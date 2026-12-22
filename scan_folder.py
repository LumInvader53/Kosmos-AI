"""Scans a folder and saves an index of its files.

Read-only: it never changes, moves or deletes your files. Uses only the
Python standard library.

Usage:
    python scan_folder.py            # opens a folder picker
    python scan_folder.py "C:/path"  # skips the picker
"""

import os
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

SKIP_DIRS = {
    ".git",
    "__pycache__",
    "node_modules",
    "$RECYCLE.BIN",
    "System Volume Information",
}
SKIP_FILES = {"thumbs.db", "desktop.ini", ".ds_store"}
MAX_FILES = 5000  # Safety limit for the first version.


def pick_folder():
    """Opens a folder picker window.

    Returns:
        The chosen folder path, or an empty string if the user cancelled.
    """
    import tkinter as tk
    from tkinter import filedialog

    root = tk.Tk()
    root.withdraw()
    folder = filedialog.askdirectory(title="Choose the folder to organize")
    root.destroy()
    return folder


def scan(root_folder, on_progress=None):
    """Walks a folder and describes each file it finds.

    Hidden folders, system files and temporary files are skipped, and the
    scan stops after MAX_FILES files.

    Args:
        root_folder: Path of the folder to scan.
        on_progress: Optional function called with the file count after
            every 100 files.

    Yields:
        One dict per file with the keys path (relative to root_folder),
        name, ext, size and modified (an ISO date string).
    """
    root = Path(root_folder).resolve()
    count = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [
            d for d in dirnames
            if d not in SKIP_DIRS and not d.startswith(".")
        ]
        for name in filenames:
            if name.lower() in SKIP_FILES or name.startswith("~$"):
                continue
            full = Path(dirpath) / name
            try:
                stat = full.stat()
            except OSError:
                continue  # File vanished or is unreadable: skip it.
            count += 1
            if count > MAX_FILES:
                return
            if on_progress and count % 100 == 0:
                on_progress(count)
            modified = datetime.fromtimestamp(stat.st_mtime)
            yield {
                "path": full.relative_to(root).as_posix(),
                "name": name,
                "ext": full.suffix.lower(),
                "size": stat.st_size,
                "modified": modified.isoformat(timespec="seconds"),
            }


def save_index(root_folder, files, db_path="file_index.db"):
    """Saves the scan result to a SQLite database.

    The index holds one folder only: all old rows are replaced.

    Args:
        root_folder: Path of the scanned folder.
        files: The dicts produced by scan().
        db_path: Where to keep the database file.
    """
    con = sqlite3.connect(db_path)
    con.execute(
        "CREATE TABLE IF NOT EXISTS files ("
        "root TEXT, path TEXT, name TEXT, ext TEXT, size INT, "
        "modified TEXT, PRIMARY KEY (root, path))"
    )
    root = str(Path(root_folder).resolve())
    con.execute("DELETE FROM files")  # Keep only the latest scan.
    con.executemany(
        "INSERT INTO files VALUES (?, ?, ?, ?, ?, ?)",
        [
            (root, f["path"], f["name"], f["ext"], f["size"], f["modified"])
            for f in files
        ],
    )
    con.commit()
    con.close()


def as_text(files):
    """Builds the compact text list that is sent to the AI.

    Args:
        files: The dicts produced by scan().

    Returns:
        The relative paths, one per line.
    """
    return "\n".join(f["path"] for f in files)


def main():
    """Runs the scan from the command line and prints a short summary."""
    folder = sys.argv[1] if len(sys.argv) > 1 else pick_folder()
    if not folder:
        sys.exit("No folder chosen.")
    files = list(
        scan(folder, on_progress=lambda n: print(f"scanned {n} files..."))
    )
    save_index(folder, files)
    print(f"\nFound {len(files)} files in {folder} (limit {MAX_FILES}).")
    print("Index saved to file_index.db\n")
    print(as_text(files[:50]))
    if len(files) > 50:
        print(f"... and {len(files) - 50} more")


if __name__ == "__main__":
    main()