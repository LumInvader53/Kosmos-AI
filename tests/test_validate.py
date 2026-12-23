"""Tests for the safety checks on the AI's organizing answer."""

import suggest


def change(file, action="rename", to="", reason="r"):
    """Builds one change dict like the AI would return."""
    return {"file": file, "action": action, "to": to, "reason": reason}


def run(changes, scanned, **kwargs):
    """Runs validate() on a list of changes."""
    return suggest.validate({"changes": changes}, scanned, **kwargs)


def by_file(clean):
    """Indexes the clean changes by their source file."""
    return {c["file"]: c for c in clean}


def test_good_rename_is_accepted():
    """A safe rename passes unchanged."""
    clean, problems = run([change("a.pdf", to="Docs/a.pdf")], ["a.pdf"])
    assert clean == [change("a.pdf", to="Docs/a.pdf")]
    assert problems == []


def test_delete_becomes_needs_review():
    """Delete is never allowed."""
    clean, problems = run([change("a.pdf", "delete")], ["a.pdf"])
    assert clean[0]["action"] == "needs_review"
    assert clean[0]["to"] == ""
    assert any("not allowed" in p for p in problems)


def test_unknown_action_becomes_needs_review():
    """Any action outside the allowed set is sent to review."""
    clean, _ = run([change("a.pdf", "run_script")], ["a.pdf"])
    assert clean[0]["action"] == "needs_review"


def test_unknown_file_is_ignored():
    """A file that was never scanned is dropped."""
    clean, problems = run(
        [change("ghost.txt", to="g.txt"), change("a.pdf", to="b.pdf")],
        ["a.pdf"],
    )
    assert [c["file"] for c in clean] == ["a.pdf"]
    assert any("Unknown file" in p for p in problems)


def test_file_listed_twice_keeps_the_first():
    """The second entry for the same file is ignored."""
    clean, problems = run(
        [change("a.pdf", to="x.pdf"), change("a.pdf", to="y.pdf")],
        ["a.pdf"],
    )
    assert len(clean) == 1 and clean[0]["to"] == "x.pdf"
    assert any("twice" in p for p in problems)


def test_parent_folder_path_is_rejected():
    """A path using .. is sent to review."""
    clean, _ = run([change("a.pdf", to="../../etc/a.pdf")], ["a.pdf"])
    assert clean[0]["action"] == "needs_review"


def test_absolute_and_drive_paths_are_rejected():
    """Paths outside the folder are sent to review."""
    for target in ("/etc/a.pdf", "C:/Windows/a.pdf", "c:\\temp\\a.pdf"):
        clean, _ = run([change("a.pdf", to=target)], ["a.pdf"])
        assert clean[0]["action"] == "needs_review", target


def test_empty_target_is_rejected():
    """A rename with no new name is sent to review."""
    clean, _ = run([change("a.pdf", to="")], ["a.pdf"])
    assert clean[0]["action"] == "needs_review"


def test_backslashes_are_normalized():
    """Windows-style separators become forward slashes."""
    clean, _ = run([change("a.pdf", to="Docs\\a.pdf")], ["a.pdf"])
    assert clean[0]["to"] == "Docs/a.pdf"


def test_illegal_characters_are_rejected():
    """Characters Windows forbids in names are sent to review."""
    for target in ("a?.pdf", "a*.pdf", 'a".pdf', "a<b>.pdf", "a|b.pdf"):
        clean, _ = run([change("a.pdf", to=target)], ["a.pdf"])
        assert clean[0]["action"] == "needs_review", target


def test_name_over_limit_is_rejected():
    """Names longer than 120 characters are sent to review."""
    long_name = "x" * 121 + ".pdf"
    clean, _ = run([change("a.pdf", to=long_name)], ["a.pdf"])
    assert clean[0]["action"] == "needs_review"
    ok_name = "x" * 116 + ".pdf"
    clean, _ = run([change("a.pdf", to=ok_name)], ["a.pdf"])
    assert clean[0]["action"] == "rename"


