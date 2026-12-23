# AI File Organizer

Your filing rules, applied by AI. It suggests how to sort and rename files in
a messy folder, and finds files from a plain description. It works from **file
names only**. Every suggestion is checked by code first, and **nothing changes
until a person approves it**. By default, approved files are *copied* into a
new folder, so the originals are never touched.

> Status: Sprint 1 (core) plus the first part of Sprint 2. Scanning, AI
> suggestions, validation, name hiding, find-a-file, the review window, and
> applying approved changes (copy or move, with a log and undo) work. The
> missing-file check and team rule packs are planned.

## What it does

| Feature | Where | Status |
|---|---|---|
| Scan a folder and index its files | `scan_folder.py` | Done |
| Suggest folders and clearer names | `suggest.py` | Done |
| Check every AI answer before showing it | `suggest.py` | Done |
| Hide sensitive names before sending | `sanitize.py` | Done |
| Find a file by describing it | `find.py` | Done |
| Apply approved changes (copy or move), log, undo | `apply.py` | Done |
| Window: review table, tick boxes, edit names, Apply | `app.py` | Done |
| Remember folder, provider, model and mode | `settings.py` | Done |
| Missing-file check, rule packs | planned | Sprint 3 |

## Quick start

1. Install Python 3 (tkinter comes with the Windows installer). No `pip
   install` is needed to run the app: it uses only the standard library.
2. Keep all the `.py` files in one folder.
3. **Windows:** double-click `run_app.bat`. Anywhere else: `python app.py`.
4. The window starts in **sample mode** (no AI, made-up answers). Choose the
   `samples` folder, press **Scan and suggest**, tick what you want and press
   **Copy N selected files**. Look in the new `samples_organized_...` folder.
5. To use a real AI, open **Settings**, pick a service, paste your key and press
   **Test connection**. Using made-up files only until your company approves a
   service. The key lives in memory only and is never saved.
6. The same things work from the command line:
   ```
   python scan_folder.py samples
   python suggest.py "organize these files" --mock
   python find.py "batch schedule" --mock
   python app.py
   ```
7. Or set the AI in PowerShell before starting:
   ```
   $env:GEMINI_API_KEY = "your-key"
   $env:AI_MODEL = "exact-model-name-from-ai-studio"
   ```
   For Claude instead: `$env:AI_PROVIDER = "claude"` and
   `$env:ANTHROPIC_API_KEY = "your-key"`. In the window you can type the
   provider, model and key instead. The key is kept in memory only.

Never put a key in a file or in Git.

## How it works

```
Choose folder -> scan_folder.py reads names -> file_index.db
        |
        v
sanitize.py hides typed names, emails and long numbers
        |
        v
suggest.py / find.py send ONLY names (and dates for find) to the AI
        |
        v
AI returns JSON data -> code validates it -> names are restored locally
        |
        v
app.py shows a review table. You tick, edit, and press Apply.
        |
        v
apply.py re-checks each change, then COPIES (default) or MOVES,
writes a log, and never overwrites or deletes anything.
```

The AI only returns data. The app never runs anything the AI writes, and there
is no delete action.

## Files and what is inside

### `scan_folder.py` - reads the folder

Read-only. Walks a folder, skips hidden and system files, and saves an index.

- `SKIP_DIRS`, `SKIP_FILES`: folders and files that are ignored.
- `MAX_FILES` (5000): safety limit for the first version.
- `pick_folder()`: opens a folder picker window.
- `scan(root_folder, on_progress)`: yields one dict per file (relative path,
  name, extension, size, modified date). Paths always use `/`.
- `save_index(root_folder, files, db_path)`: saves the result to
  `file_index.db`. The index holds one folder only; a new scan replaces it.
- `as_text(files)`: the compact list of paths sent to the AI.
- `main()`: command-line use, `python scan_folder.py [folder]`.

### `sanitize.py` - hides sensitive text

Replaces sensitive parts of names with placeholders before anything is sent,
then puts the real text back locally.

- `Sanitizer`: the class that does the work.
  - `mask(text)`: replaces emails (`EMAIL_1`), listed or typed names
    (`PERSON_1`) and numbers of 6+ digits (`NUM_1`).
  - `mask_path(path)`: like `mask()` for file paths, but keeps the extension
    (.pdf, .docx) readable so the AI can still judge the file type.
  - `restore(text)`: puts the original text back.
  - `report()`: counts what was hidden, e.g. `{"PERSON": 2}`.
- `split_names(text)`: turns typed names (commas, semicolons, new lines) into
  a list.
- Names also load from `sensitive_names.txt` (one per line, `#` for comments).
  Copy `sensitive_names.example.txt` to start.

