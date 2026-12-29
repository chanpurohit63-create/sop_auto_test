
import json
import time
import html
from pathlib import Path
from datetime import datetime
from playwright.sync_api import sync_playwright

BASE_URL = "https://soptools.tradestreet.in/#/login"

OUTPUT_DIR = Path("audit_reports")
OUTPUT_DIR.mkdir(exist_ok=True)

events = []
request_times = {}
authenticated = False


def record(event_type, details):
    events.append({
        "time": datetime.now().isoformat(timespec="seconds"),
        "type": event_type,
        "details": details
    })


def safe_url(url):
    # Hide common sensitive query parameters
    import re
    return re.sub(
        r"(?i)(token|password|secret|key|session)=([^&]+)",
        r"\1=REDACTED",
        url
    )


def on_request(request):
    request_times[id(request)] = time.time()


def on_response(response):
    request = response.request
    elapsed = time.time() - request_times.pop(id(request), time.time())

    status = response.status
    url = safe_url(response.url)

    if status >= 400:
        category = "HTTP_ERROR"

        if status == 401 and not authenticated:
            category = "PRE_LOGIN_401"

        record(category, {
            "method": request.method,
            "url": url,
            "status": status,
            "duration_seconds": round(elapsed, 2)
        })

    elif elapsed > 5:
        record("SLOW_API", {
            "method": request.method,
            "url": url,
            "status": status,
            "duration_seconds": round(elapsed, 2)
        })


def on_request_failed(request):
    record("REQUEST_FAILED", {
        "method": request.method,
        "url": safe_url(request.url),
        "failure": request.failure
    })


def on_console(message):
    if message.type == "error":
        record("CONSOLE_ERROR", {
            "message": message.text
        })


def on_page_error(error):
    record("PAGE_ERROR", {
        "message": str(error)
    })


def generate_report():
    json_path = OUTPUT_DIR / "network-errors.json"
    html_path = OUTPUT_DIR / "bug-report.html"

    json_path.write_text(
        json.dumps(events, indent=4),
        encoding="utf-8"
    )

    rows = ""

    for event in events:
        rows += f"""
        <tr>
            <td>{html.escape(event['time'])}</td>
            <td>{html.escape(event['type'])}</td>
            <td><pre>{html.escape(json.dumps(event['details'], indent=2))}</pre></td>
        </tr>
        """

    report = f"""
    <html>
    <head>
        <title>SOPTOOLS QA Audit Report</title>
        <style>
            body {{ font-family: Arial; padding: 20px; }}
            table {{ border-collapse: collapse; width: 100%; }}
            td, th {{ border: 1px solid #ccc; padding: 8px; }}
            th {{ background: #eee; }}
            pre {{ white-space: pre-wrap; }}
        </style>
    </head>
    <body>
        <h1>SOPTOOLS QA Audit Report</h1>
        <p>Total findings: {len(events)}</p>
        <table>
            <tr><th>Time</th><th>Type</th><th>Details</th></tr>
            {rows}
        </table>
    </body>
    </html>
    """

    html_path.write_text(report, encoding="utf-8")

    print("\nAudit completed!")
    print("JSON:", json_path.resolve())
    print("HTML:", html_path.resolve())


def main():
    global authenticated

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        page = browser.new_page()

        # Start monitoring before login
        page.on("request", on_request)
        page.on("response", on_response)
        page.on("requestfailed", on_request_failed)
        page.on("console", on_console)
        page.on("pageerror", on_page_error)

        try:
            page.goto(BASE_URL, wait_until="domcontentloaded")

            print("\nSOPTOOLS login karo.")
            print("CAPTCHA ho to manually complete karo.")

            input("Successful login ke baad yahan Enter dabao... ")

            authenticated = True

            print("\nMonitoring started.")
            print("Ab dashboard, Clients, Backtest aur safe UI test cases check karo.")
            print("Real payment, recharge ya live trade execute mat karna.")

            input("\nTesting complete hone par Enter dabao... ")

        except Exception as error:
            record("AUDIT_RUN_ERROR", {"message": str(error)})

        finally:
            generate_report()
            browser.close()


if __name__ == "__main__":
    main()
