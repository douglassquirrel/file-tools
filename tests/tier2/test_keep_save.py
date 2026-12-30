"""Tier 2: keep-save run as a user runs it (PLAN.md, keep-save, 1-10)."""

import errno
import json
import os
import stat

import pytest

from filetools import keep_save
from tests.tier2.conftest import make_docx, sha, snapshot

CMD = "keep-save"


@pytest.fixture
def book(tmp_path):
    """A save, a copies folder holding ms240 and ms241 (both different from it), and a snapshot
    of everything, so each test can check nothing it was given was changed (L1)."""
    save = make_docx(tmp_path / "Book.docx")
    copies = tmp_path / "compare"
    copies.mkdir()
    make_docx(copies / "ms240.docx", revision="10")
    make_docx(copies / "ms241.docx", revision="11")
    (copies / "notes.txt").write_text("not a copy\n", encoding="utf-8")
    before = snapshot(tmp_path)

    class Book:
        pass
    b = Book()
    b.save, b.copies, b.before, b.root = save, copies, before, tmp_path
    b.unchanged = lambda: snapshot(tmp_path) == before
    b.added = lambda: sorted(set(snapshot(tmp_path)) - set(before))
    return b


# --- bad arguments: exit 2 ------------------------------------------------------------------------

@pytest.mark.parametrize("args, words", [
    ((), "required: verb"),
    (("status", "Book.docx"), "required: --copies"),
    (("status", "--copies", "compare"), "required: FILE"),
    (("status", "Book.docx", "--copies", "nowhere"), "the copies folder nowhere is not a folder"),
    (("status", "Book.docx", "--copies", "Book.docx"),
     "the copies folder Book.docx is not a folder"),
    (("status", "Book.docx", "--copies", "compare", "--prefix", ""),
     "--prefix must not be empty"),
    (("status", "Book.docx", "--copies", "compare", "--prefix", "a/b"),
     "--prefix must not contain /"),
    (("status", "Book.docx", "--copies", "compare", "--start", "-1"),
     "--start must be 0 or more"),
    (("status", "Book.docx", "--copies", "compare", "--start", "x"), "invalid int value"),
    (("status", "Book.docx", "--copies", "compare", "--wait", "-3"),
     "--wait must be 0 or more seconds"),
    (("status", "Book.docx", "--copies", "compare", "--tz", "Mars/Olympus"),
     "--tz Mars/Olympus is not a time zone"),
    (("keep", "Book.docx", "--copies", "compare", "--check-sha", "xyz"),
     "--check-sha must be 1 to 64 hexadecimal characters"),
    (("keep", "Book.docx", "--copies", "compare", "--check-sha", "a" * 65),
     "--check-sha must be 1 to 64 hexadecimal characters"),
    (("keep", "Book.docx", "--copies", "compare", "--wait", "5"), "unrecognized arguments"),
    (("status", "Book.docx", "--copies", "compare", "--check-sha", "ab"),
     "unrecognized arguments"),
    (("tidy", "Book.docx"), "invalid choice: 'tidy'"),
])
def test_bad_arguments_exit_2_with_a_plain_message(run, book, args, words):
    result = run(CMD, *args, cwd=book.root)
    assert (result.code, result.out) == (2, "")
    assert words in result.err
    assert "Traceback" not in result.err
    assert book.unchanged()


def test_help_names_both_verbs(script):
    result = script(CMD, "--help")
    assert result.code == 0
    assert "status" in result.out and "keep" in result.out
    assert "Exit codes: 0 done, 1 refused or not arrived, 2 bad arguments." in result.out


@pytest.mark.parametrize("verb, flags", [
    ("status", ["--copies", "--prefix", "--start", "--wait", "--tz", "--json"]),
    ("keep", ["--copies", "--prefix", "--start", "--check-sha", "--tz", "--json"]),
])
def test_help_for_each_verb_names_its_flags(run, verb, flags):
    result = run(CMD, verb, "--help")
    assert result.code == 0
    for flag in flags:
        assert flag in result.out


# --- status ---------------------------------------------------------------------------------------

