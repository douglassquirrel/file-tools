"""Tier 2: changes run as a user runs it (PLAN.md, changes, 1-10)."""

import json
import os
from datetime import datetime, timezone

import pytest

from filetools import changes
from tests.tier2.conftest import sha, snapshot

CMD = "changes"
KEY = r"^(fc-\d+)"


@pytest.fixture
def book(tmp_path):
    """An invented book: a manuscript, a deck, a folder of three tickets (and a hidden file and a
    subfolder that are not looked at), an empty records folder."""
    (tmp_path / "Book.docx").write_bytes(b"manuscript, first version\n")
    (tmp_path / "Art.pptx").write_bytes(b"deck, first version\n")
    tasks = tmp_path / "tasks"
    tasks.mkdir()
    for number, title in ((1, "One"), (2, "Two"), (10, "Ten")):
        (tasks / f"fc-{number} - {title}.md").write_text(f"ticket {number}\n", encoding="utf-8")
    (tasks / ".fc-99 - hidden.md").write_text("hidden\n", encoding="utf-8")
    (tasks / "sub").mkdir()
    (tasks / "sub" / "fc-50 - deeper.md").write_text("deeper\n", encoding="utf-8")
    (tmp_path / "records").mkdir()

    class Book:
        root = tmp_path
        args = ("--records", "records", "--name", "manuscript=Book.docx", "--name",
                "deck=Art.pptx", "--folder", "tickets=tasks", "--glob", "*.md", "--key", KEY)
    return Book


# --- 9: bad arguments, exit 2 ---------------------------------------------------------------------

@pytest.mark.parametrize("args, words", [
    (("--name", "ms=Book.docx"), "required: --records"),
    (("--records", "nowhere", "--name", "ms=Book.docx"), "--records nowhere is not a folder"),
    (("--records", "Book.docx", "--name", "ms=Book.docx"), "--records Book.docx is not a folder"),
    (("--records", "records"), "give at least one --name or --folder"),
    (("--records", "records", "--name", "Book.docx"), "'Book.docx' is not LABEL=PATH"),
    (("--records", "records", "--name", "ms="), "'ms=' is not LABEL=PATH"),
    (("--records", "records", "--name", "ms=Book.docx", "--name", "ms=Art.pptx"),
     "the label ms is used twice"),
    (("--records", "records", "--name", "t=Book.docx", "--folder", "t=tasks", "--glob", "*.md",
      "--key", KEY), "the label t is used twice"),
    (("--records", "records", "--folder", "t=tasks", "--glob", "*.md"),
     "each --folder needs one --glob and one --key, in the same order"),
    (("--records", "records", "--folder", "t=tasks", "--key", KEY),
     "each --folder needs one --glob and one --key, in the same order"),
    (("--records", "records", "--glob", "*.md", "--key", KEY),
     "each --folder needs one --glob and one --key, in the same order"),
    (("--records", "records", "--folder", "t=tasks", "--glob", "sub/*.md", "--key", KEY),
     "--glob sub/*.md must not contain /"),
    (("--records", "records", "--folder", "t=tasks", "--glob", "*.md", "--key", "^(fc-"),
     "--key ^(fc- is not a regular expression"),
    (("--records", "records", "--folder", "t=tasks", "--glob", "*.md", "--key", "^fc-\\d+"),
     "--key ^fc-\\d+ has no group: put the part that names a file in ( )"),
    (("--records", "records", "--name", "ms=Book.docx", "--tidy"), "unrecognized arguments"),
])
def test_bad_arguments_exit_2_with_a_plain_message(run, book, args, words):
    before = snapshot(book.root)
    result = run(CMD, *args, cwd=book.root)
    assert (result.code, result.out) == (2, "")
    assert words in result.err
    assert "Traceback" not in result.err
    assert snapshot(book.root) == before


