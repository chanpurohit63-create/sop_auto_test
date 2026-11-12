import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

from playwright.sync_api import expect

from settings import IMAGES_DIR


@dataclass
class HistoryResult:
    headers: list[str]
    records: list[dict[str, str]]
    summary_text: str = ""
    no_records_message: str = ""
    selected_row_count: int = 0


def _is_expected_no_data_response(message: str) -> bool:
    return (
        "No Record Found" in message
        and "No data available for the selected criteria." in message
    )


def _normalize_cell(value: str, header: str) -> str:
    value = value.strip()
    if value.lower().startswith(header.lower()):
        return value[len(header):].lstrip(" :\t")
    return value


def _select_target_history_row(page, unique_name: str) -> int:
    history_search = page.get_by_placeholder("Search by unique name")
    if history_search.count() != 1:
        raise AssertionError("Could not find the unique-name history search.")
    history_search.fill(unique_name)
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(500)

    table = None
    unique_name_column = -1
    execution_column = -1
    for candidate in page.locator("table").all():
        headers = [
            header.strip().casefold()
            for header in candidate.locator("thead th").all_inner_texts()
        ]
        if "unique name" in headers and "trade execution" in headers:
            table = candidate
            unique_name_column = headers.index("unique name")
            execution_column = headers.index("trade execution")
            break
    if table is None:
        raise AssertionError(
            "Could not find the history table with Unique Name and "
            "Trade Execution columns."
        )

    target_rows = []
    for row in table.locator("tbody tr").all():
        cells = row.locator("td")
        if cells.count() <= max(unique_name_column, execution_column):
            continue

        row_name = cells.nth(unique_name_column).inner_text().strip()
        checkbox = row.locator('input[type="checkbox"]').first
        if checkbox.count() == 0:
            if row_name == unique_name:
                raise AssertionError(
                    f"History row for {unique_name} has no selection checkbox."
                )
            continue

        if row_name == unique_name:
            execution_mode = cells.nth(execution_column).inner_text().strip()
            if execution_mode.casefold() != "mock trade":
                raise AssertionError(
                    f"Refusing to generate history for {unique_name}: "
                    f"Trade Execution is {execution_mode!r}, not 'Mock Trade'."
                )
            target_rows.append((row, checkbox))
            if not checkbox.is_checked():
                checkbox.check()
        elif checkbox.is_checked():
            checkbox.uncheck()

    if len(target_rows) != 1:
        raise AssertionError(
            f"Expected exactly one history row for {unique_name}; "
            f"found {len(target_rows)}."
        )

    selected_rows = []
    for row in table.locator("tbody tr").all():
        checkbox = row.locator('input[type="checkbox"]').first
        if checkbox.count() and checkbox.is_checked():
            cells = row.locator("td")
            selected_rows.append(
                cells.nth(unique_name_column).inner_text().strip()
            )

    if selected_rows != [unique_name]:
        raise AssertionError(
            f"Expected only {unique_name} to be selected; "
            f"found {selected_rows!r}."
        )
    return len(selected_rows)


def _read_generated_history(page) -> tuple[str, list[str], list[dict[str, str]]]:
    heading = page.get_by_text("Total Profit/Loss Overview", exact=True).last
    expect(heading).to_be_visible(timeout=15000)
    section = heading

    for _ in range(8):
        section = section.locator("xpath=..")
        if section.evaluate(
            "(element) => ['BODY', 'HTML'].includes(element.tagName)"
        ):
            break

        summary_text = section.inner_text().strip()
        if "Total PnL:" not in summary_text:
            continue

        for table in section.locator("table").all():
            rows = table.locator("tr").all()
            headers = []
            for row in rows:
                cells = [
                    cell.strip()
                    for cell in row.locator("th, td").all_text_contents()
                    if cell.strip()
                ]
                if "Entry Price" in cells and "Target" in cells:
                    headers = cells
                    break
            if not headers:
                continue

            records = []
            for row in rows:
                raw_values = row.locator("td").all_text_contents()
                if not raw_values:
                    continue
                values = [
                    _normalize_cell(value, header)
                    for value, header in zip(raw_values, headers)
                ]
                record = dict(zip(headers, values))
                if any(record.values()):
                    records.append(record)

            if records:
                return summary_text, headers, records

    raise AssertionError("Generated history summary had no readable trade table.")


