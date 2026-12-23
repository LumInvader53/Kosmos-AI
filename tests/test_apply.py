"""Tests for applying approved changes: copy, move, log and undo."""

import json
import os
from pathlib import Path

import pytest

import apply


def make_folder(tmp_path, names):
    """Creates a folder with small files and returns its path."""
    root = tmp_path / "work"
    for name in names:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"content of {name}")
    return root


def change(file, to, action="move"):
    """Builds one change dict."""
    return {"file": file, "action": action, "to": to}


def tree(root):
    """Lists every file under root, ignoring the hidden log folder."""
    return sorted(
        p.relative_to(root).as_posix()
        for p in Path(root).rglob("*")
        if p.is_file() and apply.LOG_DIR not in p.parts
    )


# ---------- check_destination ----------

@pytest.mark.parametrize("target", [
    "", "   ", "/etc/a.pdf", "C:/x/a.pdf", "c:\\x\\a.pdf", "../a.pdf",
    "x/../../a.pdf", "x//a.pdf", "./a.pdf", "a?.pdf", "a*.pdf", 'a".pdf',
    "a<b.pdf", "a|b.pdf", "a. /b.pdf", "a./b.pdf", "CON.pdf", "docs/nul.pdf",
    "x" * 121 + ".pdf", "a.exe",
])
def test_bad_destinations_are_refused(target):
    """Every unsafe or invalid path gets a reason."""
    assert apply.check_destination("a.pdf", target)


@pytest.mark.parametrize("target", [
    "a.pdf", "Docs/a.pdf", "Docs\\Sub\\a.pdf", "日本語/ノート.pdf",
    "A.PDF", "x" * 116 + ".pdf", "My file (1).pdf", "console.pdf",
    "  a.pdf  ",
])
def test_good_destinations_are_accepted(target):
    """Normal paths pass, including backslashes and other alphabets."""
    assert apply.check_destination("a.pdf", target) is None


def test_summarize_plan_counts_files_and_folders():
    """Only rename and move changes count."""
    changes = [
        change("a.pdf", "Docs/a.pdf"),
        change("b.pdf", "Docs/b.pdf"),
        change("c.pdf", "Pics/c.pdf"),
        change("d.pdf", "d2.pdf", "rename"),
        {"file": "e.pdf", "action": "needs_review", "to": ""},
    ]
    assert apply.summarize_plan(changes) == (4, 2)


# ---------- copy mode ----------

def test_copy_leaves_originals_and_fills_a_new_folder(tmp_path):
    """Copy mode never touches the scanned folder."""
    root = make_folder(tmp_path, ["a.pdf", "b.docx"])
    before = {p: (root / p).read_text() for p in tree(root)}
    result = apply.apply_changes(
        root, [change("a.pdf", "Docs/a_clean.pdf"),
               change("b.docx", "Docs/b.docx")], mode="copy",
    )
    assert tree(root) == ["a.pdf", "b.docx"]
    assert {p: (root / p).read_text() for p in tree(root)} == before
    base = Path(result["base"])
    assert base.parent == root.parent and base != root
    assert "_organized_" in base.name
    assert tree(base) == ["Docs/a_clean.pdf", "Docs/b.docx"]
    assert (base / "Docs/a_clean.pdf").read_text() == "content of a.pdf"
    assert (result["applied"], result["failed"], result["skipped"]) == (2, 0, 0)


def test_copy_keeps_the_modified_date(tmp_path):
    """Copies keep the original file dates."""
    root = make_folder(tmp_path, ["a.pdf"])
    os.utime(root / "a.pdf", (1_700_000_000, 1_700_000_000))
    result = apply.apply_changes(root, [change("a.pdf", "x/a.pdf")], "copy")
    copied = Path(result["base"]) / "x/a.pdf"
    assert int(copied.stat().st_mtime) == 1_700_000_000


def test_copy_writes_a_log_inside_the_new_folder(tmp_path):
    """The log lists each item with its result."""
    root = make_folder(tmp_path, ["a.pdf"])
    result = apply.apply_changes(root, [change("a.pdf", "x/a.pdf")], "copy")
    log = Path(result["log"])
    assert log.parent == Path(result["base"]) / apply.LOG_DIR
    data = json.loads(log.read_text(encoding="utf-8"))
    assert data["mode"] == "copy" and data["undone"] is None
    assert data["items"][0]["file"] == "a.pdf"
    assert data["items"][0]["status"] == "applied"


def test_each_run_gets_its_own_output_folder(tmp_path, monkeypatch):
    """Two runs never write into the same folder."""
    from datetime import datetime, timedelta
    root = make_folder(tmp_path, ["a.pdf"])
    ticks = iter(range(100))

    class Clock:
        @staticmethod
        def now():
            return datetime(2026, 12, 23, 10, 0, 0) + timedelta(
                seconds=next(ticks) * 2
            )

    monkeypatch.setattr(apply, "datetime", Clock)
    one = apply.apply_changes(root, [change("a.pdf", "a.pdf")], "copy")
    two = apply.apply_changes(root, [change("a.pdf", "a.pdf")], "copy")
    assert one["base"] != two["base"]


