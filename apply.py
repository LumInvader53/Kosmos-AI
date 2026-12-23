"""Applies approved changes to files: copy (safe) or move, with a log and undo.

Nothing here talks to the AI. It only does what the person approved, and it
re-checks every item right before touching a file, because files can change
between the scan and the click.

Two modes:
    copy  Copies the files into a NEW folder next to the scanned one. The
          originals are never touched. This is the default.
    move  Moves the files inside the scanned folder. Every move is written to
          a log, and undo() can put the files back.

Safety rules, applied to every single item:
    - The new path must stay inside the target folder (no .., no drive).
    - The file extension cannot change.
    - An existing file is never overwritten.
    - Shortcuts (symbolic links) are skipped.
    - A failure on one file never stops the others.
    - This module never deletes a file. undo() only moves files back and
      removes empty folders that apply_changes() itself created.

Every run writes a JSON log in a hidden .organizer_logs folder, so scans skip
it.
"""

import json
import re
import shutil
from datetime import datetime
from pathlib import Path

from suggest import ILLEGAL_CHARS, MAX_NAME_LEN

LOG_DIR = ".organizer_logs"
APPLY_ACTIONS = {"rename", "move"}
MODES = ("copy", "move")
RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def normalize(path):
    """Uses forward slashes and trims spaces around a relative path.

    Args:
        path: A relative path typed by a person or returned by the AI.

    Returns:
        The path with forward slashes.
    """
    return (path or "").strip().replace("\\", "/")


def check_destination(source, target):
    """Checks a new relative path before it is used.

    Args:
        source: The current relative path of the file.
        target: The proposed new relative path.

    Returns:
        A short problem description, or None if the path is acceptable.
    """
    target = normalize(target)
    if not target:
        return "no new name was given"
    parts = target.split("/")
    if target.startswith("/") or re.match(r"^[A-Za-z]:", target):
        return "the path must stay inside the folder"
    if ".." in parts:
        return "the path must stay inside the folder"
    if any(part in ("", ".") for part in parts):
        return "the path has an empty part"
    if any(ILLEGAL_CHARS.search(part) for part in parts):
        return 'names cannot contain any of < > : " / \\ | ? *'
    if any(part != part.rstrip(" .") for part in parts):
        return "names cannot end with a dot or a space"
    if any(part.split(".")[0].upper() in RESERVED_NAMES for part in parts):
        return "that name is reserved by Windows"
    if len(parts[-1]) > MAX_NAME_LEN:
        return f"the name is longer than {MAX_NAME_LEN} characters"
    if Path(target).suffix.lower() != Path(normalize(source)).suffix.lower():
        return "the file extension cannot change"
    return None


def summarize_plan(changes):
    """Counts what a set of changes would do.

    Args:
        changes: Dicts with action and to keys.

    Returns:
        A tuple of (number of files, number of different target folders).
    """
    todo = [c for c in changes if c.get("action") in APPLY_ACTIONS]
    folders = {
        str(Path(normalize(c["to"])).parent) for c in todo
        if Path(normalize(c["to"])).parent != Path(".")
    }
    return len(todo), len(folders)


def _inside(base, path):
    """Tells whether a path is inside a base folder after resolving it.

    Args:
        base: The folder that must contain the path.
        path: The path to test. It does not have to exist yet.

    Returns:
        True if the resolved path is strictly inside the resolved base.
    """
    return Path(base).resolve() in Path(path).resolve().parents


def _make_parents(base, destination, created):
    """Creates the missing folders for a destination and records them.

    Args:
        base: The folder everything must stay inside.
        destination: The full path of the file that will be written.
        created: List that receives each new folder, relative to base.
    """
    missing = []
    folder = destination.parent
    while not folder.exists() and folder != base:
        missing.append(folder)
        folder = folder.parent
    destination.parent.mkdir(parents=True, exist_ok=True)
    for folder in reversed(missing):
        created.append(folder.relative_to(base).as_posix())


def _apply_one(root, base, mode, change, created):
    """Applies one change, re-checking everything first.

    Args:
        root: The scanned folder (resolved).
        base: Where files end up: root for move, a new folder for copy.
        mode: "copy" or "move".
        change: A dict with file and to keys.
        created: List that receives folders created for this item.

    Returns:
        A dict with file, to, status (applied, skipped or failed), message
        and size.
    """
    source_rel = normalize(change.get("file", ""))
    target_rel = normalize(change.get("to", ""))
    item = {
        "file": source_rel, "to": target_rel, "status": "failed",
        "message": "", "size": 0,
    }
    problem = check_destination(source_rel, target_rel)
    if problem:
        item["message"] = problem
        return item
    source = root / source_rel
    destination = base / target_rel
    if source.is_symlink():
        item["message"] = "it is a shortcut, so it was skipped"
    elif not source.is_file() or not _inside(root, source):
        item["message"] = "the file is no longer there"
    elif not _inside(base, destination):
        item["message"] = "the path must stay inside the folder"
    elif mode == "move" and str(source).lower() == str(destination).lower():
        item["status"] = "skipped"
        item["message"] = "the name is already the same"
    elif destination.exists():
        item["message"] = "a file with that name already exists"
    if item["message"]:
        return item

    size = source.stat().st_size
    item["size"] = size
    try:
        _make_parents(base, destination, created)
        if mode == "copy":
            shutil.copy2(source, destination)
        else:
            shutil.move(str(source), str(destination))
    except OSError as error:
        item["message"] = error.strerror or str(error)
        return item
    if not destination.is_file() or destination.stat().st_size != size:
        item["message"] = "the result did not match the original"
        return item
    item["status"] = "applied"
    item["message"] = "copied" if mode == "copy" else "moved"
    return item


