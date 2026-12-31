"""Compare successive looks at invented files with a dictionary of names and bytes."""

import hashlib
import json
import random
from collections import Counter

from tests.tier2.conftest import snapshot


def _vary(rng, files, step):
    """Return a new version. A key survives a change of name, contents, or both."""
    now = files.copy()
    for key in rng.sample(["book", *(f"fc-{n}" for n in range(15))], rng.randrange(8)):
        if key not in now:
            now[key] = (f"{key} - Draft.md", rng.randbytes(rng.randrange(12)))
            continue
        name, data = now[key]
        if key == "book":
            now[key] = (name, data + b"!")
            continue
        action = rng.choice(["remove", "rename", "edit", "rename and edit"])
        if action == "remove":
            now.pop(key)
        else:
            if "rename" in action:
                name = f"{key} - Title {step}.md"
            if "edit" in action:
                data += b"!"
            now[key] = (name, data)
    return now


def _state(key, previous, current):
    if key not in previous:
        return "new"
    if key not in current:
        return "gone"
    if previous[key][1] != current[key][1]:
        return "changed"
    return "unchanged"


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _check_report(result, previous, current, step):
    expected = {k: _state(k, previous, current) for k in previous.keys() | current.keys()}
    counts = Counter(expected.values())
    code = 0 if counts["unchanged"] == len(expected) else 3
    assert (result.code, result.err) == (code, ""), step
    report = json.loads(result.out)
    assert report["recorded"] is None
    assert report["totals"] == {s: counts[s] for s in ("unchanged", "changed", "new", "gone")}, step
    [book] = report["names"]
    [folder] = report["folders"]
    assert (book["label"], book["path"]) == ("book", "book.txt")
    assert book["sha256"] == _digest(current["book"][1])
    assert book["was"] == (_digest(previous["book"][1]) if expected["book"] == "changed" else None)
    assert folder["count"] == len(current) - 1

    # Folder output omits unchanged keys. Check for duplicates before inferring those keys.
    actual = {"book": book["state"]}
    for item in folder["files"]:
        key = item["key"]
        assert key not in actual and key in expected, (step, item)
        assert item["state"] != "unchanged"
        actual[key] = item["state"]
        assert item["name"] == (current if key in current else previous)[key][0]
        assert item["sha256"] == (_digest(current[key][1]) if key in current else None)
        assert item["was"] == (_digest(previous[key][1]) if key in previous else None)
    for key in current:
        actual.setdefault(key, "unchanged")
    assert actual == expected, step


def test_changes_against_dictionary(tmp_path, run):
    rng = random.Random(20261231)
    records = tmp_path / "records"
    records.mkdir()
    args = ["--records", records, "--name", "book=book.txt", "--folder", "tickets=tasks",
            "--glob", "*.md", "--key", r"^(fc-\d+)", "--json"]
    previous = {}
    current = {"book": ("book.txt", b"Chapter one")}
    for step in range(300):
        # Keep successive trees separate so removed files simply stay in an earlier tree.
        root = tmp_path / str(step)
        (root / "tasks").mkdir(parents=True)
        current = _vary(rng, current, step)
        for key, (name, data) in current.items():
            folder = root if key == "book" else root / "tasks"
            (folder / name).write_bytes(data)

        before = snapshot(root, records)
        result = run("changes", *args, cwd=root)
        assert snapshot(root, records) == before, step
        _check_report(result, previous, current, step)

        if step == 0 or rng.random() < 0.4:
            updated = run("changes", *args, "--update", cwd=root)
            assert (updated.code, updated.err) == (result.code, ""), step
            path = json.loads(updated.out)["recorded"]
            assert path not in before
            after = snapshot(root, records)
            after.pop(path)
            assert after == before, step
            with open(path, encoding="utf-8") as handle:
                record = json.load(handle)
            assert record["folders"]["tickets"]["files"] == {
                k: {"name": name, "sha256": _digest(data)}
                for k, (name, data) in current.items() if k != "book"
            }, step
            previous = current
