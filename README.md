# SOPTools

Automated trading workflow for browsing the Tradestreet SOPTools app, creating a scalping script, waiting for activation, generating history, and sending the exported CSV to Gemini for analysis.

## What this project does

- Logs in to the Tradestreet SOPTools portal with Playwright
- Opens Dashboard > Current Script and selects the strategy from `settings.py`
- Adds a Scalping Bot script for the configured trade side and target offset
- Waits for script activation
- Generates historical trade data for the target script
- Stores CSV output and status text in the project folder
- Sends the CSV to Gemini for analysis via the Google GenAI SDK

## Project layout

- `main.py`: end-to-end workflow entry point
- `login.py`: login automation
- `add_script.py`: create a script for the configured market setup
- `continue_script.py`: wait for activation and continue the workflow
- `generate_history.py`: generate history from the live app and validate output
- `llm.py`: Gemini-based CSV review and summary
- `settings.py`: runtime configuration and output paths
- `*_test.py`: verification scripts for the workflow components

## Requirements

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
```

## Environment setup

Copy the example environment file and add your Gemini key:

```bash
cp .env.example .env
```

Then edit `.env` and set a valid API key:

```env
GEMINI_API_KEY=your_api_key_here
GEMINI_MODEL=gemini-2.5-flash
```

## Run the automated trading flow

> **This is not the read-only bug audit.** `main.py` creates and continues a script and may generate trade history. Keep it separate from exploratory testing.

```bash
python main.py
```

This will create or update generated CSV and analysis artifacts in the project directory.

## Run the read-only SDET audit

Use the audit for exploratory testing, including when switching to another authorized SOPTools account. It prompts for that account's username/password (or accepts `SOPTOOLS_USERNAME` and `SOPTOOLS_PASSWORD` from the process environment). Do not put credentials in source files or reports. If CAPTCHA appears, complete it in the visible browser. To ensure PowerShell prompts instead of reusing credentials from this terminal, clear those variables first:

```powershell
Remove-Item Env:SOPTOOLS_USERNAME, Env:SOPTOOLS_PASSWORD -ErrorAction SilentlyContinue
python audit_current_script.py
```

The audit exercises **Dashboard > Current Script > configured strategy > Add Script**, inspects the Scalping form, and records DOM/selector drift, duplicate IDs, missing programmatic form labels, browser JavaScript/console errors, failed requests, and server errors. It does **not** click Add/Submit on the form, edit, continue, or delete a script, or enable Live Trading.

- `current_script_scalping_latest.json` is the latest run.
- `audit_reports/current_script/<run-id>/report.json` preserves each completed or failed run; previous runs are not overwritten.
- Set a different archive location with `--archive-dir PATH`, or a different latest-report path with `--output PATH`.
- Dynamic exchange/symbol/expiry options can vary between accounts and market sessions; review those drift findings before treating them as defects.
- This baseline currently audits the **Scalping Bot** form only. Other strategy forms need their own verified inventories before expanding coverage.
- Reports are local generated evidence and are Git-ignored. Review them before sharing because even metadata can identify an account or environment.

## Run the application-wide read-only audit

The approved application-wide audit checks the 14 observed sidebar routes, Dashboard tabs, all five Current Script strategy tabs, four available non-submitting script forms, and the Backtest subviews. It captures masked screenshots and sanitized UI metadata; it does not read input values or table row contents.

```powershell
python audit_application.py
```

The runner only navigates routes/tabs and opens the Add Script forms for inspection. It never submits a form. It does not activate row actions, Live Trading, the simulator, purchases, ticket creation, or account settings.

- `READ_ONLY_TEST_EXECUTION_REPORT.md` contains the latest detailed execution summary.
- `application_readonly_latest.json` contains the latest structured run.
- `audit_reports/application_readonly/<run-id>/report.json` archives each run and stores masked screenshots.
- Use `python -m unittest discover -v` to run offline regression tests without logging in.
- A route can be marked partial when the app exposes a loading/empty state or its page heading is not yet verified. Review the archived screenshot and diagnostics; do not infer missing controls.

Run offline regression tests without logging in:

```powershell
python -m unittest discover -v
```

Run the reusable offline trade validators and generate HTML/JSON test reports:

```powershell
python -m pytest -q
```

Pytest writes `reports/report.html` and `reports/report.json` (ignored by Git).
The SC-004 browser workflow is skipped unless `SOPTOOLS_ENABLE_LIVE_MOCK_TRADE=1`
is explicitly set. Do not set that variable unless a live Mock Trade run has
been authorized; no real broker orders are part of the offline suite.

The 10-row historical baseline CSV is not checked into this workspace. Place
the authorized, sanitized records at `historical_baseline.csv` to load it with
`utils.test_data.load_historical_baseline`; the loader rejects any file that
does not contain exactly 10 trade rows. Tests that reproduce the documented
summary totals use explicitly synthetic values and are not represented as
historical trade evidence.

## Notes

- The workflow is designed around the external Tradestreet SOPTools web app and may require valid credentials and a live market session.
- Generated CSV and analysis files are ignored by Git to avoid committing local output and secrets.
- Some tests exercise end-to-end browser actions against the live site and may fail when the site is unavailable or a script does not exist yet.
- `STRATEGY_TAB` defaults to `Scalping Bot`. The current configured trade-side and target-offset form workflow only supports Scalping Bot; other strategy forms are detected and left unsubmitted until their field mappings are implemented. The inspected ChartingPlatform page does not currently expose an Add Script button.
- Script creation explicitly selects and verifies `Mock Trade`. `DELETE_SCRIPT_AFTER_RUN` defaults to `False`.
- `current_script_scalping_inventory.json` is the UI baseline. The live DOM has a confirmed duplicate ID on the Working Day selector (`multiSelection`). The audit also checks control labels and browser/network errors without recording script-row values.
- An earlier Edit workflow run reported `Exit Day` reverting to `Intraday` after a successful update; the tester has manually verified this. Reproduce it with the app team's known-safe test script before treating it as an account-independent regression.
