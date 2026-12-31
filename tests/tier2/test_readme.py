"""Run the README transcripts offline, including the two abbreviated examples."""

import os
import re
import shlex
from datetime import datetime, timezone
from pathlib import Path

from filetools import changes
from tests.tier2.conftest import make_docx, sha, snapshot

README = Path(__file__).resolve().parents[2] / "README.md"


def examples(program, count):
    text = README.read_text(encoding="utf-8")
    found = []
    for block in re.findall(r"^```[^\n]*\n(\$ .*?)\n```$", text, re.MULTILINE | re.DOTALL):
        for example in block[2:].split("\n\n$ "):
            command, expected = example.split("\n", 1)
            name, *args = shlex.split(command)
            assert name in ("keep-save", "changes", "measure")
            for arg in args:
                path = Path(arg.split("=", 1)[-1])
                assert not path.is_absolute() and ".." not in path.parts, command
            if name == program:
                found.append((args, expected + "\n"))
    assert len(found) == count
    return found


def test_keep_save(tmp_path, run):
    (tmp_path / "compare").mkdir()
    make_docx(tmp_path / "compare/ms02.docx")
    book = make_docx(tmp_path / "Book.docx", revision="3", modified="2026-11-14T10:05:00Z",
                     body="<document />")
    stamp = datetime(2026, 11, 14, 10, 5, 20, tzinfo=timezone.utc).timestamp()
    os.utime(book, (stamp, stamp))

    # Zip timestamps change the digest. Use the real hash of this test's save throughout.
    digest = sha(book)
    printed = "997b546cc6707227598f9d610609b90a202a7df5f620d80b5721611dd6adad1c"
    status, keep, after = examples("keep-save", 3)
    for args, expected in (status, keep, after):
        if args[0] == "keep":
            assert args[-2:] == ["--check-sha", printed[:8]]
            args[-1] = digest[:8]
            expected = expected.replace("…the status lines…\n", status[1])
        expected = expected.replace(printed, digest).replace(printed[:8], digest[:8])
        before = snapshot(tmp_path)
        result = run("keep-save", *args)
        assert (result.code, result.err) == (0, "")
        assert result.out == expected
        if args[0] == "keep":
            before[str(tmp_path / "compare/ms03.docx")] = digest
        assert snapshot(tmp_path) == before


def test_changes(tmp_path, monkeypatch, call):
    monkeypatch.chdir(tmp_path)
    Path("records").mkdir()
    Path("tasks").mkdir()
    hashes = {}

    def write(name, content, printed):
        path = Path(name)
        path.write_text(content, encoding="utf-8")
        hashes[printed + "…"] = sha(path)[:8] + "…"

    write("Book.docx", "first draft", "9dfdbc97")
    write("Art.pptx", "art", "dcf309f0")
    write("tasks/fc-1 - Set up.md", "setup", "2c8b08da")
    write("tasks/fc-2 - Draft chapter 1.md", "draft", "27dd8ed4")
    write("tasks/fc-10 - Index.md", "index", "6db0f6e1")
    first, update, edited = examples("changes", 3)
    assert update[0] == [*first[0], "--update"]
    for args, expected in (first, update, edited):
        if args is edited[0]:
            assert " ".join(args) == "…the same, without --update, after the edits…"
            args = first[0]
            write("Book.docx", "second draft", "f213a950")
            Path("tasks/fc-1 - Set up.md").rename("tasks/fc-1 - Setup done.md")
            write("tasks/fc-2 - Draft chapter 1.md", "revised", "63acbc07")
            Path("tasks/fc-10 - Index.md").rename("archived.md")
            write("tasks/fc-9 - Permissions.md", "rights", "9257872a")
        for printed, actual in hashes.items():
            expected = expected.replace(printed, actual)
        before = snapshot(tmp_path)
        result = call(changes.main, args,
                      now=lambda: datetime(2026, 11, 28, 7, 1, tzinfo=timezone.utc))
        assert (result.code, result.err) == (3, "")
        assert result.out == expected
        if "--update" in args:
            record = tmp_path / "records/changes-0001.json"
            before[str(record)] = sha(record)
        assert snapshot(tmp_path) == before


def test_measure(tmp_path, run, ffprobe):
    takes = tmp_path / "takes"
    (takes / "old").mkdir(parents=True)
    (takes / "notes.txt").write_bytes(b"Take one is short.\nTake two is much longer")
    (takes / ".hidden").write_bytes(b"x")
    (takes / "old/first.wav").write_bytes(b"old")
    for name, size, minute in [("notes.txt", 42, 0), ("take 1.wav", 220_000, 31),
                               ("take 2.wav", 8_622_281, 32)]:
        if name.endswith(".wav"):
            with (takes / name).open("xb") as file:
                file.truncate(size)
        stamp = datetime(2026, 11, 27, 8, minute, tzinfo=timezone.utc).timestamp()
        os.utime(takes / name, (stamp, stamp))

    # The ffprobe stand-in reads its answer from each file's first line.
    probe = tmp_path / "probe"
    (probe / "takes").mkdir(parents=True)
    (probe / "takes/take 1.wav").write_bytes(b"2.520000\n")
    (probe / "takes/take 2.wav").write_bytes(b"95.240000\n")
    (probe / "takes/notes.txt").write_bytes(b"fail: Invalid data found when processing input\n")
    before = snapshot(tmp_path)
    for args, expected in examples("measure", 6):
        length = args[0] == "length"
        result = run("measure", *args, cwd=probe if length else tmp_path)
        assert result.code == (1 if length else 0)
        error = ""
        if length:
            error, expected = expected.split("\n", 1)
            error += "\n"
        assert (result.err, result.out) == (error, expected), args
        assert snapshot(tmp_path) == before
    assert len(ffprobe()) == 3
