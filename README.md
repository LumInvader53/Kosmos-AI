# AI File Organizer
 
An AI helper that suggests how to sort and rename files in a messy folder, and
finds files from a plain description. It works from **file names only**, and it
**never changes anything on disk** in the current version. Every suggestion is
checked by code first, and a person approves what happens.
 
> Status: Sprint 1 (core). Scanning, AI suggestions, validation, name hiding,
> find-a-file and the preview window work. Applying changes, undo, the
> missing-file check and team rule packs are planned for later sprints.
 
## What it does
 
| Feature | Where | Status |
|---|---|---|
| Scan a folder and index its files | `scan_folder.py` | Done |
| Suggest folders and clearer names | `suggest.py` | Done (preview only) |
| Check every AI answer before showing it | `suggest.py` | Done |
| Hide sensitive names before sending | `sanitize.py` | Done |
| Find a file by describing it | `find.py` | Done |
| Window with Organize and Find tabs | `app.py` | Done, needs testing on a screen |
| Apply, undo and change log | planned | Sprint 2 |
| Missing-file check, rule packs | planned | Sprint 3 |
 
## Quick start
 
1. Install Python 3 (tkinter comes with the Windows installer). No `pip
   install` is needed: the project uses only the standard library.
2. Put all the `.py` files in one folder.
3. Try it without an AI key first:
   ```
   python scan_folder.py samples
   python suggest.py "organize these files" --mock
   python find.py "batch schedule" --mock
   python app.py
   ```
4. To use a real AI, set your settings (made-up files only until your company
   approves a service). In PowerShell:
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
app.py shows a preview table. Nothing on disk is changed.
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
 
A Tkinter window. Shared at the top: folder, names to hide, AI provider,
model, API key, and a "use sample answer" checkbox. Two tabs below:
 
- **Organize**: type a request, press "Scan and suggest", read the preview
  table. Rows that need review are highlighted yellow.
- **Find a file**: describe a file, press "Find", double-click a result to
  open it.
 
Long work runs in a background thread so the window stays responsive. There is
a Cancel button, a progress bar and a status line showing counts, AI response
time and what was hidden. Key parts: `App`, `PROVIDERS`, `_scan()`, `work()`,
`find_work()`, `show()`, `show_matches()`, `open_file()`.
 
### Other files and folders
 
| Name | What it is | In Git? |
|---|---|---|
| `samples/` | Made-up empty files for testing. Never put real files here. | Yes |
| `sensitive_names.example.txt` | Example of the names list. | Yes |
| `sensitive_names.txt` | Your own list of names to hide. | **No** |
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
 
These checks protect against unsafe actions. They do not judge whether a
suggestion is a good one, which is why the preview and approval matter.
 
## Privacy
 
- Only file names are sent, never contents. The finder also sends modified
  dates.
- Sensitive names you type are replaced before sending and restored after.
- Use **made-up files only** until your company approves an AI service and tier.
  Free tiers may use your data to improve the provider's products.
- Prompts and answers are not saved to disk.
 
## Known limits
 
- No apply step yet, so nothing is moved or renamed.
- Window not yet tested on every machine.
- The finder sends up to 300 candidates. In bigger folders, a file whose name
  shares no word with your description may not be considered.
- Name hiding only catches names it was given.
- Names only: the AI cannot tell what is inside a file.
- The default Gemini model name in `app.py` should be checked against Google
  AI Studio.
 
## Roadmap
 
- **Sprint 2:** Allow, Allow All and skip buttons; edit a suggestion; copy to a
  new folder instead of moving; change log and undo; re-check each change right
  before it is applied; automated tests for the validators.
- **Sprint 3:** missing-file check against a required-files list; duplicate and
  version flags; reusable team rule packs (for example HR).
- **Sprint 4:** testing with real users, measured time saved, comparison with
  other tools, demo.
 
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
 
`app.py` (the window) is not covered by automated tests. Check it by hand.
 
## Code style
 
Python 3, PEP 8 names, Google-style docstrings, lines of 80 characters or less.
Check with:
 
```
pip install ruff
ruff check --line-length 80 --select E,W,F,N,D,I --config "lint.pydocstyle.convention='google'" .
```
 