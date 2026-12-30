"""Tier 2: measure run as a user runs it (PLAN.md, measure, 1-9)."""

import json
import os
import shutil
import struct
import subprocess
import sys
import zipfile
from datetime import datetime, timezone

import pytest

from filetools import measure
from tests.tier2.conftest import REPO, make_docx, snapshot

CMD = "measure"
NOW = datetime(2026, 11, 28, 7, 30, tzinfo=timezone.utc)


def stamp(path, when):
    """Give PATH the modification time WHEN (an aware datetime)."""
    os.utime(path, (when.timestamp(), when.timestamp()))


@pytest.fixture
def recordings(tmp_path):
    """An invented folder of arrivals: three takes, a note, a hidden file, a subfolder with one
    take and a hidden folder with one, each with a known modification time."""
    folder = tmp_path / "takes"
    (folder / "old").mkdir(parents=True)
    (folder / ".cache").mkdir()
    times = {"take 1.wav": datetime(2026, 11, 27, 8, 0, tzinfo=timezone.utc),
             "take 2.wav": datetime(2026, 11, 27, 8, 20, tzinfo=timezone.utc),
             "take 3.WAV": datetime(2026, 11, 27, 9, 0, tzinfo=timezone.utc),
             "notes.txt": datetime(2026, 11, 27, 9, 30, tzinfo=timezone.utc),
             ".DS_Store": datetime(2026, 11, 27, 9, 40, tzinfo=timezone.utc),
             "old/take 0.wav": datetime(2026, 11, 26, 8, 0, tzinfo=timezone.utc),
             ".cache/x.wav": datetime(2026, 11, 27, 10, 0, tzinfo=timezone.utc)}
    for name, when in times.items():
        (folder / name).write_bytes(b"RIFF" + name.encode("utf-8"))
        stamp(folder / name, when)
    return folder


def measured(run, root, *args):
    before = snapshot(root)
    result = run(CMD, *args, cwd=root)
    assert snapshot(root) == before
    assert "Traceback" not in result.err
    return result


# --- 8: bad arguments, exit 2 ---------------------------------------------------------------------

@pytest.mark.parametrize("args, words", [
    ((), "required: verb"),
    (("tidy", "x"), "invalid choice: 'tidy'"),
    (("count",), "required: DIR"),
    (("count", "nowhere"), "nowhere is not a folder"),
    (("count", "takes/notes.txt"), "takes/notes.txt is not a folder"),
    (("count", "takes", "--newer-than", "yesterday"),
     "--newer-than: yesterday is neither a file nor a time (try 2026-11-27T08:12Z)"),
    (("count", "takes", "--newer-than", "2026-11-27T08:12"),
     "--newer-than: 2026-11-27T08:12 has no time zone: add Z for UTC"),
    (("size",), "required: PATH"),
    (("lines",), "required: FILE"),
    (("words",), "required: FILE"),
    (("length",), "required: FILE"),
    (("length", "a.wav", "--timeout", "0"), "--timeout must be more than 0 seconds"),
    (("length", "a.wav", "--timeout", "soon"), "invalid float value"),
    (("size", "a", "--recursive"), "unrecognized arguments"),
])
def test_bad_arguments_exit_2_with_a_plain_message(run, recordings, args, words):
    result = measured(run, recordings.parent, *args)
    assert (result.code, result.out) == (2, "")
    assert words in result.err


def test_help_names_every_verb_and_says_it_writes_nothing(script):
    result = script(CMD, "--help")
    assert result.code == 0
    for verb in ("count", "size", "length", "lines", "words"):
        assert verb in result.out
    assert "It never writes, moves or deletes anything, so it has no --dry-run." in result.out
    assert "Exit codes: 0 everything measured, 1 something could not be, 2 bad arguments." \
        in result.out


# --- 1, 2: count ----------------------------------------------------------------------------------

@pytest.mark.parametrize("args, line", [
    ((), "4 files in takes"),
    (("--hidden",), "5 files in takes"),
    (("--recursive",), "5 files in takes"),
    (("--recursive", "--hidden"), "7 files in takes"),
    (("--pattern", "*.wav"), "2 files in takes"),
    (("--pattern", "*.wav", "--recursive"), "3 files in takes"),
    (("--pattern", "*.mp3"), "0 files in takes"),
    (("--pattern", "notes.txt"), "1 file in takes"),
])
def test_count_counts_the_files_directly_in_a_folder(run, recordings, args, line):
    result = measured(run, recordings.parent, "count", "takes", *args)
    assert (result.code, result.out, result.err) == (0, line + "\n", "")


