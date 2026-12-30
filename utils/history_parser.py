"""Header-order-independent Trade History parser and identity matcher."""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field


CANONICAL_HISTORY_HEADERS = (
    "S.No",
    "Symbol",
    "Trade",
    "Entry Time",
    "Entry Price",
    "Exit Time",
    "Exit Price",
    "Trade Type",
    "Target",
    "SL",
    "Lot Size",
    "PnL",
    "ExitReason",
    "MainSymbol",
    "TradeExecution",
)

_HEADER_ALIASES: dict[str, str] = {
    "s.no": "s_no",
    "sno": "s_no",
    "sr no": "s_no",
    "sr.no": "s_no",
    "symbol": "symbol",
    "trade": "trade",
    "side": "trade",
    "transaction type": "trade",
    "entry time": "entry_time",
    "entrytime": "entry_time",
    "entry price": "entry_price",
    "entryprice": "entry_price",
    "exit time": "exit_time",
    "exittime": "exit_time",
    "exit price": "exit_price",
    "exitprice": "exit_price",
    "trade type": "trade_type",
    "tradetype": "trade_type",
    "target": "target",
    "sl": "sl",
    "stoploss": "sl",
    "stop loss": "sl",
    "lot size": "lot_size",
    "lotsize": "lot_size",
    "lot": "lot_size",
    "quantity": "quantity",
    "qty": "quantity",
    "executed quantity": "quantity",
    "pnl": "pnl",
    "p&l": "pnl",
    "profit/loss": "pnl",
    "exitreason": "exit_reason",
    "exit reason": "exit_reason",
    "reason": "exit_reason",
    "status": "status",
    "mainsymbol": "main_symbol",
    "main symbol": "main_symbol",
    "tradeexecution": "trade_execution",
    "trade execution": "trade_execution",
    "strategy tag": "strategy_tag",
    "stg": "strategy_tag",
    "groupn": "strategy_tag",
    "group name": "strategy_tag",
    "unique name": "strategy_tag",
    "price": "price",
}

_SUMMARY_PREFIXES = ("total", "summary", "gross profit", "gross loss", "net pnl")


def _normalize_header(header: str) -> str:
    cleaned = re.sub(r"\s+", " ", str(header).strip()).casefold()
    return _HEADER_ALIASES.get(cleaned, re.sub(r"[^a-z0-9]+", "_", cleaned).strip("_"))


def _strip_label_prefix(value: str, raw_header: str) -> str:
    text = str(value).strip()
    header = str(raw_header).strip()
    if header and text.casefold().startswith(header.casefold()):
        remainder = text[len(header):]
        if remainder.startswith((" ", ":", "\t")):
            return remainder.lstrip(" :\t")
    return text


@dataclass(frozen=True)
class TradeRecord:
    """Normalized representation of a single Trade History UI or CSV row."""

    s_no: str = ""
    symbol: str = ""
    trade: str = ""
    entry_time: str = ""
    entry_price: str = ""
    exit_time: str = ""
    exit_price: str = ""
    trade_type: str = ""
    target: str = ""
    sl: str = ""
    lot_size: str = ""
    quantity: str = ""
    pnl: str = ""
    exit_reason: str = ""
    status: str = ""
    main_symbol: str = ""
    trade_execution: str = ""
    strategy_tag: str = ""
    price: str = ""
    raw: dict[str, str] = field(default_factory=dict)

    @property
    def is_cancelled(self) -> bool:
        status_cf = self.status.strip().casefold()
        reason_cf = self.exit_reason.strip().casefold()
        if "cancel" in status_cf or "cancel" in reason_cf:
            return True
        if status_cf == "" and any(
            token in reason_cf
            for token in (
                "timeframe expired",
                "paper discontinue",
                "trading disabled",
                "script discontinued",
                "invalid signal",
                "entry not executed",
                "duplicate signal",
            )
        ):
            return True
        return False

    def identity_key(self) -> tuple[str, str, str]:
        """Stable identity independent of table row numbering or sort order."""
        return (
            self.symbol.strip().upper(),
            self.entry_time.strip(),
            self.strategy_tag.strip(),
        )

    def as_dict(self) -> dict[str, str]:
        return {
            "s_no": self.s_no,
            "symbol": self.symbol,
            "trade": self.trade,
            "entry_time": self.entry_time,
            "entry_price": self.entry_price,
            "exit_time": self.exit_time,
            "exit_price": self.exit_price,
            "trade_type": self.trade_type,
            "target": self.target,
            "sl": self.sl,
            "lot_size": self.lot_size,
            "quantity": self.quantity,
            "pnl": self.pnl,
            "exit_reason": self.exit_reason,
            "status": self.status,
            "main_symbol": self.main_symbol,
            "trade_execution": self.trade_execution,
            "strategy_tag": self.strategy_tag,
            "price": self.price,
        }


