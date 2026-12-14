"""Налаштування бота. Токен: змінна середовища BOT_TOKEN або файл token.txt поруч із програмою."""
import os
from datetime import datetime
from zoneinfo import ZoneInfo

BASE_DIR = os.path.dirname(os.path.abspath(__file__))  # файли лежать поруч із програмою, звідки б її не запустили


def _read_token() -> str:
    """Токен зі змінної BOT_TOKEN, а якщо її немає — з першого рядка файлу token.txt."""
    token = os.getenv("BOT_TOKEN", "9062286074:AAHzp9UkzDThmMxmHWMew4oOWNiParkjqDM").strip()
    path = os.path.join(BASE_DIR, "token.txt")
    if not token and os.path.isfile(path):
        with open(path, encoding="utf-8") as file:
            token = file.read().strip()
    return token


BOT_TOKEN = _read_token()
DB_PATH = os.getenv("DB_PATH", os.path.join(BASE_DIR, "helper.db"))
DEFAULT_REMIND_TIME = "19:00"

try:
    TZ = ZoneInfo("Europe/Kyiv")
except Exception:  # на Windows без пакета tzdata часового поясу може не бути
    TZ = datetime.now().astimezone().tzinfo
