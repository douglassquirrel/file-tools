"""changes: what changed in a set of files since the last look (PLAN.md, changes)."""

import argparse
import errno
import fnmatch
import json
import os
import re
import stat
import sys
import unicodedata
from datetime import datetime, timezone

from filetools.facts import sha256_of
from filetools.whole import DENIED, EmptyLeft, Unsettled, whole, write_advice

RECORD = re.compile(r"changes-(\d+)\.json")


def last_record(names):
    """The name of the last record among NAMES (the highest number), or None."""
    numbered = [(int(match.group(1)), name) for name in names
                for match in [RECORD.fullmatch(name)] if match]
    return max(numbered)[1] if numbered else None


def next_record(last):
    """The name of the record after LAST (None: the first)."""
    number = int(RECORD.fullmatch(last).group(1)) + 1 if last else 1
    return f"changes-{number:04d}.json"


def label_and_path(text):
    """LABEL=PATH as (LABEL, PATH), split at the first =."""
    label, equals, path = text.partition("=")
    if not (label and equals and path):
        raise ValueError(f"{text!r} is not LABEL=PATH")
    return label, path


def key_of(name, pattern):
    """The first group of PATTERN searched for in NAME, in NFC, or None."""
    match = re.search(pattern, unicodedata.normalize("NFC", name))
    return match.group(1) or None if match else None


def natural(key):
    """A sort key that puts the numbers in KEY in numeric order."""
    parts = re.split(r"(\d+)", key)
    return [int(part) if index % 2 else part for index, part in enumerate(parts)], key


def make_record(time, names, folders):
    """The record of what a run found: TIME (UTC text), NAMES and FOLDERS as compare takes them."""
    return {
        "format": 1,
        "time": time,
        "names": {label: {"path": path, "sha256": digest} for label, path, digest in names},
        "folders": {label: {"path": path, "glob": glob, "key": key,
                            "files": {k: {"name": name, "sha256": digest}
                                      for k, (name, digest) in files.items()}}
                    for label, path, glob, key, files in folders},
    }


def compare(record, names, folders):
    """Each file's state against RECORD (None: no record yet)."""
    record = record or {"names": {}, "folders": {}}
    totals = {"changed": 0, "new": 0, "gone": 0, "unchanged": 0}

    def state(now, then):
        """The state of a file whose SHA-256 is NOW (None: gone) and was THEN (None: new)."""
        found = ("new" if then is None else "gone" if now is None
                 else "unchanged" if now == then else "changed")
        totals[found] += 1
        return found, (None if found in ("new", "unchanged") else then)

    shown_names = []
    for label, path, digest in names:
        then = record["names"].get(label, {}).get("sha256")
        found, was = state(digest, then)
        shown_names.append({"label": label, "path": path, "state": found, "sha256": digest,
                            "was": was})
    shown_folders = []
    for label, path, _glob, _key, files in folders:
        before = record["folders"].get(label, {}).get("files", {})
        listed = []
        for key in sorted(set(files) | set(before), key=natural):
            name, digest = files.get(key) or (before[key]["name"], None)
            found, was = state(digest, before.get(key, {}).get("sha256"))
            if found != "unchanged":
                listed.append({"key": key, "name": name, "state": found, "sha256": digest,
                               "was": was})
        shown_folders.append({"label": label, "path": path, "count": len(files), "files": listed})
    return {"names": shown_names, "folders": shown_folders, "totals": totals}


def text_report(result, last, last_time, recorded):
    """The lines changes prints for RESULT (from compare)."""
    def shown(item):
        short = (item["sha256"] or item["was"])[:8] + "…"
        if item["state"] == "changed":
            return f"CHANGED (was {item['was'][:8]}…)  {short}"
        return f"{'GONE' if item['state'] == 'gone' else item['state']}  {short}"

    if last:
        lines = [f"last record: {last}, {last_time[:10]} {last_time[11:16]}Z"]
    else:
        lines = ["last record: none (first run): every file is new"]
    width = max([len(n["label"]) for n in result["names"]]
                + [len(f["label"]) for f in result["folders"]] + [0])
    for name in result["names"]:
        lines.append(f"{name['label']:<{width}}  {shown(name)}  {name['path']}")
    for folder in result["folders"]:
        files = "1 file" if folder["count"] == 1 else f"{folder['count']} files"
        lines.append(f"{folder['label']:<{width}}  {files}  {folder['path']}")
        lines.extend(f"  {item['key']}  {shown(item)}  {item['name']}" for item in folder["files"])
    totals = result["totals"]
    lines.append(f"total: {totals['changed']} changed, {totals['new']} new, {totals['gone']} gone, "
                 f"{totals['unchanged']} unchanged")
    if recorded:
        lines.append(f"recorded: {recorded}")
    return lines


