import json
import re
from datetime import datetime, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright

from login import login
from settings import APP_DIR, IMAGES_DIR


OUTPUT_PATH = APP_DIR / "scalping_strategy_discovery.json"
SCREENSHOT_DIR = IMAGES_DIR / "scalping_strategy_discovery"


def _read_visible_form(page) -> dict:
    return page.evaluate(
        """() => {
          const isVisible = (element) => {
            const style = window.getComputedStyle(element);
            const rect = element.getBoundingClientRect();
            return style.display !== "none" &&
              style.visibility !== "hidden" &&
              rect.width > 0 &&
              rect.height > 0;
          };
          const cleanText = (value) => value.replace(/\\s+/g, " ").trim();
          const visibleControls = Array.from(
            document.querySelectorAll("input, select, textarea")
          ).filter(isVisible);
          const labelFor = (control) => {
            const explicit = Array.from(control.labels || [])
              .map((label) => cleanText(label.innerText))
              .filter(Boolean);
            if (explicit.length) return explicit.join(" / ");

            let parent = control.parentElement;
            for (let level = 0; parent && level < 5; level += 1) {
              const labels = Array.from(parent.querySelectorAll("label"))
                .filter(isVisible)
                .map((label) => cleanText(label.innerText))
                .filter(Boolean);
              if (labels.length) return labels.join(" / ");
              parent = parent.parentElement;
            }
            return "";
          };
          const optionsFor = (select) => Array.from(select.options).map((option) => ({
            label: cleanText(option.textContent || ""),
            value: option.value,
            disabled: option.disabled
          }));

          const fields = visibleControls.map((control) => {
            const label = labelFor(control);
            const labelRequired = Array.from(control.labels || []).some(
              (item) => /\\*/.test(item.innerText)
            );
            const required = Boolean(
              control.required ||
              control.getAttribute("aria-required") === "true" ||
              labelRequired
            );
            const field = {
              label: cleanText(label.replace(/\\*/g, "")),
              required,
              control: control.tagName.toLowerCase(),
              id: control.id || "",
              name: control.name || "",
              type: control.type || "",
              value: control.value || ""
            };
            if (control.tagName === "SELECT") {
              field.options = optionsFor(control);
            }
            return field;
          });

          return {
            visibleFieldLabels: Array.from(
              document.querySelectorAll("label")
            ).filter(isVisible).map((label) => cleanText(label.innerText)).filter(Boolean),
            requiredFields: fields.filter((field) => field.required).map((field) => field.label),
            fields,
            dropdowns: visibleControls
              .filter((control) => control.tagName === "SELECT")
              .map((select) => ({
                label: labelFor(select),
                id: select.id || "",
                name: select.name || "",
                selectedValue: select.value || "",
                options: optionsFor(select)
              }))
          };
        }"""
    )


def _safe_filename(value: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_-]+", "-", value).strip("-")
    return safe or "unnamed"


def inspect_scalping_strategies() -> dict:
    SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
    screenshots = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            login(page)

            scalping_tab = page.get_by_text("Scalping Bot", exact=True)
            if scalping_tab.count():
                scalping_tab.first.click()

            page.locator("button:has-text('Add Script')").first.click()
            warning = page.locator(".swal2-popup:visible")
            if warning.count():
                raise AssertionError(
                    f"Could not open Scalping Add Script form: "
                    f"{warning.first.inner_text()}"
                )

            page.get_by_text(
                re.compile(r"Add Script\s*[-–]\s*Scalping", re.I)
            ).wait_for(state="visible", timeout=15000)

            initial_screenshot = SCREENSHOT_DIR / "scalping_form_initial.png"
            page.screenshot(path=str(initial_screenshot), full_page=True)
            screenshots.append(str(initial_screenshot))

            target_type = page.locator("#Targetselection")
            if target_type.count() != 1:
                raise AssertionError(
                    "Could not find exactly one Scalping Target Type selector."
                )
            options = target_type.evaluate(
                """select => Array.from(select.options).map(option => ({
                  label: option.textContent.trim(),
                  value: option.value,
                  disabled: option.disabled
                }))"""
            )
            target_types = [
                option
                for option in options
                if option["label"] and option["value"] and not option["disabled"]
            ]
            if not target_types:
                raise AssertionError(
                    "The Scalping Target Type selector has no enabled options."
                )

            print("Available Scalping Target Type options:")
            for option in target_types:
                print(f"- {option['label']}")

            strategies = []
            for option in target_types:
                target_type.select_option(value=option["value"])
                page.wait_for_timeout(300)
                form = _read_visible_form(page)

                screenshot = (
                    SCREENSHOT_DIR
                    / f"target_type_{_safe_filename(option['label'])}.png"
                )
                page.screenshot(path=str(screenshot), full_page=True)
                screenshots.append(str(screenshot))

                strategies.append(
                    {
                        "strategyName": option["label"],
                        "targetTypeValue": option["value"],
                        "visibleFieldLabels": form["visibleFieldLabels"],
                        "requiredFields": form["requiredFields"],
                        "fields": form["fields"],
                        "dropdownOptions": form["dropdowns"],
                        "screenshot": str(screenshot),
                        "tradingRules": "Not assessed by this read-only discovery."
                    }
                )

            discovery = {
                "application": "SOPTools",
                "section": "Scalping",
                "discoveredAtUtc": datetime.now(timezone.utc).isoformat(),
                "targetTypeOptions": options,
                "strategies": strategies,
                "screenshots": screenshots,
                "inspectionNotes": [
                    "No script was submitted.",
                    "No existing script status was changed.",
                    "No trade history was generated.",
                    "Target type selections only changed the unsaved Add Script form."
                ]
            }
            OUTPUT_PATH.write_text(
                json.dumps(discovery, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            print(f"Discovery saved to {OUTPUT_PATH}.")
            return discovery
        finally:
            browser.close()


if __name__ == "__main__":
    inspect_scalping_strategies()
