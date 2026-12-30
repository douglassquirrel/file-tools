"""measure: facts about files, read only (PLAN.md, measure)."""

import argparse
import fnmatch
import json
import math
import os
import re
import shutil
import stat
import subprocess
import sys
import zipfile
from datetime import datetime, timedelta, timezone

from filetools.facts import CHECKED_ONLY, is_office

DATE = r"(?P<date>\d{4}-\d\d-\d\d)"
CLOCK = r"(?P<hour>\d\d):(?P<minute>\d\d)(?::(?P<second>\d\d))?"
ZONE = r"(?P<zone>Z|[+-]\d\d:\d\d)?"
FORMS = [re.compile(DATE + "T" + CLOCK + ZONE), re.compile(CLOCK + ZONE),
         re.compile(DATE)]


def utc_time(text, now):
    """TEXT, one of the forms PLAN.md (measure, 2) names, as an aware UTC datetime; NOW gives
    today for a time of day alone."""
    for form in FORMS:
        match = form.fullmatch(text)
        if match:
            break
    else:
        raise ValueError(f"{text} is not a time (try 2026-11-27T08:12Z)")
    parts = match.groupdict()
    if "hour" in parts and parts["zone"] is None:
        raise ValueError(f"{text} has no time zone: add Z for UTC")
    try:
        day = (datetime.strptime(parts["date"], "%Y-%m-%d").date() if parts.get("date")
               else now.astimezone(timezone.utc).date())
        zone = timezone.utc
        if parts.get("zone") not in (None, "Z"):
            sign = 1 if parts["zone"][0] == "+" else -1
            zone = timezone(sign * timedelta(hours=int(parts["zone"][1:3]),
                                             minutes=int(parts["zone"][4:6])))
        when = datetime(day.year, day.month, day.day, int(parts.get("hour") or 0),
                        int(parts.get("minute") or 0), int(parts.get("second") or 0), tzinfo=zone)
    except ValueError:
        raise ValueError(f"{text} is not a time (try 2026-11-27T08:12Z)") from None
    return when.astimezone(timezone.utc)


def count_lines(path):
    """The lines in the file at PATH, counting a last line with no newline."""
    lines, last = 0, b"\n"
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            lines += block.count(b"\n")
            last = block[-1:]
    return lines + (last != b"\n")


def count_words(path):
    """The words in the file at PATH, as str.split() separates them."""
    with open(path, encoding="utf-8", errors="replace") as handle:
        return len(handle.read().split())


def clock(seconds):
    """SECONDS as H:MM:SS.s."""
    tenths = round(seconds * 10)
    hours, tenths = divmod(tenths, 36000)
    minutes, tenths = divmod(tenths, 600)
    return f"{hours}:{minutes:02d}:{tenths // 10:02d}.{tenths % 10}"


def duration(text):
    """The seconds in ffprobe's answer TEXT, or None if it is not one plain duration."""
    try:
        seconds = float(text.strip())
    except ValueError:
        return None
    return seconds if math.isfinite(seconds) and seconds >= 0 else None


HELP = """Facts about files, read only, so that nobody needs a loop to get them.

  count   how many files are directly in DIR (and how many changed after a time)
  size    the length in bytes of each file, and the total of each folder
  length  the playing time of each audio or video file (needs ffprobe, from ffmpeg)
  lines   how many lines each file has (a last line with no newline counts)
  words   how many words each file has

lines and words leave out an Office file by name (.docx, .pptx, .xlsx, .ppsx, .xlsb and the like).
They also leave out regular files with a zip header at the start or a zip end record,
whatever their names.

Each prints one line per item and a total line; --json prints the same numbers as JSON.
It never writes, moves or deletes anything, so it has no --dry-run.
Exit codes: 0 everything measured, 1 something could not be, 2 bad arguments.
count and size can also exit 0 if files or subfolders disappear during measurement.
Look for "skipped" on the folder's line or in the JSON output."""