def _write_log(base, stamp, data):
    """Writes the run log as JSON.

    Args:
        base: The folder that holds the hidden log folder.
        stamp: The run's timestamp text, used as the file name.
        data: The log content.

    Returns:
        The path of the log file.
    """
    log_dir = base / LOG_DIR
    log_dir.mkdir(parents=True, exist_ok=True)
    path = log_dir / f"{stamp}.json"
    path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return path


def apply_changes(root, changes, mode="copy", on_progress=None):
    """Applies the approved rename and move changes.

    Args:
        root: The folder that was scanned.
        changes: Dicts with file, action and to keys. Only rename and move
            actions are applied; needs_review and anything else is ignored.
        mode: "copy" (new folder, originals untouched) or "move".
        on_progress: Optional function called as on_progress(done, total).

    Returns:
        A dict with mode, root, base (where the files went), log (path of the
        log file or None), items (one dict per change), and the counts
        applied, skipped and failed.

    Raises:
        ValueError: If the mode is not copy or move.
        RuntimeError: If the folder no longer exists.
    """
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    root = Path(root).resolve()
    if not root.is_dir():
        raise RuntimeError("The folder no longer exists.")
    started = datetime.now()
    stamp = started.strftime("%Y%m%d_%H%M%S")
    if mode == "move":
        base = root
    else:
        base = root.with_name(f"{root.name}_organized_{stamp}")
    todo = [c for c in changes if c.get("action") in APPLY_ACTIONS]
    items, created = [], []
    for done, change in enumerate(todo, start=1):
        items.append(_apply_one(root, base, mode, change, created))
        if on_progress:
            on_progress(done, len(todo))
    counts = {
        status: sum(1 for i in items if i["status"] == status)
        for status in ("applied", "skipped", "failed")
    }
    log = None
    if items:
        log = _write_log(base, stamp, {
            "version": 1,
            "mode": mode,
            "root": str(root),
            "base": str(base),
            "started": started.isoformat(timespec="seconds"),
            "finished": datetime.now().isoformat(timespec="seconds"),
            "created_dirs": created,
            "undone": None,
            "items": items,
        })
    return {
        "mode": mode, "root": str(root), "base": str(base),
        "log": str(log) if log else None, "items": items, **counts,
    }


def undo(log_path, on_progress=None):
    """Puts moved files back where they were, using a move log.

    Only files that are still where the log says, and unchanged in size, are
    moved back. Nothing is overwritten. Empty folders that the run created
    are removed. Copy runs cannot be undone here, because the originals were
    never touched: delete the organized folder instead.

    Args:
        log_path: Path of a log file written by apply_changes().
        on_progress: Optional function called as on_progress(done, total).

    Returns:
        A dict with items (file, status, message) and the counts restored,
        skipped and failed.

    Raises:
        RuntimeError: If the log is a copy run, was already undone, or cannot
            be read.
    """
    path = Path(log_path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise RuntimeError("That log file could not be read.") from None
    if data.get("mode") != "move":
        raise RuntimeError(
            "Only moves can be undone. A copy leaves your originals "
            "untouched; delete the organized folder to undo it."
        )
    if data.get("undone"):
        raise RuntimeError("That run was already undone.")
    base = Path(data["base"])
    applied = [i for i in data["items"] if i["status"] == "applied"]
    results = []
    for done, item in enumerate(reversed(applied), start=1):
        moved = base / item["to"]
        original = base / item["file"]
        result = {"file": item["file"], "status": "skipped", "message": ""}
        if not _inside(base, moved) or not _inside(base, original):
            result["status"] = "failed"
            result["message"] = "the log has an unsafe path"
        elif not moved.is_file():
            result["message"] = "the moved file is no longer there"
        elif moved.stat().st_size != item.get("size", moved.stat().st_size):
            result["message"] = "the file changed after it was moved"
        elif original.exists():
            result["message"] = "something else is in the original place"
        else:
            try:
                original.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(moved), str(original))
                result["status"] = "restored"
                result["message"] = "put back"
            except OSError as error:
                result["status"] = "failed"
                result["message"] = error.strerror or str(error)
        results.append(result)
        if on_progress:
            on_progress(done, len(applied))
    for relative in sorted(data.get("created_dirs", []), key=len,
                           reverse=True):
        folder = base / relative
        if _inside(base, folder):
            try:
                folder.rmdir()  # Only succeeds if the folder is empty.
            except OSError:
                pass
    data["undone"] = datetime.now().isoformat(timespec="seconds")
    path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    counts = {
        status: sum(1 for r in results if r["status"] == status)
        for status in ("restored", "skipped", "failed")
    }
    return {"items": results, **counts}
