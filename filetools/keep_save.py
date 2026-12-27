"""keep-save: the bookkeeping around a checked save of a file (PLAN.md, keep-save)."""

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from filetools.copies import last_copy, next_copy
from filetools.facts import (
    ReadFailed,
    arrival,
    arrival_problem,
    blocks,
    core_properties,
    is_office,
    local_time,
    sha256_of,
    sha256_stream,
    thousands,
    zip_arrival,
)
from filetools.whole import DENIED, EmptyLeft, Unsettled, whole, write_advice


def gather(file, copies, prefix, start, source=None):
    """The facts of FILE (a path as given) and of the numbered copies in the folder COPIES."""
    if source is None:
        info = os.stat(file)
        digest = sha256_of(file)
    else:
        info = os.fstat(source.fileno())
        source.seek(0)
        digest = sha256_stream(source, file)
    props = core_properties(file, source) or {}
    ext = os.path.splitext(file)[1]
    with os.scandir(copies) as entries:
        names = [entry.name for entry in entries if entry.is_file(follow_symlinks=False)]
    last = last_copy(names, prefix, ext)
    last_path = os.path.join(copies, last) if last else None
    last_info = os.stat(last_path) if last_path else None
    return {
        "file": file,
        "sha256": digest,
        "sha256_short": digest[:8],
        "size": info.st_size,
        "file_time": datetime.fromtimestamp(info.st_mtime, timezone.utc),
        "office": is_office(file),
        "revision": props.get("revision"),
        "modified": props.get("modified"),
        "modified_by": props.get("modified_by"),
        "last_copy": last_path,
        "identical_to_last": (sha256_of(last_path) == digest) if last_path else None,
        "last_copy_empty": (last_info.st_size == 0) if last_path else None,
        "last_copy_same_file": os.path.samestat(info, last_info) if last_path else None,
        "next_copy": os.path.join(copies, next_copy(last, prefix, ext, start)),
    }


def _has_props(facts):
    return any(facts[key] is not None for key in ("revision", "modified", "modified_by"))


def text_report(facts, zone):
    lines = [
        f"file:        {facts['file']}",
        "arrived:     yes",
        f"sha256:      {facts['sha256']}",
        f"cited as:    {facts['sha256_short']}…",
        f"size:        {thousands(facts['size'])} bytes",
        f"file time:   {local_time(facts['file_time'], zone)} {zone}",
    ]
    if facts["office"] and not _has_props(facts):
        lines.append("properties:  none readable in docProps/core.xml")
    elif facts["office"]:
        if facts["revision"] is not None:
            lines.append(f"revision:    {facts['revision']}")
        saved = (f"{local_time(facts['modified'], zone)} {zone}" if facts["modified"]
                 else "unknown")
        if facts["modified_by"]:
            saved += f", by {facts['modified_by']}"
        lines.append(f"saved:       {saved}")
    if facts["last_copy"] is None:
        lines.append("last copy:   none")
    elif facts["last_copy_empty"]:
        lines.append(f"last copy:   {facts['last_copy']} (EMPTY: 0 bytes, no copy)")
    elif facts["last_copy_same_file"]:
        lines.append(f"last copy:   {facts['last_copy']} (the same file as this one: no second "
                     "copy)")
    elif facts["identical_to_last"]:
        lines.append(f"last copy:   {facts['last_copy']} (identical: this file is already kept)")
    else:
        lines.append(f"last copy:   {facts['last_copy']} (differs)")
    lines.append(f"next copy:   {facts['next_copy']}")
    return lines


def diary_line(facts, kept, zone):
    saved = local_time(facts["modified"] or facts["file_time"], zone)[-5:]
    revision = f"revision {facts['revision']}, " if facts["revision"] is not None else ""
    return (f"`{facts['file']}` saved {saved}, SHA-256 `{facts['sha256_short']}…`, {revision}"
            f"{thousands(facts['size'])} bytes. Kept as `{kept}`.")


def json_report(facts, zone, kept=None, diary=None):
    def iso(when):
        return when.astimezone(ZoneInfo(zone)).isoformat(timespec="seconds") if when else None

    data = dict(facts, arrived=True, zone=zone, file_time=iso(facts["file_time"]),
                modified=iso(facts["modified"]))
    if kept is not None:
        data.update(kept=kept, diary=diary)
    return json.dumps(data, ensure_ascii=False)



