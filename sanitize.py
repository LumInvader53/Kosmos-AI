"""Hides sensitive parts of file names before they go to an AI service.

It masks three kinds of text and can restore them afterwards:
    1. Emails                        -> EMAIL_1, EMAIL_2, ...
    2. Names (typed or from a file)  -> PERSON_1, PERSON_2, ...
    3. Long digit strings (6+)       -> NUM_1, NUM_2, ...

This is a safety net, not a guarantee. It misses nicknames, misspellings and
anything not in the names list. Always check the payload preview
(python suggest.py "..." --show-payload) before sending real names.
"""

import re
from pathlib import Path

EMAIL = r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"
LONG_NUM = r"\d{6,}"
MAX_EXT_LEN = 8


class Sanitizer:
    """Swaps sensitive text for placeholders and swaps it back later.

    Attributes:
        names: The names that will be masked, longest first.
        counts: How many placeholders of each kind have been created.
    """

    def __init__(self, names_file="sensitive_names.txt", extra_names=None):
        """Creates a sanitizer.

        Args:
            names_file: Text file with one name per line. Lines starting
                with # are ignored. A missing file is fine.
            extra_names: Names typed by the user, as a list of strings.
                They are added to the names from the file.
        """
        self._to_token = {}  # (kind, original text) -> placeholder
        self._to_original = {}  # placeholder -> original text
        self.counts = {"EMAIL": 0, "PERSON": 0, "NUM": 0}
        typed = [n.strip() for n in (extra_names or []) if n and n.strip()]
        all_names = set(self._load_names(names_file)) | set(typed)
        # Longest first, so "Juan Dela Cruz" is matched before "Juan".
        self.names = sorted(all_names, key=len, reverse=True)
        self._pattern = self._build_pattern()

    def _build_pattern(self):
        """Builds one pattern that finds names, emails and long numbers.

        Everything is found in a single pass, and names come first. That way
        an email can never swallow part of a name that sits next to it.

        Returns:
            The compiled pattern. Its group names are PERSON, EMAIL and NUM.
        """
        parts = []
        if self.names:
            names = "|".join(re.escape(n) for n in self.names)
            parts.append(f"(?P<PERSON>(?i:{names}))")
        parts.append(f"(?P<EMAIL>{EMAIL})")
        parts.append(f"(?P<NUM>{LONG_NUM})")
        return re.compile("|".join(parts))

    @staticmethod
    def _load_names(path):
        """Reads names from a text file.

        Args:
            path: Path of the names file.

        Returns:
            A list of names, or an empty list if the file does not exist.
        """
        file = Path(path)
        if not file.exists():
            return []
        lines = file.read_text(encoding="utf-8").splitlines()
        names = [line.strip() for line in lines]
        return [n for n in names if n and not n.startswith("#")]

    def _placeholder(self, kind, original):
        """Returns the placeholder for a piece of text, creating it once.

        Args:
            kind: EMAIL, PERSON or NUM.
            original: The text being hidden.

        Returns:
            A placeholder such as PERSON_1. The same text always gets the
            same placeholder.
        """
        key = (kind, original)
        if key not in self._to_token:
            self.counts[kind] += 1
            token = f"{kind}_{self.counts[kind]}"
            self._to_token[key] = token
            self._to_original[token] = original
        return self._to_token[key]

    def mask(self, text):
        """Replaces sensitive parts of text with placeholders.

        Args:
            text: A user request or any other string.

        Returns:
            The text with emails, listed names and long numbers replaced.
        """
        return self._pattern.sub(
            lambda m: self._placeholder(m.lastgroup, m[0]), text
        )

    def mask_path(self, path):
        """Masks a file path but leaves its extension readable.

        The AI needs the extension (.pdf, .docx) to judge a file, and an
        email at the end of a name would otherwise swallow it.

        Args:
            path: A relative file path.

        Returns:
            The path with sensitive parts replaced and the extension kept.
        """
        stem, dot, ext = path.rpartition(".")
        if dot and ext.isalnum() and len(ext) <= MAX_EXT_LEN:
            return self.mask(stem) + dot + ext
        return self.mask(path)

    def restore(self, text):
        """Puts the original text back in place of the placeholders.

        Args:
            text: Text that may contain placeholders from mask().

        Returns:
            The text with the original values restored.
        """
        # Longest placeholder first, so PERSON_10 is not broken by PERSON_1.
        for token in sorted(self._to_original, key=len, reverse=True):
            text = text.replace(token, self._to_original[token])
        return text

    def report(self):
        """Summarizes what was masked.

        Returns:
            A dict such as {"PERSON": 2}, leaving out kinds with zero.
        """
        return {k: v for k, v in self.counts.items() if v}


def split_names(text):
    """Turns typed text into a clean list of names.

    Args:
        text: Names separated by commas, semicolons or new lines.

    Returns:
        A list of non-empty, trimmed names.
    """
    return [n.strip() for n in re.split(r"[,;\n]", text or "") if n.strip()]