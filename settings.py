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
# Set True to delete the newly created Mock Trade script at the end of main.py.
# When the script is in "Continue" state, delete_script switches it back to
# "Discontinue" first so SOPTools shows the Delete option in the Action menu.
DELETE_SCRIPT_AFTER_RUN = False

HISTORY_CSV_PATH = APP_DIR / "generated_history.csv"
HISTORY_STATUS_PATH = APP_DIR / "generate history.txt"
