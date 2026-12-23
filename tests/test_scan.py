"""Tests for scanning a folder and saving the index."""

import sqlite3

import scan_folder


def make_tree(root):
    """Creates a small folder with normal, hidden and system files."""
    (root / "B39").mkdir()
    (root / ".hidden").mkdir()
    (root / "node_modules").mkdir()
    for name in (
        "report.pdf", "B39/Batch_42.xls", ".hidden/secret.txt",
        "node_modules/x.js", "Thumbs.db", "~$temp.docx", "日本語.docx",
    ):
        (root / name).write_text("x")


def test_scan_lists_normal_files_with_posix_paths(tmp_path):
    """Normal files are found, with forward slashes."""
    make_tree(tmp_path)
    paths = sorted(f["path"] for f in scan_folder.scan(tmp_path))
    assert paths == ["B39/Batch_42.xls", "report.pdf", "日本語.docx"]


def test_scan_describes_each_file(tmp_path):
    """Each dict has name, extension, size and a date."""
    (tmp_path / "Report.PDF").write_text("hello")
    (file,) = list(scan_folder.scan(tmp_path))
    assert file["name"] == "Report.PDF"
    assert file["ext"] == ".pdf"
    assert file["size"] == 5
    assert len(file["modified"]) == 19  # YYYY-MM-DDTHH:MM:SS


def test_scan_stops_at_the_limit(tmp_path, monkeypatch):
    """No more than MAX_FILES files are returned."""
    monkeypatch.setattr(scan_folder, "MAX_FILES", 3)
    for i in range(10):
        (tmp_path / f"f{i}.txt").write_text("x")
    assert len(list(scan_folder.scan(tmp_path))) == 3


def test_scan_reports_progress(tmp_path):
    """The progress callback fires every 100 files."""
    for i in range(205):
        (tmp_path / f"f{i}.txt").write_text("x")
    seen = []
    list(scan_folder.scan(tmp_path, on_progress=seen.append))
    assert seen == [100, 200]


def test_scan_of_empty_folder_is_empty(tmp_path):
    """Nothing to find gives an empty list."""
    assert list(scan_folder.scan(tmp_path)) == []


def test_save_index_replaces_old_rows(tmp_path):
    """A new scan replaces the previous index completely."""
    db = str(tmp_path / "index.db")
    one, two = tmp_path / "one", tmp_path / "two"
    one.mkdir()
    two.mkdir()
    (one / "a.pdf").write_text("x")
    (two / "b.pdf").write_text("x")
    scan_folder.save_index(one, list(scan_folder.scan(one)), db)
    scan_folder.save_index(two, list(scan_folder.scan(two)), db)
    rows = sqlite3.connect(db).execute("SELECT path FROM files").fetchall()
    assert rows == [("b.pdf",)]


def test_as_text_lists_one_path_per_line():
    """The AI text is just the paths."""
    files = [{"path": "a.pdf"}, {"path": "B/b.pdf"}]
    assert scan_folder.as_text(files) == "a.pdf\nB/b.pdf"
