"""AI File Organizer window: sort files with approval, and find files.

How it works:
    1. Choose a folder and say what you want ("by topic", "rename only"...).
    2. The app sends only file names to the AI and checks every answer.
    3. You review a table, untick what you do not want, edit any name, and
       press Apply. By default the files are COPIED into a new folder, so
       your originals are never touched. Moves can be undone.

The second tab finds a file from a plain description.

Usage:
    python app.py        (or double-click run_app.bat on Windows)

Keep it in the same folder as the other .py files.
"""

import os
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

import apply
import find
import scan_folder
import settings
import suggest
from sanitize import split_names

APP_DIR = Path(__file__).resolve().parent
SETTINGS_PATH = APP_DIR / settings.SETTINGS_FILE

# Provider: (default model, environment variable for the key).
PROVIDERS = {
    "gemini": ("gemini-3.8-flash", "GEMINI_API_KEY"),
    "claude": ("claude-haiku-5-5", "ANTHROPIC_API_KEY"),
}
PRESETS = (
    ("By topic",
     "Group these files into folders by topic and rename them clearly."),
    ("By file type",
     "Group these files into folders by file type (documents, spreadsheets, "
     "presentations, images) and keep the names."),
    ("Rename only",
     "Only rename the files so the names are clear and consistent. Do not "
     "move them into folders."),
)
MODE_TEXT = {
    "copy": "Copy into a new folder (your originals stay untouched)",
    "move": "Move inside this folder (you can undo it)",
}
COLUMNS = (
    ("sel", "", 46),
    ("action", "Action", 90),
    ("file", "Current name", 230),
    ("to", "Suggested name", 250),
    ("reason", "Why", 190),
    ("result", "Result", 190),
)
FIND_COLUMNS = (
    ("file", "File", 420),
    ("reason", "Why it matches", 450),
)
CHECKED, UNCHECKED = "[x]", "[ ]"
ACTION_LABELS = {
    "rename": "Rename", "move": "Move", "needs_review": "Needs review",
}
GREEN, AMBER, RED = "#14532d", "#664d03", "#b42318"


def reveal(path, select=False):
    """Opens a folder, or shows a file inside its folder, in the file manager.

    Args:
        path: The file or folder to show.
        select: If True and path is a file, highlight it in its folder.
    """
    path = Path(path)
    if sys.platform.startswith("win"):
        if select and path.is_file():
            subprocess.run(["explorer", f"/select,{path}"], check=False)
        else:
            os.startfile(path if path.is_dir() else path.parent)
    elif sys.platform == "darwin":
        args = ["open", "-R", str(path)] if select and path.is_file() else [
            "open", str(path if path.is_dir() else path.parent)]
        subprocess.run(args, check=False)
    else:
        target = path if path.is_dir() else path.parent
        subprocess.run(["xdg-open", str(target)], check=False)


def open_with_default_program(path):
    """Opens a file with the program Windows (or the OS) chooses for it.

    Args:
        path: The file to open.
    """
    if sys.platform.startswith("win"):
        os.startfile(path)
    elif sys.platform == "darwin":
        subprocess.run(["open", str(path)], check=False)
    else:
        subprocess.run(["xdg-open", str(path)], check=False)