# ---------- move mode ----------

def test_move_moves_files_and_logs(tmp_path):
    """Move mode relocates files inside the folder."""
    root = make_folder(tmp_path, ["a.pdf", "b.docx"])
    result = apply.apply_changes(
        root, [change("a.pdf", "Docs/a.pdf"),
               change("b.docx", "b_new.docx", "rename")], mode="move",
    )
    assert tree(root) == ["Docs/a.pdf", "b_new.docx"]
    assert result["base"] == str(root.resolve())
    assert result["applied"] == 2


def test_undo_puts_everything_back_and_removes_new_folders(tmp_path):
    """Undo restores names and removes the empty folders the run made."""
    root = make_folder(tmp_path, ["a.pdf", "sub/b.docx"])
    before = {p: (root / p).read_text() for p in tree(root)}
    result = apply.apply_changes(
        root, [change("a.pdf", "New/Deep/a.pdf"),
               change("sub/b.docx", "New/b2.docx")], mode="move",
    )
    assert not (root / "a.pdf").exists()
    undone = apply.undo(result["log"])
    assert undone["restored"] == 2 and undone["failed"] == 0
    assert tree(root) == ["a.pdf", "sub/b.docx"]
    assert {p: (root / p).read_text() for p in tree(root)} == before
    assert not (root / "New").exists()
    assert (root / "sub").is_dir()


def test_undo_twice_is_refused(tmp_path):
    """A run can only be undone once."""
    root = make_folder(tmp_path, ["a.pdf"])
    result = apply.apply_changes(root, [change("a.pdf", "x/a.pdf")], "move")
    apply.undo(result["log"])
    with pytest.raises(RuntimeError, match="already undone"):
        apply.undo(result["log"])


def test_undo_refuses_copy_runs(tmp_path):
    """Copies have nothing to put back."""
    root = make_folder(tmp_path, ["a.pdf"])
    result = apply.apply_changes(root, [change("a.pdf", "x/a.pdf")], "copy")
    with pytest.raises(RuntimeError, match="Only moves"):
        apply.undo(result["log"])


def test_undo_skips_files_that_changed_or_are_missing(tmp_path):
    """Undo never overwrites and never restores a changed file."""
    root = make_folder(tmp_path, ["a.pdf", "b.pdf", "c.pdf"])
    result = apply.apply_changes(
        root, [change("a.pdf", "x/a.pdf"), change("b.pdf", "x/b.pdf"),
               change("c.pdf", "x/c.pdf")], mode="move",
    )
    (root / "x/a.pdf").unlink()                      # gone
    (root / "x/b.pdf").write_text("edited and longer than before!")
    (root / "c.pdf").write_text("new file in the old place")
    undone = apply.undo(result["log"])
    messages = {i["file"]: i["message"] for i in undone["items"]}
    assert undone["restored"] == 0 and undone["skipped"] == 3
    assert "no longer there" in messages["a.pdf"]
    assert "changed" in messages["b.pdf"]
    assert "something else" in messages["c.pdf"]
    assert (root / "c.pdf").read_text() == "new file in the old place"


def test_undo_with_a_bad_log(tmp_path):
    """An unreadable log gives a clear error."""
    bad = tmp_path / "bad.json"
    bad.write_text("not json")
    with pytest.raises(RuntimeError, match="could not be read"):
        apply.undo(bad)
    with pytest.raises(RuntimeError, match="could not be read"):
        apply.undo(tmp_path / "missing.json")


def test_undo_refuses_unsafe_paths_in_a_tampered_log(tmp_path):
    """A log pointing outside the folder is not followed."""
    root = make_folder(tmp_path, ["a.pdf"])
    outside = tmp_path / "secret.txt"
    outside.write_text("keep me")
    result = apply.apply_changes(root, [change("a.pdf", "x/a.pdf")], "move")
    data = json.loads(Path(result["log"]).read_text(encoding="utf-8"))
    data["items"][0]["to"] = "../secret.txt"
    Path(result["log"]).write_text(json.dumps(data), encoding="utf-8")
    undone = apply.undo(result["log"])
    assert undone["failed"] == 1
    assert outside.read_text() == "keep me"


# ---------- safety, in both modes ----------

@pytest.mark.parametrize("mode", ["copy", "move"])
def test_never_overwrites_an_existing_file(tmp_path, mode):
    """An occupied target fails and leaves the other file alone."""
    root = make_folder(tmp_path, ["a.pdf", "b.pdf"])
    base_name = "b.pdf" if mode == "move" else None
    if mode == "copy":
        # In copy mode the target folder is new, so clash two items instead.
        result = apply.apply_changes(
            root, [change("a.pdf", "same.pdf"), change("b.pdf", "same.pdf")],
            mode,
        )
        assert [i["status"] for i in result["items"]] == ["applied", "failed"]
        copied = Path(result["base"]) / "same.pdf"
        assert copied.read_text() == "content of a.pdf"
    else:
        result = apply.apply_changes(root, [change("a.pdf", base_name)], mode)
        assert result["failed"] == 1
        assert "already exists" in result["items"][0]["message"]
        assert (root / "b.pdf").read_text() == "content of b.pdf"
        assert (root / "a.pdf").read_text() == "content of a.pdf"


