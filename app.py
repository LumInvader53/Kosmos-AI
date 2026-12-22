"""Sprint 1 window: scan a folder and preview validated AI suggestions.

Choose a folder, type a request, and get suggestions in a table. Sensitive
names you type are hidden from the AI and restored in the results. The app
never changes files on disk.

Usage:
    python app.py

Keep it in the same folder as scan_folder.py, suggest.py and sanitize.py.
"""

import os
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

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


class App(tk.Tk):
    """The main window of the AI File Organizer."""

    def __init__(self):
        """Creates the window and its widgets."""
        super().__init__()
        self.title("AI File Organizer")
        self.geometry("980x600")
        self.folder = tk.StringVar()
        self.use_mock = tk.BooleanVar(value=True)
        self.status = tk.StringVar(value="Choose a folder to start.")
        self.cancel = threading.Event()
        self.provider = tk.StringVar(value="gemini")
        self.model = tk.StringVar(value=PROVIDERS["gemini"][0])
        self.api_key = tk.StringVar()
        self._build()

    def _build(self):
        """Lays out the folder picker, inputs, buttons, table and status."""
        top = ttk.Frame(self, padding=10)
        top.pack(fill="x")
        ttk.Button(top, text="Choose folder", command=self.pick).pack(
            side="left"
        )
        ttk.Label(top, textvariable=self.folder).pack(side="left", padx=10)

        mid = ttk.Frame(self, padding=(10, 0))
        mid.pack(fill="x")
        ttk.Label(mid, text="How do you want it organized?").pack(anchor="w")
        self.prompt = tk.Text(mid, height=3)
        self.prompt.pack(fill="x", pady=4)
        self.prompt.insert("1.0", DEFAULT_REQUEST)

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

        row = ttk.Frame(self, padding=10)
        row.pack(fill="x")
        self.go = ttk.Button(row, text="Scan and suggest", command=self.start)
        self.go.pack(side="left")
        ttk.Button(row, text="Cancel", command=self.cancel.set).pack(
            side="left", padx=6
        )
        ttk.Checkbutton(
            row,
            text="Use sample AI answer (no key needed)",
            variable=self.use_mock,
        ).pack(side="left", padx=12)

        self.table = ttk.Treeview(
            self, columns=[c[0] for c in COLUMNS], show="headings"
        )
        for key, title, width in COLUMNS:
            self.table.heading(key, text=title)
            self.table.column(key, width=width, anchor="w")
        self.table.tag_configure("review", background="#fff3cd")
        self.table.pack(fill="both", expand=True, padx=10)

        self.bar = ttk.Progressbar(self, mode="indeterminate")
        self.bar.pack(fill="x", padx=10, pady=(6, 0))
        ttk.Label(self, textvariable=self.status, padding=10).pack(fill="x")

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

    def start(self):
        """Starts a scan and suggestion run in a background thread."""
        if not self.folder.get():
            messagebox.showinfo("Choose a folder", "Choose a folder first.")
            return
        self.cancel.clear()
        self.apply_ai_settings()
        self.go.state(["disabled"])
        self.table.delete(*self.table.get_children())
        self.bar.start(12)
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
            self.say("Scanning files...")
            files = []
            scanned = scan_folder.scan(
                folder, on_progress=lambda n: self.say(f"Scanned {n} files...")
            )
            for file in scanned:
                if self.cancel.is_set():
                    return self.done("Cancelled.")
                files.append(file)
            scan_folder.save_index(folder, files)
            self.say(f"Found {len(files)} files. Asking the AI...")
            _, changes, problems = suggest.suggest(
                request, use_mock=mock, extra_names=hidden
            )
            if self.cancel.is_set():
                return self.done("Cancelled.")
            self.after(0, self.show, changes, problems, mock)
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
        """Stops the progress bar, re-enables the button and shows text.

        Args:
            text: The final status message.
        """
        self.bar.stop()
        self.go.state(["!disabled"])
        self.status.set(text)

    def show(self, changes, problems, mock):
        """Fills the table with the suggested changes.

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
        if mock:
            timing = "Sample answer, no AI call. "
        else:
            timing = f"AI response time: {suggest.LAST_AI_TIME['seconds']:.1f} s. "
        self._finish(
            f"{len(changes)} files covered, {n_review} need review, "
            f"{len(problems)} checks caught problems. "
            f"{timing}"
            f"Hidden before sending: {hidden}. "
            "Nothing was changed on disk."
        )


if __name__ == "__main__":
    App().mainloop()
