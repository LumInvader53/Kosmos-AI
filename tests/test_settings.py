"""Tests for the saved window preferences."""

import json

import settings


def test_missing_file_gives_defaults(tmp_path):
    """No file yet means the defaults."""
    assert settings.load_settings(tmp_path / "s.json") == settings.DEFAULTS


def test_round_trip(tmp_path):
    """Saved values come back."""
    path = tmp_path / "s.json"
    values = {"provider": "claude", "model": "m", "folder": "C:/x",
              "mode": "move"}
    assert settings.save_settings(values, path) is True
    assert settings.load_settings(path) == values


def test_api_key_and_unknown_keys_are_never_saved(tmp_path):
    """Secrets and extras are dropped."""
    path = tmp_path / "s.json"
    settings.save_settings(
        {"provider": "gemini", "api_key": "SECRET", "names": "Juan"}, path
    )
    text = path.read_text(encoding="utf-8")
    assert "SECRET" not in text and "Juan" not in text
    assert set(json.loads(text)) == set(settings.DEFAULTS)


def test_damaged_or_wrong_files_give_defaults(tmp_path):
    """Bad content never crashes the app."""
    path = tmp_path / "s.json"
    for text in ("not json", "[1, 2]", '{"provider": 5, "mode": null}'):
        path.write_text(text, encoding="utf-8")
        assert settings.load_settings(path) == settings.DEFAULTS


def test_unwritable_location_returns_false(tmp_path):
    """A disk error is reported, not raised."""
    missing = tmp_path / "no" / "dir" / "s.json"
    assert settings.save_settings({}, missing) is False
