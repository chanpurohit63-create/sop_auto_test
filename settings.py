from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path


APP_DIR = Path(__file__).resolve().parent
IMAGES_DIR = APP_DIR / "images"

BASE_URL = "https://soptools.tradestreet.in/#/login"
SELECTED_MODEL = "Scalping"
STRATEGY_TAB = "Scalping Bot"
TRADE_SIDE = "BUY"
TARGET_OFFSET = Decimal("10")
ACTIVATION_WAIT_SECONDS = 60
IST = timezone(timedelta(hours=5, minutes=30))
AFTER_HOURS_CUTOFF_HOUR = 15  # 3:00 PM IST
POST_ACTION_WAIT_SECONDS = 30
# Set True to delete the newly created Mock Trade script at the end of main.py.
# When the script is in "Continue" state, delete_script switches it back to
# "Discontinue" first so SOPTools shows the Delete option in the Action menu.
DELETE_SCRIPT_AFTER_RUN = False

HISTORY_CSV_PATH = APP_DIR / "generated_history.csv"
HISTORY_STATUS_PATH = APP_DIR / "generate history.txt"


def post_action_wait_seconds(now: datetime | None = None) -> int:
    current = now if now is not None else datetime.now(IST)
    if current.tzinfo is not None:
        current = current.astimezone(IST)
    return POST_ACTION_WAIT_SECONDS if current.hour >= AFTER_HOURS_CUTOFF_HOUR else 0


def wait_after_script_action(
    page,
    action_name: str,
    wait_seconds: int | None = None,
) -> int:
    seconds = (
        post_action_wait_seconds()
        if wait_seconds is None
        else max(0, int(wait_seconds))
    )
    if seconds > 0:
        print(
            f"Waiting {seconds} seconds after {action_name} "
            "(post-3:00 PM IST timer)."
        )
        page.wait_for_timeout(seconds * 1000)
    return seconds
