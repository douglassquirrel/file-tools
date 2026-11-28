# file-tools

Small command-line tools for routine work with files: manuscripts, slide decks, spreadsheets,
sources, folders of them. Each command takes the files it works on as arguments, keeps anything
particular to one piece of work on its command line, and never writes over, moves or deletes a
file it is given. For anyone who keeps the books on files by hand in Terminal on a Mac.

The commands so far:

- **`keep-save`**: the bookkeeping around a checked save of a file. Has the save fully arrived,
  what are its facts (SHA-256, size, times, and for an Office file its revision), is it the same
  as the last numbered copy, and, if asked, keep it as the next numbered copy and print a line for
  a diary.
- **`changes`**: what changed in a set of files since the last look. Each file is hashed and
  compared with the last record: unchanged, CHANGED, new or GONE; a folder's files are known by a
  key in their names, so a renamed file is the same file. `--update` writes a new record.

## Requirements

- macOS with the Python 3 that comes with it (`/usr/bin/python3`, 3.9 or later), or Linux's
  Python 3.10 (tried on 3.10.12, 14 November 2026).
- Nothing else: standard library only, no packages to install, no Homebrew.

## Installation

```bash
git clone https://github.com/douglassquirrel/file-tools.git
cd file-tools
./keep-save --help
./changes --help
```

Run the commands from the checkout, by their path, from any folder (`~/file-tools/keep-save …`).
Nothing is copied anywhere.

## Quick start

`keep-save status` reads only, so it is the safe way to see what `keep` would do (its dry run):

```
$ keep-save status Book.docx --copies compare
file:        Book.docx
arrived:     yes
sha256:      997b546cc6707227598f9d610609b90a202a7df5f620d80b5721611dd6adad1c
cited as:    997b546c…
size:        675 bytes
file time:   2026-11-14 10:05 Europe/London
revision:    3
saved:       2026-11-14 10:05 Europe/London, by Ada Example
last copy:   compare/ms02.docx (differs)
next copy:   compare/ms03.docx
```

`changes` without `--update` reads only:

```
$ changes --records records --name manuscript=Book.docx --name deck=Art.pptx --folder tickets=tasks --glob '*.md' --key '^(fc-\d+)'
last record: none (first run): every file is new
manuscript  new  9dfdbc97…  Book.docx
deck        new  dcf309f0…  Art.pptx
tickets     3 files  tasks
  fc-1  new  2c8b08da…  fc-1 - Set up.md
  fc-2  new  27dd8ed4…  fc-2 - Draft chapter 1.md
  fc-10  new  6db0f6e1…  fc-10 - Index.md
total: 0 changed, 5 new, 0 gone, 0 unchanged
```

## Usage: keep-save

```
keep-save status FILE --copies DIR [--prefix ms] [--start N] [--wait SECONDS] [--tz ZONE] [--json]
keep-save keep   FILE --copies DIR [--prefix ms] [--start N] [--check-sha HEX] [--tz ZONE] [--json]
```

- **FILE** is the save. It has **arrived** when it exists, is a regular file, is not empty, and,
  for a zip-based file (`.docx .docm .dotx .dotm .pptx .pptm .potx .xlsx .xlsm .xltx .zip`, any
  case), opens as a zip. A download still in progress, or a folder view that lags behind, fails
  this check.
- **`--copies DIR`** (required) is the folder of numbered copies. A copy is a regular file named
  PREFIX, digits, then FILE's extension exactly (`ms241.docx`); anything else there is ignored. The
  **last copy** has the highest number; the **next copy** is one more, zero-padded to the same
  width (`ms099.docx` → `ms100.docx`, `ms9.docx` → `ms10.docx`).
- **`--prefix`** (default `ms`): the copies' names before the number; not empty, no `/`.
- **`--start N`** (default 1): the first number when DIR has no copies yet, unpadded (`ms1.docx`).
- **`--tz ZONE`** (default `Europe/London`): the time zone times are shown in, such as `UTC` or
  `America/New_York`. Summer time is handled.