def _record_from_mapping(mapping: dict[str, object]) -> TradeRecord:
    raw: dict[str, str] = {}
    canonical: dict[str, str] = {}
    for key, value in mapping.items():
        text = "" if value is None else str(value).strip()
        raw[str(key)] = text
        norm_key = _normalize_header(str(key))
        canonical[norm_key] = text

    return TradeRecord(
        s_no=canonical.get("s_no", ""),
        symbol=canonical.get("symbol", ""),
        trade=canonical.get("trade", ""),
        entry_time=canonical.get("entry_time", ""),
        entry_price=canonical.get("entry_price", ""),
        exit_time=canonical.get("exit_time", ""),
        exit_price=canonical.get("exit_price", ""),
        trade_type=canonical.get("trade_type", ""),
        target=canonical.get("target", ""),
        sl=canonical.get("sl", ""),
        lot_size=canonical.get("lot_size", ""),
        quantity=canonical.get("quantity", ""),
        pnl=canonical.get("pnl", ""),
        exit_reason=canonical.get("exit_reason", ""),
        status=canonical.get("status", ""),
        main_symbol=canonical.get("main_symbol", ""),
        trade_execution=canonical.get("trade_execution", ""),
        strategy_tag=canonical.get("strategy_tag", ""),
        price=canonical.get("price", ""),
        raw=raw,
    )


def _is_summary_or_blank_row(values: list[str]) -> bool:
    if not any(v.strip() for v in values):
        return True
    first_non_empty = next((v.strip().casefold() for v in values if v.strip()), "")
    if any(first_non_empty.startswith(prefix) for prefix in _SUMMARY_PREFIXES):
        return True
    return False


def parse_table_rows(
    headers: list[str] | tuple[str, ...],
    rows: list[list[str] | tuple[str, ...]],
) -> list[TradeRecord]:
    """Parse table rows by header name rather than fixed positional assumptions."""
    if not headers:
        raise ValueError("Cannot parse Trade History without table headers.")

    records: list[TradeRecord] = []
    for raw_row in rows:
        cleaned = [
            _strip_label_prefix(cell, header)
            for header, cell in zip(headers, raw_row)
        ]
        if _is_summary_or_blank_row(cleaned):
            continue
        mapping = dict(zip(headers, cleaned))
        records.append(_record_from_mapping(mapping))
    return records


def parse_dicts(items: list[dict[str, object]]) -> list[TradeRecord]:
    """Convert a list of dict records (e.g., fixtures or JSON rows) to TradeRecord."""
    return [_record_from_mapping(item) for item in items]


def parse_csv_text(csv_text: str) -> list[TradeRecord]:
    """Parse Trade History CSV content (handles UTF-8 BOM and header aliases)."""
    cleaned_text = csv_text.lstrip("\ufeff")
    reader = csv.reader(io.StringIO(cleaned_text))
    rows = list(reader)
    if not rows:
        return []
    return parse_table_rows(rows[0], rows[1:])


def find_trade(
    records: list[TradeRecord],
    *,
    symbol: str,
    entry_time: str | None = None,
    strategy_tag: str | None = None,
    require_unique: bool = False,
) -> TradeRecord | None:
    """Locate a trade by Symbol + optional Entry Time + Strategy Tag."""
    target_symbol = symbol.strip().upper()
    target_time = entry_time.strip() if entry_time is not None else None
    target_tag = strategy_tag.strip() if strategy_tag is not None else None

    matches = [
        record
        for record in records
        if record.symbol.strip().upper() == target_symbol
        and (target_time is None or record.entry_time.strip() == target_time)
        and (target_tag is None or record.strategy_tag.strip() == target_tag)
    ]
    if not matches:
        return None
    if require_unique and len(matches) > 1:
        raise ValueError(
            f"Expected unique trade match for symbol={symbol!r}, "
            f"entry_time={entry_time!r}, strategy_tag={strategy_tag!r}; "
            f"found {len(matches)} matches."
        )
    return matches[0]


def extract_table_from_page(page, *, max_pages: int = 100) -> list[TradeRecord]:
    """Read paginated Trade History table rows from a Playwright page dynamically."""
    all_records: list[TradeRecord] = []
    for _ in range(max_pages):
        table = None
        headers: list[str] = []
        for candidate in page.locator("table").all():
            candidate_headers = [
                re.sub(r"\s+", " ", text).strip()
                for text in candidate.locator("thead th").all_inner_texts()
                if text.strip()
            ]
            normalized = {_normalize_header(h) for h in candidate_headers}
            if "symbol" in normalized and (
                "entry_price" in normalized or "pnl" in normalized
            ):
                table = candidate
                headers = candidate_headers
                break

        if table is None:
            break

        raw_rows = [
            row.locator("td").all_text_contents()
            for row in table.locator("tbody tr").all()
        ]
        all_records.extend(parse_table_rows(headers, raw_rows))

        next_page = page.get_by_role("button", name="Next Page")
        if next_page.count() == 0 or next_page.is_disabled():
            break
        next_page.click()
        page.wait_for_load_state("networkidle")

    return all_records
