"""Tests for hiding and restoring sensitive text."""

from sanitize import Sanitizer, split_names


def make(names=None, tmp_path=None, file_text=None):
    """Builds a Sanitizer, optionally with a names file."""
    path = "no_such_file.txt"
    if file_text is not None:
        file = tmp_path / "names.txt"
        file.write_text(file_text, encoding="utf-8")
        path = str(file)
    return Sanitizer(names_file=path, extra_names=names)


def test_masks_typed_names_ignoring_case():
    """Typed names are hidden whatever the capitalization."""
    s = make(["Juan Dela Cruz"])
    assert s.mask("JUAN DELA CRUZ_Contract.pdf") == "PERSON_1_Contract.pdf"
    # A different spelling gets its own placeholder, so restore() keeps it.
    assert s.mask("juan dela cruz resume.docx") == "PERSON_2 resume.docx"


def test_longest_name_wins():
    """Juan Dela Cruz is one name, not Juan plus leftovers."""
    s = make(["Juan", "Juan Dela Cruz"])
    assert s.mask("Juan Dela Cruz.pdf") == "PERSON_1.pdf"


def test_same_text_gets_same_placeholder():
    """Repeated text reuses one placeholder."""
    s = make(["Maria"])
    out = s.mask("Maria a.pdf") + "|" + s.mask("Maria b.pdf")
    assert out == "PERSON_1 a.pdf|PERSON_1 b.pdf"


def test_masks_emails():
    """Emails are hidden before names are looked at."""
    s = make()
    assert s.mask("maria@acme.com offer.docx") == "EMAIL_1 offer.docx"


def test_masks_long_numbers_only():
    """Six or more digits are hidden; short numbers stay."""
    s = make()
    assert s.mask("invoice_123456789.pdf") == "invoice_NUM_1.pdf"
    assert s.mask("L38-vocab_12345.pdf") == "L38-vocab_12345.pdf"


def test_restore_round_trip():
    """Masking then restoring returns the original text."""
    s = make(["Juan Dela Cruz"])
    original = "Juan Dela Cruz_inv_123456789_juan@x.com.pdf"
    masked = s.mask_path(original)
    assert "Juan" not in masked and "123456789" not in masked
    assert "@" not in masked
    assert s.restore(masked) == original


def test_restore_handles_ten_or_more_placeholders():
    """PERSON_10 is not damaged by restoring PERSON_1."""
    names = [f"Name{i:02d}" for i in range(1, 12)]
    s = make(names)
    masked = " ".join(s.mask(n) for n in names)
    assert "PERSON_10" in masked
    assert s.restore(masked) == " ".join(names)


def test_restore_keeps_case_found_in_the_file_name():
    """The original spelling, not the typed one, comes back."""
    s = make(["juan"])
    assert s.restore(s.mask("JUAN resume.docx")) == "JUAN resume.docx"


def test_names_with_special_characters_are_safe():
    """Regex characters in a name are treated as plain text."""
    s = make(["A.B. (Jr)", "C++"])
    assert s.mask("A.B. (Jr) file C++ notes") == "PERSON_1 file PERSON_2 notes"
    assert s.mask("AxBx (Jr)") == "AxBx (Jr)"


def test_names_file_is_loaded_and_comments_ignored(tmp_path):
    """Names come from the file, skipping blank and # lines."""
    s = make(tmp_path=tmp_path, file_text="# comment\n\nMaria Santos\n")
    assert s.mask("Maria Santos.pdf") == "PERSON_1.pdf"
    assert s.names == ["Maria Santos"]


def test_file_and_typed_names_are_merged(tmp_path):
    """Both sources of names are hidden."""
    s = make(["Juan"], tmp_path, "Maria\n")
    assert s.mask("Juan Maria.pdf") == "PERSON_1 PERSON_2.pdf"


def test_missing_file_and_no_names_is_fine():
    """With nothing to hide, text passes through unchanged."""
    s = make()
    assert s.mask("report.pdf") == "report.pdf"
    assert s.report() == {}


def test_report_counts_only_what_was_hidden():
    """The report lists kinds that were actually masked."""
    s = make(["Juan"])
    s.mask("Juan 123456.pdf a@b.co")
    assert s.report() == {"EMAIL": 1, "PERSON": 1, "NUM": 1}


def test_blank_typed_names_are_ignored():
    """Empty or spaces-only names do not mask everything."""
    s = make(["", "   ", None])
    assert s.mask("report.pdf") == "report.pdf"


def test_split_names():
    """Typed text splits on commas, semicolons and new lines."""
    assert split_names("A, B;C\n D ,, ") == ["A", "B", "C", "D"]
    assert split_names("") == [] and split_names(None) == []


def test_email_next_to_a_name_does_not_leave_part_of_the_name():
    """Regression: an email used to swallow half of a neighboring name."""
    s = make(["Juan Dela Cruz"])
    masked = s.mask_path("Juan Dela Cruz_inv_123456789_juan@x.com.pdf")
    for secret in ("Juan", "Dela", "Cruz", "123456789", "@"):
        assert secret not in masked, masked
    assert masked.endswith(".pdf")


def test_mask_path_keeps_the_extension_readable():
    """The AI can still see the file type after masking."""
    assert make().mask_path("maria@acme.com_offer.pdf").endswith(".pdf")
    assert make().mask_path("maria@acme.com.pdf") == "EMAIL_1.pdf"
    assert make().mask_path("B39/inv_123456789.xlsx") == (
        "B39/inv_NUM_1.xlsx"
    )


def test_mask_path_without_an_extension():
    """Names with no extension are masked as a whole."""
    s = make(["Juan"])
    assert s.mask_path("Juan notes") == "PERSON_1 notes"
    assert s.mask_path("folder.v2/Juan") == "folder.v2/PERSON_1"


def test_mask_path_round_trip_with_many_kinds():
    """Mixed sensitive text always restores exactly."""
    s = make(["Juan Dela Cruz", "Acme"])
    for path in (
        "Acme/Juan Dela Cruz_987654321.pdf",
        "a.b@acme.com notes.docx",
        "日本語_Juan Dela Cruz.docx",
    ):
        assert s.restore(s.mask_path(path)) == path