def test_count_of_an_empty_folder_is_0(run, tmp_path):
    (tmp_path / "empty").mkdir()
    result = measured(run, tmp_path, "count", "empty")
    assert (result.code, result.out) == (0, "0 files in empty\n")


@pytest.mark.parametrize("since, line", [
    ("2026-11-27T08:20Z", "4 files in takes; 2 changed after 2026-11-27 08:20:00Z"),
    ("2026-11-27T09:20:00+01:00", "4 files in takes; 2 changed after 2026-11-27 08:20:00Z"),
    ("2026-11-27", "4 files in takes; 4 changed after 2026-11-27 00:00:00Z"),
    ("2026-11-28", "4 files in takes; 0 changed after 2026-11-28 00:00:00Z"),
])
def test_count_newer_than_a_time_counts_those_changed_strictly_after_it(call, recordings,
                                                                       monkeypatch, since, line):
    monkeypatch.chdir(recordings.parent)
    result = call(measure.main, ["count", "takes", "--newer-than", since], now=lambda: NOW)
    assert (result.code, result.out) == (0, line + "\n")


def test_count_newer_than_a_time_of_day_is_today_in_utc(call, recordings, monkeypatch):
    monkeypatch.chdir(recordings.parent)
    result = call(measure.main, ["count", "takes", "--newer-than", "08:00Z"],
                  now=lambda: datetime(2026, 11, 27, 23, 0, tzinfo=timezone.utc))
    assert result.out == "4 files in takes; 3 changed after 2026-11-27 08:00:00Z\n"


def test_count_newer_than_a_file_uses_its_modification_time(run, recordings):
    marker = recordings.parent / "job started"
    marker.write_text("")
    stamp(marker, datetime(2026, 11, 27, 8, 30, tzinfo=timezone.utc))
    result = measured(run, recordings.parent, "count", "takes", "--newer-than", "job started")
    assert result.out == ("4 files in takes; 2 changed after 2026-11-27 08:30:00Z "
                          "(the time of job started)\n")


def test_count_json_gives_the_same_numbers(run, recordings):
    result = measured(run, recordings.parent, "count", "takes", "--newer-than",
                      "2026-11-27T08:20Z", "--json")
    assert json.loads(result.out) == {"verb": "count", "dir": "takes", "files": 4, "newer": 2,
                                      "newer_than": "2026-11-27T08:20:00Z"}
    plain = json.loads(measured(run, recordings.parent, "count", "takes", "--json").out)
    assert (plain["newer"], plain["newer_than"]) == (None, None)


# --- 3, 6: size, and what cannot be measured ------------------------------------------------------

@pytest.fixture
def texts(tmp_path):
    """Invented text files: one with no final newline, one in NFD-named Unicode, one not UTF-8,
    one empty, and a folder of them with a hidden file and a subfolder."""
    (tmp_path / "plain.txt").write_bytes(b"one two\nthree")
    (tmp_path / "Café note.txt").write_bytes("Grüße aus Köln\ncafé\n".encode())
    (tmp_path / "latin1.txt").write_bytes(b"caf\xe9 na\xefve\n")
    (tmp_path / "empty.txt").write_bytes(b"")
    box = tmp_path / "box"
    (box / "sub").mkdir(parents=True)
    (box / "a.txt").write_bytes(b"x" * 1000)
    (box / ".hidden").write_bytes(b"y" * 200)
    (box / "sub" / "b.txt").write_bytes(b"z" * 34)
    return tmp_path


def test_size_gives_each_file_each_folder_and_a_total(run, texts):
    result = measured(run, texts, "size", "plain.txt", "box", "empty.txt")
    assert (result.code, result.err) == (0, "")
    assert result.out.splitlines() == [
        "13 bytes  plain.txt",
        "1,234 bytes  box (3 files)",
        "0 bytes  empty.txt",
        "1,247 bytes  total",
    ]


def test_size_names_a_missing_path_measures_the_rest_and_exits_1(run, texts):
    result = measured(run, texts, "size", "plain.txt", "gone.txt", "box")
    assert result.code == 1
    assert result.err == "measure: gone.txt: it does not exist; left out.\n"
    assert result.out.splitlines() == ["13 bytes  plain.txt", "1,234 bytes  box (3 files)",
                                       "1,247 bytes  total"]


def move_during_walk(monkeypatch, source, destination, operation, target, replacement=None):
    """Move a file or folder just before the walk reaches TARGET."""
    original = getattr(os, operation)

    def going(path, **kwargs):
        if path == target:
            os.rename(source, destination)
            if replacement is not None:
                os.rename(replacement, source)
        return original(path, **kwargs)

    monkeypatch.setattr(os, operation, going)