HELP = """What changed in a set of files since the last look.

Each --name file, and each file directly in a --folder whose name matches its --glob, is hashed
(SHA-256) and compared with the last record in the --records folder: unchanged, CHANGED, new or
GONE. A folder's files are known by --key, a regular expression whose first group names a file
(^(fc-\\d+) for fc-012 - A ticket.md), so a file renamed with the same key is the same file.
The nth --folder goes with the nth --glob and the nth --key.

Without --update it only reads. With --update it writes the next record, changes-0001.json and
on, as a new file in the --records folder. Nothing else is ever written, moved or deleted.
Exit codes: 0 nothing changed, 3 something changed, 1 refused, 2 bad arguments."""


def _parser():
    parser = argparse.ArgumentParser(prog="changes", description=HELP,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--records", metavar="DIR", required=True,
                        help="the folder of records (changes-0001.json and on)")
    parser.add_argument("--name", metavar="LABEL=PATH", action="append", default=[],
                        help="a file to look at, under a label; may be given again")
    parser.add_argument("--folder", metavar="LABEL=DIR", action="append", default=[],
                        help="a folder whose files to look at (not its subfolders)")
    parser.add_argument("--glob", metavar="PATTERN", action="append", default=[],
                        help="which of the folder's files, by name (*.md)")
    parser.add_argument("--key", metavar="REGEX", action="append", default=[],
                        help="what names a folder's file: the first group of REGEX in its name")
    parser.add_argument("--update", action="store_true",
                        help="write the next record (without it, nothing is written)")
    parser.add_argument("--json", action="store_true",
                        help="print the same facts as one JSON object instead of the text")
    return parser


def _arguments(argv):
    parser = _parser()
    args = parser.parse_args(argv)
    if not os.path.isdir(args.records):
        parser.error(f"--records {args.records} is not a folder")
    if not len(args.folder) == len(args.glob) == len(args.key):
        parser.error("each --folder needs one --glob and one --key, in the same order")
    if not (args.name or args.folder):
        parser.error("give at least one --name or --folder")
    try:
        args.name = [label_and_path(text) for text in args.name]
        args.folder = [label_and_path(text) for text in args.folder]
    except ValueError as problem:
        parser.error(str(problem))
    labels = [label for label, _ in args.name + args.folder]
    for label in labels:
        if labels.count(label) > 1:
            parser.error(f"the label {label} is used twice")
    for glob in args.glob:
        if "/" in glob:
            parser.error(f"--glob {glob} must not contain /")
    for key in args.key:
        try:
            groups = re.compile(key).groups
        except re.error:
            parser.error(f"--key {key} is not a regular expression")
        if not groups:
            parser.error(f"--key {key} has no group: put the part that names a file in ( )")
    return args


class Refused(Exception):
    """A refusal: its text goes to stderr after "changes: ", and the exit is 1."""


def _look_at_names(names):
    found = []
    for label, path in names:
        try:
            regular = stat.S_ISREG(os.stat(path).st_mode)
        except OSError as problem:
            if problem.errno not in (errno.ENOENT, errno.ENOTDIR, errno.ELOOP, errno.ENAMETOOLONG):
                raise
            regular = False
        if not regular:
            raise Refused(f"the {label} file {path} is not there (or is not a file); "
                          "nothing was written. Check the path.")
        found.append((label, path, sha256_of(path)))
    return found


def _look_at_folders(folders, globs, keys):
    found = []
    for (label, path), glob, key in zip(folders, globs, keys):
        if not os.path.isdir(path):
            raise Refused(f"the {label} folder {path} is not there (or is not a folder); "
                          "nothing was written. Check the path.")
        files = {}
        for name in sorted(os.listdir(path)):
            if name.startswith(".") or not fnmatch.fnmatchcase(name, glob):
                continue
            full = os.path.join(path, name)
            try:
                info = os.stat(full)
            except OSError as problem:
                if problem.errno in (errno.ENOENT, errno.ENOTDIR, errno.ELOOP):
                    continue
                raise
            if not stat.S_ISREG(info.st_mode):
                continue
            k = key_of(name, key)
            if k is None:
                raise Refused(f"in {path}, the --key {key} does not name {name}; nothing was "
                              "written. Give a --glob that leaves it out, or another --key.")
            if k in files:
                raise Refused(f"in {path}, {files[k][0]} and {name} have the same key, {k}; "
                              "nothing was written. Rename one, or give another --key.")
            files[k] = (name, sha256_of(full))
        found.append((label, path, glob, key, files))
    return found


TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")


def _shape(record):
    """None if RECORD has the shape of a record (PLAN.md, changes, 3); otherwise what is wrong."""
    def hashed(entry, *fields):
        return isinstance(entry, dict) and all(isinstance(entry.get(f), str) for f in fields)

    if not isinstance(record, dict):
        return "it is not a JSON object"
    if record.get("format") != 1:
        return "its format is not 1"
    if not isinstance(record.get("time"), str) or not TIME.fullmatch(record["time"]):
        return "it has no time in the form 2026-11-28T06:54:12Z"
    names, folders = record.get("names"), record.get("folders")
    if not (isinstance(names, dict) and all(hashed(e, "sha256") for e in names.values())):
        return "its names are not label: path and SHA-256"
    if not (isinstance(folders, dict) and all(
            isinstance(f, dict) and isinstance(f.get("files"), dict)
            and all(hashed(e, "name", "sha256") for e in f["files"].values())
            for f in folders.values())):
        return "its folders are not label: files by key, each with name and SHA-256"
    return None


def _read_record(path):
    try:
        with open(path, encoding="utf-8") as handle:
            record = json.load(handle)
        wrong = _shape(record)
    except (OSError, UnicodeDecodeError, ValueError) as problem:
        wrong = (os.strerror(problem.errno).lower() if isinstance(problem, OSError)
                 else "it is not JSON")
    if wrong:
        raise Refused(f"the last record, {path}, cannot be read as a record ({wrong}); nothing "
                      "was written. Look at it, and move it aside if it is not a record.")
    return record


def _write_record(folder, last, record):
    target = os.path.join(folder, next_record(last))
    try:
        with whole(target) as part:
            try:
                with open(part, "w", encoding="utf-8") as out:
                    json.dump(record, out, ensure_ascii=False, indent=1)
                    out.write("\n")
            except OSError as problem:
                raise Refused(f"cannot write {target} ({os.strerror(problem.errno).lower()}); "
                              "nothing was recorded.") from None
    except FileExistsError:
        raise Refused(f"{target} already exists; nothing was written over. Run again.") from None
    except EmptyLeft as problem:
        raise Refused(f"cannot write in {folder} ({os.strerror(problem.errno).lower()}); nothing "
                      f"was recorded. An empty file is left at {target}: move it away.") from None
    except Unsettled as problem:
        raise Refused(f"{target} is written, but {folder} could not be flushed to disk "
                      f"({os.strerror(problem.errno).lower()}): a power cut could still take it "
                      "away. Check that disk.") from None
    except OSError as problem:
        raise Refused(f"cannot write in {folder} ({os.strerror(problem.errno).lower()}); nothing "
                      f"was recorded. {write_advice(problem)}") from None
    return target


def main(argv=None, now=None):
    """The command: ARGV as typed; NOW, a function giving the time (UTC), injected in tests."""
    args = _arguments(sys.argv[1:] if argv is None else argv)
    now = now or (lambda: datetime.now(timezone.utc))
    try:
        try:
            names = _look_at_names(args.name)
            folders = _look_at_folders(args.folder, args.glob, args.key)
            last = last_record(os.listdir(args.records))
        except OSError as problem:
            advice = ("Check its permissions." if problem.errno in DENIED else
                      "Check the disk it is on, then run again.")
            raise Refused(f"cannot read {problem.filename} "
                          f"({os.strerror(problem.errno).lower()}); nothing was written. "
                          f"{advice}") from None
        record = _read_record(os.path.join(args.records, last)) if last else None
        result = compare(record, names, folders)
        recorded = None
        if args.update:
            time = now().astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            recorded = _write_record(args.records, last, make_record(time, names, folders))
    except Refused as refusal:
        print(f"changes: {refusal}", file=sys.stderr)
        return 1
    last_path = os.path.join(args.records, last) if last else None
    last_time = record["time"] if record else None
    if args.json:
        print(json.dumps(dict(result, last_record=last_path, last_time=last_time,
                              recorded=recorded), ensure_ascii=False))
    else:
        print("\n".join(text_report(result, last, last_time, recorded)))
    totals = result["totals"]
    return 3 if totals["changed"] or totals["new"] or totals["gone"] else 0