@pytest.mark.parametrize("mode", ["copy", "move"])
def test_path_escapes_fail_and_create_nothing_outside(tmp_path, mode):
    """A .. path never leaves the folder."""
    root = make_folder(tmp_path, ["a.pdf"])
    result = apply.apply_changes(
        root, [change("a.pdf", "../escaped/a.pdf")], mode
    )
    assert result["failed"] == 1
    assert not (tmp_path / "escaped").exists()
    assert (root / "a.pdf").exists()


@pytest.mark.parametrize("mode", ["copy", "move"])
def test_one_failure_does_not_stop_the_rest(tmp_path, mode):
    """Good items still apply after a bad one."""
    root = make_folder(tmp_path, ["a.pdf", "b.pdf"])
    result = apply.apply_changes(
        root, [change("ghost.pdf", "x/ghost.pdf"), change("b.pdf", "x/b.pdf")],
        mode,
    )
    assert [i["status"] for i in result["items"]] == ["failed", "applied"]
    assert "no longer there" in result["items"][0]["message"]


@pytest.mark.parametrize("mode", ["copy", "move"])
def test_only_rename_and_move_are_applied(tmp_path, mode):
    """needs_review and delete are ignored completely."""
    root = make_folder(tmp_path, ["a.pdf", "b.pdf", "c.pdf"])
    result = apply.apply_changes(root, [
        {"file": "a.pdf", "action": "needs_review", "to": "x/a.pdf"},
        {"file": "b.pdf", "action": "delete", "to": ""},
        change("c.pdf", "x/c.pdf"),
    ], mode)
    assert len(result["items"]) == 1
    assert (root / "a.pdf").exists() and (root / "b.pdf").exists()


def test_empty_plan_creates_nothing(tmp_path):
    """No approved changes means no folder and no log."""
    root = make_folder(tmp_path, ["a.pdf"])
    result = apply.apply_changes(root, [], "copy")
    assert result["log"] is None and result["items"] == []
    assert [p.name for p in tmp_path.iterdir()] == ["work"]


def test_case_only_rename_is_skipped_in_move_mode(tmp_path):
    """a.pdf to A.pdf is skipped rather than risking a clash on Windows."""
    root = make_folder(tmp_path, ["a.pdf"])
    result = apply.apply_changes(root, [change("a.pdf", "A.pdf")], "move")
    assert result["skipped"] == 1 and (root / "a.pdf").exists()


def test_symlinks_are_skipped(tmp_path):
    """Shortcuts are never followed."""
    root = make_folder(tmp_path, ["a.pdf"])
    try:
        (root / "link.pdf").symlink_to(root / "a.pdf")
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are not allowed here")
    result = apply.apply_changes(root, [change("link.pdf", "x/l.pdf")], "move")
    assert result["failed"] == 1
    assert "shortcut" in result["items"][0]["message"]


def test_missing_folder_gives_a_clear_error(tmp_path):
    """A folder that disappeared is reported."""
    with pytest.raises(RuntimeError, match="no longer exists"):
        apply.apply_changes(tmp_path / "nope", [change("a", "b")], "copy")


def test_bad_mode_is_refused(tmp_path):
    """Only copy and move exist."""
    with pytest.raises(ValueError):
        apply.apply_changes(tmp_path, [], "delete")


def test_progress_is_reported(tmp_path):
    """The callback sees each item."""
    root = make_folder(tmp_path, ["a.pdf", "b.pdf"])
    seen = []
    apply.apply_changes(
        root, [change("a.pdf", "x/a.pdf"), change("b.pdf", "x/b.pdf")],
        "copy", on_progress=lambda done, total: seen.append((done, total)),
    )
    assert seen == [(1, 2), (2, 2)]


def test_backslash_targets_work(tmp_path):
    """Windows-style separators from the AI or the editor are accepted."""
    root = make_folder(tmp_path, ["a.pdf"])
    result = apply.apply_changes(root, [change("a.pdf", "Docs\\a.pdf")], "move")
    assert (root / "Docs/a.pdf").is_file() and result["applied"] == 1


def test_the_log_folder_is_hidden_from_scans(tmp_path):
    """Logs written by a move run do not show up as files to organize."""
    import scan_folder
    root = make_folder(tmp_path, ["a.pdf"])
    apply.apply_changes(root, [change("a.pdf", "x/a.pdf")], "move")
    assert (root / apply.LOG_DIR).is_dir()
    assert [f["path"] for f in scan_folder.scan(root)] == ["x/a.pdf"]