def test_help_says_what_it_does_and_its_exit_codes(script):
    result = script(CMD, "--help")
    assert result.code == 0
    assert "What changed in a set of files since the last look" in result.out
    assert "Exit codes: 0 nothing changed, 3 something changed, 1 refused, 2 bad arguments." \
        in result.out


# --- 1-7: the runs --------------------------------------------------------------------------------

WHEN = datetime(2026, 11, 28, 6, 54, 12, tzinfo=timezone.utc)


def at(when=WHEN):
    return lambda: when


def short(path):
    return sha(path)[:8]


def test_a_first_run_says_so_lists_every_file_as_new_and_writes_nothing(run, book):
    result = run(CMD, *book.args, cwd=book.root)
    assert result.code == 3
    tasks = book.root / "tasks"
    assert result.out.splitlines() == [
        "last record: none (first run): every file is new",
        f"manuscript  new  {short(book.root / 'Book.docx')}…  Book.docx",
        f"deck        new  {short(book.root / 'Art.pptx')}…  Art.pptx",
        "tickets     3 files  tasks",
        f"  fc-1  new  {short(tasks / 'fc-1 - One.md')}…  fc-1 - One.md",
        f"  fc-2  new  {short(tasks / 'fc-2 - Two.md')}…  fc-2 - Two.md",
        f"  fc-10  new  {short(tasks / 'fc-10 - Ten.md')}…  fc-10 - Ten.md",
        "total: 0 changed, 5 new, 0 gone, 0 unchanged",
    ]
    assert (result.err, os.listdir(book.root / "records")) == ("", [])


def test_update_writes_the_first_record(call, book, monkeypatch):
    monkeypatch.chdir(book.root)
    result = call(changes.main, [*book.args, "--update"], now=at())
    assert result.code == 3
    assert result.out.splitlines()[-1] == f"recorded: {os.path.join('records', 'changes-0001.json')}"
    record = json.loads((book.root / "records" / "changes-0001.json").read_text(encoding="utf-8"))
    tasks = book.root / "tasks"
    assert record == {
        "format": 1,
        "time": "2026-11-28T06:54:12Z",
        "names": {"manuscript": {"path": "Book.docx", "sha256": sha(book.root / "Book.docx")},
                  "deck": {"path": "Art.pptx", "sha256": sha(book.root / "Art.pptx")}},
        "folders": {"tickets": {"path": "tasks", "glob": "*.md", "key": KEY, "files": {
            "fc-1": {"name": "fc-1 - One.md", "sha256": sha(tasks / "fc-1 - One.md")},
            "fc-2": {"name": "fc-2 - Two.md", "sha256": sha(tasks / "fc-2 - Two.md")},
            "fc-10": {"name": "fc-10 - Ten.md", "sha256": sha(tasks / "fc-10 - Ten.md")}}}},
    }


def test_after_an_update_with_nothing_changed_it_says_so_and_exits_0(call, run, book,
                                                                         monkeypatch):
    monkeypatch.chdir(book.root)
    call(changes.main, [*book.args, "--update"], now=at())
    result = run(CMD, *book.args, cwd=book.root)
    assert result.code == 0
    assert result.out.splitlines() == [
        "last record: changes-0001.json, 2026-11-28 06:54Z",
        f"manuscript  unchanged  {short(book.root / 'Book.docx')}…  Book.docx",
        f"deck        unchanged  {short(book.root / 'Art.pptx')}…  Art.pptx",
        "tickets     3 files  tasks",
        "total: 0 changed, 0 new, 0 gone, 5 unchanged",
    ]


