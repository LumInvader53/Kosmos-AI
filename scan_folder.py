"""Sprint 1 starter: pick a folder, scan it, save an index, print a text summary.

Run:  python scan_folder.py            (opens a folder picker)
      python scan_folder.py "C:/path"  (skips the picker)
Needs only the Python standard library. Read-only: it never changes your files.
"""
import os
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

SKIP_DIRS = {".git", "__pycache__", "node_modules", "$RECYCLE.BIN", "System Volume Information"}
SKIP_FILES = {"thumbs.db", "desktop.ini", ".ds_store"}
MAX_FILES = 5000  # safety limit for the first version


def pick_folder():
    import tkinter as tk
    from tkinter import filedialog

    root = tk.Tk()
    root.withdraw()
    folder = filedialog.askdirectory(title="Choose the folder to organize")
    root.destroy()
    return folder


def scan(root_folder, on_progress=None):
    """Yield one dict per file: relative path, name, extension, size, modified date."""
    root = Path(root_folder).resolve()
    count = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        for name in filenames:
            if name.lower() in SKIP_FILES or name.startswith("~$"):
                continue
            full = Path(dirpath) / name
            try:
                stat = full.stat()
            except OSError:
                continue  # file vanished or is unreadable: skip it
            count += 1
            if count > MAX_FILES:
                return
            if on_progress and count % 100 == 0:
                on_progress(count)
            yield {
                "path": str(full.relative_to(root)),
                "name": name,
                "ext": full.suffix.lower(),
                "size": stat.st_size,
                "modified": datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds"),
            }


def save_index(root_folder, files, db_path="file_index.db"):
    con = sqlite3.connect(db_path)
    con.execute(
        "CREATE TABLE IF NOT EXISTS files (root TEXT, path TEXT, name TEXT, ext TEXT, size INT, modified TEXT,"
        " PRIMARY KEY (root, path))"
    )
    root = str(Path(root_folder).resolve())
    con.execute("DELETE FROM files WHERE root = ?", (root,))
    con.executemany(
        "INSERT INTO files VALUES (?, ?, ?, ?, ?, ?)",
        [(root, f["path"], f["name"], f["ext"], f["size"], f["modified"]) for f in files],
    )
    con.commit()
    con.close()


def as_text(files):
    """The compact text that later gets sent to the AI along with the user's prompt."""
    return "\n".join(f["path"] for f in files)


if __name__ == "__main__":
    folder = sys.argv[1] if len(sys.argv) > 1 else pick_folder()
    if not folder:
        sys.exit("No folder chosen.")
    files = list(scan(folder, on_progress=lambda n: print(f"scanned {n} files...")))
    save_index(folder, files)
    print(f"\nFound {len(files)} files in {folder} (limit {MAX_FILES}).")
    print("Index saved to file_index.db\n")
    print(as_text(files[:50]))
    if len(files) > 50:
        print(f"... and {len(files) - 50} more")
