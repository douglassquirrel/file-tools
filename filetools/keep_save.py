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
from filetools.facts import arrival, core_properties, is_office, local_time, sha256_of, thousands


def gather(file, copies, prefix, start):
    """The facts of FILE (a path as given) and of the numbered copies in the folder COPIES."""
    info = os.stat(file)
    digest = sha256_of(file)
    props = core_properties(file) or {}
    ext = os.path.splitext(file)[1]
    names = [name for name in os.listdir(copies)
             if os.path.isfile(os.path.join(copies, name))]
    last = last_copy(names, prefix, ext)
    last_path = os.path.join(copies, last) if last else None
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



def copy_new(source, target):
    """Copy SOURCE to TARGET, creating TARGET only if it does not exist; if the copy fails part
    way, remove the part written (only ever this new file)."""
    descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    try:
        with os.fdopen(descriptor, "wb") as out, open(source, "rb") as inp:
            for block in iter(lambda: inp.read(1 << 20), b""):
                out.write(block)
    except BaseException:
        os.remove(target)
        raise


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
        waited = f" after waiting {wait:g} seconds" if wait else ""
        end = "" if reason.endswith("?") else "."
        raise Refused(f"{file} has not arrived{waited}: {reason}{end}")


def _keep(args, facts):
    file, target = args.file, facts["next_copy"]
    if args.check_sha and not facts["sha256"].startswith(args.check_sha.lower()):
        raise Refused(f"not kept: {file}'s SHA-256 is {facts['sha256_short']}…, which does not "
                      f"start with {args.check_sha}; it may have changed since it was checked. "
                      "Check it again.")
    if facts["identical_to_last"]:
        raise Refused(f"not kept: {file} is identical to the last copy, {facts['last_copy']}; "
                      "there is nothing new to keep.")
    exists = (f"not kept: {target} already exists; nothing was written over. Move it aside, "
              "or keep with another --prefix.")
    if os.path.lexists(target):
        raise Refused(exists)
    try:
        copy_new(file, target)
    except FileExistsError:
        raise Refused(exists) from None
    except OSError as problem:
        raise Refused(f"not kept: cannot write in {args.copies} "
                      f"({os.strerror(problem.errno).lower()}). "
                      "Check the folder's permissions.") from None
    if sha256_of(target) != facts["sha256"]:
        os.remove(target)
        raise Refused(f"not kept: the copy {target} did not match {file} (did it change while "
                      "being copied?); the copy was removed. Try again.")
    return target


def main(argv=None, clock=None, sleep=None):
    args = _arguments(sys.argv[1:] if argv is None else argv)
    try:
        try:
            _await(args.file, getattr(args, "wait", 0), clock or time.monotonic,
                   sleep or time.sleep)
            facts = gather(args.file, args.copies, args.prefix, args.start)
        except OSError as problem:
            raise Refused(f"cannot read {problem.filename} "
                          f"({os.strerror(problem.errno).lower()}). "
                          "Check its permissions.") from None
        kept = _keep(args, facts) if args.verb == "keep" else None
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
