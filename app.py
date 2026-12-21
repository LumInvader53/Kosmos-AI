"""Sprint 1 window: choose a folder, type a request, scan, get validated AI suggestions in a table.

Run:  python app.py
Put it in the same folder as scan_folder.py and suggest.py. It never changes files on disk.
"""
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import scan_folder
import suggest


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("AI File Organizer")
        self.geometry("980x600")
        self.folder = tk.StringVar()
        self.use_mock = tk.BooleanVar(value=True)
        self.status = tk.StringVar(value="Choose a folder to start.")
        self.cancel = threading.Event()
        self._build()

    def _build(self):
        top = ttk.Frame(self, padding=10)
        top.pack(fill="x")
        ttk.Button(top, text="Choose folder", command=self.pick).pack(side="left")
        ttk.Label(top, textvariable=self.folder).pack(side="left", padx=10)

        mid = ttk.Frame(self, padding=(10, 0))
        mid.pack(fill="x")
        ttk.Label(mid, text="How do you want it organized?").pack(anchor="w")
        self.prompt = tk.Text(mid, height=3)
        self.prompt.pack(fill="x", pady=4)
        self.prompt.insert("1.0", "Organize these files by topic and rename them clearly.")

        row = ttk.Frame(self, padding=10)
        row.pack(fill="x")
        self.go = ttk.Button(row, text="Scan and suggest", command=self.start)
        self.go.pack(side="left")
        ttk.Button(row, text="Cancel", command=self.cancel.set).pack(side="left", padx=6)
        ttk.Checkbutton(row, text="Use sample AI answer (no key needed)", variable=self.use_mock).pack(side="left", padx=12)

        cols = ("action", "file", "to", "reason")
        self.table = ttk.Treeview(self, columns=cols, show="headings")
        for c, w in zip(cols, (110, 280, 280, 260)):
            self.table.heading(c, text={"action": "Action", "file": "Current", "to": "Suggested", "reason": "Reason"}[c])
            self.table.column(c, width=w, anchor="w")
        self.table.tag_configure("review", background="#fff3cd")
        self.table.pack(fill="both", expand=True, padx=10)

        self.bar = ttk.Progressbar(self, mode="indeterminate")
        self.bar.pack(fill="x", padx=10, pady=(6, 0))
        ttk.Label(self, textvariable=self.status, padding=10).pack(fill="x")

    def pick(self):
        folder = filedialog.askdirectory(title="Choose the folder to organize")
        if folder:
            self.folder.set(folder)
            self.status.set("Ready. Nothing will be changed on disk.")

    def start(self):
        if not self.folder.get():
            messagebox.showinfo("Choose a folder", "Choose a folder first.")
            return
        self.cancel.clear()
        self.go.state(["disabled"])
        self.table.delete(*self.table.get_children())
        self.bar.start(12)
        request = self.prompt.get("1.0", "end").strip()
        threading.Thread(target=self.work, args=(self.folder.get(), request, self.use_mock.get()), daemon=True).start()

    def work(self, folder, request, mock):
        """Runs in a background thread so the window stays responsive."""
        try:
            self.say("Scanning files...")
            files = []
            for f in scan_folder.scan(folder, on_progress=lambda n: self.say(f"Scanned {n} files...")):
                if self.cancel.is_set():
                    return self.done("Cancelled.")
                files.append(f)
            scan_folder.save_index(folder, files)
            self.say(f"Found {len(files)} files. Asking the AI...")
            _, changes, problems = suggest.suggest(request, use_mock=mock)
            if self.cancel.is_set():
                return self.done("Cancelled.")
            self.after(0, self.show, changes, problems)
        except NotImplementedError:
            self.done("The AI service is not set up yet. Tick 'Use sample AI answer' or fill in call_ai().")
        except Exception as e:  # show any error instead of crashing
            self.done(f"Error: {e}")

    def say(self, text):
        self.after(0, self.status.set, text)

    def done(self, text):
        self.after(0, self._finish, text)

    def _finish(self, text):
        self.bar.stop()
        self.go.state(["!disabled"])
        self.status.set(text)

    def show(self, changes, problems):
        for c in changes:
            tag = ("review",) if c["action"] == "needs_review" else ()
            self.table.insert("", "end", values=(c["action"], c["file"], c["to"], c["reason"]), tags=tag)
        n_review = sum(c["action"] == "needs_review" for c in changes)
        self._finish(f"{len(changes)} files covered, {n_review} need review, {len(problems)} checks caught problems. Nothing was changed on disk.")


if __name__ == "__main__":
    App().mainloop()