def _parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true",
                        help="print the same numbers as one JSON object")
    parser = argparse.ArgumentParser(prog="measure", description=HELP,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    verbs = parser.add_subparsers(dest="verb", required=True)
    count = verbs.add_parser("count", parents=[common], help="how many files are in DIR")
    count.add_argument("dir", metavar="DIR")
    count.add_argument("--pattern", metavar="GLOB", help="only files whose names match (*.wav)")
    count.add_argument("--newer-than", metavar="TIME|FILE",
                       help="also count those changed after TIME (2026-11-27T08:12Z, 08:12Z, "
                            "2026-11-27) or after FILE was")
    count.add_argument("--recursive", action="store_true", help="count in subfolders too")
    count.add_argument("--hidden", action="store_true",
                       help="count names starting with . too")
    size = verbs.add_parser("size", parents=[common], help="bytes in each file or folder")
    size.add_argument("paths", metavar="PATH", nargs="+")
    length = verbs.add_parser("length", parents=[common],
                              help="the playing time of each file (ffprobe)")
    length.add_argument("paths", metavar="FILE", nargs="+")
    length.add_argument("--timeout", type=float, default=30, metavar="SECONDS",
                        help="the most ffprobe may take over one file (default: 30)")
    for verb in ("lines", "words"):
        counted = verbs.add_parser(verb, parents=[common], help=f"{verb} in each file")
        counted.add_argument("paths", metavar="FILE", nargs="+")
    return parser, verbs.choices


def _arguments(argv, now):
    parser, verbs = _parser()
    args = parser.parse_args(argv)
    error = verbs[args.verb].error
    args.since = args.since_file = args.since_ns = None
    if args.verb == "count":
        if not os.path.isdir(args.dir):
            error(f"{args.dir} is not a folder")
        if args.newer_than is not None:
            if os.path.exists(args.newer_than):
                args.since_file = args.newer_than
                args.since_ns = os.stat(args.newer_than).st_mtime_ns
                args.since = datetime.fromtimestamp(args.since_ns // 1_000_000_000, timezone.utc)
            else:
                try:
                    args.since = utc_time(args.newer_than, now())
                    args.since_ns = int(args.since.timestamp()) * 1_000_000_000
                except ValueError as problem:
                    text = str(problem).replace(" is not a time", " is neither a file nor a time")
                    error(f"--newer-than: {text}")
    if args.verb == "length" and not args.timeout > 0:
        error("--timeout must be more than 0 seconds")
    return args


def _walk(folder, onerror, onskip):
    """Call ONSKIP for each vanished subfolder and ONERROR for a missing FOLDER or other error."""
    def unreadable(problem):
        gone = isinstance(problem, (FileNotFoundError, NotADirectoryError))
        if gone and problem.filename != folder:
            onskip()
        else:
            onerror(problem)

    return os.walk(folder, onerror=unreadable)


def _files_in(folder, pattern, recursive, hidden, onerror, onskip):
    """The lstat of each file to count in FOLDER; ONERROR is told of a folder that cannot be
    read. ONSKIP is told of each file or subfolder that goes while the count runs."""
    for root, dirs, files in _walk(folder, onerror, onskip):
        if not hidden:
            dirs[:] = [name for name in dirs if not name.startswith(".")]
        for name in files:
            if (hidden or not name.startswith(".")) and \
                    (pattern is None or fnmatch.fnmatchcase(name, pattern)):
                try:
                    info = os.lstat(os.path.join(root, name))
                except FileNotFoundError:
                    onskip()
                    continue
                except OSError as problem:  # the folder may be listed but not entered
                    problem.filename = root
                    onerror(problem)
                    break
                if stat.S_ISREG(info.st_mode):
                    yield info
        if not recursive:
            break


def _count(args):
    problems = []
    skipped = 0

    def onskip():
        nonlocal skipped
        skipped += 1

    files = list(_files_in(args.dir, args.pattern, args.recursive, args.hidden,
                           problems.append, onskip))
    errors = [{"path": args.dir, "error": _folder_error(problem)} for problem in problems]
    for error in errors:
        _report_error(error["path"], error["error"])
    newer = None
    if args.since_ns is not None:
        newer = sum(1 for info in files if info.st_mtime_ns > args.since_ns)
    if args.json:
        when = args.since.strftime("%Y-%m-%dT%H:%M:%SZ") if args.since else None
        result = {"verb": "count", "dir": args.dir, "files": len(files), "newer": newer,
                  "newer_than": when}
        if skipped:
            result["skipped"] = skipped
        if errors:
            result["errors"] = errors
        print(json.dumps(result, ensure_ascii=False))
    else:
        line = f"{len(files)} file{'' if len(files) == 1 else 's'} in {args.dir}"
        if skipped:
            line += f" ({skipped} skipped)"
        if args.since is not None:
            line += f"; {newer} changed after {args.since.strftime('%Y-%m-%d %H:%M:%S')}Z"
            if args.since_file:
                line += f" (the time of {args.since_file})"
        print(line)
    return 1 if errors else 0


class LeftOut(Exception):
    """A path that cannot be measured: its text is why, in plain words."""


def _reason(problem):
    if isinstance(problem, FileNotFoundError):
        return "it does not exist"
    return f"it cannot be read ({os.strerror(problem.errno).lower()})"


def _folder_error(problem):
    return f"{problem.filename} cannot be read ({os.strerror(problem.errno).lower()})"


def _size(path):
    """Measure a file or sum regular files under PATH, including hidden files, ignoring links.
    For a folder, count the files measured and any entries that vanished during the walk."""
    if not os.path.isdir(path):
        return {"bytes": os.stat(path).st_size}

    result = {"bytes": 0, "files": 0}

    def unreadable(problem):
        raise LeftOut(_folder_error(problem))

    def skipped():
        result["skipped"] = result.get("skipped", 0) + 1

    for root, _dirs, names in _walk(path, unreadable, skipped):
        for name in names:
            try:
                info = os.lstat(os.path.join(root, name))
            except FileNotFoundError:
                skipped()
                continue
            if stat.S_ISREG(info.st_mode):
                result["bytes"] += info.st_size
                result["files"] += 1

    # Missing children can mean PATH itself vanished. Follow a link named by the user.
    if not stat.S_ISDIR(os.stat(path).st_mode):
        raise LeftOut("it is no longer a folder")
    return result


# Left out by name, beside is_office's endings. A .odt or .pages file is judged by its content.
EXTRA_OFFICE = CHECKED_ONLY - {".odt", ".pages"}


def _check_zip(handle):
    """Leave out a zip even if its download stopped before the end record."""
    position = handle.tell()
    try:
        handle.seek(0)
        header = handle.read(4)
        has_end = zipfile.is_zipfile(handle)
    except zipfile.BadZipFile:
        # Python 3.9 recognises a multi-disk zip but raises because it cannot open it.
        has_end = True
    finally:
        # On macOS, opening /dev/stdin again shares this file position.
        handle.seek(position)

    if has_end:
        reason = ("it is a zip archive" if header.startswith(b"PK")
                  else "it is, or ends with, a zip archive")
        raise LeftOut(f"{reason} (extract the text files or export the document "
                      "as plain text, then count those files)")
    if header == b"PK\x03\x04":
        raise LeftOut("it starts with a zip header (finish the download if needed, then extract "
                      "the text files or export the document as plain text)")


def _text(counter, key):
    """Measure one text file by COUNTER, leaving out folders, Office files and other zips."""
    def measure_one(path):
        if os.path.isdir(path):
            raise LeftOut("it is a folder (only size measures a folder)")
        if is_office(path):
            # Let missing files and permission errors keep their usual reasons.
            with open(path, "rb"):
                pass
            raise LeftOut("it is an Office file, whose text is inside a zip (save it as plain "
                          "text to count it)")
        extra_office = os.path.splitext(path)[1].lower() in EXTRA_OFFICE
        # Do not open a pipe twice. Use unbuffered seeks to restore the shared offset.
        regular = os.path.isfile(path)
        if regular or extra_office:
            with open(path, "rb", buffering=0) as handle:
                if regular and handle.seekable():
                    _check_zip(handle)
            if extra_office:
                raise LeftOut("it has an Office file extension (save it as plain text to count it)")
        return {key: counter(path)}
    return measure_one


NO_FFPROBE = ("length needs ffprobe, which is not installed here. It comes with ffmpeg (on a Mac: "
              "brew install ffmpeg). Nothing was measured.")


def _length(program, run, timeout):
    """A measure of one file's playing time by PROGRAM (ffprobe), started by RUN."""
    def measure_one(path):
        if os.path.isdir(path):
            raise LeftOut("it is a folder (only size measures a folder)")
        with open(path, "rb"):
            pass
        command = [program, "-v", "error", "-show_entries", "format=duration", "-of",
                   "default=noprint_wrappers=1:nokey=1",
                   "./" + path if path.startswith("-") else path]
        try:
            done = run(command, capture_output=True, encoding="utf-8", errors="replace",
                       timeout=timeout, check=False)
        except subprocess.TimeoutExpired:
            raise LeftOut(f"ffprobe took more than {timeout:g} seconds") from None
        if done.returncode != 0:
            first = (done.stderr.strip().splitlines() or ["it gave no reason"])[0]
            raise LeftOut(f"ffprobe could not read it ({first})")
        seconds = duration(done.stdout)
        if seconds is None:
            raise LeftOut("ffprobe gave no playing time")
        return {"seconds": seconds}
    return measure_one


def _each(paths, measure_one):
    """Each of PATHS measured: the items (path and numbers) and the errors (path and why)."""
    items, errors = [], []
    for path in paths:
        try:
            items.append(dict({"path": path}, **measure_one(path)))
        except LeftOut as why:
            errors.append({"path": path, "error": str(why)})
        except OSError as problem:
            errors.append({"path": path, "error": _reason(problem)})
    return items, errors


def _report_error(path, error):
    print(f"measure: {path}: {error}; left out.", file=sys.stderr)


def _report(verb, items, errors, key, show, as_json):
    total = sum(item[key] for item in items)
    for error in errors:
        _report_error(error["path"], error["error"])
    if as_json:
        print(json.dumps({"verb": verb, "items": items, "total": total, "errors": errors},
                         ensure_ascii=False))
    else:
        for item in items:
            line = f"{show(item[key])}  {item['path']}"
            if "files" in item:
                details = f"{item['files']} file{'' if item['files'] == 1 else 's'}"
                if "skipped" in item:
                    details += f", {item['skipped']} skipped"
                line += f" ({details})"
            print(line)
        print(f"{show(total)}  total")
    return 1 if errors else 0


def main(argv=None, now=None, run=None):
    """The command: ARGV as typed; NOW (the time, UTC) and RUN (subprocess.run) injected in tests."""
    now = now or (lambda: datetime.now(timezone.utc))
    args = _arguments(sys.argv[1:] if argv is None else argv, now)
    if args.verb == "count":
        return _count(args)
    if args.verb == "length":
        program = shutil.which("ffprobe")
        if program is None:
            print(f"measure: {NO_FFPROBE}", file=sys.stderr)
            return 1
        items, errors = _each(args.paths, _length(program, run or subprocess.run, args.timeout))
        return _report("length", items, errors, "seconds", clock, args.json)
    if args.verb in ("lines", "words"):
        counter = count_lines if args.verb == "lines" else count_words
        items, errors = _each(args.paths, _text(counter, args.verb))
        return _report(args.verb, items, errors, args.verb, str, args.json)
    items, errors = _each(args.paths, _size)
    return _report("size", items, errors, "bytes", lambda n: f"{n:,} bytes", args.json)