def generate_history(
    page,
    model_name: str,
    unique_name: str,
    from_date: date,
    to_date: date,
) -> HistoryResult:
    page.get_by_text("Trade History", exact=True).first.click()
    page.wait_for_load_state("networkidle")

    model_search = page.get_by_placeholder("Search Symbol, Type, Target, Token...")
    model_search.fill(model_name)
    page.get_by_text(model_name, exact=True).last.click()
    if model_name.lower() not in model_search.input_value().lower():
        raise AssertionError(f"Could not select the {model_name} model.")

    clear_search = page.locator('button[title="Clear search"]')
    if clear_search.is_visible():
        clear_search.click()

    date_inputs = page.locator(".react-datepicker__input-container input")
    date_inputs.nth(0).fill(from_date.strftime("%d/%m/%Y"))
    date_inputs.nth(0).press("Enter")
    date_inputs.nth(1).fill(to_date.strftime("%d/%m/%Y"))
    date_inputs.nth(1).press("Enter")
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(3000)

    selected_row_count = _select_target_history_row(page, unique_name)
    print(f"Selected {selected_row_count} history row for {unique_name}.")

    generate_button = page.get_by_role(
        "button", name=re.compile(r"Generate History", re.I)
    )
    expect(generate_button).to_be_enabled(timeout=10000)
    generate_button.click()
    page.wait_for_timeout(2000)

    dialog = page.locator(".swal2-popup")
    if dialog.is_visible() and "No Record Found" in dialog.inner_text():
        message = dialog.inner_text()
        dialog.get_by_role("button", name="OK", exact=True).click()
        return HistoryResult(
            headers=[],
            records=[],
            no_records_message=message,
            selected_row_count=selected_row_count,
        )

    summary_text, headers, records = _read_generated_history(page)
    page.screenshot(
        path=str(IMAGES_DIR / "after_history_generation.png"),
        full_page=True,
    )
    return HistoryResult(
        headers=headers,
        records=records,
        summary_text=summary_text,
        selected_row_count=selected_row_count,
    )


def validate_target(
    records: list[dict[str, str]],
    unique_name: str,
    trade_side: str,
    target_offset: Decimal,
) -> str:
    matching_record = next(
        (
            record
            for record in records
            if record.get("GroupN", "").strip() == unique_name
        ),
        None,
    )
    if matching_record is None:
        return (
            f"Target validation: SKIPPED\n"
            f"Reason: Generated history did not include {unique_name}.\n"
        )

    try:
        entry_price = Decimal(matching_record["Entry Price"].replace(",", ""))
        target_price = Decimal(matching_record["Target"].replace(",", ""))
    except (KeyError, InvalidOperation) as error:
        raise AssertionError(
            f"Could not parse Entry Price and Target for {unique_name}."
        ) from error

    normalized_side = trade_side.upper()
    if normalized_side == "BUY":
        expected_target = entry_price + target_offset
    elif normalized_side == "SELL":
        expected_target = entry_price - target_offset
    else:
        raise ValueError(f"Unsupported trade side: {trade_side}")

    status = "PASS" if target_price == expected_target else "FAIL"
    validation = (
        f"Target validation: {status}\n"
        f"Trade side: {normalized_side}\n"
        f"Configured target offset: {target_offset}\n"
        f"Entry Price: {entry_price}\n"
        f"Expected Target: {expected_target}\n"
        f"Generated Target: {target_price}\n"
    )
    if status == "FAIL":
        raise AssertionError(
            f"Generated Target {target_price} does not match expected "
            f"{expected_target} for {unique_name}."
        )
    return validation
