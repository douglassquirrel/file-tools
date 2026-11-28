"""Tier 1: the pure parts of changes (PLAN.md, changes, 2, 3, 4, 5, 6)."""

import pytest

from filetools import changes

# --- 3, 6: the records' names ---------------------------------------------------------------------

@pytest.mark.parametrize("names, last", [
    ([], None),
    (["notes.txt", "changes-.json", "changes-12.txt", "other-0001.json"], None),
    (["changes-0001.json"], "changes-0001.json"),
    (["changes-0002.json", "changes-0010.json", "changes-0009.json"], "changes-0010.json"),
    (["changes-9999.json", "changes-10000.json"], "changes-10000.json"),
    (["changes-0003.json", "changes-0003.json.prev", "xchanges-0009.json"], "changes-0003.json"),
])
def test_the_last_record_is_the_highest_number(names, last):
    assert changes.last_record(names) == last


@pytest.mark.parametrize("last, following", [
    (None, "changes-0001.json"),
    ("changes-0001.json", "changes-0002.json"),
    ("changes-0099.json", "changes-0100.json"),
    ("changes-9999.json", "changes-10000.json"),
    ("changes-7.json", "changes-0008.json"),
])
def test_the_next_record_is_one_more_in_at_least_four_figures(last, following):
    assert changes.next_record(last) == following


# --- 9: LABEL=PATH --------------------------------------------------------------------------------

@pytest.mark.parametrize("text, pair", [
    ("manuscript=WranglingAI.docx", ("manuscript", "WranglingAI.docx")),
    ("deck=art/a=b.pptx", ("deck", "art/a=b.pptx")),
    ("tickets=backlog/tasks", ("tickets", "backlog/tasks")),
    ("bok=Böker/Manus 1.docx", ("bok", "Böker/Manus 1.docx")),
])
def test_a_label_and_path_split_at_the_first_equals_sign(text, pair):
    assert changes.label_and_path(text) == pair


@pytest.mark.parametrize("text", ["WranglingAI.docx", "=WranglingAI.docx", "manuscript=", "="])
def test_a_label_and_path_needs_both_sides(text):
    with pytest.raises(ValueError, match="LABEL=PATH"):
        changes.label_and_path(text)


# --- 2: the key -----------------------------------------------------------------------------------

KEY = r"^(fc-\d+)"


@pytest.mark.parametrize("name, key", [
    ("fc-012 - A ticket.md", "fc-012"),
    ("fc-012 - A ticket renamed.md", "fc-012"),
    ("README.md", None),
    ("x fc-012.md", None),
])
def test_the_key_is_the_first_group_of_the_pattern(name, key):
    assert changes.key_of(name, KEY) == key


def test_the_key_is_in_nfc_so_both_spellings_of_a_name_are_one_file():
    nfc, nfd = "café-1.md", "café-1.md"
    assert changes.key_of(nfc, r"^(caf.+?)-") == changes.key_of(nfd, r"^(caf.+?)-") == "café"


def test_an_empty_first_group_is_no_key():
    assert changes.key_of("ticket.md", r"^(\d*)ticket") is None


def test_keys_sort_in_natural_order():
    keys = ["fc-10", "fc-9", "fc-100", "fc-010", "ab", "fc-2"]
    assert sorted(keys, key=changes.natural) == ["ab", "fc-2", "fc-9", "fc-010", "fc-10", "fc-100"]


# --- 3, 4: comparing with the last record ---------------------------------------------------------

A, B, C, D = "a" * 64, "b" * 64, "c" * 64, "d" * 64
TIME = "2026-11-27T18:02:00Z"


def seen(names=(), folders=()):
    """What a run found: names as (label, path, sha256); folders as (label, path, glob, key,
    {key: (name, sha256)})."""
    return list(names), list(folders)


def record_of(names, folders):
    return changes.make_record(TIME, names, folders)


def test_a_record_holds_the_time_each_name_and_each_folder_file():
    names, folders = seen([("ms", "Book.docx", A)],
                          [("tickets", "tasks", "*.md", KEY, {"fc-1": ("fc-1 - One.md", B)})])
    assert record_of(names, folders) == {
        "format": 1,
        "time": TIME,
        "names": {"ms": {"path": "Book.docx", "sha256": A}},
        "folders": {"tickets": {"path": "tasks", "glob": "*.md", "key": KEY,
                                "files": {"fc-1": {"name": "fc-1 - One.md", "sha256": B}}}},
    }


def test_with_no_record_every_file_is_new():
    names, folders = seen([("ms", "Book.docx", A)],
                          [("tickets", "tasks", "*.md", KEY, {"fc-1": ("fc-1 - One.md", B)})])
    result = changes.compare(None, names, folders)
    assert result["names"] == [{"label": "ms", "path": "Book.docx", "state": "new",
                                "sha256": A, "was": None}]
    assert result["folders"] == [{"label": "tickets", "path": "tasks", "count": 1, "files": [
        {"key": "fc-1", "name": "fc-1 - One.md", "state": "new", "sha256": B, "was": None}]}]
    assert result["totals"] == {"changed": 0, "new": 2, "gone": 0, "unchanged": 0}