Names, emails and numbers are found in one pass, with names first, so an email
can never swallow part of a name next to it. Masking is a safety net, not a
guarantee. It misses nicknames and misspellings, and a partial name (typing
"Juan Dela Cruz" does not hide "Juan" on its own, so type both). Check the
payload preview before sending real names.

### `suggest.py` - the organizer brain

Turns the index into validated suggestions. Needs `file_index.db`.

- `SYSTEM_PROMPT`: the fixed safety rules for the AI (file names are data,
  no delete, keep extensions, list every file once, return only JSON).
- `load_files()`: reads paths from the index.
- `build_user_message()`: the request plus the file list, marked as data.
- `mock_ai()`: a built-in sample answer so you can test without a key.
- `call_ai()`: the only function that talks to the internet. Supports
  `gemini` and `claude`, chosen by `AI_PROVIDER`.
- `_post_json()`: sends the request and retries when the service is busy.
- `timed_call()`: wraps `call_ai()` and records the waiting time in
  `LAST_AI_TIME`.
- `parse_json()`: reads the AI reply, even inside a markdown code fence.
- `validate()` and `_check_target()`: the safety checks (see below).
- `prepare()`: loads the index and hides sensitive text.
- `suggest()`: the full flow in batches of 100 files, with one retry on bad
  JSON. Returns `(root, changes, problems)`.
- `main()`: command-line use.

```
python suggest.py "your request" [--mock] [--show-payload] [--names "A, B"]
```

### `find.py` - find a file by description

Read-only. Narrows the index to likely candidates, asks the AI to pick the
best matches, and checks the answer.

- `load_index()`: reads paths, extensions and dates.
- `query_words()`, `score_row()`, `pick_candidates()`: code picks up to 300
  candidates by keywords, file-type words ("pdf", "excel") and recent dates.
  Folders with 300 files or fewer send everything.
- `build_message()`: today's date, the request and the candidate list
  (path and modified date only).
- `mock_find()`: simple keyword answer for testing without a key.
- `validate_matches()`: keeps only real candidate files, removes duplicates,
  caps results at 5.
- `find()`: the full flow. Returns `(root, matches, problems, info)`.
- `resolve_inside()`: makes sure a file to open is inside the chosen folder.
- `main()`: command-line use.

```
python find.py "the contract for the new hire" [--mock] [--show-payload]
```

### `app.py` - the window

A Tkinter window. A banner always says whether sample mode or a real AI is in
use. The folder and the names to hide are at the top; provider, model, key,
"Test connection" and the sample-mode checkbox are in **Settings**. Two tabs:

- **Sort my files**: pick a preset or type a request, press "Scan and
  suggest". The table has a tick box, the action, the current and suggested
  names, the reason and a result. Click a box (or press the space bar) to
  tick it. Double-click a suggested name to edit it; your edit goes through the
  same safety checks. Choose *copy* (default) or *move*, then press the Apply
  button and confirm. Each row then shows what happened. "Open result folder"
  shows the new folder, and "Undo last move" puts moved files back.
- **Find a file**: describe a file, press "Find", double-click a result to
  open it, or use "Show in folder".

Long work runs in a background thread so the window stays responsive. There is
a Cancel button, a progress bar and a status line showing counts, AI response
time and what was hidden. Key parts: `App`, `PROVIDERS`, `work()`, `show()`,
`apply_selected()`, `apply_work()`, `undo_last()`, `find_work()`,
`show_matches()`.

### `apply.py` - does the sorting

`apply_changes(root, changes, mode)` applies only approved `rename` and `move`
items. Before each item it checks again that the source exists, is not a
shortcut (symlink), and that the destination is inside the folder and free.

- **copy** (default): writes to a new folder `<folder>_organized_<date_time>`
  next to the scanned one. Originals are never touched. Dates are kept.
- **move**: renames or moves inside the scanned folder.
- It never overwrites, never deletes, and keeps going if one file fails.
- A JSON log is written to `.organizer_logs/` (inside the new folder for copy,
  inside the scanned folder for move).
- `undo(log)` works for **move** logs only. It puts a file back only if it is
  unchanged and its old place is free, and removes only the empty folders the
  run made. Copy runs need no undo: delete the new folder yourself.

### `settings.py` - remembers harmless choices

Saves provider, model, folder and mode to `settings.json`. It never saves the
API key or the hidden names.

### Other files and folders

| Name | What it is | In Git? |
|---|---|---|
| `samples/` | Made-up empty files for testing. Never put real files here. | Yes |
| `sensitive_names.example.txt` | Example of the names list. | Yes |
| `sensitive_names.txt` | Your own list of names to hide. | **No** |
| `run_app.bat` | Double-click launcher for Windows. | Yes |
| `settings.json` | Saved folder, provider, model, mode. No secrets. | **No** |
| `.organizer_logs/` | Change logs written when you apply. | **No** |
| `*_organized_*/` | Folders made by copy mode. | **No** |
| `file_index.db` | The index made by a scan. Rebuilt each time. | **No** |
| `tests/`, `pytest.ini`, `requirements-dev.txt` | The automated tests. | Yes |
| `.env`, `.venv/`, `__pycache__/`, `.pytest_cache/`, `.coverage`, `htmlcov/` | Secrets and local files. | **No** |

