from pathlib import Path
import os

DEFAULT_DB_PATH = Path.home() / ".local" / "share" / "bayaz" / "bayaz.db"
DEFAULT_WEB_DIR = Path(__file__).resolve().parents[2] / "web"


def db_path() -> Path:
    return Path(os.environ.get("BAYAZ_DB_PATH", DEFAULT_DB_PATH)).expanduser()


def web_dir() -> Path:
    return Path(os.environ.get("BAYAZ_WEB_DIR", DEFAULT_WEB_DIR)).expanduser()
