"""Shared test helpers."""

import pytest

import scan_folder


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """Makes a scanned sample folder and moves into the test directory.

    Returns:
        A function that creates the given files, scans them and returns
        the sample folder path.
    """
    monkeypatch.chdir(tmp_path)

    def build(names):
        """Creates empty files, then scans and indexes them."""
        root = tmp_path / "samples"
        for name in names:
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("x")
        scan_folder.save_index(root, list(scan_folder.scan(root)))
        return root

    return build
