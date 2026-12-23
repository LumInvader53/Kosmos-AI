"""Sprint 1 window: organize suggestions and find-a-file, with a preview.

Choose a folder, then either get organizing suggestions in a table or find
a file by describing it. Sensitive names you type are hidden from the AI and
restored in the results. The app never changes files on disk.

Usage:
    python app.py

Keep it in the same folder as scan_folder.py, suggest.py, sanitize.py and
find.py.
"""

import os
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import find
import scan_folder
import suggest
from sanitize import split_names

DEFAULT_REQUEST = "Organize these files by topic and rename them clearly."
# Provider: (default model, environment variable for the key).
PROVIDERS = {
    "gemini": ("gemini-3.8-flash", "GEMINI_API_KEY"),
    "claude": ("claude-haiku-5-5", "ANTHROPIC_API_KEY"),
}
COLUMNS = (
    ("action", "Action", 110),
    ("file", "Current", 280),
    ("to", "Suggested", 280),
    ("reason", "Reason", 260),
)
FIND_COLUMNS = (
    ("file", "File", 420),
    ("reason", "Why it matches", 450),
)


class App(tk.Tk):
    """The main window of the AI File Organizer."""

    def __init__(self):
        """Creates the window and its widgets."""
        super().__init__()
        self.title("AI File Organizer")
        self.geometry("980x680")
        self.folder = tk.StringVar()
        self.use_mock = tk.BooleanVar(value=True)
        self.status = tk.StringVar(value="Choose a folder to start.")
        self.cancel = threading.Event()
        self.provider = tk.StringVar(value="gemini")
        self.model = tk.StringVar(value=PROVIDERS["gemini"][0])
        self.api_key = tk.StringVar()
        self.find_root = ""
        self.find_paths = []
        self._build()

    def _build(self):
        """Lays out the shared inputs, the two tabs and the status bar."""
        self._build_shared()
        tabs = ttk.Notebook(self)
        tabs.pack(fill="both", expand=True, padx=10, pady=(6, 0))
        organize = ttk.Frame(tabs, padding=6)
        finder = ttk.Frame(tabs, padding=6)
        tabs.add(organize, text="Organize")
        tabs.add(finder, text="Find a file")
        self._build_organize(organize)
        self._build_find(finder)
        self.bar = ttk.Progressbar(self, mode="indeterminate")
        self.bar.pack(fill="x", padx=10, pady=(6, 0))
        ttk.Label(self, textvariable=self.status, padding=10).pack(fill="x")

    def _build_shared(self):
        """Builds the folder, hidden names and AI settings used by both tabs."""
        top = ttk.Frame(self, padding=10)
        top.pack(fill="x")
        ttk.Button(top, text="Choose folder", command=self.pick).pack(
            side="left"
        )
        ttk.Label(top, textvariable=self.folder).pack(side="left", padx=10)

        names = ttk.Frame(self, padding=(10, 0))
        names.pack(fill="x")
        ttk.Label(
            names, text="Names to hide from the AI (separate with commas):"
        ).pack(anchor="w")
        self.names_box = ttk.Entry(names)
        self.names_box.pack(fill="x", pady=4)

        ai = ttk.Frame(self, padding=(10, 0))
        ai.pack(fill="x")
        ttk.Label(ai, text="AI:").pack(side="left")
        choice = ttk.Combobox(
            ai, textvariable=self.provider, values=list(PROVIDERS),
            state="readonly", width=8,
        )
        choice.pack(side="left", padx=(4, 12))
        choice.bind("<<ComboboxSelected>>", self.change_provider)
        ttk.Label(ai, text="Model:").pack(side="left")
        ttk.Entry(ai, textvariable=self.model, width=24).pack(
            side="left", padx=(4, 12)
        )
        ttk.Label(ai, text="Your API key (not saved):").pack(side="left")
        ttk.Entry(ai, textvariable=self.api_key, show="*").pack(
            side="left", fill="x", expand=True, padx=4
        )
        ttk.Checkbutton(
            self,
            text="Use sample answer instead of the AI (no key needed)",
            variable=self.use_mock,
        ).pack(anchor="w", padx=10, pady=(6, 0))

    def _build_organize(self, tab):
        """Builds the organize tab.

        Args:
            tab: The frame to build in.
        """
        ttk.Label(tab, text="How do you want it organized?").pack(anchor="w")
        self.prompt = tk.Text(tab, height=3)
        self.prompt.pack(fill="x", pady=4)
        self.prompt.insert("1.0", DEFAULT_REQUEST)

        row = ttk.Frame(tab)
        row.pack(fill="x", pady=4)
        self.go = ttk.Button(row, text="Scan and suggest", command=self.start)
        self.go.pack(side="left")
        ttk.Button(row, text="Cancel", command=self.cancel.set).pack(
            side="left", padx=6
        )

        self.table = ttk.Treeview(
            tab, columns=[c[0] for c in COLUMNS], show="headings"
        )
        for key, title, width in COLUMNS:
            self.table.heading(key, text=title)
            self.table.column(key, width=width, anchor="w")
        self.table.tag_configure("review", background="#fff3cd")
        self.table.pack(fill="both", expand=True)

    def _build_find(self, tab):
        """Builds the find-a-file tab.

        Args:
            tab: The frame to build in.
        """
        ttk.Label(tab, text="Describe the file you are looking for:").pack(
            anchor="w"
        )
        self.query = ttk.Entry(tab)
        self.query.pack(fill="x", pady=4)
        self.query.bind("<Return>", lambda _e: self.find_start())

        row = ttk.Frame(tab)
        row.pack(fill="x", pady=4)
        self.find_go = ttk.Button(row, text="Find", command=self.find_start)
        self.find_go.pack(side="left")
        ttk.Button(row, text="Open selected file", command=self.open_file).pack(
            side="left", padx=6
        )
        ttk.Button(row, text="Cancel", command=self.cancel.set).pack(
            side="left"
        )

        self.results = ttk.Treeview(
            tab, columns=[c[0] for c in FIND_COLUMNS], show="headings"
        )
        for key, title, width in FIND_COLUMNS:
            self.results.heading(key, text=title)
            self.results.column(key, width=width, anchor="w")
        self.results.pack(fill="both", expand=True)
        self.results.bind("<Double-1>", lambda _e: self.open_file())

    def pick(self):
        """Asks the user for a folder and remembers the choice."""
        folder = filedialog.askdirectory(title="Choose the folder to organize")
        if folder:
            self.folder.set(folder)
            self.status.set("Ready. Nothing will be changed on disk.")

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

    def _begin(self):
        """Gets the window ready for a background run.

        Returns:
            True if the run can start, False if no folder is chosen.
        """
        if not self.folder.get():
            messagebox.showinfo("Choose a folder", "Choose a folder first.")
            return False
        self.cancel.clear()
        self.apply_ai_settings()
        self.go.state(["disabled"])
        self.find_go.state(["disabled"])
        self.bar.start(12)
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

    def start(self):
        """Starts a scan and suggestion run in a background thread."""
        if not self._begin():
            return
        self.table.delete(*self.table.get_children())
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
            self.say(f"Found {len(files)} files. Asking the AI...")
            _, changes, problems = suggest.suggest(
                request, use_mock=mock, extra_names=hidden
            )
            if self.cancel.is_set():
                return self.done("Cancelled.")
            self.after(0, self.show, changes, problems, mock)
        except Exception as e:  # Show any error instead of crashing.
            self.done(f"Error: {e}")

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
            self.say(f"Found {len(files)} files. Looking for a match...")
            root, matches, problems, info = find.find(
                query, use_mock=mock, extra_names=hidden
            )
            if self.cancel.is_set():
                return self.done("Cancelled.")
            self.after(0, self.show_matches, root, matches, info, mock)
        except Exception as e:  # Show any error instead of crashing.
            self.done(f"Error: {e}")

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
        self.bar.stop()
        self.go.state(["!disabled"])
        self.find_go.state(["!disabled"])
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
        seconds = suggest.LAST_AI_TIME["seconds"]
        return f"AI response time: {seconds:.1f} s. "

    def show(self, changes, problems, mock):
        """Fills the organize table with the suggested changes.

        Args:
            changes: The validated changes from suggest.suggest().
            problems: The problems the validator caught.
            mock: True if the sample answer was used.
        """
        for c in changes:
            tag = ("review",) if c["action"] == "needs_review" else ()
            self.table.insert(
                "", "end",
                values=(c["action"], c["file"], c["to"], c["reason"]),
                tags=tag,
            )
        n_review = sum(c["action"] == "needs_review" for c in changes)
        hidden = suggest.LAST_MASK_REPORT or "nothing"
        self._finish(
            f"{len(changes)} files covered, {n_review} need review, "
            f"{len(problems)} checks caught problems. "
            f"{self._timing(mock)}"
            f"Hidden before sending: {hidden}. "
            "Nothing was changed on disk."
        )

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

    def open_file(self):
        """Opens the selected search result with its default program."""
        selected = self.results.selection()
        if not selected:
            messagebox.showinfo("Open file", "Select a result first.")
            return
        relative = self.find_paths[int(selected[0])]
        target = find.resolve_inside(self.find_root, relative)
        if target is None or not target.exists():
            messagebox.showerror("Open file", "That file could not be found.")
            return
        if sys.platform.startswith("win"):
            os.startfile(target)
        elif sys.platform == "darwin":
            subprocess.run(["open", str(target)], check=False)
        else:
            subprocess.run(["xdg-open", str(target)], check=False)


if __name__ == "__main__":
    App().mainloop()