class App(tk.Tk):
    """The main window of the AI File Organizer."""

    def __init__(self):
        """Creates the window, restores saved choices and builds the layout."""
        super().__init__()
        self.title("AI File Organizer")
        self.geometry("1060x760")
        self.minsize(940, 640)
        saved = settings.load_settings(SETTINGS_PATH)
        provider = saved["provider"]
        if provider not in PROVIDERS:
            provider = "gemini"
        self.provider = tk.StringVar(value=provider)
        self.model = tk.StringVar(value=saved["model"] or
                                  PROVIDERS[provider][0])
        self.api_key = tk.StringVar()
        has_key = bool(os.environ.get(PROVIDERS[provider][1], "").strip())
        self.use_mock = tk.BooleanVar(value=not has_key)
        self.folder = tk.StringVar(
            value=saved["folder"] if Path(saved["folder"]).is_dir() else ""
        )
        self.mode = tk.StringVar(
            value=saved["mode"] if saved["mode"] in apply.MODES else "copy"
        )
        self.status = tk.StringVar(value="Choose a folder to start.")
        self.elapsed_text = tk.StringVar(value="")
        self.run_started = 0.0
        self.cancel = threading.Event()
        self.busy = False
        self.rows = []
        self.result_root = ""
        self.last_log = ""
        self.last_base = ""
        self.find_root = ""
        self.find_paths = []
        self._style()
        self._build()
        self._update_banner()
        self._update_counts()
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    # ---------- layout ----------

    def _style(self):
        """Sets fonts, colours and row heights."""
        style = ttk.Style(self)
        if sys.platform != "win32" and "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("Treeview", rowheight=28)
        style.configure("Title.TLabel", font=("Segoe UI", 17, "bold"))
        style.configure("Sub.TLabel", foreground="#555555")
        style.configure("Accent.TButton", font=("Segoe UI", 10, "bold"))
        style.configure("Step.TLabel", font=("Segoe UI", 10, "bold"))

    def _build(self):
        """Lays out the header, shared inputs, tabs and status bar."""
        header = ttk.Frame(self, padding=(14, 12, 14, 4))
        header.pack(fill="x")
        titles = ttk.Frame(header)
        titles.pack(side="left")
        ttk.Label(titles, text="AI File Organizer", style="Title.TLabel").pack(
            anchor="w"
        )
        ttk.Label(
            titles,
            text="Sort and find files from their names. Nothing changes "
                 "until you approve it.",
            style="Sub.TLabel",
        ).pack(anchor="w")
        ttk.Button(header, text="Settings", command=self.open_settings).pack(
            side="right"
        )

        self.banner = tk.Label(self, anchor="w", padx=14, pady=6)
        self.banner.pack(fill="x", padx=14, pady=(4, 6))

        foot = ttk.Frame(self)
        foot.pack(side="bottom", fill="x")
        ttk.Label(foot, textvariable=self.elapsed_text, style="Sub.TLabel",
                  padding=(0, 6, 14, 6)).pack(side="right")
        ttk.Label(foot, textvariable=self.status, padding=(14, 6),
                  wraplength=900).pack(side="left", fill="x", expand=True)
        self.bar = ttk.Progressbar(self, mode="indeterminate")
        self.bar.pack(side="bottom", fill="x", padx=14, pady=(8, 0))
        self._build_shared()
        tabs = ttk.Notebook(self)
        tabs.pack(fill="both", expand=True, padx=14, pady=(8, 0))
        organize = ttk.Frame(tabs, padding=8)
        finder = ttk.Frame(tabs, padding=8)
        tabs.add(organize, text="  Sort my files  ")
        tabs.add(finder, text="  Find a file  ")
        self._build_organize(organize)
        self._build_find(finder)


    def _build_shared(self):
        """Builds the folder row and the hidden-names row."""
        row = ttk.Frame(self, padding=(14, 0))
        row.pack(fill="x")
        ttk.Label(row, text="Folder", style="Step.TLabel", width=11).pack(
            side="left"
        )
        ttk.Entry(row, textvariable=self.folder, state="readonly").pack(
            side="left", fill="x", expand=True, padx=(0, 8)
        )
        ttk.Button(row, text="Choose folder...", command=self.pick).pack(
            side="left"
        )
        ttk.Button(row, text="Open", command=self.open_folder).pack(
            side="left", padx=(6, 0)
        )

        row = ttk.Frame(self, padding=(14, 6, 14, 0))
        row.pack(fill="x")
        ttk.Label(row, text="Hide names", style="Step.TLabel", width=11).pack(
            side="left"
        )
        self.names_box = ttk.Entry(row)
        self.names_box.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Label(
            row, text="e.g. Juan Dela Cruz, Juan (replaced before sending)",
            style="Sub.TLabel",
        ).pack(side="left")

    def _build_organize(self, tab):
        """Builds the sorting tab.

        Args:
            tab: The frame to build in.
        """
        row = ttk.Frame(tab)
        row.pack(fill="x")
        ttk.Label(row, text="1. What should it do?", style="Step.TLabel").pack(
            side="left"
        )
        for title, text in PRESETS:
            ttk.Button(
                row, text=title, command=lambda t=text: self.use_preset(t)
            ).pack(side="left", padx=(8, 0))
        self.prompt = tk.Text(tab, height=2, wrap="word")
        self.prompt.pack(fill="x", pady=(6, 6))
        self.prompt.insert("1.0", PRESETS[0][1])

        row = ttk.Frame(tab)
        row.pack(fill="x", pady=(0, 6))
        self.go = ttk.Button(
            row, text="2. Scan and suggest", style="Accent.TButton",
            command=self.start,
        )
        self.go.pack(side="left")
        ttk.Button(row, text="Cancel", command=self.cancel.set).pack(
            side="left", padx=6
        )
        ttk.Label(
            row, text="Tick what you want, double-click a suggested name to "
                      "edit it.", style="Sub.TLabel",
        ).pack(side="left", padx=10)

        frame = ttk.Frame(tab)
        frame.pack(fill="both", expand=True)
        self.table = ttk.Treeview(
            frame, columns=[c[0] for c in COLUMNS], show="headings",
            selectmode="browse", height=7,
        )
        for key, title, width in COLUMNS:
            self.table.heading(key, text=title)
            self.table.column(
                key, width=width, anchor="center" if key == "sel" else "w",
                stretch=key != "sel",
            )
        scroll = ttk.Scrollbar(frame, command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.table.pack(side="left", fill="both", expand=True)
        self.table.tag_configure("review", background="#fff3cd")
        self.table.tag_configure("done", background="#d9f2e1")
        self.table.tag_configure("failed", background="#fde0dd")
        self.table.tag_configure("skipped", foreground="#777777")
        self.table.bind("<Button-1>", self.on_click)
        self.table.bind("<Double-1>", self.on_double_click)
        self.table.bind("<space>", self.on_space)

        bar = ttk.Frame(tab, padding=(0, 8, 0, 0))
        bar.pack(fill="x")
        ttk.Button(
            bar, text="Select all", command=lambda: self.select_all(True)
        ).pack(side="left")
        ttk.Button(
            bar, text="Select none", command=lambda: self.select_all(False)
        ).pack(side="left", padx=6)
        self.counts = ttk.Label(bar, text="", style="Sub.TLabel")
        self.counts.pack(side="left", padx=10)

        bottom = ttk.Frame(tab, padding=(0, 8, 0, 0))
        bottom.pack(fill="x")
        modes = ttk.Frame(bottom)
        modes.pack(side="left")
        ttk.Label(modes, text="3. When you apply", style="Step.TLabel").pack(
            anchor="w"
        )
        for mode in apply.MODES:
            ttk.Radiobutton(
                modes, text=MODE_TEXT[mode], value=mode, variable=self.mode
            ).pack(anchor="w")
        right = ttk.Frame(bottom)
        right.pack(side="right")
        self.apply_btn = ttk.Button(
            right, text="Apply", style="Accent.TButton",
            command=self.apply_selected,
        )
        self.apply_btn.pack(side="left")
        self.open_btn = ttk.Button(
            right, text="Open result folder", command=self.open_result
        )
        self.open_btn.pack(side="left", padx=6)
        self.undo_btn = ttk.Button(
            right, text="Undo last move", command=self.undo_last
        )
        self.undo_btn.pack(side="left")

    def _build_find(self, tab):
        """Builds the find-a-file tab.

        Args:
            tab: The frame to build in.
        """
        ttk.Label(
            tab, text="Describe the file you are looking for",
            style="Step.TLabel",
        ).pack(anchor="w")
        self.query = ttk.Entry(tab)
        self.query.pack(fill="x", pady=(4, 6))
        self.query.bind("<Return>", lambda _e: self.find_start())

        row = ttk.Frame(tab)
        row.pack(fill="x", pady=(0, 6))
        self.find_go = ttk.Button(
            row, text="Find", style="Accent.TButton", command=self.find_start
        )
        self.find_go.pack(side="left")
        ttk.Button(row, text="Open file", command=self.open_file).pack(
            side="left", padx=6
        )
        ttk.Button(row, text="Show in folder", command=self.show_in_folder
                   ).pack(side="left")
        ttk.Button(row, text="Cancel", command=self.cancel.set).pack(
            side="left", padx=6
        )

        frame = ttk.Frame(tab)
        frame.pack(fill="both", expand=True)
        self.results = ttk.Treeview(
            frame, columns=[c[0] for c in FIND_COLUMNS], show="headings"
        )
        for key, title, width in FIND_COLUMNS:
            self.results.heading(key, text=title)
            self.results.column(key, width=width, anchor="w")
        scroll = ttk.Scrollbar(frame, command=self.results.yview)
        self.results.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.results.pack(side="left", fill="both", expand=True)
        self.results.bind("<Double-1>", lambda _e: self.open_file())

    # ---------- settings and banner ----------

    def open_settings(self):
        """Opens the AI settings dialog."""
        win = tk.Toplevel(self)
        win.title("AI settings")
        win.transient(self)
        win.resizable(False, False)
        body = ttk.Frame(win, padding=16)
        body.pack(fill="both", expand=True)
        body.columnconfigure(1, weight=1)

        ttk.Label(body, text="AI service").grid(row=0, column=0, sticky="w")
        choice = ttk.Combobox(
            body, textvariable=self.provider, values=list(PROVIDERS),
            state="readonly", width=12,
        )
        choice.grid(row=0, column=1, sticky="w", pady=4)
        choice.bind("<<ComboboxSelected>>", self.change_provider)
        ttk.Label(body, text="Model").grid(row=1, column=0, sticky="w")
        ttk.Entry(body, textvariable=self.model, width=34).grid(
            row=1, column=1, sticky="we", pady=4
        )
        ttk.Label(body, text="API key").grid(row=2, column=0, sticky="w")
        ttk.Entry(body, textvariable=self.api_key, show="*").grid(
            row=2, column=1, sticky="we", pady=4
        )
        ttk.Label(
            body, text="The key stays in memory only and is never saved.",
            style="Sub.TLabel",
        ).grid(row=3, column=1, sticky="w")
        ttk.Checkbutton(
            body, text="Use a made-up sample answer instead of the AI",
            variable=self.use_mock, command=self._update_banner,
        ).grid(row=4, column=0, columnspan=2, sticky="w", pady=(10, 4))

        result = ttk.Label(body, text="", wraplength=380)
        result.grid(row=6, column=0, columnspan=2, sticky="w", pady=(6, 0))
        buttons = ttk.Frame(body)
        buttons.grid(row=5, column=0, columnspan=2, sticky="we", pady=(8, 0))
        ttk.Button(
            buttons, text="Test connection",
            command=lambda: self.test_connection(result),
        ).pack(side="left")
        ttk.Button(
            buttons, text="Done", style="Accent.TButton",
            command=lambda: self.close_settings(win),
        ).pack(side="right")
        win.update_idletasks()
        x = self.winfo_rootx() + (self.winfo_width() - win.winfo_width()) // 2
        y = self.winfo_rooty() + 120
        win.geometry(f"+{max(x, 0)}+{y}")
        win.grab_set()

    def close_settings(self, win):
        """Closes the settings dialog and refreshes the banner.

        Args:
            win: The settings window.
        """
        if self.api_key.get().strip() and self.use_mock.get():
            self.use_mock.set(False)  # A typed key means "use the real AI".
        win.destroy()
        self._update_banner()

    def _update_banner(self):
        """Shows whether the real AI or the sample answer will be used."""
        if self.use_mock.get():
            self.banner.configure(
                text="Sample mode: no AI is used and the answers are made "
                     "up. Open Settings to add your key.",
                bg="#fff3cd", fg=AMBER,
            )
        else:
            self.banner.configure(
                text=f"Using {self.provider.get()} ({self.model.get()}). "
                     "Only file names are sent, never file contents.",
                bg="#e7f5ec", fg=GREEN,
            )

    def change_provider(self, _event=None):
        """Fills in the default model and clears the other service's key."""
        self.model.set(PROVIDERS[self.provider.get()][0])
        self.api_key.set("")

    def apply_ai_settings(self):
        """Hands the AI settings to suggest.py for this run of the app.

        They are kept in memory only. A blank key box leaves any key already
        set as an environment variable in place.
        """
        provider = self.provider.get()
        os.environ["AI_PROVIDER"] = provider
        os.environ["AI_MODEL"] = self.model.get().strip()
        key = self.api_key.get().strip()
        if key:
            os.environ[PROVIDERS[provider][1]] = key

    def test_connection(self, label):
        """Sends a tiny test message to check the key and model.

        Args:
            label: The label that shows the outcome.
        """
        self.apply_ai_settings()
        label.configure(text="Testing...", foreground="#555555")

        def show(text, colour):
            try:
                label.configure(text=text, foreground=colour)
            except tk.TclError:
                pass  # The dialog was closed meanwhile.

        def run():
            started = time.perf_counter()
            try:
                suggest.call_ai("Reply with the single word OK.", "OK?")
            except Exception as error:  # Show any problem to the person.
                self.after(0, show, f"Failed: {error}", RED)
                return
            seconds = time.perf_counter() - started
            self.after(
                0, show, f"Connected. The AI answered in {seconds:.1f} s.",
                GREEN,
            )

        threading.Thread(target=run, daemon=True).start()

    # ---------- folder and presets ----------

    def pick(self):
        """Asks the user for a folder and clears the old results."""
        folder = filedialog.askdirectory(title="Choose the folder to organize")
        if folder:
            self.folder.set(folder)
            self._clear_table()
            self.status.set("Ready. Nothing will be changed on disk.")

    def open_folder(self):
        """Shows the chosen folder in the file manager."""
        if self.folder.get() and Path(self.folder.get()).is_dir():
            reveal(self.folder.get())

    def use_preset(self, text):
        """Puts a ready-made request in the box.

        Args:
            text: The request to use.
        """
        self.prompt.delete("1.0", "end")
        self.prompt.insert("1.0", text)

    # ---------- shared run plumbing ----------

    def _set_busy(self, busy):
        """Enables or disables the buttons while work is running.

        Args:
            busy: True while a background task is running.
        """
        self.busy = busy
        state = ["disabled"] if busy else ["!disabled"]
        for button in (self.go, self.find_go):
            button.state(state)
        if busy:
            self.run_started = time.perf_counter()
            self.bar.configure(mode="indeterminate", value=0)
            self.bar.start(12)
            self._tick()
        else:
            self.bar.stop()
            self.bar.configure(mode="determinate", maximum=100, value=0)
            self.elapsed_text.set("")
        self._update_counts()

    def _tick(self):
        """Shows how long the current run has been going, every second."""
        if not self.busy:
            return
        seconds = int(time.perf_counter() - self.run_started)
        self.elapsed_text.set(f"Running {seconds // 60}:{seconds % 60:02d}")
        self.after(1000, self._tick)

    def _bar_progress(self, done, total):
        """Switches the bar to a real progress bar.

        Args:
            done: Files checked so far.
            total: All files to check.
        """
        self.bar.stop()
        self.bar.configure(mode="determinate", maximum=max(total, 1),
                           value=done)

    def _begin(self):
        """Gets the window ready for a background run.

        Returns:
            True if the run can start, False if no folder is chosen.
        """
        folder = self.folder.get()
        if not folder or not Path(folder).is_dir():
            messagebox.showinfo("Choose a folder", "Choose a folder first.")
            return False
        self.cancel.clear()
        self.apply_ai_settings()
        self._set_busy(True)
        return True

    def _scan(self, folder):
        """Scans the folder and saves the index. Runs in a background thread.

        Args:
            folder: The folder to scan.

        Returns:
            The list of scanned files, or None if the user cancelled.
        """
        self.say("Scanning files...")
        files = []
        scanned = scan_folder.scan(
            folder, on_progress=lambda n: self.say(f"Scanned {n} files...")
        )
        for file in scanned:
            if self.cancel.is_set():
                return None
            files.append(file)
        scan_folder.save_index(folder, files)
        return files

    def say(self, text):
        """Updates the status line from any thread.

        Args:
            text: The message to show.
        """
        self.after(0, self.status.set, text)

    def done(self, text):
        """Ends a run from any thread.

        Args:
            text: The final status message.
        """
        self.after(0, self._finish, text)

    def _finish(self, text):
        """Stops the progress bar, re-enables the buttons and shows text.

        Args:
            text: The final status message.
        """
        self._set_busy(False)
        self.status.set(text)

    @staticmethod
    def _timing(mock):
        """Describes how long the AI took.

        Args:
            mock: True if the sample answer was used.

        Returns:
            A short sentence for the status line.
        """
        if mock:
            return "Sample answer, no AI call. "
        return f"AI response time: {suggest.LAST_AI_TIME['seconds']:.1f} s. "

    # ---------- sorting: scan and suggest ----------

    def start(self):
        """Starts a scan and suggestion run in a background thread."""
        if not self._begin():
            return
        self._clear_table()
        request = self.prompt.get("1.0", "end").strip()
        hidden = split_names(self.names_box.get())
        threading.Thread(
            target=self.work,
            args=(self.folder.get(), request, self.use_mock.get(), hidden),
            daemon=True,
        ).start()

    def work(self, folder, request, mock, hidden):
        """Scans the folder and asks for suggestions.

        Runs in a background thread so the window stays responsive. Results
        are handed back to the window thread with after().

        Args:
            folder: The folder to scan.
            request: What the user asked for.
            mock: If True, use the sample answer instead of a real AI.
            hidden: Names to hide from the AI.
        """
        try:
            files = self._scan(folder)
            if files is None:
                return self.done("Cancelled.")
            total = len(files)
            batches = max(-(-total // suggest.BATCH_SIZE), 1)
            step = "sample answer" if mock else "the AI"
            self.after(0, self._bar_progress, 0, total)
            self.say(f"Found {total} files. Asking {step} for batch 1 of "
                     f"{batches}..." if not mock else
                     f"Found {total} files. Using the sample answer, "
                     f"batch 1 of {batches}...")
            root, changes, problems = suggest.suggest(
                request, use_mock=mock, extra_names=hidden,
                on_batch=lambda *args: self.after(0, self.add_batch, *args),
                should_cancel=self.cancel.is_set,
            )
            if self.cancel.is_set() and not changes:
                return self.done("Cancelled. Nothing was checked.")
            self.after(0, self.show, root, changes, problems, mock,
                       self.cancel.is_set())
        except Exception as e:  # Show any error instead of crashing.
            self.done(f"Error: {e}")

    @staticmethod
    def _make_row(change):
        """Builds a table row from one suggested change.

        Args:
            change: A dict from suggest.suggest().

        Returns:
            A row dict used by the review table.
        """
        return {
            "file": change["file"], "action": change["action"],
            "to": change["to"], "reason": change["reason"],
            "checked": change["action"] in apply.APPLY_ACTIONS
            and change["to"] != change["file"],
            "result": "", "state": "",
        }

    def add_batch(self, done, total, number, count, changes):
        """Adds one finished batch to the table while the run continues.

        Args:
            done: Files checked so far.
            total: All files to check.
            number: This batch's number.
            count: How many batches there are.
            changes: The checked suggestions for this batch.
        """
        self._bar_progress(done, total)
        first_new = len(self.rows)
        for change in sorted(
                changes,
                key=lambda c: (c["action"] == "needs_review",
                               c["file"].lower())):
            row = self._make_row(change)
            self.rows.append(row)
            self.table.insert(
                "", "end", iid=str(len(self.rows) - 1),
                values=self._values(row), tags=self._tags(row),
            )
        if len(self.rows) > first_new:
            self.table.see(str(first_new))  # Show where the new rows start.
        percent = done * 100 // max(total, 1)
        text = (f"Batch {number} of {count} done: {done} of {total} files "
                f"checked ({percent}%).")
        if number < count and not self.cancel.is_set():
            text += f" Asking for batch {number + 1}..."
        self.status.set(text)

    def show(self, root, changes, problems, mock, cancelled=False):
        """Shows the final review table once all batches are done.

        Args:
            root: The scanned folder, which the changes refer to.
            changes: The validated changes from suggest.suggest().
            problems: The problems the validator caught.
            mock: True if the sample answer was used.
            cancelled: True if the run was stopped before every batch.
        """
        self.result_root = root
        self.table.delete(*self.table.get_children())
        ordered = sorted(
            changes,
            key=lambda c: (c["action"] == "needs_review", c["file"].lower()),
        )
        self.rows = [self._make_row(c) for c in ordered]
        for index, row in enumerate(self.rows):
            self.table.insert("", "end", iid=str(index),
                              values=self._values(row), tags=self._tags(row))
        n_review = sum(r["action"] == "needs_review" for r in self.rows)
        hidden = suggest.LAST_MASK_REPORT or "nothing"
        stopped = ""
        if cancelled:
            stopped = ("Stopped early: only the batches already finished "
                       "are shown. ")
        self._finish(
            f"{stopped}{len(self.rows)} files checked, {n_review} need your "
            f"decision, {len(problems)} unsafe suggestions were blocked. "
            f"{self._timing(mock)}Hidden before sending: {hidden}. "
            "Nothing has been changed yet."
        )

    # ---------- the review table ----------

    @staticmethod
    def _actionable(row):
        """Tells whether a row can be ticked.

        Args:
            row: One row dict.

        Returns:
            True for a rename or move that has not been applied yet.
        """
        return (row["action"] in apply.APPLY_ACTIONS
                and row["state"] != "applied")

    def _values(self, row):
        """Builds the displayed cells for a row.

        Args:
            row: One row dict.

        Returns:
            A tuple matching COLUMNS.
        """
        if self._actionable(row):
            box = CHECKED if row["checked"] else UNCHECKED
        else:
            box = ""
        return (box, ACTION_LABELS.get(row["action"], row["action"]),
                row["file"], row["to"], row["reason"], row["result"])

    @staticmethod
    def _tags(row):
        """Chooses the colour tag for a row.

        Args:
            row: One row dict.

        Returns:
            A tuple with at most one tag name.
        """
        if row["state"] == "applied":
            return ("done",)
        if row["state"] == "failed":
            return ("failed",)
        if row["state"] in ("skipped", "restored"):
            return ("skipped",)
        if row["action"] == "needs_review":
            return ("review",)
        return ()

    def _refresh_row(self, index):
        """Redraws one row after its data changed.

        Args:
            index: The row number.
        """
        row = self.rows[index]
        self.table.item(str(index), values=self._values(row),
                        tags=self._tags(row))

    def _clear_table(self):
        """Empties the review table and forgets the old results."""
        self.table.delete(*self.table.get_children())
        self.rows = []
        self.result_root = ""
        self._update_counts()

    def _update_counts(self):
        """Refreshes the selection summary and the button states."""
        ready = [r for r in self.rows if self._actionable(r)]
        picked = [r for r in ready if r["checked"]]
        review = sum(r["action"] == "needs_review" for r in self.rows)
        if self.rows:
            self.counts.configure(
                text=f"{len(picked)} selected of {len(ready)} ready"
                     f" - {review} need your decision"
            )
        else:
            self.counts.configure(text="")
        word = "Copy" if self.mode.get() == "copy" else "Move"
        self.apply_btn.configure(text=f"{word} {len(picked)} selected files")
        self.apply_btn.state(
            ["!disabled"] if picked and not self.busy else ["disabled"]
        )
        self.open_btn.state(
            ["!disabled"] if self.last_base and not self.busy
            else ["disabled"]
        )
        self.undo_btn.state(
            ["!disabled"] if self.last_log and not self.busy else ["disabled"]
        )

    def toggle(self, index):
        """Ticks or unticks one row.

        Args:
            index: The row number.
        """
        row = self.rows[index]
        if self._actionable(row):
            row["checked"] = not row["checked"]
            self._refresh_row(index)
            self._update_counts()

    def select_all(self, flag):
        """Ticks or unticks every row that can be applied.

        Args:
            flag: True to tick, False to untick.
        """
        for index, row in enumerate(self.rows):
            if self._actionable(row):
                row["checked"] = flag
                self._refresh_row(index)
        self._update_counts()

    def on_click(self, event):
        """Toggles a row when its tick box is clicked.

        Args:
            event: The mouse event.
        """
        if self.table.identify_region(event.x, event.y) != "cell":
            return
        index = self.table.identify_row(event.y)
        if index and self.table.identify_column(event.x) == "#1":
            self.toggle(int(index))

    def on_space(self, _event):
        """Toggles the selected row when the space bar is pressed."""
        for index in self.table.selection():
            self.toggle(int(index))
        return "break"

    def on_double_click(self, event):
        """Edits the suggested name when that cell is double-clicked.

        Args:
            event: The mouse event.
        """
        if self.table.identify_region(event.x, event.y) != "cell":
            return
        index = self.table.identify_row(event.y)
        if index and self.table.identify_column(event.x) == "#4":
            self.edit_row(int(index))

    def edit_row(self, index):
        """Lets the person type a different suggested name or folder.

        The new path goes through the same safety checks as the AI's.

        Args:
            index: The row number.
        """
        row = self.rows[index]
        if row["state"] == "applied" or self.busy:
            return
        new = simpledialog.askstring(
            "Edit suggested name",
            f"New name for:\n{row['file']}\n\nUse / for folders, for example "
            "Reports/2026/name.pdf",
            initialvalue=row["to"] or row["file"], parent=self,
        )
        if new is None:
            return
        new = apply.normalize(new)
        problem = apply.check_destination(row["file"], new)
        if problem:
            messagebox.showerror("Cannot use that name",
                                 problem[0].upper() + problem[1:] + ".")
            return
        for other, data in enumerate(self.rows):
            if (other != index and data["to"].lower() == new.lower()
                    and data["action"] in apply.APPLY_ACTIONS):
                messagebox.showerror(
                    "Cannot use that name",
                    "Another file is already going to that name.",
                )
                return
        moved = Path(new).parent != Path(row["file"]).parent
        row.update(
            to=new, action="move" if moved else "rename", checked=True,
            reason="Edited by you", result="", state="",
        )
        self._refresh_row(index)
        self._update_counts()

    # ---------- sorting: apply and undo ----------

    def apply_selected(self):
        """Asks for confirmation, then applies the ticked rows."""
        if self.busy:
            return
        chosen = [(i, r) for i, r in enumerate(self.rows)
                  if r["checked"] and self._actionable(r)]
        if not chosen:
            messagebox.showinfo("Apply", "Tick at least one file first.")
            return
        changes = [{"file": r["file"], "action": r["action"], "to": r["to"]}
                   for _, r in chosen]
        files, folders = apply.summarize_plan(changes)
        mode = self.mode.get()
        if mode == "copy":
            question = (
                f"Copy {files} files into {folders} folders inside a NEW "
                f"folder next to:\n{self.result_root}\n\nYour originals "
                "will not be changed."
            )
        else:
            question = (
                f"Move {files} files inside:\n{self.result_root}\n\n"
                "The move is saved in a log, and you can undo it with "
                "'Undo last move'."
            )
        if not messagebox.askyesno("Apply these changes?", question,
                                   parent=self):
            return
        self._set_busy(True)
        threading.Thread(
            target=self.apply_work, args=(self.result_root, changes, mode),
            daemon=True,
        ).start()

    def apply_work(self, root, changes, mode):
        """Applies the changes. Runs in a background thread.

        Args:
            root: The scanned folder.
            changes: The approved changes.
            mode: "copy" or "move".
        """
        try:
            result = apply.apply_changes(
                root, changes, mode,
                on_progress=lambda d, t: self.say(f"Applying {d} of {t}..."),
            )
            self.after(0, self.show_apply_result, result)
        except Exception as e:  # Show any error instead of crashing.
            self.done(f"Error: {e}")

    def show_apply_result(self, result):
        """Shows what happened to each file.

        Args:
            result: The dict returned by apply.apply_changes().
        """
        by_file = {i["file"]: i for i in result["items"]}
        verb = "Copied" if result["mode"] == "copy" else "Moved"
        for index, row in enumerate(self.rows):
            item = by_file.get(row["file"])
            if not item or not row["checked"]:
                continue
            row["checked"] = False
            row["state"] = item["status"]
            if item["status"] == "applied":
                row["result"] = f"{verb}"
            elif item["status"] == "skipped":
                row["result"] = f"- {item['message']}"
            else:
                row["result"] = f"Failed: {item['message']}"
            self._refresh_row(index)
        self.last_base = result["base"] if result["applied"] else ""
        self.last_log = (result["log"] if result["applied"]
                         and result["mode"] == "move" else "")
        if result["mode"] == "copy":
            text = (f"Done. {result['applied']} files copied into "
                    f"{result['base']}. Your originals were not changed.")
        else:
            text = (f"Done. {result['applied']} files moved. "
                    "Use 'Undo last move' to put them back.")
        if result["failed"] or result["skipped"]:
            text += (f" {result['failed']} failed and "
                     f"{result['skipped']} skipped (see the Result column).")
        self._finish(text)
        if result["applied"] and messagebox.askyesno(
                "Done", text + "\n\nOpen the folder now?", parent=self):
            reveal(result["base"])

    def open_result(self):
        """Shows the folder where the last run put the files."""
        if self.last_base and Path(self.last_base).is_dir():
            reveal(self.last_base)

    def undo_last(self):
        """Asks for confirmation, then puts the last moved files back."""
        if self.busy or not self.last_log:
            return
        if not messagebox.askyesno(
                "Undo last move",
                "Put the moved files back where they were?", parent=self):
            return
        self._set_busy(True)
        threading.Thread(
            target=self.undo_work, args=(self.last_log,), daemon=True
        ).start()

    def undo_work(self, log):
        """Undoes a move run. Runs in a background thread.

        Args:
            log: Path of the log file.
        """
        try:
            result = apply.undo(
                log,
                on_progress=lambda d, t: self.say(f"Putting back {d} of {t}"),
            )
            self.after(0, self.show_undo_result, result)
        except Exception as e:  # Show any error instead of crashing.
            self.done(f"Error: {e}")

    def show_undo_result(self, result):
        """Shows which files were put back.

        Args:
            result: The dict returned by apply.undo().
        """
        restored = {i["file"] for i in result["items"]
                    if i["status"] == "restored"}
        for index, row in enumerate(self.rows):
            if row["file"] in restored and row["state"] == "applied":
                row.update(state="skipped", result="Put back",
                           checked=False)
                self._refresh_row(index)
        self.last_log = ""
        self.last_base = ""
        self._finish(
            f"{result['restored']} files put back, {result['skipped']} "
            f"skipped, {result['failed']} failed."
        )

    # ---------- finding files ----------

    def find_start(self):
        """Starts a find-a-file run in a background thread."""
        query = self.query.get().strip()
        if not query:
            messagebox.showinfo("Find a file", "Describe the file first.")
            return
        if not self._begin():
            return
        self.results.delete(*self.results.get_children())
        hidden = split_names(self.names_box.get())
        threading.Thread(
            target=self.find_work,
            args=(self.folder.get(), query, self.use_mock.get(), hidden),
            daemon=True,
        ).start()

    def find_work(self, folder, query, mock, hidden):
        """Scans the folder and looks for the described file.

        Runs in a background thread. Results are handed back to the window
        thread with after().

        Args:
            folder: The folder to search.
            query: The description the user typed.
            mock: If True, use a keyword match instead of a real AI.
            hidden: Names to hide from the AI.
        """
        try:
            files = self._scan(folder)
            if files is None:
                return self.done("Cancelled.")
            step = "Using the sample answer..." if mock else "Asking the AI..."
            self.say(f"Found {len(files)} files. {step}")
            root, matches, _problems, info = find.find(
                query, use_mock=mock, extra_names=hidden
            )
            if self.cancel.is_set():
                return self.done("Cancelled.")
            self.after(0, self.show_matches, root, matches, info, mock)
        except Exception as e:  # Show any error instead of crashing.
            self.done(f"Error: {e}")

    def show_matches(self, root, matches, info, mock):
        """Fills the results table with the files that were found.

        Args:
            root: The scanned folder.
            matches: The validated matches from find.find().
            info: Counts from find.find() (checked, total, masked).
            mock: True if the keyword match was used.
        """
        self.find_root = root
        self.find_paths = [m["file"] for m in matches]
        for i, match in enumerate(matches):
            self.results.insert(
                "", "end", iid=str(i), values=(match["file"], match["reason"])
            )
        found = f"{len(matches)} found" if matches else "No match found"
        self._finish(
            f"{found}. Checked {info['checked']} of {info['total']} files. "
            f"{self._timing(mock)}"
            f"Hidden before sending: {info['masked'] or 'nothing'}. "
            "Double-click a result to open it."
        )

    def _selected_match(self):
        """Finds the full path of the selected search result.

        Returns:
            The Path, or None after telling the person what is wrong.
        """
        selected = self.results.selection()
        if not selected:
            messagebox.showinfo("Find a file", "Select a result first.")
            return None
        relative = self.find_paths[int(selected[0])]
        target = find.resolve_inside(self.find_root, relative)
        if target is None or not target.exists():
            messagebox.showerror("Find a file",
                                 "That file could not be found.")
            return None
        return target

    def open_file(self):
        """Opens the selected search result with its default program."""
        target = self._selected_match()
        if target:
            open_with_default_program(target)

    def show_in_folder(self):
        """Shows the selected search result in its folder."""
        target = self._selected_match()
        if target:
            reveal(target, select=True)

    # ---------- closing ----------

    def on_close(self):
        """Saves harmless preferences and closes the window."""
        settings.save_settings({
            "provider": self.provider.get(),
            "model": self.model.get(),
            "folder": self.folder.get(),
            "mode": self.mode.get(),
        }, SETTINGS_PATH)
        self.destroy()


if __name__ == "__main__":
    os.chdir(APP_DIR)  # The index file lives next to the program.
    App().mainloop()