@pytest.mark.parametrize("operation, target", [("scandir", "box/sub"), ("lstat", "box/sub/b.txt")])
def test_size_passes_over_a_vanished_subfolder(run, texts, monkeypatch, operation, target):
    sibling = texts / "box" / ".cache"
    sibling.mkdir()
    (sibling / "c.txt").write_bytes(b"abc")
    move_during_walk(monkeypatch, "box/sub", texts / "moved", operation, target)
    result = run(CMD, "size", "box", "--json", cwd=texts)
    assert (result.code, result.err) == (0, "")
    assert json.loads(result.out) == {
        "verb": "size", "items": [{"path": "box", "bytes": 1203, "files": 3, "skipped": 1}],
        "total": 1203, "errors": [],
    }


@pytest.mark.parametrize("operation, target", [("scandir", "box/sub"), ("lstat", "box/sub/b.txt")])
def test_size_leaves_out_a_named_folder_that_goes_mid_walk(run, texts, monkeypatch,
                                                           operation, target):
    move_during_walk(monkeypatch, "box", texts / "moved", operation, target)
    result = run(CMD, "size", "box", "plain.txt", "--json", cwd=texts)
    assert (result.code, result.err) == (1, "measure: box: it does not exist; left out.\n")
    assert json.loads(result.out) == {
        "verb": "size", "items": [{"path": "plain.txt", "bytes": 13}], "total": 13,
        "errors": [{"path": "box", "error": "it does not exist"}],
    }


def test_size_leaves_out_a_named_folder_replaced_by_a_file(run, texts, monkeypatch):
    move_during_walk(monkeypatch, "box", texts / "moved", "scandir", "box/sub",
                     replacement="empty.txt")
    result = run(CMD, "size", "box", cwd=texts)
    assert (result.code, result.out) == (1, "0 bytes  total\n")
    assert result.err == "measure: box: it is no longer a folder; left out.\n"


def test_size_passes_over_a_vanished_file(run, texts, monkeypatch):
    move_during_walk(monkeypatch, "box/a.txt", texts / "moved", "lstat", "box/a.txt")
    result = run(CMD, "size", "box", cwd=texts)
    assert (result.code, result.err) == (0, "")
    assert result.out == "234 bytes  box (2 files, 1 skipped)\n234 bytes  total\n"


@pytest.mark.parametrize("flags", [(), ("--json",)])
def test_size_counts_skipped_files_and_subfolders_per_folder(run, texts, monkeypatch, flags):
    (texts / "other").mkdir()
    (texts / "other" / "kept").write_bytes(b"abc")
    move_during_walk(monkeypatch, "box/a.txt", texts / "moved-file", "lstat", "box/a.txt")
    move_during_walk(monkeypatch, "box/sub", texts / "moved-sub", "scandir", "box/sub")
    result = run(CMD, "size", "box", "other", *flags, cwd=texts)
    assert (result.code, result.err) == (0, "")
    if "--json" in flags:
        assert json.loads(result.out) == {
            "verb": "size",
            "items": [{"path": "box", "bytes": 200, "files": 1, "skipped": 2},
                      {"path": "other", "bytes": 3, "files": 1}],
            "total": 203, "errors": [],
        }
    else:
        assert result.out.splitlines() == [
            "200 bytes  box (1 file, 2 skipped)", "3 bytes  other (1 file)", "203 bytes  total",
        ]


def test_size_follows_a_named_link_to_a_folder(run, texts):
    os.symlink("box", texts / "alias")
    result = measured(run, texts, "size", "alias")
    assert (result.code, result.err) == (0, "")
    assert result.out == "1,234 bytes  alias (3 files)\n1,234 bytes  total\n"


def test_size_leaves_out_a_named_folder_that_goes_before_the_scan(run, texts, monkeypatch):
    move_during_walk(monkeypatch, "box", texts / "moved", "scandir", "box")
    result = run(CMD, "size", "box", "plain.txt", cwd=texts)
    assert (result.code, result.out) == (1, "13 bytes  plain.txt\n13 bytes  total\n")
    assert result.err == "measure: box: box cannot be read (no such file or directory); left out.\n"


def test_size_leaves_out_a_folder_it_may_list_but_not_enter(run, texts):
    folder = texts / "box" / "sub"
    folder.chmod(0o444)
    try:
        result = run(CMD, "size", "box", "plain.txt", cwd=texts)
    finally:
        folder.chmod(0o755)
    assert (result.code, result.out) == (1, "13 bytes  plain.txt\n13 bytes  total\n")
    assert result.err == "measure: box: it cannot be read (permission denied); left out.\n"