Add the "No" items to `.gitignore`.

## Safety checks

After the AI answers, code checks the answer (`validate()` in `suggest.py`).
Anything unsafe becomes `needs_review`, so a person decides.

- The file must be one that was scanned, and listed only once.
- Only `rename`, `move` and `needs_review` are allowed. `delete` is not.
- The new path stays inside the folder: no `..`, no `/` start, no drive letter.
- No illegal Windows characters, and a name of 120 characters or fewer.
- The extension cannot change.
- Two files cannot get the same name, even across batches.
- A new name cannot overwrite an existing file.
- Every scanned file must be covered; skipped files go to `needs_review`.

The finder checks that every result is a real candidate and that an opened
file is inside the chosen folder.

When you apply, `apply.py` checks again, because the folder may have changed
since the scan: the source must still exist, nothing is overwritten, and
shortcuts are skipped. A name you edit by hand is checked by the same rules.

These checks protect against unsafe actions. They do not judge whether a
suggestion is a good one, which is why the review and approval matter.

## Privacy

- Only file names are sent, never contents. The finder also sends modified
  dates.
- Sensitive names you type are replaced before sending and restored after.
- Use **made-up files only** until your company approves an AI service and tier.
  Free tiers may use your data to improve the provider's products.
- Prompts and answers are not saved to disk.

## Known limits

- Undo exists for moves only. Copies are undone by deleting the new folder.
- Undo covers the last move of this session (the log file is also kept on disk).
- The window was exercised on a virtual screen and on Windows by the team, but
  not yet on every machine.
- The real AI call has been tested with the mocked tests; check it once with
  your own key and made-up files ("Test connection").
- The finder sends up to 300 candidates. In bigger folders, a file whose name
  shares no word with your description may not be considered.
- Name hiding only catches names it was given.
- Names only: the AI cannot tell what is inside a file.
- The default model names in `app.py` should be checked against your AI
  account if a call is refused.

## Roadmap

- **Sprint 2 (done in part):** tick boxes, edit a suggestion, copy to a new
  folder, change log, undo for moves, re-check before each change. Still to do:
  a log picker for older runs and a speed test on 200 and 2,000 files.
- **Sprint 3:** missing-file check against a required-files list; duplicate and
  version flags; reusable team rule packs (for example HR).
- **Sprint 4:** testing with real users, measured time saved (manual versus
  app on the same folder), comparison with other tools, demo.

### Ideas from mentors (future, not built)

- **Recently added files in Google Drive.** List what was added or changed in
  the last days, then sort or find on that list. Needs a Google Drive
  connection or API with sign-in (OAuth) and the company's approval. File
  names and dates are enough, so the privacy rules stay the same.
- **Find photos by day or by what is in them** (for example from a phone).
  By day is simple: read the date the photo was taken (EXIF). By content needs
  a vision AI, which means sending the *picture* to a service. That is a
  bigger privacy decision and must wait for company approval.

## Tests

The tests need no AI key and no internet. They feed the code made-up AI answers
(including unsafe ones) and check what happens.

```
pip install -r requirements-dev.txt
pytest
pytest --cov=. --cov-report=term-missing
```

| File | What it checks |
|---|---|
| `tests/test_validate.py` | Every safety rule in `validate()`: delete, `..` paths, drive letters, illegal characters, long names, changed extensions, duplicate targets, overwrites, skipped files, clashes between batches. |
| `tests/test_sanitize.py` | Hiding and restoring names, emails and numbers, including edge cases and past bugs. |
| `tests/test_suggest.py` | The AI call for each provider (mocked), JSON parsing and retry, network retry logic, the full flow with fake AI answers, and the command line. |
| `tests/test_find.py` | Candidate picking, answer checking, opening files safely, the full flow and the command line. |
| `tests/test_scan.py` | Scanning, skipped files, the file limit and saving the index. |
| `tests/test_apply.py` | Copy and move, never overwriting, escapes, failures that do not stop the run, symlinks, the log, and undo (including tampered logs). |
| `tests/test_settings.py` | Saving and loading choices, and that the key is never saved. |

`app.py` (the window) is not covered by automated tests. Check it by hand.

## Code style

Python 3, PEP 8 names, Google-style docstrings, lines of 80 characters or less.
Check with:

```
pip install ruff
ruff check --line-length 80 --select E,W,F,N,D,I --config "lint.pydocstyle.convention='google'" .
```