def test_status_reports_the_facts_and_writes_nothing(run, book):
    result = run(CMD, "status", "Book.docx", "--copies", "compare", cwd=book.root)
    assert (result.code, result.err) == (0, "")
    lines = result.out.splitlines()
    assert lines[0] == "file:        Book.docx"
    assert f"sha256:      {sha(book.save)}" in lines
    assert "revision:    12" in lines
    assert "saved:       2026-10-06 18:00 Europe/London, by Ada Example" in lines
    assert "last copy:   compare/ms241.docx (differs)" in lines
    assert lines[-1] == "next copy:   compare/ms242.docx"
    assert book.unchanged()


def test_status_says_when_the_save_is_already_kept(run, book):
    (book.root / "Same.docx").write_bytes((book.copies / "ms241.docx").read_bytes())
    result = run(CMD, "status", "Same.docx", "--copies", "compare", cwd=book.root)
    assert result.code == 0
    assert "last copy:   compare/ms241.docx (identical: this file is already kept)" in result.out


@pytest.mark.parametrize("make, reason", [
    (lambda p: None, "it does not exist"),
    (lambda p: p.write_bytes(b""), "it is empty (0 bytes)"),
    (lambda p: p.write_bytes(b"PK\x03\x04half a zip"),
     "it does not open as a zip (an Office file is a zip): not complete yet?"),
])
def test_status_fails_with_exit_1_when_the_file_has_not_arrived(run, book, make, reason):
    make(book.root / "New.docx")
    before = snapshot(book.root)
    result = run(CMD, "status", "New.docx", "--copies", "compare", cwd=book.root)
    assert (result.code, result.out) == (1, "")
    end = "" if reason.endswith("?") else "."
    assert result.err == f"keep-save: New.docx has not arrived: {reason}{end}\n"
    assert snapshot(book.root) == before


def test_status_json(run, book):
    result = run(CMD, "status", "Book.docx", "--copies", "compare", "--json", cwd=book.root)
    data = json.loads(result.out)
    assert result.code == 0
    assert (data["sha256"], data["revision"], data["modified"], data["next_copy"], data["zone"]) \
        == (sha(book.save), "12", "2026-10-06T18:00:00+01:00", "compare/ms242.docx",
            "Europe/London")
    assert "kept" not in data


def test_status_in_another_zone(run, book):
    result = run(CMD, "status", "Book.docx", "--copies", "compare", "--tz", "UTC",
                 cwd=book.root)
    assert "saved:       2026-10-06 17:00 UTC, by Ada Example" in result.out


def test_status_on_a_pptx_and_a_text_file(run, book):
    make_docx(book.root / "Deck.pptx")
    (book.root / "list.txt").write_text("one\n", encoding="utf-8")
    deck = run(CMD, "status", "Deck.pptx", "--copies", "compare", cwd=book.root)
    text = run(CMD, "status", "list.txt", "--copies", "compare", "--prefix", "v", cwd=book.root)
    assert deck.code == text.code == 0
    assert "next copy:   compare/ms1.pptx" in deck.out
    assert "revision:    12" in deck.out
    assert "next copy:   compare/v1.txt" in text.out
    assert "revision" not in text.out and "saved:" not in text.out


class Clock:
    """A fake clock: sleeping moves it on, and ON_SLEEP runs at each pause."""
    def __init__(self, on_sleep=lambda n: None):
        self.now, self.slept, self.on_sleep = 1000.0, [], on_sleep

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds
        self.on_sleep(len(self.slept))


def test_wait_looks_again_every_two_seconds_until_the_file_arrives(call, book):
    late = book.root / "Late.docx"
    clock = Clock(on_sleep=lambda n: n == 3 and make_docx(late))
    result = call(keep_save.main, ["status", late, "--copies", book.copies, "--wait", 30],
                  clock=clock.clock, sleep=clock.sleep)
    assert result.code == 0
    assert clock.slept == [2, 2, 2]
    assert f"file:        {late}" in result.out


def test_wait_gives_up_when_the_time_runs_out(call, book):
    clock = Clock()
    result = call(keep_save.main, ["status", book.root / "Never.docx", "--copies", book.copies,
                                   "--wait", 5], clock=clock.clock, sleep=clock.sleep)
    assert (result.code, result.out) == (1, "")
    assert clock.slept == [2, 2, 1]
    assert result.err == (f"keep-save: {book.root / 'Never.docx'} has not arrived after waiting "
                          "5 seconds: it does not exist.\n")


