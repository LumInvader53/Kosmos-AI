"""Remembers a few window choices between runs.

Only harmless preferences are saved: the AI provider, the model name, the last
folder and the apply mode. The API key and the hidden names are never saved.
"""

import json
from pathlib import Path

SETTINGS_FILE = "settings.json"
DEFAULTS = {"provider": "gemini", "model": "", "folder": "", "mode": "copy"}


def load_settings(path=SETTINGS_FILE):
    """Reads the saved preferences.

    Args:
        path: Path of the settings file.

    Returns:
        A dict with every key in DEFAULTS. A missing or damaged file gives
        the defaults.
    """
    values = dict(DEFAULTS)
    try:
        saved = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return values
    if isinstance(saved, dict):
        for key in DEFAULTS:
            if isinstance(saved.get(key), str):
                values[key] = saved[key]
    return values


def save_settings(values, path=SETTINGS_FILE):
    """Saves the preferences, ignoring anything that is not allowed.

    Args:
        values: A dict of preferences. Unknown keys, including any API key,
            are dropped.
        path: Path of the settings file.

    Returns:
        True if the file was written, False if the disk refused.
    """
    clean = {k: str(values.get(k, DEFAULTS[k])) for k in DEFAULTS}
    try:
        Path(path).write_text(json.dumps(clean, indent=2), encoding="utf-8")
    except OSError:
        return False
    return True
