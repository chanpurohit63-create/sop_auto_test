from decimal import Decimal
from pathlib import Path


APP_DIR = Path(__file__).resolve().parent
IMAGES_DIR = APP_DIR / "images"

BASE_URL = "https://soptools.tradestreet.in/#/login"
SELECTED_MODEL = "Scalping"
TRADE_SIDE = "BUY"
TARGET_OFFSET = Decimal("10")
ACTIVATION_WAIT_SECONDS = 60

HISTORY_CSV_PATH = APP_DIR / "generated_history.csv"
HISTORY_STATUS_PATH = APP_DIR / "generate history.txt"