def test_without_wait_there_is_no_pause(call, book):
    clock = Clock()
    result = call(keep_save.main, ["status", book.root / "Never.docx", "--copies", book.copies],
                  clock=clock.clock, sleep=clock.sleep)
    assert result.code == 1 and clock.slept == []


# --- keep -----------------------------------------------------------------------------------------

def test_keep_copies_the_save_as_the_next_number_and_prints_the_diary_line(run, book):
    result = run(CMD, "keep", "Book.docx", "--copies", "compare", cwd=book.root)
    assert (result.code, result.err) == (0, "")
    kept = book.copies / "ms242.docx"
    assert kept.read_bytes() == book.save.read_bytes()
    assert book.added() == [str(kept)]
    lines = result.out.splitlines()
    assert lines[-2] == "kept:        compare/ms242.docx (SHA-256 of the copy checked)"
    size = f"{book.save.stat().st_size:,}"
    assert lines[-1] == (f"`Book.docx` saved 18:00, SHA-256 `{sha(book.save)[:8]}…`, "
                         f"revision 12, {size} bytes. Kept as `compare/ms242.docx`.")
    # L1: nothing that was there is changed, moved or gone.
    after = snapshot(book.root)
    assert all(after.get(path) == digest for path, digest in book.before.items())


def test_keep_json_adds_kept_and_diary(run, book):
    result = run(CMD, "keep", "Book.docx", "--copies", "compare", "--json", cwd=book.root)
    data = json.loads(result.out)
    assert data["kept"] == "compare/ms242.docx"
    assert data["diary"].endswith("Kept as `compare/ms242.docx`.")


def test_keep_into_an_empty_folder_starts_at_one_or_at_start(run, book):
    (book.root / "empty").mkdir()
    first = run(CMD, "keep", "Book.docx", "--copies", "empty", cwd=book.root)
    assert first.code == 0 and (book.root / "empty" / "ms1.docx").exists()
    (book.root / "other").mkdir()
    started = run(CMD, "keep", "Book.docx", "--copies", "other", "--start", "203",
                  cwd=book.root)
    assert started.code == 0 and (book.root / "other" / "ms203.docx").exists()


def test_keep_a_text_file(run, book):
    (book.root / "list.txt").write_text("one\n", encoding="utf-8")
    result = run(CMD, "keep", "list.txt", "--copies", "compare", "--prefix", "v", cwd=book.root)
    assert result.code == 0
    assert (book.copies / "v1.txt").read_text(encoding="utf-8") == "one\n"
    assert ", revision" not in result.out.splitlines()[-1]


def test_keep_with_the_right_check_sha_in_any_case(run, book):
    prefix = sha(book.save)[:8].upper()
    result = run(CMD, "keep", "Book.docx", "--copies", "compare", "--check-sha", prefix,
                 cwd=book.root)
    assert result.code == 0 and (book.copies / "ms242.docx").exists()


def test_keep_refuses_a_wrong_check_sha_and_changes_nothing(run, book):
    wrong = "0" * 8 if not sha(book.save).startswith("0" * 8) else "f" * 8
    result = run(CMD, "keep", "Book.docx", "--copies", "compare", "--check-sha", wrong,
                 cwd=book.root)
    assert (result.code, result.out) == (1, "")
    assert result.err == (f"keep-save: not kept: Book.docx's SHA-256 is {sha(book.save)[:8]}…, "
                          f"which does not start with {wrong}; it may have changed since it was "
                          "checked. Check it again.\n")
    assert book.unchanged()


def test_keep_refuses_a_save_identical_to_the_last_copy(run, book):
    (book.root / "Same.docx").write_bytes((book.copies / "ms241.docx").read_bytes())
    before = snapshot(book.root)
    result = run(CMD, "keep", "Same.docx", "--copies", "compare", cwd=book.root)
    assert (result.code, result.out) == (1, "")
    assert result.err == ("keep-save: not kept: Same.docx is identical to the last copy, "
                          "compare/ms241.docx; there is nothing new to keep.\n")
    assert snapshot(book.root) == before