def test_a_changed_name_and_changed_new_and_gone_tickets_are_shown(call, run, book, monkeypatch):
    monkeypatch.chdir(book.root)
    call(changes.main, [*book.args, "--update"], now=at())
    was_ms = short(book.root / "Book.docx")
    tasks = book.root / "tasks"
    was_two = short(tasks / "fc-2 - Two.md")
    was_ten = short(tasks / "fc-10 - Ten.md")
    (book.root / "Book.docx").write_bytes(b"manuscript, second version\n")
    (tasks / "fc-2 - Two.md").write_text("ticket 2, edited\n", encoding="utf-8")
    (tasks / "fc-10 - Ten.md").unlink()
    (tasks / "fc-9 - Nine.md").write_text("ticket 9\n", encoding="utf-8")
    result = run(CMD, *book.args, cwd=book.root)
    assert result.code == 3
    assert result.out.splitlines() == [
        "last record: changes-0001.json, 2026-11-28 06:54Z",
        f"manuscript  CHANGED (was {was_ms}…)  {short(book.root / 'Book.docx')}…  Book.docx",
        f"deck        unchanged  {short(book.root / 'Art.pptx')}…  Art.pptx",
        "tickets     3 files  tasks",
        f"  fc-2  CHANGED (was {was_two}…)  {short(tasks / 'fc-2 - Two.md')}…  fc-2 - Two.md",
        f"  fc-9  new  {short(tasks / 'fc-9 - Nine.md')}…  fc-9 - Nine.md",
        f"  fc-10  GONE  {was_ten}…  fc-10 - Ten.md",
        "total: 2 changed, 1 new, 1 gone, 2 unchanged",
    ]


def test_a_ticket_renamed_with_the_same_content_is_unchanged(call, run, book, monkeypatch):
    monkeypatch.chdir(book.root)
    call(changes.main, [*book.args, "--update"], now=at())
    tasks = book.root / "tasks"
    (tasks / "fc-1 - One.md").rename(tasks / "fc-1 - One, with a better title.md")
    result = run(CMD, *book.args, cwd=book.root)
    assert (result.code, result.out.splitlines()[-1]) == (
        0, "total: 0 changed, 0 new, 0 gone, 5 unchanged")


def test_names_in_nfc_and_nfd_are_one_ticket(call, run, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "records").mkdir()
    (tmp_path / "tasks").mkdir()
    (tmp_path / "tasks" / "café-1 - x.md").write_text("same\n", encoding="utf-8")
    args = ["--records", "records", "--folder", "t=tasks", "--glob", "*.md", "--key", r"^(.+?)-"]
    call(changes.main, [*args, "--update"], now=at())
    os.remove(tmp_path / "tasks" / "café-1 - x.md")
    (tmp_path / "tasks" / "café-1 - x.md").write_text("same\n", encoding="utf-8")
    result = run(CMD, *args, cwd=tmp_path)
    assert (result.code, result.out.splitlines()[-1]) == (
        0, "total: 0 changed, 0 new, 0 gone, 1 unchanged")


def test_each_update_writes_the_next_record_and_leaves_the_last_as_it_was(call, book, monkeypatch):
    monkeypatch.chdir(book.root)
    call(changes.main, [*book.args, "--update"], now=at())
    first = sha(book.root / "records" / "changes-0001.json")
    later = datetime(2026, 11, 29, 7, 0, 0, tzinfo=timezone.utc)
    result = call(changes.main, [*book.args, "--update"], now=at(later))
    assert result.code == 0
    assert sorted(os.listdir(book.root / "records")) == ["changes-0001.json", "changes-0002.json"]
    assert sha(book.root / "records" / "changes-0001.json") == first
    second = json.loads((book.root / "records" / "changes-0002.json").read_text(encoding="utf-8"))
    assert second["time"] == "2026-11-29T07:00:00Z"
    assert result.out.splitlines()[0] == "last record: changes-0001.json, 2026-11-28 06:54Z"


def test_the_glob_is_case_sensitive_and_skips_other_names(run, book):
    result = run(CMD, "--records", "records", "--folder", "t=tasks", "--glob", "*.MD", "--key", KEY,
                 cwd=book.root)
    assert result.out.splitlines()[1:] == ["t  0 files  tasks",
                                           "total: 0 changed, 0 new, 0 gone, 0 unchanged"]