def test_size_names_a_folder_it_cannot_read_inside(run, texts):
    os.chmod(texts / "box" / "sub", 0)
    try:
        result = run(CMD, "size", "box", "plain.txt", cwd=texts)
    finally:
        os.chmod(texts / "box" / "sub", 0o755)
    assert result.code == 1
    assert result.err == (f"measure: box: {os.path.join('box', 'sub')} cannot be read "
                          "(permission denied); left out.\n")
    assert result.out.splitlines() == ["13 bytes  plain.txt", "13 bytes  total"]


def test_size_json_gives_the_same_numbers_and_the_errors(run, texts):
    result = measured(run, texts, "size", "plain.txt", "box", "gone.txt", "--json")
    assert result.code == 1
    assert json.loads(result.out) == {
        "verb": "size",
        "items": [{"path": "plain.txt", "bytes": 13}, {"path": "box", "bytes": 1234, "files": 3}],
        "total": 1247,
        "errors": [{"path": "gone.txt", "error": "it does not exist"}],
    }


def test_a_folder_of_one_file_says_1_file(run, tmp_path):
    (tmp_path / "one").mkdir()
    (tmp_path / "one" / "a").write_bytes(b"abc")
    assert measured(run, tmp_path, "size", "one").out.splitlines()[0] == "3 bytes  one (1 file)"


# --- 5: lines and words ---------------------------------------------------------------------------

NFD = "Café note.txt"


def test_lines_count_each_file_and_a_total(run, texts):
    result = measured(run, texts, "lines", "plain.txt", NFD, "latin1.txt", "empty.txt")
    assert (result.code, result.err) == (0, "")
    assert result.out.splitlines() == ["2  plain.txt", f"2  {NFD}", "1  latin1.txt",
                                       "0  empty.txt", "5  total"]


def test_words_count_each_file_and_a_total(run, texts):
    result = measured(run, texts, "words", "plain.txt", NFD, "latin1.txt", "empty.txt")
    assert (result.code, result.err) == (0, "")
    assert result.out.splitlines() == ["3  plain.txt", f"4  {NFD}", "2  latin1.txt",
                                       "0  empty.txt", "9  total"]


@pytest.mark.parametrize("verb", ["lines", "words"])
def test_lines_and_words_leave_out_a_folder_and_a_missing_file(run, texts, verb):
    result = measured(run, texts, verb, "box", "plain.txt", "gone.txt")
    assert result.code == 1
    assert result.err == ("measure: box: it is a folder (only size measures a folder); "
                          "left out.\nmeasure: gone.txt: it does not exist; left out.\n")
    assert result.out.splitlines()[-1] == ("2  total" if verb == "lines" else "3  total")


def test_lines_name_a_file_it_cannot_read(run, texts):
    os.chmod(texts / "plain.txt", 0)
    try:
        result = run(CMD, "lines", "plain.txt", "empty.txt", cwd=texts)
    finally:
        os.chmod(texts / "plain.txt", 0o644)
    assert result.code == 1
    assert result.err == "measure: plain.txt: it cannot be read (permission denied); left out.\n"
    assert result.out.splitlines() == ["0  empty.txt", "0  total"]


def test_words_json_gives_the_same_numbers(run, texts):
    data = json.loads(measured(run, texts, "words", "plain.txt", NFD, "--json").out)
    assert data == {"verb": "words", "items": [{"path": "plain.txt", "words": 3},
                                               {"path": NFD, "words": 4}],
                    "total": 7, "errors": []}


@pytest.mark.parametrize("verb, count", [("lines", 2), ("words", 3)])
@pytest.mark.parametrize("source", ["file", "pipe"])
def test_text_from_stdin(texts, verb, count, source):
    command = [sys.executable, os.path.join(REPO, CMD), verb, "/dev/stdin"]
    with (texts / "plain.txt").open("rb") as notes:
        options = {"stdin": notes} if source == "file" else {"input": notes.read()}
        result = subprocess.run(command, capture_output=True, timeout=30, check=False, **options)
    assert (result.returncode, result.stderr) == (0, b"")
    assert result.stdout == f"{count}  /dev/stdin\n{count}  total\n".encode()


def test_leaving_out_a_zip_on_stdin_preserves_its_position(tmp_path):
    path = tmp_path / "bundle.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("note.txt", "one two\n")
    with path.open("rb") as source:
        source.seek(7)
        result = subprocess.run([sys.executable, os.path.join(REPO, CMD), "words", "/dev/stdin"],
                                stdin=source, capture_output=True, text=True, check=False)
        assert source.tell() == 7
    assert (result.returncode, result.stdout) == (1, "0  total\n")
    assert "zip archive" in result.stderr


# --- 5: an Office file is a zip, so lines and words leave it out ----------------------------------