def test_keep_refuses_a_file_that_has_not_arrived(run, book):
    (book.root / "New.docx").write_bytes(b"")
    before = snapshot(book.root)
    result = run(CMD, "keep", "New.docx", "--copies", "compare", cwd=book.root)
    assert result.code == 1
    assert result.err == "keep-save: New.docx has not arrived: it is empty (0 bytes).\n"
    assert snapshot(book.root) == before


def test_keep_refuses_when_the_next_name_is_taken_by_something_not_a_copy(run, book):
    (book.copies / "ms242.docx").mkdir()
    before = snapshot(book.root)
    result = run(CMD, "keep", "Book.docx", "--copies", "compare", cwd=book.root)
    assert result.code == 1
    assert result.err == ("keep-save: not kept: compare/ms242.docx already exists; nothing "
                          "was written over. Move it aside, or keep with another --prefix.\n")
    assert snapshot(book.root) == before


def test_keep_refuses_cleanly_when_the_folder_cannot_be_written(run, book):
    os.chmod(book.copies, stat.S_IRUSR | stat.S_IXUSR)
    try:
        result = run(CMD, "keep", "Book.docx", "--copies", "compare", cwd=book.root)
    finally:
        os.chmod(book.copies, stat.S_IRWXU)
    assert (result.code, result.out) == (1, "")
    assert result.err == ("keep-save: not kept: cannot write in compare (permission denied). "
                          "Check the folder's permissions.\n")
    assert book.unchanged()


def test_keep_removes_its_own_copy_when_the_copy_does_not_match(call, book, monkeypatch):
    real = keep_save.copy_new

    def corrupting(source, target):
        real(source, target)
        with open(target, "ab") as handle:
            handle.write(b"!")
    monkeypatch.setattr(keep_save, "copy_new", corrupting)
    monkeypatch.chdir(book.root)
    result = call(keep_save.main, ["keep", "Book.docx", "--copies", "compare"])
    assert (result.code, result.out) == (1, "")
    assert result.err == ("keep-save: not kept: the copy compare/ms242.docx did not match "
                          "Book.docx (did it change while being copied?); the copy was removed. "
                          "Try again.\n")
    assert book.unchanged()


def test_keep_says_so_plainly_when_the_file_cannot_be_read(run, book):
    os.chmod(book.save, 0)
    try:
        result = run(CMD, "keep", "Book.docx", "--copies", "compare", cwd=book.root)
    finally:
        os.chmod(book.save, stat.S_IRUSR | stat.S_IWUSR)
    assert (result.code, result.out) == (1, "")
    assert "Traceback" not in result.err
    assert result.err.startswith("keep-save: cannot read Book.docx (permission denied)")
    assert book.unchanged()