def test_json_gives_the_same_facts(call, run, book, monkeypatch):
    monkeypatch.chdir(book.root)
    call(changes.main, [*book.args, "--update"], now=at())
    (book.root / "Art.pptx").write_bytes(b"deck, second version\n")
    was = sha(book.root / "records" / "changes-0001.json")
    result = call(changes.main, [*book.args, "--json", "--update"],
                  now=at(datetime(2026, 11, 29, 7, 0, tzinfo=timezone.utc)))
    assert result.code == 3
    data = json.loads(result.out)
    assert data["last_record"] == os.path.join("records", "changes-0001.json")
    assert data["last_time"] == "2026-11-28T06:54:12Z"
    assert data["recorded"] == os.path.join("records", "changes-0002.json")
    assert [(n["label"], n["state"]) for n in data["names"]] == [
        ("manuscript", "unchanged"), ("deck", "changed")]
    deck = data["names"][1]
    assert (deck["sha256"], deck["was"]) == (
        sha(book.root / "Art.pptx"),
        json.loads((book.root / "records" / "changes-0001.json").read_text())["names"]["deck"][
            "sha256"])
    assert data["folders"] == [{"label": "tickets", "path": "tasks", "count": 3, "files": []}]
    assert data["totals"] == {"changed": 1, "new": 0, "gone": 0, "unchanged": 4}
    assert sha(book.root / "records" / "changes-0001.json") == was


# --- 8: refusals, exit 1, nothing written ---------------------------------------------------------

def refused(run, book, *args, words):
    before = snapshot(book.root)
    result = run(CMD, *args, "--update", cwd=book.root)
    assert (result.code, result.out) == (1, "")
    assert result.err.startswith("changes: ")
    assert words in result.err
    assert "Traceback" not in result.err
    assert snapshot(book.root) == before
    return result


def test_refuses_a_name_that_is_missing(run, book):
    os.remove(book.root / "Art.pptx")
    refused(run, book, *book.args,
            words="the deck file Art.pptx is not there (or is not a file); nothing was written")


def test_refuses_a_name_that_is_a_folder(run, book):
    refused(run, book, "--records", "records", "--name", "ms=tasks",
            words="the ms file tasks is not there (or is not a file)")


def test_refuses_a_link_loop_a_path_through_a_file_and_a_long_name(run, book):
    (book.root / "loop").symlink_to("loop")
    for path in ("loop", "Book.docx/x", "a" * 300):
        result = run(CMD, "--records", "records", "--name", f"ms={path}", "--update",
                     cwd=book.root)
        assert (result.code, result.out) == (1, "")
        assert result.err == (f"changes: the ms file {path} is not there (or is not a file); "
                              "nothing was written. Check the path.\n")
        assert not list((book.root / "records").iterdir())


def test_refuses_a_name_it_cannot_read(run, book):
    before = snapshot(book.root)
    os.chmod(book.root / "Book.docx", 0)
    try:
        result = run(CMD, *book.args, "--update", cwd=book.root)
    finally:
        os.chmod(book.root / "Book.docx", 0o644)
    assert (result.code, result.out) == (1, "")
    assert result.err == ("changes: cannot read Book.docx (permission denied); nothing was "
                          "written. Check its permissions.\n")
    assert snapshot(book.root) == before


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_refuses_a_name_in_a_folder_it_cannot_enter(run, book):
    tasks = book.root / "tasks"
    before = snapshot(book.root)
    tasks.chmod(0o444)
    try:
        result = run(CMD, "--records", "records", "--name", "ticket=tasks/fc-1 - One.md",
                     "--update", cwd=book.root)
    finally:
        tasks.chmod(0o755)
    assert (result.code, result.out) == (1, "")
    assert result.err == ("changes: cannot read tasks/fc-1 - One.md (permission denied); "
                          "nothing was written. Check its permissions.\n")
    assert snapshot(book.root) == before


def test_refuses_a_folder_that_is_not_there(run, book):
    refused(run, book, "--records", "records", "--folder", "t=nowhere", "--glob", "*.md",
            "--key", KEY,
            words="the t folder nowhere is not there (or is not a folder); nothing was written")