- **`--json`**: the same facts as one JSON object, times in ISO 8601 with their offset.

**`status`** says whether FILE has arrived and gives its facts: SHA-256 in full and as the first 8
characters a diary cites; the size in bytes; the file's own modification time; for an Office file,
the revision, the time it was saved and by whom, from `docProps/core.xml`; the last copy and
whether FILE is byte-identical to it; and the next copy's name. It writes nothing.
**`--wait SECONDS`** looks again every 2 seconds until FILE has arrived or the time is up.

**`keep`** does what `status` does, then copies FILE to the next copy's name, checks the copy's
SHA-256 against FILE's, and prints the line for the diary:

```
$ keep-save keep Book.docx --copies compare --check-sha 997b546c
…the status lines…
kept:        compare/ms03.docx (SHA-256 of the copy checked)
`Book.docx` saved 10:05, SHA-256 `997b546c…`, revision 3, 675 bytes. Kept as `compare/ms03.docx`.
```

"saved" is the time in `docProps/core.xml` when there is one, otherwise the file's own time; the
revision is left out for a file that has none. **`--check-sha HEX`** refuses unless FILE's SHA-256
starts with HEX (any case): give it the hash of the save you checked, so that a newer save which
arrived meanwhile is not the one kept.

With `--json`:

```
$ keep-save status Book.docx --copies compare --json
{"file": "Book.docx", "sha256": "997b546cc6707227598f9d610609b90a202a7df5f620d80b5721611dd6adad1c", "sha256_short": "997b546c", "size": 675, "file_time": "2026-11-14T10:05:20+00:00", "office": true, "revision": "3", "modified": "2026-11-14T10:05:00+00:00", "modified_by": "Ada Example", "last_copy": "compare/ms03.docx", "identical_to_last": true, "next_copy": "compare/ms04.docx", "arrived": true, "zone": "Europe/London"}
```