def test_keep_runs_from_any_folder_with_absolute_paths(script, book, tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    result = script(CMD, "keep", book.save, "--copies", book.copies, cwd=elsewhere)
    assert result.code == 0
    assert result.out.splitlines()[-1].endswith(f"Kept as `{book.copies / 'ms242.docx'}`.")
    assert os.listdir(elsewhere) == []


def test_names_with_spaces_quotes_and_non_ascii_are_data(script, book):
    odd = book.root / "Ödd \"name\" $HOME `x` 's.docx"
    odd.write_bytes(book.save.read_bytes())
    folder = book.root / "my copies; rm -rf"
    folder.mkdir()
    result = script(CMD, "keep", odd.name, "--copies", folder.name, cwd=book.root)
    assert result.code == 0
    assert (folder / "ms1.docx").read_bytes() == odd.read_bytes()
    assert result.out.splitlines()[-1].startswith(f"`{odd.name}` saved 18:00")


def test_the_script_refuses_with_exit_1_and_no_traceback(script, book):
    result = script(CMD, "keep", "Missing.docx", "--copies", "compare", cwd=book.root)
    assert (result.code, result.out) == (1, "")
    assert result.err == "keep-save: Missing.docx has not arrived: it does not exist.\n"


def test_the_script_rejects_bad_arguments_with_exit_2(script, book):
    result = script(CMD, "status", "Book.docx", cwd=book.root)
    assert result.code == 2 and "required: --copies" in result.err


def test_keep_refuses_when_the_next_name_appears_just_before_the_copy(run, book, monkeypatch):
    # Another session keeps a save between the check for the name and the copy: O_EXCL refuses.
    def appears(path):
        (book.copies / "ms242.docx").write_bytes(b"theirs")
        return False
    monkeypatch.setattr(keep_save.os.path, "lexists", appears)
    result = run(CMD, "keep", "Book.docx", "--copies", "compare", cwd=book.root)
    assert result.code == 1
    assert "compare/ms242.docx already exists; nothing was written over" in result.err
    assert (book.copies / "ms242.docx").read_bytes() == b"theirs"


def test_keep_refuses_replacement_during_arrival(run, book, monkeypatch):
    import zipfile

    replacement = book.root / "unfinished"
    replacement.write_bytes(b"PK")
    real = zipfile.ZipFile

    def replacing(*args, **kwargs):
        archive = real(*args, **kwargs)
        if replacement.exists():
            replacement.replace(book.save)
        return archive

    monkeypatch.setattr(zipfile, "ZipFile", replacing)
    result = run(CMD, "keep", "Book.docx", "--copies", "compare", cwd=book.root)
    assert (result.code, result.out) == (1, "")
    assert "changed" in result.err and "again" in result.err
    assert not (book.copies / "ms242.docx").exists()


def test_keep_refuses_replacement_after_copying(run, book, monkeypatch):
    copy = keep_save.copy_new

    def replacing(source, target):
        copy(source, target)
        replacement = book.root / "replacement"
        replacement.write_bytes(book.save.read_bytes())
        replacement.replace(book.save)

    monkeypatch.setattr(keep_save, "copy_new", replacing)
    result = run(CMD, "keep", "Book.docx", "--copies", "compare", cwd=book.root)
    assert (result.code, result.out) == (1, "")
    assert "changed" in result.err and "again" in result.err
    assert not (book.copies / "ms242.docx").exists()


@pytest.mark.parametrize("link_to", ["Book.docx", "missing.docx"])
def test_numbered_link_is_ignored_but_its_name_is_taken(run, book, link_to):
    link = book.copies / "ms242.docx"
    link.symlink_to("../" + link_to)
    status = run(CMD, "status", "Book.docx", "--copies", "compare", "--json", cwd=book.root)
    assert json.loads(status.out)["last_copy"] == "compare/ms241.docx"
    result = run(CMD, "keep", "Book.docx", "--copies", "compare", cwd=book.root)
    assert (result.code, result.out) == (1, "")
    assert "compare/ms242.docx already exists" in result.err
    assert os.readlink(link) == "../" + link_to
    assert not (book.copies / "ms243.docx").exists()


def test_killed_keep_leaves_only_a_hidden_part_and_can_be_retried(run, book):
    import signal
    import subprocess
    import sys
    from pathlib import Path

    code = """
import os
import signal
from filetools import keep_save

def interrupted(source, target):
    with open(target, "wb") as handle:
        handle.write(b"partial")
    os.kill(os.getpid(), signal.SIGKILL)

keep_save.copy_new = interrupted
raise SystemExit(keep_save.main())
"""
    before = set(book.copies.iterdir())
    env = dict(os.environ, PYTHONPATH=str(Path(keep_save.__file__).resolve().parents[1]))
    args = ["keep", "Book.docx", "--copies", "compare"]
    result = subprocess.run([sys.executable, "-c", code, *args], check=False, cwd=book.root,
                            env=env)
    assert result.returncode == -signal.SIGKILL
    parts = set(book.copies.iterdir()) - before
    assert len(parts) == 1
    assert all(path.name.startswith(".") and path.name.endswith(".part") for path in parts)
    assert run(CMD, *args, cwd=book.root).code == 0
    assert (book.copies / "ms242.docx").read_bytes() == book.save.read_bytes()


def test_keep_checks_the_hash_before_publishing(run, book, monkeypatch):
    copy = keep_save.copy_new

    def corrupting(source, target):
        copy(source, target)
        with open(target, "ab") as handle:
            handle.write(b"!")
        assert not (book.copies / "ms242.docx").exists()

    monkeypatch.setattr(keep_save, "copy_new", corrupting)
    result = run(CMD, "keep", "Book.docx", "--copies", "compare", cwd=book.root)
    assert result.code == 1 and "did not match" in result.err
    assert book.unchanged()


@pytest.mark.parametrize("name, data, why", [
    ("Missing.docx", None, "it does not exist."),
    ("Half.docx", b"PK", "it does not open as a zip (an Office file is a zip): not complete yet?"),
])
def test_keep_says_why_a_missing_or_half_file_has_not_arrived(run, book, name, data, why):
    if data is not None:
        (book.root / name).write_bytes(data)
    result = run(CMD, "keep", name, "--copies", "compare", cwd=book.root)
    assert (result.code, result.out) == (1, "")
    assert result.err == f"keep-save: {name} has not arrived: {why}\n"
    assert not (book.copies / "ms242.docx").exists()


@pytest.mark.xfail(strict=True, reason="waiting for the code")
@pytest.mark.parametrize("name", ["Half.ppsx", "Half.ODT", "Half.pages"])
def test_keep_refuses_a_half_arrived_zip_of_another_kind(run, book, name):
    (book.root / name).write_bytes(b"PK")
    before = snapshot(book.root)
    result = run(CMD, "keep", name, "--copies", "compare", cwd=book.root)
    assert (result.code, result.out) == (1, "")
    assert result.err == (f"keep-save: {name} has not arrived: it does not open as a zip "
                          "(an Office file is a zip): not complete yet?\n")
    assert snapshot(book.root) == before


def test_keep_refuses_a_save_removed_while_it_is_copied(run, book, monkeypatch):
    copy = keep_save.copy_new

    def removing(source, part):
        copy(source, part)
        book.save.unlink()

    monkeypatch.setattr(keep_save, "copy_new", removing)
    result = run(CMD, "keep", "Book.docx", "--copies", "compare", cwd=book.root)
    assert (result.code, result.out) == (1, "")
    assert "changed while it was being checked" in result.err
    assert not (book.copies / "ms242.docx").exists()


# --- an empty file under a copy's name ------------------------------------------------------------


def failing(code):
    def fail(*args, **kwargs):
        raise OSError(code, os.strerror(code))
    return fail


def fail_on(monkeypatch, name, ending, code):
    """Make os.NAME raise CODE whenever one of its paths ends with ENDING."""
    real = getattr(os, name)

    def refusing(*paths, **kwargs):
        if any(str(path).endswith(ending) for path in paths):
            failing(code)()
        return real(*paths, **kwargs)

    monkeypatch.setattr(os, name, refusing)


def test_status_names_an_empty_last_copy_as_no_copy(run, book):
    (book.copies / "ms242.docx").write_bytes(b"")
    result = run(CMD, "status", "Book.docx", "--copies", "compare", cwd=book.root)
    assert result.code == 0
    assert "last copy:   compare/ms242.docx (EMPTY: 0 bytes, no copy)\n" in result.out
    assert "next copy:   compare/ms243.docx\n" in result.out


def test_json_says_whether_the_last_copy_is_empty(run, book):
    def empty_said(folder):
        result = run(CMD, "status", "Book.docx", "--copies", folder, "--json", cwd=book.root)
        return json.loads(result.out)["last_copy_empty"]

    assert empty_said("compare") is False
    (book.copies / "ms242.docx").write_bytes(b"")
    assert empty_said("compare") is True
    (book.root / "none").mkdir()
    assert empty_said("none") is None


def test_keep_goes_on_past_an_empty_copy_and_says_so(run, book):
    (book.copies / "ms242.docx").write_bytes(b"")
    result = run(CMD, "keep", "Book.docx", "--copies", "compare", cwd=book.root)
    assert result.code == 0
    assert "compare/ms242.docx (EMPTY: 0 bytes, no copy)" in result.out
    assert sha(book.copies / "ms243.docx") == sha(book.save)
    assert (book.copies / "ms242.docx").read_bytes() == b""


def test_keep_names_the_empty_file_it_could_not_remove(run, book, monkeypatch):
    monkeypatch.setattr(os, "link", failing(errno.ENOTSUP))
    fail_on(monkeypatch, "replace", "ms242.docx", errno.EIO)
    fail_on(monkeypatch, "remove", "ms242.docx", errno.EIO)
    result = run(CMD, "keep", "Book.docx", "--copies", "compare", cwd=book.root)
    assert (result.code, result.out) == (1, "")
    assert result.err == (
        "keep-save: not kept: cannot write in compare (input/output error). An empty file is "
        "left at compare/ms242.docx: it is no copy; move it away.\n")
    assert (book.copies / "ms242.docx").read_bytes() == b""


# --- the folder is flushed; the save is not its own copy; a taken name; reading and writing -------

KEEP = ("keep", "Book.docx", "--copies", "compare")


def test_keep_does_not_say_kept_when_the_folder_cannot_be_flushed(run, book, monkeypatch):
    real = os.fsync

    def folders_fail(descriptor):
        if stat.S_ISDIR(os.fstat(descriptor).st_mode):
            failing(errno.EIO)()
        real(descriptor)

    monkeypatch.setattr(os, "fsync", folders_fail)
    result = run(CMD, *KEEP, cwd=book.root)
    assert (result.code, result.out) == (1, "")
    assert result.err == (
        "keep-save: compare/ms242.docx is written and checked, but compare could not be flushed "
        "to disk (input/output error): a power cut could still take it away. Check that disk.\n")
    assert sha(book.copies / "ms242.docx") == sha(book.save)


SAME = ("keep-save: not kept: {} and the last copy, {}, are the same file, so there is no second "
        "copy. Keep into another folder (--copies) or with another --prefix.\n")


def test_keep_refuses_when_the_last_copy_is_a_hard_link_to_the_save(run, book):
    os.link(book.save, book.copies / "ms242.docx")
    before = snapshot(book.root)
    result = run(CMD, *KEEP, cwd=book.root)
    assert (result.code, result.out) == (1, "")
    assert result.err == SAME.format("Book.docx", "compare/ms242.docx")
    assert snapshot(book.root) == before


def test_keep_refuses_a_save_that_lies_in_the_copies_folder_as_the_last_copy(run, book):
    result = run(CMD, "keep", "compare/ms241.docx", "--copies", "compare", cwd=book.root)
    assert (result.code, result.out) == (1, "")
    assert result.err == SAME.format("compare/ms241.docx", "compare/ms241.docx")
    assert book.unchanged()


def test_status_says_when_the_last_copy_is_the_save_itself(run, book):
    def status(*more):
        return run(CMD, "status", "Book.docx", "--copies", "compare", *more, cwd=book.root).out

    assert json.loads(status("--json"))["last_copy_same_file"] is False
    os.link(book.save, book.copies / "ms242.docx")
    assert json.loads(status("--json"))["last_copy_same_file"] is True
    assert ("last copy:   compare/ms242.docx (the same file as this one: no second copy)\n"
            in status())


TAKEN = ("keep-save: not kept: compare/ms242.docx already exists; nothing was written over. "
         "Run again.\n")


def test_keep_says_run_again_when_another_run_took_the_name(run, book, monkeypatch):
    gather = keep_save.gather

    def then_theirs(*args):
        facts = gather(*args)
        (book.copies / "ms242.docx").write_bytes(b"theirs")
        return facts

    monkeypatch.setattr(keep_save, "gather", then_theirs)
    result = run(CMD, *KEEP, cwd=book.root)
    assert (result.code, result.err) == (1, TAKEN)
    assert (book.copies / "ms242.docx").read_bytes() == b"theirs"


def test_keep_says_run_again_when_the_name_is_taken_during_the_copy(run, book, monkeypatch):
    copy = keep_save.copy_new

    def meanwhile(source, part):
        copy(source, part)
        (book.copies / "ms242.docx").write_bytes(b"theirs")

    monkeypatch.setattr(keep_save, "copy_new", meanwhile)
    result = run(CMD, *KEEP, cwd=book.root)
    assert (result.code, result.err) == (1, TAKEN)
    assert (book.copies / "ms242.docx").read_bytes() == b"theirs"


def case_blind(folder):
    (folder / "probe").write_bytes(b"")
    found = (folder / "PROBE").exists()
    (folder / "probe").unlink()
    return found


def test_keep_says_move_aside_for_a_name_in_another_case(run, book, tmp_path):
    if not case_blind(tmp_path):
        pytest.skip("this disk tells names apart by case")
    (book.copies / "MS242.docx").write_bytes(b"not a copy")
    result = run(CMD, *KEEP, cwd=book.root)
    assert result.code == 1 and "Move it aside" in result.err


FULL = ("keep-save: not kept: cannot write in compare (no space left on device). Make room, then "
        "run again.\n")


@pytest.mark.parametrize("module, name", [(keep_save, "copy_new"), (os, "fsync"), (os, "link")])
def test_keep_calls_a_full_disk_a_full_disk(run, book, monkeypatch, module, name):
    monkeypatch.setattr(module, name, failing(errno.ENOSPC))
    result = run(CMD, *KEEP, cwd=book.root)
    assert (result.code, result.out, result.err) == (1, "", FULL)
    assert book.unchanged()


def test_keep_does_not_blame_permissions_for_a_failing_disk(run, book, monkeypatch):
    monkeypatch.setattr(keep_save, "copy_new", failing(errno.EIO))
    result = run(CMD, *KEEP, cwd=book.root)
    assert result.err == ("keep-save: not kept: cannot write in compare (input/output error). "
                          "Check that disk, then run again.\n")


class Unreadable:
    """An open file whose reads fail from the FIRST_BAD'th start-from-the-top on."""

    def __init__(self, handle, first_bad):
        self.handle, self.first_bad, self.starts = handle, first_bad, 0

    def __getattr__(self, name):
        return getattr(self.handle, name)

    def __enter__(self):
        return self

    def __exit__(self, *gone):
        self.handle.close()

    def seek(self, *where):
        self.starts += 1
        return self.handle.seek(*where)

    def read(self, *size):
        if self.starts >= self.first_bad:
            failing(errno.EIO)()
        return self.handle.read(*size)


HALF = ("cannot read {} (input/output error). Check that it has arrived whole, and the disk it is "
        "on, then run again.\n")


@pytest.mark.parametrize("first_bad", [1, 2], ids=["while-checked", "while-copied"])
def test_keep_says_the_save_cannot_be_read(run, book, monkeypatch, first_bad):
    (book.root / "Book.txt").write_bytes(b"an invented save\n")

    def opening(path, mode="r", **kwargs):
        handle = open(path, mode, **kwargs)  # noqa: SIM115  (the caller closes it)
        return Unreadable(handle, first_bad) if path == "Book.txt" else handle

    monkeypatch.setattr(keep_save, "open", opening, raising=False)
    result = run(CMD, "keep", "Book.txt", "--copies", "compare", cwd=book.root)
    assert (result.code, result.out) == (1, "")
    assert result.err == "keep-save: " + HALF.format("Book.txt")
    assert sorted(p.name for p in book.copies.iterdir()) == ["ms240.docx", "ms241.docx",
                                                             "notes.txt"]


def test_status_says_the_save_cannot_be_read(run, book, monkeypatch):
    from filetools import facts

    def opening(path, mode="r", **kwargs):
        handle = open(path, mode, **kwargs)  # noqa: SIM115  (the caller closes it)
        return Unreadable(handle, 0) if path == "Book.txt" else handle

    (book.root / "Book.txt").write_bytes(b"an invented save\n")
    monkeypatch.setattr(facts, "open", opening, raising=False)
    result = run(CMD, "status", "Book.txt", "--copies", "compare", cwd=book.root)
    assert (result.code, result.err) == (1, "keep-save: " + HALF.format("Book.txt"))


def test_keep_says_when_the_copy_cannot_be_read_back(run, book, monkeypatch):
    from filetools import facts

    def opening(path, mode="r", **kwargs):
        handle = open(path, mode, **kwargs)  # noqa: SIM115  (the caller closes it)
        return Unreadable(handle, 0) if str(path).endswith(".part") else handle

    monkeypatch.setattr(facts, "open", opening, raising=False)
    result = run(CMD, *KEEP, cwd=book.root)
    assert (result.code, result.out) == (1, "")
    assert result.err == ("keep-save: not kept: the copy in compare could not be read back "
                          "(input/output error); it was removed. Check that disk, then run "
                          "again.\n")
    assert book.unchanged()