OFFICE = ["Book.docx", "b.docm", "c.dotx", "d.dotm", "Deck.PPTX", "f.pptm", "g.potx", "h.xlsx",
          "i.XlSm", "j.xltx"]
OFFICE_REASON = ("it is an Office file, whose text is inside a zip "
                 "(save it as plain text to count it)")


@pytest.mark.parametrize("verb, count", [("lines", 2), ("words", 3)])
def test_lines_and_words_leave_out_each_kind_of_office_file(run, texts, verb, count):
    for name in OFFICE:
        (texts / name).write_bytes(b"no zip: the name alone decides\n")
    result = measured(run, texts, verb, *OFFICE, "plain.txt")
    assert result.code == 1
    assert result.err.splitlines() == [f"measure: {name}: {OFFICE_REASON}; left out."
                                       for name in OFFICE]
    assert result.out.splitlines() == [f"{count}  plain.txt", f"{count}  total"]


def test_words_json_puts_an_office_file_among_the_errors(run, texts):
    odd = 'Café "$HOME".docx'
    make_docx(texts / odd)
    result = measured(run, texts, "words", odd, "plain.txt", "--json")
    assert result.code == 1
    assert json.loads(result.out) == {"verb": "words",
                                      "items": [{"path": "plain.txt", "words": 3}], "total": 3,
                                      "errors": [{"path": odd, "error": OFFICE_REASON}]}


def test_help_says_lines_and_words_leave_out_an_office_file(script):
    assert "lines and words leave out an Office file" in script(CMD, "--help").out


def test_help_describes_zip_detection(script):
    assert "a zip header at the start or a zip end record" in script(CMD, "--help").out


@pytest.mark.parametrize("verb, count", [("lines", 2), ("words", 3)])
def test_other_office_names_without_zip_content(run, texts, verb, count):
    names = ["show.PpSx", "show.ppsm", "slides.POTM", "sheet.xltm", "book.xlsb"]
    for name in names:
        # An Office file wrapped for password protection need not look like a zip.
        (texts / name).write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")
    result = measured(run, texts, verb, *names, "plain.txt", "--json")
    assert result.code == 1
    reason = "it has an Office file extension (save it as plain text to count it)"
    assert json.loads(result.out) == {
        "verb": verb, "items": [{"path": "plain.txt", verb: count}], "total": count,
        "errors": [{"path": name, "error": reason} for name in names],
    }


@pytest.mark.parametrize("verb", ["lines", "words"])
def test_an_office_name_keeps_the_reason_for_what_cannot_be_opened(run, texts, verb):
    (texts / "folder.docx").mkdir()
    make_docx(texts / "locked.docx")
    os.chmod(texts / "locked.docx", 0)
    try:
        result = run(CMD, verb, "gone.docx", "locked.docx", "folder.docx", cwd=texts)
    finally:
        os.chmod(texts / "locked.docx", 0o644)
    assert (result.code, result.out) == (1, "0  total\n")
    assert result.err.splitlines() == [
        "measure: gone.docx: it does not exist; left out.",
        "measure: locked.docx: it cannot be read (permission denied); left out.",
        "measure: folder.docx: it is a folder (only size measures a folder); left out.",
    ]


@pytest.mark.parametrize("verb, each, total", [("lines", 1, 4), ("words", 2, 8)])
def test_lines_and_words_count_a_name_that_only_resembles_an_office_one(run, tmp_path, verb, each,
                                                                        total):
    names = ["notes.docx.txt", "docx", "old.zip", "Book.doc"]
    for name in names:
        (tmp_path / name).write_bytes(b"one two\n")
    result = measured(run, tmp_path, verb, *names)
    assert (result.code, result.err) == (0, "")
    assert result.out.splitlines() == [f"{each}  {name}" for name in names] + [f"{total}  total"]


ZIP_REASON = ("it is a zip archive (extract the text files or export the document as plain "
              "text, then count those files)")


@pytest.mark.parametrize("verb, count", [("lines", 2), ("words", 3)])
def test_a_zip_cut_short_under_any_name(run, texts, verb, count):
    partial = texts / "download"
    with zipfile.ZipFile(partial, "w") as archive:
        archive.writestr("note.txt", "one two\n")
    partial.write_bytes(partial.read_bytes()[:32])
    (texts / "start.odt").write_bytes(b"PK\x03\x04")
    result = measured(run, texts, verb, "download", "start.odt", "plain.txt")
    assert result.code == 1
    assert result.out == f"{count}  plain.txt\n{count}  total\n"
    reason = ("it starts with a zip header (finish the download if needed, then extract the "
              "text files or export the document as plain text)")
    assert result.err.splitlines() == [f"measure: {name}: {reason}; left out."
                                       for name in ("download", "start.odt")]


