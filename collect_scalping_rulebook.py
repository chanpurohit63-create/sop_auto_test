import json
import re
from datetime import datetime, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright

from login import login
from settings import APP_DIR, IMAGES_DIR


SOURCE_URL = "https://soptools.tradestreet.in/#/user/discription"
STRATEGY_TYPES = (
    "Single",
    "Fixed Target",
    "Average Target",
    "Entry Wise Target",
    "Entry Wise SL",
)
OUTPUT_PATH = APP_DIR / "scalping_rulebook.json"
SCREENSHOT_DIR = IMAGES_DIR / "scalping_rulebook"


def _slug(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "-", value).strip("-") or "strategy"


def _select_strategy_type(page, strategy_name: str) -> None:
    for select in page.locator("select").all():
        matching_options = select.locator("option").filter(
            has_text=re.compile(rf"^{re.escape(strategy_name)}$")
        )
        if matching_options.count():
            value = matching_options.first.get_attribute("value")
            if value is None:
                raise AssertionError(
                    f"Strategy option {strategy_name!r} has no value."
                )
            select.select_option(value=value)
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(500)
            return

    for role in ("tab", "button", "link"):
        control = page.get_by_role(role, name=strategy_name, exact=True)
        if control.count() and control.first.is_visible():
            control.first.click()
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(500)
            return

    matches = page.get_by_text(strategy_name, exact=True)
    for index in range(matches.count()):
        match = matches.nth(index)
        if not match.is_visible():
            continue
        clicked = match.evaluate(
            """element => {
              const control = element.closest(
                'button, a, [role="tab"], [role="button"], [role="option"]'
              );
              if (!control) return false;
              control.click();
              return true;
            }"""
        )
        if clicked:
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(500)
            return

    raise AssertionError(
        f"Could not find a visible control for strategy type {strategy_name!r}."
    )


def _scroll_and_capture(page, strategy_name: str) -> list[str]:
    paths = []
    scroll_index = 0
    while True:
        scroll_index += 1
        if scroll_index > 200:
            raise AssertionError(
                f"Description for {strategy_name!r} exceeded 200 scroll captures."
            )

        screenshot = SCREENSHOT_DIR / (
            f"{_slug(strategy_name)}_scroll_{scroll_index:03d}.png"
        )
        page.screenshot(path=str(screenshot))
        paths.append(str(screenshot))

        previous_y = page.evaluate("window.scrollY")
        page.evaluate("window.scrollBy(0, window.innerHeight * 0.8)")
        page.wait_for_timeout(200)
        current = page.evaluate(
            """() => ({
              y: window.scrollY,
              height: document.documentElement.scrollHeight,
              viewport: window.innerHeight
            })"""
        )
        if current["y"] <= previous_y or (
            current["y"] + current["viewport"] >= current["height"]
        ):
            break

    page.evaluate("window.scrollTo(0, 0)")
    page.wait_for_timeout(200)
    return paths


def _extract_visible_content(page) -> dict:
    return page.evaluate(
        """() => {
          const visible = (element) => {
            const style = window.getComputedStyle(element);
            const rect = element.getBoundingClientRect();
            return style.display !== "none" &&
              style.visibility !== "hidden" &&
              rect.width > 0 &&
              rect.height > 0;
          };
          const root = Array.from(
            document.querySelectorAll("main, [role='main'], article")
          ).find(visible) || document.body;
          const text = (element) => element.innerText || element.textContent || "";
          const withinRoot = (element) => root === element || root.contains(element);
          const elements = Array.from(root.querySelectorAll(
            "h1, h2, h3, h4, h5, h6, p, li, blockquote, dt, dd, " +
            "[class*='formula' i], [class*='note' i], [class*='example' i], " +
            "[class*='math' i], [class*='katex' i], [class*='equation' i]"
          )).filter(element => visible(element) && withinRoot(element));
          const tables = Array.from(root.querySelectorAll("table"))
            .filter(visible)
            .map(table => ({
              text: text(table),
              rows: Array.from(table.querySelectorAll("tr")).map(row =>
                Array.from(row.querySelectorAll("th, td")).map(cell => text(cell))
              ),
              html: table.outerHTML
            }));
          const images = Array.from(root.querySelectorAll("img, svg"))
            .filter(visible)
            .map(image => ({
              tag: image.tagName.toLowerCase(),
              alt: image.getAttribute("alt") || "",
              title: image.getAttribute("title") || "",
              src: image.getAttribute("src") || "",
              accessibleName: image.getAttribute("aria-label") || "",
              text: text(image),
              html: image.outerHTML
            }));

          return {
            strategyName: document.title,
            pageText: text(root),
            textBlocks: elements.map(element => ({
              tag: element.tagName.toLowerCase(),
              className: typeof element.className === "string"
                ? element.className
                : "",
              text: text(element),
              html: element.outerHTML
            })),
            tables,
            images
          };
        }"""
    )


def collect_scalping_rulebook() -> dict:
    SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
    strategy_records = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=False)
        try:
            page = browser.new_page()
            login(page)
            page.goto(SOURCE_URL, wait_until="networkidle")

            for strategy_name in STRATEGY_TYPES:
                _select_strategy_type(page, strategy_name)
                screenshots = _scroll_and_capture(page, strategy_name)
                page.screenshot(
                    path=str(SCREENSHOT_DIR / f"{_slug(strategy_name)}_full.png"),
                    full_page=True,
                )
                screenshots.append(
                    str(SCREENSHOT_DIR / f"{_slug(strategy_name)}_full.png")
                )
                content = _extract_visible_content(page)
                strategy_records.append(
                    {
                        "strategyName": strategy_name,
                        "descriptionAndVisibleContent": content["pageText"],
                        "textBlocks": content["textBlocks"],
                        "tables": content["tables"],
                        "images": content["images"],
                        "screenshots": screenshots,
                    }
                )

            rulebook = {
                "sourceUrl": SOURCE_URL,
                "collectedAtUtc": datetime.now(timezone.utc).isoformat(),
                "strategyTypesRequested": list(STRATEGY_TYPES),
                "strategies": strategy_records,
                "notes": [
                    "Content is extracted from the rendered page without interpretation.",
                    "No scripts were submitted or modified.",
                    "No trade history was generated.",
                ],
            }
            OUTPUT_PATH.write_text(
                json.dumps(rulebook, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            print(f"Rulebook saved to {OUTPUT_PATH}.")
            return rulebook
        finally:
            browser.close()


if __name__ == "__main__":
    collect_scalping_rulebook()