def copy_new(source, part):
    """Copy the open save SOURCE, from its start, into the part file PART."""
    source.seek(0)
    with open(part, "wb") as out:
        out.writelines(blocks(source, getattr(source, "name", "the save")))


class Refused(Exception):
    """A refusal or a failure: its text goes to stderr after "keep-save: ", and the exit is 1."""


HELP = """The bookkeeping around a checked save of a file.

  status  has FILE fully arrived, what are its facts (SHA-256, size, times, and for an
          Office file its revision), and is it the same as the last numbered copy in DIR?
  keep    all that, then copy FILE into DIR as the next numbered copy (ms241.docx ->
          ms242.docx), check the copy, and print the line for the diary.

Nothing given is ever written over, moved or deleted.
Exit codes: 0 done, 1 refused or not arrived, 2 bad arguments."""


def _parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("file", metavar="FILE", help="the saved file")
    common.add_argument("--copies", metavar="DIR", required=True,
                        help="the folder of numbered copies")
    common.add_argument("--prefix", default="ms",
                        help="the copies' names before the number (default: ms)")
    common.add_argument("--start", type=int, default=1,
                        help="the first number when DIR has no copies yet (default: 1)")
    common.add_argument("--tz", default="Europe/London", metavar="ZONE",
                        help="the time zone times are shown in (default: Europe/London)")
    common.add_argument("--json", action="store_true",
                        help="print the facts as one JSON object instead of text")
    parser = argparse.ArgumentParser(prog="keep-save", description=HELP,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    verbs = parser.add_subparsers(dest="verb", required=True)
    status = verbs.add_parser("status", parents=[common],
                              help="say whether FILE has arrived and give its facts; "
                                   "writes nothing")
    status.add_argument("--wait", type=float, default=0, metavar="SECONDS",
                        help="look again every 2 seconds until FILE has arrived, for up "
                             "to SECONDS")
    keep = verbs.add_parser("keep", parents=[common],
                            help="as status, then keep FILE as the next numbered copy")
    keep.add_argument("--check-sha", metavar="HEX",
                      help="refuse unless FILE's SHA-256 starts with HEX (the save checked)")
    return parser, {"status": status, "keep": keep}


def _arguments(argv):
    parser, verbs = _parser()
    args = parser.parse_args(argv)
    error = verbs[args.verb].error
    if not os.path.isdir(args.copies):
        error(f"the copies folder {args.copies} is not a folder")
    if not args.prefix:
        error("--prefix must not be empty")
    if "/" in args.prefix or os.sep in args.prefix:
        error("--prefix must not contain /")
    if args.start < 0:
        error("--start must be 0 or more")
    if getattr(args, "wait", 0) < 0:
        error("--wait must be 0 or more seconds")
    try:
        ZoneInfo(args.tz)
    except (ZoneInfoNotFoundError, ValueError):
        error(f"--tz {args.tz} is not a time zone (try Europe/London or UTC)")
    check = getattr(args, "check_sha", None)
    if check is not None and not re.fullmatch(r"[0-9a-fA-F]{1,64}", check):
        error("--check-sha must be 1 to 64 hexadecimal characters")
    return args


def _await(file, wait, clock, sleep):
    """Look for FILE until it has arrived or WAIT seconds have gone; refuse if it never does."""
    reason = arrival(file)
    deadline = clock() + wait
    while reason and wait:
        left = deadline - clock()
        if left <= 0:
            break
        sleep(min(2, left))
        reason = arrival(file)
    if reason:
        _not_arrived(file, reason, wait)


def _not_arrived(file, reason, wait=0):
    waited = f" after waiting {wait:g} seconds" if wait else ""
    end = "" if reason.endswith("?") else "."
    raise Refused(f"{file} has not arrived{waited}: {reason}{end}")


def _save_info(file):
    try:
        return os.stat(file)
    except FileNotFoundError:
        return None


def _state(info):
    if info is not None:
        return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _check_save(file, state, source=None):
    if (_state(_save_info(file)) != state
            or (source is not None and _state(os.fstat(source.fileno())) != state)):
        raise Refused(f"not kept: {file} changed while it was being checked. Run again.")


def _open_save(path, flags):
    return os.open(path, flags | os.O_NONBLOCK)


def _keep_save(args):
    file = args.file
    info = _save_info(file)
    reason = arrival_problem(info)
    if reason:
        _not_arrived(file, reason)
    state = _state(info)
    try:
        with open(file, "rb", opener=_open_save) as source:
            _check_save(file, state, source)
            reason = zip_arrival(file, source)
            _check_save(file, state, source)
            if reason:
                _not_arrived(file, reason)
            facts = gather(file, args.copies, args.prefix, args.start, source)
            _check_save(file, state, source)
            return facts, _keep(args, facts, source, state)
    except OSError:
        _check_save(file, state)
        raise


def _taken(target):
    """The refusal when something has the next copy's name: a numbered copy that has appeared
    since the folder was listed (another run's), or something else."""
    folder, name = os.path.split(target)
    with os.scandir(folder or ".") as entries:
        copy = any(e.name == name and e.is_file(follow_symlinks=False) for e in entries)
    advice = "Run again." if copy else "Move it aside, or keep with another --prefix."
    return f"not kept: {target} already exists; nothing was written over. {advice}"


def _keep(args, facts, source, state):
    file, target = args.file, facts["next_copy"]
    if args.check_sha and not facts["sha256"].startswith(args.check_sha.lower()):
        raise Refused(f"not kept: {file}'s SHA-256 is {facts['sha256_short']}…, which does not "
                      f"start with {args.check_sha}; it may have changed since it was checked. "
                      "Check it again.")
    if facts["last_copy_same_file"]:
        raise Refused(f"not kept: {file} and the last copy, {facts['last_copy']}, are the same "
                      "file, so there is no second copy. Keep into another folder (--copies) or "
                      "with another --prefix.")
    if facts["identical_to_last"]:
        raise Refused(f"not kept: {file} is identical to the last copy, {facts['last_copy']}; "
                      "there is nothing new to keep.")
    if os.path.lexists(target):
        raise Refused(_taken(target))
    try:
        with whole(target) as part:
            copy_new(source, part)
            digest = sha256_of(part)
            _check_save(file, state, source)
            if digest != facts["sha256"]:
                raise Refused(f"not kept: the copy {target} did not match {file} (did it change "
                              "while being copied?); the copy was removed. Try again.")
    except FileExistsError:
        _check_save(file, state, source)
        raise Refused(_taken(target)) from None
    except EmptyLeft as problem:
        raise Refused(f"not kept: cannot write in {args.copies} "
                      f"({os.strerror(problem.errno).lower()}). An empty file is left at "
                      f"{target}: it is no copy; move it away.") from None
    except Unsettled as problem:
        raise Refused(f"{target} is written and checked, but {args.copies} could not be flushed "
                      f"to disk ({os.strerror(problem.errno).lower()}): a power cut could still "
                      "take it away. Check that disk.") from None
    except ReadFailed as problem:
        if problem.filename == file:
            raise  # the save: main() says what could not be read
        _check_save(file, state, source)
        raise Refused(f"not kept: the copy in {args.copies} could not be read back "
                      f"({os.strerror(problem.errno).lower()}); it was removed. Check that disk, "
                      "then run again.") from None
    except OSError as problem:
        _check_save(file, state, source)
        raise Refused(f"not kept: cannot write in {args.copies} "
                      f"({os.strerror(problem.errno).lower()}). {write_advice(problem)}") from None
    return target


def main(argv=None, clock=None, sleep=None):
    args = _arguments(sys.argv[1:] if argv is None else argv)
    try:
        try:
            if args.verb == "keep":
                facts, kept = _keep_save(args)
            else:
                _await(args.file, args.wait, clock or time.monotonic, sleep or time.sleep)
                facts = gather(args.file, args.copies, args.prefix, args.start)
                kept = None
        except OSError as problem:
            advice = ("Check its permissions." if problem.errno in DENIED else
                      "Check that it has arrived whole, and the disk it is on, then run again.")
            raise Refused(f"cannot read {problem.filename or args.file} "
                          f"({os.strerror(problem.errno).lower()}). {advice}") from None
    except Refused as refusal:
        print(f"keep-save: {refusal}", file=sys.stderr)
        return 1
    diary = diary_line(facts, kept, args.tz) if kept else None
    if args.json:
        print(json_report(facts, args.tz, kept=kept, diary=diary))
    else:
        print("\n".join(text_report(facts, args.tz)))
        if kept:
            print(f"kept:        {kept} (SHA-256 of the copy checked)")
            print(diary)
    return 0