def test_a_program_with_a_zip_at_the_end(run, texts):
    program = texts / "program"
    program.write_bytes(b"#!/usr/bin/env python3\n")
    with zipfile.ZipFile(program, "a") as archive:
        archive.writestr("note.txt", "one two\n")
    result = measured(run, texts, "lines", "program")
    assert (result.code, result.out) == (1, "0  total\n")
    assert "it is, or ends with, a zip archive" in result.err


@pytest.mark.parametrize("verb, count", [("lines", 2), ("words", 3)])
def test_lines_and_words_leave_out_zip_archives_by_content(run, texts, verb, count):
    archives = ["show.ppsx", "show.PPSM", "slides.potm", "sheet.xltm", "book.xlsb",
                "letter.odt", "draft.pages", "bundle.zip", "renamed"]
    for name in archives:
        with zipfile.ZipFile(texts / name, "w") as archive:
            archive.writestr("note.txt", "one two\n")
    (texts / "note.pages").write_bytes(b"PK notes\n")
    result = measured(run, texts, verb, "note.pages", *archives, "plain.txt")
    assert result.code == 1
    assert result.err.splitlines() == [f"measure: {name}: {ZIP_REASON}; left out."
                                       for name in archives]
    notes = 1 if verb == "lines" else 2
    assert result.out.splitlines() == [f"{notes}  note.pages", f"{count}  plain.txt",
                                       f"{notes + count}  total"]


def test_words_json_leaves_out_even_an_empty_zip(run, texts):
    with zipfile.ZipFile(texts / "empty.zip", "w"):
        pass
    result = measured(run, texts, "words", "empty.zip", "plain.txt", "--json")
    assert result.code == 1
    assert json.loads(result.out) == {"verb": "words",
                                      "items": [{"path": "plain.txt", "words": 3}], "total": 3,
                                      "errors": [{"path": "empty.zip", "error": ZIP_REASON}]}


def test_a_split_zip_does_not_stop_the_count(run, texts):
    # ZIP64 locator on disk 1 of 2, followed by the end of the central directory.
    locator = struct.pack("<4sLQL", b"PK\x06\x07", 1, 0, 2)
    (texts / "split.zip").write_bytes(locator + b"PK\x05\x06" + bytes(18))
    result = measured(run, texts, "lines", "split.zip", "plain.txt")
    assert result.code == 1
    assert result.err == f"measure: split.zip: {ZIP_REASON}; left out.\n"
    assert result.out == "2  plain.txt\n2  total\n"


def test_count_size_and_length_take_an_office_name_as_any_other(run, tmp_path, ffprobe):
    (tmp_path / "take.docx").write_bytes(b"2.500000\n")
    assert measured(run, tmp_path, "count", ".").out == "1 file in .\n"
    assert measured(run, tmp_path, "size", "take.docx").out.splitlines()[0] == "9 bytes  take.docx"
    length = measured(run, tmp_path, "length", "take.docx")
    assert (length.code, length.out.splitlines()[0]) == (0, "0:00:02.5  take.docx")


# --- 4, 6: length ---------------------------------------------------------------------------------

ASKED = ["-v", "error", "-show_entries", "format=duration", "-of",
         "default=noprint_wrappers=1:nokey=1"]


@pytest.fixture
def media(tmp_path):
    """Invented 'media' files: their first line is what the stand-in ffprobe answers."""
    for name, answer in (("take 1.wav", "2.500000"), ("take 2.wav", "205.430000"),
                         ("-dash.wav", "60.000000"), ("Café \"$HOME\".wav", "0.100000"),
                         ("text.wav", "fail: Invalid data found when processing input"),
                         ("still.png", "N/A")):
        (tmp_path / name).write_text(answer + "\n", encoding="utf-8")
    (tmp_path / "box").mkdir()
    return tmp_path


def test_length_gives_each_playing_time_and_the_total(run, media, ffprobe):
    result = measured(run, media, "length", "take 1.wav", "take 2.wav")
    assert (result.code, result.err) == (0, "")
    assert result.out.splitlines() == ["0:00:02.5  take 1.wav", "0:03:25.4  take 2.wav",
                                       "0:03:27.9  total"]
    assert [call[:-1] for call in ffprobe()] == [ASKED, ASKED]
    assert [call[-1] for call in ffprobe()] == ["take 1.wav", "take 2.wav"]


