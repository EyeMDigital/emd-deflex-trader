# services/theme_store.py

import json
import os

THEME_FILE = os.path.join(os.path.dirname(__file__), "..", "theme.json")

def get_saved_theme():
    """
    Read the saved theme from theme.json (light/dark).
    If the file does not exist, default to 'light'.
    """
    try:
        with open(THEME_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            # Only accept "light" or "dark"
            if data.get("theme") in ("light", "dark"):
                return data["theme"]
    except (FileNotFoundError, json.JSONDecodeError):
        pass
    return "light"

def save_theme(theme_value: str):
    """
    Write the chosen theme ('light' or 'dark') into theme.json.
    """
    if theme_value not in ("light", "dark"):
        # ignore invalid values
        return
    payload = {"theme": theme_value}
    with open(THEME_FILE, "w", encoding="utf-8") as f:
        json.dump(payload, f)