def test_refuses_a_folder_it_cannot_read(run, book):
    os.chmod(book.root / "tasks", 0)
    try:
        refused(run, book, *book.args, words="cannot read tasks (permission denied)")
    finally:
        os.chmod(book.root / "tasks", 0o755)


def test_refuses_a_folder_file_the_key_does_not_name(run, book):
    (book.root / "tasks" / "README.md").write_text("about the tickets\n", encoding="utf-8")
    refused(run, book, *book.args,
            words="in tasks, the --key ^(fc-\\d+) does not name README.md; nothing was written. "
                  "Give a --glob that leaves it out, or another --key.")


def test_refuses_two_folder_files_with_one_key(run, book):
    (book.root / "tasks" / "fc-1 - Another.md").write_text("ticket 1 again\n", encoding="utf-8")
    refused(run, book, *book.args,
            words="in tasks, fc-1 - Another.md and fc-1 - One.md have the same key, fc-1; "
                  "nothing was written")


@pytest.mark.parametrize("content", [
    "not json at all",
    "[]",
    '{"format": 2, "time": "2026-11-28T06:54:12Z", "names": {}, "folders": {}}',
    '{"format": 1, "names": {}, "folders": {}}',
    '{"format": 1, "time": "yesterday", "names": {}, "folders": {}}',
    '{"format": 1, "time": "2026-11-28T06:54:12Z", "names": {"ms": {"path": "x"}}, "folders": {}}',
    '{"format": 1, "time": "2026-11-28T06:54:12Z", "names": {"ms": "abc"}, "folders": {}}',
    '{"format": 1, "time": "2026-11-28T06:54:12Z", "names": {}, "folders": {"t": {"files": []}}}',
    ('{"format": 1, "time": "2026-11-28T06:54:12Z", "names": {}, '
     '"folders": {"t": {"files": {"fc-1": {"name": "x"}}}}}'),
    '{"format": 1, "time": "2026-11-28T06:54:12Z", "names": [], "folders": {}}',
    "\udcff",
])
def test_refuses_a_last_record_it_cannot_read(run, book, content):
    path = book.root / "records" / "changes-0001.json"
    path.write_bytes(content.encode("utf-8", "surrogateescape"))
    refused(run, book, *book.args,
            words=f"the last record, {os.path.join('records', 'changes-0001.json')}, cannot be "
                  "read as a record")


def test_refuses_a_last_record_that_is_a_folder(run, book):
    (book.root / "records" / "changes-0001.json").mkdir()
    refused(run, book, *book.args, words="cannot be read as a record")


def test_refuses_to_write_where_the_next_record_has_appeared(run, book, monkeypatch):
    (book.root / "records" / "changes-0001.json").write_text(
        '{"format": 1, "time": "2026-11-28T06:54:12Z", "names": {}, "folders": {}}\n')
    (book.root / "records" / "changes-0002.json").write_text("arrived meanwhile\n")
    monkeypatch.setattr(changes, "last_record", lambda names: "changes-0001.json")
    refused(run, book, *book.args,
            words=f"{os.path.join('records', 'changes-0002.json')} already exists; "
                  "nothing was written over. Run again.")


def test_refuses_to_record_in_a_folder_it_cannot_write(run, book):
    os.chmod(book.root / "records", 0o555)
    try:
        refused(run, book, *book.args,
                words="cannot write in records (permission denied); nothing was recorded")
    finally:
        os.chmod(book.root / "records", 0o755)


# --- 1, 10: what it never does --------------------------------------------------------------------

def test_a_subfolder_whose_name_matches_the_glob_is_not_looked_at(run, book):
    (book.root / "tasks" / "fc-77 - a folder.md").mkdir()
    result = run(CMD, *book.args, cwd=book.root)
    assert "tickets     3 files  tasks" in result.out.splitlines()
    assert "fc-77" not in result.out