def test_length_passes_names_as_data_and_a_leading_dash_as_a_path(run, media, ffprobe):
    odd = "Café \"$HOME\".wav"
    result = measured(run, media, "length", "--", "-dash.wav", odd)
    assert result.out.splitlines() == ["0:01:00.0  -dash.wav", f"0:00:00.1  {odd}",
                                       "0:01:00.1  total"]
    assert [call[-1] for call in ffprobe()] == ["./-dash.wav", odd]


def test_length_leaves_out_what_ffprobe_cannot_read_or_time(run, media, ffprobe):
    result = measured(run, media, "length", "text.wav", "take 1.wav", "still.png", "gone.wav",
                      "box")
    assert result.code == 1
    assert result.err.splitlines() == [
        ("measure: text.wav: ffprobe could not read it (text.wav: Invalid data found when "
         "processing input); left out."),
        "measure: still.png: ffprobe gave no playing time; left out.",
        "measure: gone.wav: it does not exist; left out.",
        "measure: box: it is a folder (only size measures a folder); left out.",
    ]
    assert result.out.splitlines() == ["0:00:02.5  take 1.wav", "0:00:02.5  total"]
    assert [call[-1] for call in ffprobe()] == ["text.wav", "take 1.wav", "still.png"]


def test_length_leaves_out_a_file_when_ffprobe_takes_too_long(call, media, ffprobe, monkeypatch):
    import subprocess
    seen = []

    def slow(command, **options):
        seen.append(options["timeout"])
        raise subprocess.TimeoutExpired(command, options["timeout"])
    monkeypatch.chdir(media)
    result = call(measure.main, ["length", "take 1.wav", "--timeout", "2.5"], run=slow)
    assert (result.code, seen) == (1, [2.5])
    assert result.err == "measure: take 1.wav: ffprobe took more than 2.5 seconds; left out.\n"
    assert result.out.splitlines() == ["0:00:00.0  total"]


def test_length_gives_ffprobe_30_seconds_a_file_by_default(call, media, ffprobe, monkeypatch):
    import subprocess
    seen = []

    def watched(command, **options):
        seen.append(options["timeout"])
        return subprocess.run(command, **options)  # noqa: PLW1510 (check=False is in options)
    monkeypatch.chdir(media)
    assert call(measure.main, ["length", "take 1.wav"], run=watched).code == 0
    assert seen == [30]


def test_length_without_ffprobe_says_how_to_get_it(run, media, monkeypatch):
    empty = media / "nothing-here"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    result = measured(run, media, "length", "take 1.wav")
    assert (result.code, result.out) == (1, "")
    assert result.err == ("measure: length needs ffprobe, which is not installed here. It comes "
                          "with ffmpeg (on a Mac: brew install ffmpeg). Nothing was measured.\n")


def test_length_json_gives_the_seconds(run, media, ffprobe):
    data = json.loads(measured(run, media, "length", "take 1.wav", "still.png", "--json").out)
    assert data == {"verb": "length", "items": [{"path": "take 1.wav", "seconds": 2.5}],
                    "total": 2.5,
                    "errors": [{"path": "still.png", "error": "ffprobe gave no playing time"}]}


def test_the_script_runs_as_a_user_runs_it(script, media, ffprobe):
    result = script(CMD, "length", "take 2.wav", cwd=media)
    assert (result.code, result.err) == (0, "")
    assert result.out.splitlines() == ["0:03:25.4  take 2.wav", "0:03:25.4  total"]


# --- 1, 3: symbolic links are not followed --------------------------------------------------------

def test_count_leaves_out_a_symbolic_link(run, recordings):
    os.symlink(recordings / "take 1.wav", recordings / "link.wav")
    assert measured(run, recordings.parent, "count", "takes").out == "4 files in takes\n"


def test_size_of_a_folder_does_not_follow_a_symbolic_link(run, texts):
    (texts / "big").write_bytes(b"b" * 5000)
    os.symlink(texts / "big", texts / "box" / "link")
    result = measured(run, texts, "size", "box")
    assert result.out.splitlines()[0] == "1,234 bytes  box (3 files)"


@pytest.mark.parametrize("root, flags, total", [
    ("takes/old", (), 0),
    ("takes", ("--recursive",), 4),
    ("takes", ("--recursive", "--json"), 4),
])
def test_count_reports_unreadable_folders_and_keeps_the_count(run, recordings, root, flags, total):
    unreadable = recordings / "old"
    unreadable.chmod(0)
    try:
        result = run(CMD, "count", root, *flags, cwd=recordings.parent)
    finally:
        unreadable.chmod(0o755)
    assert result.code == 1
    assert result.err == (f"measure: {root}: takes/old cannot be read "
                          "(permission denied); left out.\n")
    if "--json" in flags:
        assert json.loads(result.out)["files"] == total
    else:
        assert result.out == f"{total} files in {root}\n"