def test_extension_change_is_rejected():
    """Changing .pdf to .exe is sent to review, case ignored."""
    clean, _ = run([change("a.pdf", to="a.exe")], ["a.pdf"])
    assert clean[0]["action"] == "needs_review"
    clean, _ = run([change("a.pdf", to="b.PDF")], ["a.pdf"])
    assert clean[0]["action"] == "rename"


def test_two_files_cannot_get_the_same_name():
    """The second file with the same target goes to review, case ignored."""
    clean, problems = run(
        [change("a.pdf", to="X/f.pdf"), change("b.pdf", to="x/F.pdf")],
        ["a.pdf", "b.pdf"],
    )
    result = by_file(clean)
    assert result["a.pdf"]["action"] == "rename"
    assert result["b.pdf"]["action"] == "needs_review"
    assert any("same name" in p for p in problems)


def test_cannot_overwrite_an_existing_file():
    """A target that matches another existing file is sent to review."""
    clean, _ = run(
        [change("a.pdf", to="b.pdf")], ["a.pdf", "b.pdf"],
    )
    assert by_file(clean)["a.pdf"]["action"] == "needs_review"


def test_overwrite_check_ignores_case():
    """Windows names are case-insensitive, so Report.pdf clashes."""
    clean, _ = run(
        [change("a.pdf", to="Report.pdf")], ["a.pdf", "report.pdf"],
    )
    assert by_file(clean)["a.pdf"]["action"] == "needs_review"


def test_renaming_to_itself_is_not_an_overwrite():
    """A no-op rename is not flagged as overwriting itself."""
    clean, _ = run([change("a.pdf", to="a.pdf")], ["a.pdf"])
    assert clean[0]["action"] == "rename"


def test_needs_review_clears_the_target():
    """The AI's own needs_review passes through with no target."""
    clean, _ = run(
        [change("a.pdf", "needs_review", to="junk.pdf", reason="vague")],
        ["a.pdf"],
    )
    assert clean[0] == change("a.pdf", "needs_review", "", "vague")


def test_skipped_files_are_covered_as_needs_review():
    """Every scanned file must appear in the result."""
    clean, problems = run([change("a.pdf", to="x.pdf")], ["a.pdf", "b.pdf"])
    result = by_file(clean)
    assert result["b.pdf"]["action"] == "needs_review"
    assert result["b.pdf"]["reason"] == "Not covered by the AI answer"
    assert any("skipped" in p for p in problems)


def test_every_file_appears_exactly_once():
    """Mixed good and bad answers still cover each file once."""
    scanned = ["a.pdf", "b.pdf", "c.pdf", "d.pdf"]
    clean, _ = run(
        [
            change("a.pdf", to="x/a.pdf"),
            change("a.pdf", to="x/again.pdf"),
            change("b.pdf", "delete"),
            change("ghost.pdf", to="g.pdf"),
        ],
        scanned,
    )
    assert sorted(c["file"] for c in clean) == scanned


def test_wrong_shapes_are_rejected():
    """Output that is not {"changes": [...]} produces nothing."""
    for bad in (None, [], "text", {"changes": "no"}, {"other": []}):
        clean, problems = suggest.validate(bad, ["a.pdf"])
        assert clean == [] and problems


def test_clash_across_batches_is_caught():
    """A shared target set catches the same name in two batches."""
    targets = set()
    first, _ = suggest.validate(
        {"changes": [change("a.pdf", to="Docs/f.pdf")]}, ["a.pdf"],
        all_paths=["a.pdf", "b.pdf"], seen_targets=targets,
    )
    second, _ = suggest.validate(
        {"changes": [change("b.pdf", to="docs/F.pdf")]}, ["b.pdf"],
        all_paths=["a.pdf", "b.pdf"], seen_targets=targets,
    )
    assert first[0]["action"] == "rename"
    assert second[0]["action"] == "needs_review"


def test_overwrite_of_a_file_in_another_batch_is_caught():
    """Existing files from other batches count for the overwrite check."""
    clean, _ = suggest.validate(
        {"changes": [change("a.pdf", to="b.pdf")]}, ["a.pdf"],
        all_paths=["a.pdf", "b.pdf"],
    )
    assert clean[0]["action"] == "needs_review"