def test_an_update_changes_nothing_it_was_given_and_adds_only_the_record(call, book, monkeypatch):
    monkeypatch.chdir(book.root)
    before = snapshot(book.root)
    call(changes.main, [*book.args, "--update"], now=at())
    after = snapshot(book.root)
    added = sorted(set(after) - set(before))
    assert added == [str(book.root / "records" / "changes-0001.json")]
    assert {path: digest for path, digest in after.items() if path in before} == before


def test_files_are_hashed_in_blocks_never_read_whole(run, book, monkeypatch):
    from filetools import facts
    (book.root / "Book.docx").write_bytes(b"x" * (3 << 20))
    sizes = []
    real_open = open

    def watched(path, mode="r", *rest, **named):
        handle = real_open(path, mode, *rest, **named)
        real_read = handle.read

        def read(size=-1):
            sizes.append(size)
            return real_read(size)
        handle.read = read
        return handle
    monkeypatch.setattr(facts, "open", watched, raising=False)
    result = run(CMD, *book.args, cwd=book.root)
    assert result.code == 3
    assert sizes and all(0 < size <= 1 << 20 for size in sizes)


def test_names_with_quotes_dollars_backslashes_newlines_and_accents_are_data(call, tmp_path,
                                                                            monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "records").mkdir()
    (tmp_path / "tasks").mkdir()
    odd = "fc-5 - it's \"$HOME\" \\ <script>é\n.md"
    (tmp_path / "tasks" / odd).write_text("odd\n", encoding="utf-8")
    (tmp_path / "Bök $1.docx").write_bytes(b"book\n")
    args = ["--records", "records", "--name", "bök</script>=Bök $1.docx", "--folder", "t=tasks",
            "--glob", "*", "--key", KEY, "--json", "--update"]
    data = json.loads(call(changes.main, args, now=at()).out)
    assert (data["names"][0]["label"], data["names"][0]["path"]) == ("b\u00f6k</script>",
                                                                      "Bök $1.docx")
    assert data["folders"][0]["files"][0]["name"] == odd
    record = json.loads((tmp_path / "records" / "changes-0001.json").read_text(encoding="utf-8"))
    assert record["folders"]["t"]["files"]["fc-5"]["name"] == odd


def test_the_script_runs_as_a_user_runs_it(script, book):
    result = script(CMD, *book.args, cwd=book.root)
    assert result.code == 3
    assert result.out.splitlines()[0] == "last record: none (first run): every file is new"
    assert result.err == ""


@pytest.mark.parametrize("flags", [(), ("--update",)])
def test_listable_folder_without_search_permission_is_refused(run, book, flags):
    assert run(CMD, *book.args, "--update", cwd=book.root).code == 3
    before = snapshot(book.root)
    tasks = book.root / "tasks"
    tasks.chmod(0o444)
    try:
        result = run(CMD, *book.args, *flags, cwd=book.root)
    finally:
        tasks.chmod(0o755)
    assert (result.code, result.out) == (1, "")
    assert result.err == ("changes: cannot read tasks/fc-1 - One.md (permission denied); "
                          "nothing was written. Check its permissions.\n")
    assert snapshot(book.root) == before


def test_a_folder_entry_with_no_regular_file_is_still_gone(run, book):
    assert run(CMD, *book.args, "--update", cwd=book.root).code == 3
    ticket = book.root / "tasks" / "fc-1 - One.md"
    ticket.unlink()
    ticket.symlink_to(ticket.name)
    result = run(CMD, *book.args, cwd=book.root)
    assert (result.code, result.err) == (3, "")
    assert "fc-1  GONE" in result.out