`keep --json` adds `kept` (the copy's path) and `diary` (the line).

**What it reads and writes.** `status` reads FILE and the copies in DIR and writes nothing. `keep`
writes one new file, the next copy, created only if that name does not exist. It never writes
over, moves, renames or deletes FILE or anything in DIR. If the copy's check fails, it removes the
copy it has just made, and nothing else.

## Usage: changes

```
changes --records DIR [--name LABEL=PATH ...] [--folder LABEL=DIR --glob PATTERN --key REGEX ...]
        [--update] [--json]
```

- **`--records DIR`** (required, must exist): the folder of records, `changes-0001.json`,
  `changes-0002.json` and on. The last record is the highest number.
- **`--name LABEL=PATH`**, as many as wanted: a file to look at, under a label of your choosing
  (`manuscript=WranglingAI.docx`). The label is what the record knows it by.
- **`--folder LABEL=DIR --glob PATTERN --key REGEX`**, as many as wanted: the regular files directly
  in DIR (not in its subfolders, and not hidden ones, starting with `.`) whose names match PATTERN
  (shell wildcards, case-sensitive: `*.md`). Each one is known by **its key**, the first group of
  REGEX found in its name (`^(fc-\d+)` gives `fc-12` for `fc-12 - A ticket.md`), so a renamed file
  is the same file. Keys are compared in Unicode NFC. The *n*th `--folder` goes with the *n*th
  `--glob` and the *n*th `--key`.
- **`--update`**: write the next record, as a new file. It is written each time `--update` is given,
  changed or not, so the last record's time is the time of the last look. Without `--update`,
  nothing is written, so a session can look as often as it likes.
- **`--json`**: the same facts as one JSON object.

Each file is **unchanged**, **CHANGED** (with the first 8 characters of its SHA-256 then), **new**
(not in the last record), or, for a folder's file, **GONE** (in the last record, not there now). A
label in the last record but not on this command line is not looked at. A folder shows its count,
then only the files that differ, in natural order (`fc-9` before `fc-10`). A run on an invented book,
then the same after some edits (the manuscript and fc-2 edited, fc-1 renamed, fc-10 removed, fc-9
added):

```
$ changes --records records --name manuscript=Book.docx --name deck=Art.pptx --folder tickets=tasks --glob '*.md' --key '^(fc-\d+)' --update
last record: none (first run): every file is new
manuscript  new  9dfdbc97…  Book.docx
deck        new  dcf309f0…  Art.pptx
tickets     3 files  tasks
  fc-1  new  2c8b08da…  fc-1 - Set up.md
  fc-2  new  27dd8ed4…  fc-2 - Draft chapter 1.md
  fc-10  new  6db0f6e1…  fc-10 - Index.md
total: 0 changed, 5 new, 0 gone, 0 unchanged
recorded: records/changes-0001.json

$ changes …the same, without --update, after the edits…
last record: changes-0001.json, 2026-11-28 07:01Z
manuscript  CHANGED (was 9dfdbc97…)  f213a950…  Book.docx
deck        unchanged  dcf309f0…  Art.pptx
tickets     3 files  tasks
  fc-2  CHANGED (was 27dd8ed4…)  63acbc07…  fc-2 - Draft chapter 1.md
  fc-9  new  9257872a…  fc-9 - Permissions.md
  fc-10  GONE  6db0f6e1…  fc-10 - Index.md
total: 2 changed, 1 new, 1 gone, 2 unchanged
```

With `--json`, the same facts: `names` (each with `label`, `path`, `state`, `sha256` and `was`),
`folders` (each with `label`, `path`, `count` and `files`, only the ones that differ, each with
`key`, `name`, `state`, `sha256`, `was`), `totals`, `last_record`, `last_time` (UTC) and `recorded`
(the record written, or `null`). States are `unchanged`, `changed`, `new` and `gone`; a gone file's
`sha256` is `null` and its `was` is the hash it had.

A record is a JSON file: `format` (1), `time` (UTC, `2026-11-28T07:01:51Z`), `names` (label: path
and SHA-256) and `folders` (label: path, glob, key, and the files by key, each with its name and
SHA-256). Times are UTC throughout.

**What it reads and writes.** It reads each file it is given, in blocks of a megabyte (a large deck
is never read into memory whole), and the last record. With `--update` it writes one new file, the
next record, created only if that name does not exist. It never writes over, moves, renames or
deletes anything, the records included.

## Errors and exit codes

**`keep-save`.** Exit **0**: done. Exit **1**: refused, or FILE has not arrived; nothing was changed. Exit **2**:
bad arguments; nothing was read. Every message goes to stderr, starting `keep-save:`.

| Message | What to do |
|---|---|
| `Book.docx has not arrived: it does not exist.` / `it is empty (0 bytes).` / `it does not open as a zip (an Office file is a zip): not complete yet?` | Wait for the save or download to finish, or use `status --wait 60`. |
| `Book.docx has not arrived after waiting 60 seconds: …` | The file did not arrive in time. Look at where it comes from. |
| `not kept: Book.docx is identical to the last copy, compare/ms241.docx; there is nothing new to keep.` | This save is already kept. |
| `not kept: Book.docx's SHA-256 is 1a2b3c4d…, which does not start with 9f8e7d6c; it may have changed since it was checked. Check it again.` | A newer save has arrived. Check that one, then keep it with its own hash. |
| `not kept: compare/ms242.docx already exists; nothing was written over. Move it aside, or keep with another --prefix.` | Something that is not a copy has the next copy's name (a folder, say). |
| `not kept: cannot write in compare (permission denied). Check the folder's permissions.` | Make the folder writable, or keep somewhere else. |
| `not kept: the copy compare/ms242.docx did not match Book.docx (did it change while being copied?); the copy was removed. Try again.` | The file changed during the copy. Check it again. |
| `cannot read Book.docx (permission denied). Check its permissions.` | Make the file readable. |
| `the copies folder compare is not a folder`, `--prefix must not be empty`, `--prefix must not contain /`, `--start must be 0 or more`, `--wait must be 0 or more seconds`, `--tz Mars/Olympus is not a time zone`, `--check-sha must be 1 to 64 hexadecimal characters` (exit 2) | Correct the command line. |

**`changes`.** Exit **0**: nothing changed. Exit **3**: something changed, is new or is gone (a first
run, with every file new, is 3). Exit **1**: refused; nothing was written. Exit **2**: bad arguments.
Every message goes to stderr, starting `changes:`.

| Message | What to do |
|---|---|
| `the manuscript file Book.docx is not there (or is not a file); nothing was written. Check the path.` | A named file matters, so its absence is a refusal, not a skip. Find the file or correct the path. |
| `the tickets folder tasks is not there (or is not a folder); …` | Correct the path. |
| `cannot read Book.docx (permission denied); nothing was written. Check its permissions.` | Make it readable (a folder too). |
| `in tasks, the --key ^(fc-\d+) does not name README.md; nothing was written. Give a --glob that leaves it out, or another --key.` | Every matched file must have a key, so that none is silently left out. |
| `in tasks, fc-1 - One.md and fc-1 - Other.md have the same key, fc-1; nothing was written. Rename one, or give another --key.` | Two files cannot be one. |
| `the last record, records/changes-0004.json, cannot be read as a record (it is not JSON); nothing was written. Look at it, and move it aside if it is not a record.` | Something else has a record's name, or the record was damaged. |
| `records/changes-0005.json already exists; nothing was written over. Run again.` | Another run wrote a record at the same moment. |
| `cannot write in records (permission denied); nothing was recorded. Check the folder's permissions.` | Make the records folder writable. |
| `--records nowhere is not a folder`, `give at least one --name or --folder`, `'Book.docx' is not LABEL=PATH`, `the label ms is used twice`, `each --folder needs one --glob and one --key, in the same order`, `--glob sub/*.md must not contain /`, `--key ^(fc- is not a regular expression`, `--key ^fc-\d+ has no group: put the part that names a file in ( )` (exit 2) | Correct the command line. |

## Testing

```bash
.venv/bin/pytest          # the whole suite, with coverage
.venv/bin/ruff check .    # lint
```

The suite needs no network and no outside programs. Every fixture is invented and made inside the
test. `tests/tier1/` tests the pure parts (numbering, arrival, `core.xml`, times, reports, and
`changes`' records, keys and comparison). `tests/tier2/` runs each command as it is typed, in-process
(`run`), as the real script in a fresh Python (`script`), or with an injected clock (`call`: for
`keep-save --wait`, and for the time `changes` writes in a record). Coverage: **100%** (183 tests, 28
November 2026). The whole suite runs in about two seconds, with no slow tests.

**Tier 3, by hand, read-only.** On a real save and its copies folder: run `keep-save status` there
(it writes nothing), then `keep-save keep` with `--copies` pointing at a scratch folder outside the
project, and compare the diary line with one typed by hand from the same save. Done 14 November
2026 against a real 5 MB manuscript: the facts matched the hand-typed record exactly, and nothing in
its folder changed.

For `changes`: run it on real files without `--update` (it writes nothing), or with `--records`
pointing at an empty scratch folder outside the project, and compare a hash with `shasum -a 256`. Done
28 November 2026 on a real book (a 15 MB manuscript, two decks, 421 tickets): 0.2 seconds, a second
look found all 424 unchanged, the manuscript's hash matched `shasum`, and nothing in its folder
changed.

## Known limitations and non-goals

- `keep-save` does not compare the contents of two saves or check what is in a Word file. Other
  tools do that.
- It does not move a fresh download into place, and it does not keep a record of hashes between
  sessions.
- There is no `--dry-run` flag: `status` is `keep`'s dry run.
- Times are shown to the minute.
- `changes` does not say what changed inside a file, only that it did; it does not look in
  subfolders; and it does not read any older record format of anyone's own (a first run starts
  afresh).

## Notes for users

- 14 November 2026: `keep-save` added.
- 28 November 2026: `changes` added.

## Contributing

Dev tooling only: `python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt` (pytest,
pytest-cov, ruff). Every change starts with a failing test.