def test_count_uses_full_nanoseconds_for_a_reference_file(run, tmp_path):
    base = 1_800_000_000_000_000_300
    for name, offset in [("marker", 0), ("same", 0), ("before", -1), ("after", 1)]:
        path = tmp_path / name
        path.touch()
        os.utime(path, ns=(base + offset, base + offset))
    result = run(CMD, "count", ".", "--newer-than", "marker", "--json", cwd=tmp_path)
    assert (result.code, result.err) == (0, "")
    assert json.loads(result.out)["newer"] == 1


@pytest.mark.parametrize("flags, total", [((), 0), (("--recursive",), 4)])
def test_count_reports_a_folder_it_may_list_but_not_enter(run, recordings, flags, total):
    folder = recordings / "old"
    folder.chmod(0o444)
    root = "takes" if flags else "takes/old"
    try:
        result = run(CMD, "count", root, *flags, cwd=recordings.parent)
    finally:
        folder.chmod(0o755)
    assert (result.code, result.out) == (1, f"{total} files in {root}\n")
    assert result.err == (f"measure: {root}: takes/old cannot be read "
                          "(permission denied); left out.\n")


def test_count_as_json_says_which_folder_it_could_not_read(run, recordings):
    folder = recordings / "old"
    folder.chmod(0)
    try:
        result = run(CMD, "count", "takes", "--recursive", "--json", cwd=recordings.parent)
    finally:
        folder.chmod(0o755)
    assert result.code == 1
    assert json.loads(result.out)["errors"] == [
        {"path": "takes", "error": "takes/old cannot be read (permission denied)"}]


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_count_passes_over_a_file_that_goes_while_it_counts(run, recordings, monkeypatch):
    real = os.lstat

    def gone(path, **kwargs):
        if str(path).endswith("notes.txt"):
            raise FileNotFoundError(path)
        return real(path, **kwargs)

    monkeypatch.setattr(os, "lstat", gone)
    result = run(CMD, "count", "takes", cwd=recordings.parent)
    assert (result.code, result.out, result.err) == (0, "3 files in takes (1 skipped)\n", "")


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_count_passes_over_a_subfolder_that_goes_while_it_runs(run, recordings, monkeypatch):
    real, gone = os.lstat, []

    def going(path, **kwargs):
        if str(path).endswith("notes.txt") and not gone:
            gone.append(True)
            shutil.rmtree(recordings / "old")
        return real(path, **kwargs)

    monkeypatch.setattr(os, "lstat", going)
    result = run(CMD, "count", "takes", "--recursive", cwd=recordings.parent)
    # the four takes and notes at the top; the one in old/ went before it was reached
    assert (result.code, result.out, result.err) == (0, "4 files in takes (1 skipped)\n", "")


@pytest.mark.xfail(strict=True, reason="waiting for the code")
@pytest.mark.parametrize("flags", [(), ("--json",)])
def test_count_reports_skipped_files_and_subfolders_together(run, recordings, monkeypatch, flags):
    root = recordings.parent
    move_during_walk(monkeypatch, "takes/take 2.wav", root / "moved-file", "lstat",
                     "takes/take 2.wav")
    move_during_walk(monkeypatch, "takes/old", root / "moved-folder", "scandir", "takes/old")
    result = run(CMD, "count", "takes", "--recursive", "--hidden", "--pattern", "*.wav",
                 "--newer-than", "2026-11-27T08:00Z", *flags, cwd=root)
    assert (result.code, result.err) == (0, "")
    if "--json" in flags:
        assert json.loads(result.out) == {
            "verb": "count", "dir": "takes", "files": 2, "newer": 1,
            "newer_than": "2026-11-27T08:00:00Z", "skipped": 2,
        }
    else:
        assert result.out == "2 files in takes (2 skipped); 1 changed after 2026-11-27 08:00:00Z\n"


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_count_reports_skips_alongside_unreadable_folders(run, recordings, monkeypatch):
    root = recordings.parent
    move_during_walk(monkeypatch, "takes/notes.txt", root / "moved", "lstat", "takes/notes.txt")
    folder = recordings / "old"
    folder.chmod(0)
    try:
        result = run(CMD, "count", "takes", "--recursive", "--json", cwd=root)
    finally:
        folder.chmod(0o755)
    reason = "takes/old cannot be read (permission denied)"
    assert (result.code, result.err) == (1, f"measure: takes: {reason}; left out.\n")
    assert json.loads(result.out) == {
        "verb": "count", "dir": "takes", "files": 3, "newer": None, "newer_than": None,
        "skipped": 1, "errors": [{"path": "takes", "error": reason}],
    }