def test_full_disk_during_record_write_leaves_no_record_and_can_be_retried(
        run, book, monkeypatch):
    import errno

    def full_disk(record, out, **kwargs):
        out.write('{"format":')
        assert not (book.root / "records" / "changes-0001.json").exists()
        raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))

    before = snapshot(book.root)
    with monkeypatch.context() as patch:
        patch.setattr(changes.json, "dump", full_disk)
        result = run(CMD, *book.args, "--update", cwd=book.root)
    assert (result.code, result.out) == (1, "")
    assert result.err.count("\n") == 1 and result.err.startswith("changes: cannot write")
    assert "no space left on device" in result.err
    assert snapshot(book.root) == before
    assert run(CMD, *book.args, "--update", cwd=book.root).code == 3
    assert json.loads((book.root / "records" / "changes-0001.json").read_text())["format"] == 1


def test_names_the_empty_file_it_could_not_remove(run, book, monkeypatch):
    import errno

    def failing(code):
        def fail(*args, **kwargs):
            raise OSError(code, os.strerror(code))
        return fail

    monkeypatch.setattr(os, "link", failing(errno.ENOTSUP))
    monkeypatch.setattr(os, "replace", failing(errno.EIO))
    monkeypatch.setattr(os, "remove", failing(errno.EIO))
    result = run(CMD, *book.args, "--update", cwd=book.root)
    target = os.path.join("records", "changes-0001.json")
    assert (result.code, result.out) == (1, "")
    assert result.err == (
        "changes: cannot write in records (input/output error); nothing was recorded. An empty "
        f"file is left at {target}: move it away.\n")




def failing(code):
    def fail(*args, **kwargs):
        raise OSError(code, os.strerror(code))
    return fail


@pytest.mark.parametrize("name", ["fsync", "link"])
def test_a_full_disk_at_the_flush_or_the_naming_is_called_that(run, book, monkeypatch, name):
    import errno

    before = snapshot(book.root)
    monkeypatch.setattr(os, name, failing(errno.ENOSPC))
    result = run(CMD, *book.args, "--update", cwd=book.root)
    assert (result.code, result.out) == (1, "")
    assert result.err == ("changes: cannot write in records (no space left on device); nothing "
                          "was recorded. Make room, then run again.\n")
    assert snapshot(book.root) == before


def test_says_when_the_records_folder_cannot_be_flushed(run, book, monkeypatch):
    import errno
    import stat

    real = os.fsync

    def folders_fail(descriptor):
        if stat.S_ISDIR(os.fstat(descriptor).st_mode):
            failing(errno.EIO)()
        real(descriptor)

    monkeypatch.setattr(os, "fsync", folders_fail)
    result = run(CMD, *book.args, "--update", cwd=book.root)
    target = os.path.join("records", "changes-0001.json")
    assert (result.code, result.out) == (1, "")
    assert result.err == (
        f"changes: {target} is written, but records could not be flushed to disk (input/output "
        "error): a power cut could still take it away. Check that disk.\n")
    assert (book.root / target).exists()


def test_refuses_a_records_folder_it_may_enter_but_not_list(run, book):
    os.chmod(book.root / "records", 0o100)
    try:
        result = run(CMD, *book.args, cwd=book.root)
    finally:
        os.chmod(book.root / "records", 0o755)
    assert (result.code, result.out) == (1, "")
    assert result.err == ("changes: cannot read records (permission denied); nothing was "
                          "written. Check its permissions.\n")


def test_names_a_file_it_cannot_read_to_its_end(run, book, monkeypatch):
    import errno

    from filetools import facts

    class Failing:
        def __enter__(self):
            return self

        def __exit__(self, *gone):
            pass

        def read(self, *size):
            failing(errno.EIO)()

    def opening(path, mode="r", **kwargs):
        if str(path).endswith("Art.pptx"):
            return Failing()
        return open(path, mode, **kwargs)

    monkeypatch.setattr(facts, "open", opening, raising=False)
    result = run(CMD, *book.args, cwd=book.root)
    assert (result.code, result.out) == (1, "")
    assert result.err == ("changes: cannot read Art.pptx (input/output error); nothing was "
                          "written. Check the disk it is on, then run again.\n")
