# SOPTools

Automated trading workflow for browsing the Tradestreet SOPTools app, creating a scalping script, waiting for activation, generating history, and sending the exported CSV to Gemini for analysis.

## What this project does

- Logs in to the Tradestreet SOPTools portal with Playwright
- Adds a script for a configured trade side and target offset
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

## Run the flow

```bash
python main.py
```

This will create or update generated CSV and analysis artifacts in the project directory.

## Notes

- The workflow is designed around the external Tradestreet SOPTools web app and may require valid credentials and a live market session.
- Generated CSV and analysis files are ignored by Git to avoid committing local output and secrets.
- Some tests exercise end-to-end browser actions against the live site and may fail when the site is unavailable or a script does not exist yet.