def test_a_name_is_unchanged_changed_or_new_against_the_record():
    old = record_of([("ms", "Book.docx", A), ("deck", "Art.pptx", B)], [])
    names, folders = seen([("ms", "Book.docx", A), ("deck", "Art.pptx", C),
                           ("colour", "Colour.pptx", D)])
    result = changes.compare(old, names, folders)
    assert [(n["label"], n["state"], n["sha256"], n["was"]) for n in result["names"]] == [
        ("ms", "unchanged", A, None), ("deck", "changed", C, B), ("colour", "new", D, None)]
    assert result["totals"] == {"changed": 1, "new": 1, "gone": 0, "unchanged": 1}


def test_a_label_in_the_record_but_not_given_now_is_not_looked_at():
    old = record_of([("ms", "Book.docx", A), ("deck", "Art.pptx", B)], [])
    result = changes.compare(old, *seen([("ms", "Book.docx", A)]))
    assert [n["label"] for n in result["names"]] == ["ms"]
    assert result["totals"] == {"changed": 0, "new": 0, "gone": 0, "unchanged": 1}


def test_folder_files_are_known_by_key_and_only_the_differences_are_listed():
    old = record_of([], [("tickets", "tasks", "*.md", KEY, {
        "fc-1": ("fc-1 - One.md", A), "fc-2": ("fc-2 - Two.md", B),
        "fc-3": ("fc-3 - Three.md", C), "fc-10": ("fc-10 - Ten.md", D)})])
    now = seen([], [("tickets", "tasks", "*.md", KEY, {
        "fc-1": ("fc-1 - One renamed.md", A),          # renamed, same content
        "fc-2": ("fc-2 - Two renamed.md", C),          # renamed and changed
        "fc-10": ("fc-10 - Ten.md", A),                # changed
        "fc-9": ("fc-9 - Nine.md", D)})])              # new; fc-3 is gone
    result = changes.compare(old, *now)
    folder = result["folders"][0]
    assert folder["count"] == 4
    assert [(f["key"], f["name"], f["state"], f["sha256"], f["was"]) for f in folder["files"]] == [
        ("fc-2", "fc-2 - Two renamed.md", "changed", C, B),
        ("fc-3", "fc-3 - Three.md", "gone", None, C),
        ("fc-9", "fc-9 - Nine.md", "new", D, None),
        ("fc-10", "fc-10 - Ten.md", "changed", A, D),
    ]
    assert result["totals"] == {"changed": 2, "new": 1, "gone": 1, "unchanged": 1}


def test_a_folder_label_not_in_the_record_is_all_new():
    old = record_of([("ms", "Book.docx", A)], [])
    result = changes.compare(old, *seen([], [("tickets", "tasks", "*.md", KEY,
                                              {"fc-1": ("fc-1.md", A)})]))
    assert [f["state"] for f in result["folders"][0]["files"]] == ["new"]


def test_an_empty_folder_counts_nothing():
    result = changes.compare(None, *seen([], [("tickets", "tasks", "*.md", KEY, {})]))
    assert result["folders"] == [{"label": "tickets", "path": "tasks", "count": 0, "files": []}]
    assert result["totals"] == {"changed": 0, "new": 0, "gone": 0, "unchanged": 0}


# --- 5: the text ----------------------------------------------------------------------------------

def test_the_text_gives_the_last_record_each_name_the_folder_differences_and_a_total():
    old = record_of([("manuscript", "Book.docx", A), ("deck", "Art.pptx", B)],
                    [("tickets", "tasks", "*.md", KEY, {"fc-1": ("fc-1 - One.md", A),
                                                        "fc-3": ("fc-3 - Three.md", C)})])
    result = changes.compare(old, *seen(
        [("manuscript", "Book.docx", A), ("deck", "Art.pptx", C)],
        [("tickets", "tasks", "*.md", KEY, {"fc-1": ("fc-1 - One.md", B),
                                            "fc-2": ("fc-2 - Two.md", D)})]))
    assert changes.text_report(result, "changes-0003.json", TIME, None) == [
        "last record: changes-0003.json, 2026-11-27 18:02Z",
        "manuscript  unchanged  aaaaaaaa…  Book.docx",
        "deck        CHANGED (was bbbbbbbb…)  cccccccc…  Art.pptx",
        "tickets     2 files  tasks",
        "  fc-1  CHANGED (was aaaaaaaa…)  bbbbbbbb…  fc-1 - One.md",
        "  fc-2  new  dddddddd…  fc-2 - Two.md",
        "  fc-3  GONE  cccccccc…  fc-3 - Three.md",
        "total: 2 changed, 1 new, 1 gone, 1 unchanged",
    ]


def test_the_text_of_a_first_run_says_so_and_names_the_record_written():
    result = changes.compare(None, *seen([], [("t", "tasks", "*.md", KEY,
                                                {"fc-1": ("fc-1.md", A)})]))
    assert changes.text_report(result, None, None, "records/changes-0001.json") == [
        "last record: none (first run): every file is new",
        "t  1 file  tasks",
        "  fc-1  new  aaaaaaaa…  fc-1.md",
        "total: 0 changed, 1 new, 0 gone, 0 unchanged",
        "recorded: records/changes-0001.json",
    ]
