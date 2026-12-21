"""
Things the app remembers between runs, stored as JSON in
%APPDATA%\\P2PShare\\ (a normal per-user folder, no admin needed):

    settings.json   the device name shown to other users, visibility
    history.json    files received with this app (newest first)
"""

import json
import os
import re
import socket
from pathlib import Path

APP_DIR = Path(os.environ.get("APPDATA", Path.home())) / "P2PShare"
SETTINGS_FILE = APP_DIR / "settings.json"
HISTORY_FILE = APP_DIR / "history.json"
MAX_HISTORY = 200

# Windows computer names: 1-15 letters, digits or hyphens, not only digits.
_WINDOWS_NAME = re.compile(r"^(?![0-9]+$)[A-Za-z0-9-]{1,15}$")


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default  # missing or damaged file: start fresh


def _write_json(path: Path, data) -> None:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    temp.replace(path)  # replace in one step, so a crash never leaves half a file


# ------------------------------------------------------------------ settings

def load_settings() -> dict:
    return _read_json(SETTINGS_FILE, {})


def save_setting(key: str, value) -> None:
    settings = load_settings()
    settings[key] = value
    _write_json(SETTINGS_FILE, settings)


def device_name() -> str:
    """The name other P2P Share users see. Defaults to the computer name."""
    return load_settings().get("device_name") or socket.gethostname()


def is_valid_windows_name(name: str) -> bool:
    return bool(_WINDOWS_NAME.match(name))


# ------------------------------------------------------------------ received files

def load_history() -> list[dict]:
    return _read_json(HISTORY_FILE, [])


def add_to_history(record: dict) -> list[dict]:
    history = [record, *load_history()][:MAX_HISTORY]
    _write_json(HISTORY_FILE, history)
    return history


def remove_from_history(path: str) -> list[dict]:
    history = [item for item in load_history() if item.get("path") != path]
    _write_json(HISTORY_FILE, history)
    return history
