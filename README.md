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
- **`measure`**: facts about files, read only: how many files are in a folder (and how many
  changed after a time), their sizes, their playing times, their lines and words.

## Requirements

- macOS with the Python 3 that comes with it (`/usr/bin/python3`, 3.9 or later), or Linux's
  Python 3.10 (tried on 3.10.12, 14 November 2026).
- Nothing else: standard library only, no packages to install, no Homebrew.
- One exception, optional: `measure length` uses `ffprobe`, which comes with ffmpeg (on a Mac,
  `brew install ffmpeg`). Without it, that one verb says so; everything else works.

## Installation

```bash
git clone https://github.com/douglassquirrel/file-tools.git
cd file-tools
./keep-save --help
./changes --help
./measure --help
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
  for a zip-based file (`.docx .docm .dotx .dotm .pptx .pptm .potx .xlsx .xlsm .xltx .zip .ppsx
  .ppsm .potm .xltm .xlsb .odt .pages`, any case), opens as a zip. A download still in progress, or
  a folder view that lags behind, fails this check. So does an Office file saved with a password,
  which is not a zip. The facts from `docProps/core.xml` are read from the first eleven only.
- **`--copies DIR`** (required) is the folder of numbered copies. A copy is a regular file named
  PREFIX, digits, then FILE's extension exactly (`ms241.docx`); anything else there is ignored,
  symbolic links included, though nothing is ever written over one. The **last copy** has the
  highest number; the **next copy** is one more, zero-padded to the same width (`ms099.docx` →
  `ms100.docx`, `ms9.docx` → `ms10.docx`).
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

**`keep`** does what `status` does, then copies FILE into DIR, checks the copy's SHA-256 against
FILE's, only then gives it the next copy's name, and prints the line for the diary:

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
{"file": "Book.docx", "sha256": "997b546cc6707227598f9d610609b90a202a7df5f620d80b5721611dd6adad1c", "sha256_short": "997b546c", "size": 675, "file_time": "2026-11-14T10:05:20+00:00", "office": true, "revision": "3", "modified": "2026-11-14T10:05:00+00:00", "modified_by": "Ada Example", "last_copy": "compare/ms03.docx", "identical_to_last": true, "last_copy_empty": false, "last_copy_same_file": false, "next_copy": "compare/ms04.docx", "arrived": true, "zone": "Europe/London"}
```

`keep --json` adds `kept` (the copy's path) and `diary` (the line).

**A save is not its own copy.** When the last copy is FILE itself (FILE lies in DIR) or a hard link to
it, `status` says `the same file as this one: no second copy` (with `--json`, `last_copy_same_file`
is `true`) and `keep` refuses. Keep into another folder, or with another `--prefix`.

**What it reads and writes.** `status` reads FILE and the copies in DIR and writes nothing. `keep`
writes one new file, the next copy, and never writes over, moves, renames or deletes FILE or
anything that was already in DIR. The copy is written under a hidden `.filetools-….part` name; only
when it is whole, checked and on the disk does it get its numbered name, and only if that name is
free; then the folder is flushed to disk too, so that a power cut does not take the name away (a
disk that cannot flush a folder writes it in its own time). If FILE changes while `keep` works,
nothing is kept: run it again. A run that is stopped may leave the hidden part file, which later runs ignore and you may delete. On a disk without hard
links (exFAT, many external drives) there is one instant in which a `kill -9`, a power cut or a
drive that drops out can leave an **empty** file under the numbered name. `status` and `keep` call
a last copy of 0 bytes `EMPTY: 0 bytes, no copy` (with `--json`, `last_copy_empty` is `true`), and
`keep` goes on to the next number. It compares the save with that empty file alone, so a save
identical to the whole copy before it is kept once more.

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
next record. It never writes over, moves, renames or deletes anything, the records included. A
record is written under a hidden `.filetools-….part` name and gets its numbered name only when it is
whole, and the folder is flushed after it, as for a kept copy (the same limit on a disk without hard
links).

## Usage: measure

```
measure count  DIR [--pattern GLOB] [--newer-than TIME|FILE] [--recursive] [--hidden] [--json]
measure size   PATH ... [--json]
measure length FILE ... [--timeout SECONDS] [--json]
measure lines  FILE ... [--json]
measure words  FILE ... [--json]
```

It only reads: it never writes, moves or deletes anything, so it has no `--dry-run`. Each verb
prints one line per item and a total; `--json` prints the same numbers as one JSON object. A name
that starts with `-` goes after `--`, as with any command (`measure lines -- -notes.txt`).

- **`count DIR`**: the regular files directly in DIR. Names starting with `.` are left out unless
  `--hidden`; `--recursive` counts in subfolders too (not hidden ones, unless `--hidden`); symbolic
  links are not counted. `--pattern` matches each file's name with shell wildcards, case-sensitive.
  If files or subfolders disappear during the count, the line shows how many entries
  were skipped, as in `3 files in takes (2 skipped)`. A subfolder that disappears before
  it can be opened counts once.
  If a folder cannot be read, `count` names it on stderr, still prints what it could count, and
  exits 1 (with `--json`, an `errors` list is added).
  **`--newer-than`** also counts the files changed strictly after a time: the modification time of a
  file or folder that exists by that name (compared to the nanosecond), or a UTC time,
  `2026-11-27T08:12:00Z`,
  `2026-11-27T08:12Z`, either with an offset instead of `Z` (`+01:00`), `2026-11-27` (its midnight
  UTC) or `08:12Z` (today, UTC). A time with no zone is refused: add `Z` for UTC.
- **`size PATH ...`** gives a file's length in bytes or a folder's total over every regular file
  in it at any depth, hidden ones included. It does not follow symbolic links inside the folder.
  If files or subfolders disappear during the walk, the folder's line shows how many entries
  were skipped, as in `(1 file, 2 skipped)`. A subfolder that disappears before it can be
  opened counts once. If the named folder itself disappears or any folder cannot be read or
  entered, `size` leaves the whole named folder out, gives the reason and exits 1.
- **`length FILE ...`**: each file's playing time, from `ffprobe`, as hours, minutes and seconds to a
  tenth. Each file gets `--timeout` seconds (default 30).
- **`lines FILE ...`**: the number of lines, counting a last line with no newline (`wc -l` does not).
- **`words FILE ...`**: the number of words, separated by any white space, the text read as UTF-8
  (bytes that are not UTF-8 are read as a replacement character, so a count of a text file always comes).
- **Office files and zip archives.** `lines` and `words` leave out Word, PowerPoint and Excel
  files by name, even when password protection hides the zip. The extensions are
  `.docx .docm .dotx .dotm .pptx .pptm .potx .ppsx .ppsm .potm .xlsx .xlsm .xltx .xltm .xlsb`
  in any case. Under any name, the commands also leave out regular files that start with
  the four bytes `PK\x03\x04` or have a recognised zip end record. This catches incomplete
  downloads that retain the header and programs with a zip at the end. A plain text file
  called `old.zip` still counts. `count`, `size` and `length` take these files as any other file.

On invented files (two tones, a note, a hidden file, an older take in a subfolder):

```
$ measure count takes
3 files in takes

$ measure count takes --newer-than 2026-11-27T08:30Z
3 files in takes; 2 changed after 2026-11-27 08:30:00Z

$ measure size takes/notes.txt takes
42 bytes  takes/notes.txt
8,842,327 bytes  takes (5 files)
8,842,369 bytes  total

$ measure length 'takes/take 1.wav' 'takes/take 2.wav' takes/notes.txt
measure: takes/notes.txt: ffprobe could not read it (takes/notes.txt: Invalid data found when processing input); left out.
0:00:02.5  takes/take 1.wav
0:01:35.2  takes/take 2.wav
0:01:37.8  total

$ measure lines takes/notes.txt
2  takes/notes.txt
2  total

$ measure words takes/notes.txt --json
{"verb": "words", "items": [{"path": "takes/notes.txt", "words": 9}], "total": 9, "errors": []}
```

With `--newer-than` naming a file, the line ends `(the time of FILE)`. `count --json` gives `dir`,
`files`, `newer` and `newer_than` (`null` without the flag). The other verbs give `verb`, `items` (each
`path` with `bytes`, and `files` for a folder; `seconds`; `lines`; or `words`), `total` and `errors`
(each `path` and `error`). When files or subfolders disappear, `skipped` gives their combined
number at the top level for `count` and on the affected folder item for `size`. It is omitted
when zero.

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
| `not kept: compare/ms242.docx already exists; nothing was written over. Run again.` | Another run kept a copy under that name meanwhile. |
| `not kept: Book.docx and the last copy, compare/ms241.docx, are the same file, so there is no second copy. Keep into another folder (--copies) or with another --prefix.` | The save lies in the copies folder, or is hard linked there. Keep a real second copy. |
| `not kept: cannot write in compare (permission denied). Check the folder's permissions.` | Make the folder writable, or keep somewhere else. |
| `not kept: cannot write in compare (no space left on device). Make room, then run again.` | Free some space. |
| `not kept: cannot write in compare (input/output error). Check that disk, then run again.` | The disk or drive is failing or gone. Any other failure to write reads like this, with its own reason. |
| `compare/ms242.docx is written and checked, but compare could not be flushed to disk (input/output error): a power cut could still take it away. Check that disk.` | The copy is there but not safe yet. Check the disk, and keep a copy elsewhere if it is failing. |
| `not kept: the copy in compare could not be read back (input/output error); it was removed. Check that disk, then run again.` | The copies' disk is failing. |
| `not kept: cannot write in compare (input/output error). An empty file is left at compare/ms242.docx: it is no copy; move it away.` | The drive failed as the copy was being named. Look at the drive, move the empty file away and run again. |
| `not kept: the copy compare/ms242.docx did not match Book.docx (did it change while being copied?); the copy was removed. Try again.` | The file changed during the copy. Check it again. |
| `not kept: Book.docx changed while it was being checked. Run again.` | The file was saved, replaced or removed while `keep` worked. Run it again. |
| `cannot read Book.docx (permission denied). Check its permissions.` | Make the file readable. |
| `cannot read Book.docx (input/output error). Check that it has arrived whole, and the disk it is on, then run again.` | The file could not be read to its end. |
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
| `cannot write records/changes-0005.json (no space left on device); nothing was recorded.` | Make room, then run again. |
| `cannot write in records (no space left on device); nothing was recorded. Make room, then run again.` (or `… Check that disk, then run again.`) | As it says. |
| `records/changes-0005.json is written, but records could not be flushed to disk (input/output error): a power cut could still take it away. Check that disk.` | The record is there but not safe yet. |
| `cannot read Book.docx (input/output error); nothing was written. Check the disk it is on, then run again.` | The file could not be read to its end. |
| `cannot write in records (input/output error); nothing was recorded. An empty file is left at records/changes-0005.json: move it away.` | The drive failed as the record was being named (a disk without hard links). Look at the drive, move the empty file away and run again. |
| `--records nowhere is not a folder`, `give at least one --name or --folder`, `'Book.docx' is not LABEL=PATH`, `the label ms is used twice`, `each --folder needs one --glob and one --key, in the same order`, `--glob sub/*.md must not contain /`, `--key ^(fc- is not a regular expression`, `--key ^fc-\d+ has no group: put the part that names a file in ( )` (exit 2) | Correct the command line. |

**`measure`.** Exit **0** means everything was measured or `count` or `size` skipped files or
subfolders that disappeared during measurement. Look for `skipped` on the folder's line or in
the JSON output.
Exit **1**: something could not be measured (it is named on stderr, starting `measure:`, and
left out of the total; the rest are measured), or `ffprobe` is missing. Exit **2**: bad arguments.

| Message | What to do |
|---|---|
| `take 4.wav: it does not exist; left out.` | Correct the name. |
| `box: it is no longer a folder; left out.` | The path changed while `size` was running. Check that it still names the folder you want, then run again. |
| `notes.txt: it cannot be read (permission denied); left out.` / `box: box/sub cannot be read (permission denied); left out.` | Make it readable. |
| `box: it is a folder (only size measures a folder); left out.` | Give its files, or use `size`. |
| `Book.docx: it is an Office file, whose text is inside a zip (save it as plain text to count it); left out.` | Save or export a plain-text copy (CSV for a spreadsheet) and count that. |
| `bundle.zip: it is a zip archive (extract the text files or export the document as plain text, then count those files); left out.` | For a document, count a plain-text export. For a collection of text files, unzip it and count the files you want. |
| `show.ppsx: it has an Office file extension (save it as plain text to count it); left out.` | Open the file in its application and count a plain-text export. |
| `download: it starts with a zip header (finish the download if needed, then extract the text files or export the document as plain text); left out.` | Check that the download finished before extracting or exporting the text. |
| `program: it is, or ends with, a zip archive (extract the text files or export the document as plain text, then count those files); left out.` | Count the source files separately. |
| `take.wav: ffprobe could not read it (take.wav: Invalid data found when processing input); left out.` | It is not audio or video, or it is damaged or still arriving. |
| `still.png: ffprobe gave no playing time; left out.` | A still image or other file with no duration. |
| `take.wav: ffprobe took more than 30 seconds; left out.` | Try again, or with a longer `--timeout`. |
| `length needs ffprobe, which is not installed here. It comes with ffmpeg (on a Mac: brew install ffmpeg). Nothing was measured.` | Install ffmpeg, or do without `length`. |
| `nowhere is not a folder`, `--newer-than: yesterday is neither a file nor a time (try 2026-11-27T08:12Z)`, `--newer-than: 2026-11-27T08:12 has no time zone: add Z for UTC`, `--timeout must be more than 0 seconds` (exit 2) | Correct the command line. |

## Testing

```bash
.venv/bin/pytest          # the whole suite, with coverage
.venv/bin/ruff check .    # lint
```

The suite needs no network and no outside programs. Every fixture is invented and made inside the
test. `tests/tier1/` tests the pure parts (numbering, arrival, `core.xml`, times, reports, and
`changes`' records, keys and comparison, `measure`'s times and counts). `tests/tier2/` runs each
command as it is typed, in-process (`run`), as the real script in a fresh Python (`script`), or with
the clock injected (`call`: for `keep-save --wait`, the time `changes` records, and `measure`'s
"today"). The one outside program, `ffprobe`, is replaced by a stand-in, `tests/stubs/ffprobe`, a
`/bin/sh` script linked onto PATH, which answers as the real one was seen to and logs what it was
asked; the suite checks at its end that it was not changed. Coverage: **99%** (350 tests, 27
December 2026). The whole suite runs in a few seconds, with no slow tests.

**Tier 3, by hand, read-only.** On a real save and its copies folder: run `keep-save status` there
(it writes nothing), then `keep-save keep` with `--copies` pointing at a scratch folder outside the
project, and compare the diary line with one typed by hand from the same save. Done 14 November
2026 against a real 5 MB manuscript: the facts matched the hand-typed record exactly, and nothing in
its folder changed.

For `changes`: run it on real files without `--update` (it writes nothing), or with `--records`
pointing at an empty scratch folder outside the project, and compare a hash with `shasum -a 256`. Done
28 November 2026 on a real book (a 5 MB manuscript, decks of 11 and 16 MB, 421 tickets): 0.2 seconds, a second
look found all 424 unchanged, the manuscript's hash matched `shasum`, and nothing in its folder
changed.

For `measure`: compare with `ls | wc -l`, `stat -f %z`, `wc -l` and `wc -w` on real files, and run
`length` on a tone made with `ffmpeg -f lavfi -i sine=duration=2.5`. Done 28 November 2026 with
ffprobe 9.0.2: a 2.5-second tone gave `0:00:02.5`; a text file and a still image were left out with
ffprobe's reasons; on a real book's 421 tickets, its manuscript and one ticket, every count matched.

## Known limitations and non-goals

- `keep-save` does not compare the contents of two saves or check what is in a Word file. Other
  tools do that.
- It does not move a fresh download into place, and it does not keep a record of hashes between
  sessions.
- There is no `--dry-run` flag: `status` is `keep`'s dry run.
- Times are shown to the minute.
- `measure` measures what it is given: it does not pick files by age or size (`count --newer-than`
  counts them, it does not list them), and `length` relies on `ffprobe`.
- `changes` does not say what changed inside a file, only that it did; it does not look in
  subfolders; and it does not read any older record format of anyone's own (a first run starts
  afresh).

## Notes for users

- 14 November 2026: `keep-save` added.
- 28 November 2026: `changes` added.
- 28 November 2026: `measure` added (`count`, `size`, `length`, `lines`, `words`).
- 26 December 2026: seven mends. `keep-save` and `changes` give a file its numbered name only when
  it is whole (a run you stopped before today may have left a half copy: compare it with its save);
  `keep` refuses if the save changes while it works, and no longer counts a symbolic link as a copy.
  `changes` refuses, rather than calling files GONE, when it cannot look into a folder. `measure
  count` exits 1 and names a folder it cannot read, and `--newer-than FILE` no longer counts FILE.
- 27 December 2026: eight mends. `keep-save` names a 0-byte last copy as `EMPTY` and no copy, refuses
  when the last copy is the save itself (new `--json` names: `last_copy_empty`,
  `last_copy_same_file`), says `Run again` when another run took the name, and tells a full or
  failing disk from a permission fault. It and `changes` flush the folder after naming a file.
  `changes` no longer fails with a traceback on a records folder it may not list; `measure count
  --recursive` passes over a subfolder that goes while it runs.
- 30 December 2026: When a folder's permissions prevent `changes` from reaching a `--name` file,
  it now says `cannot read` and gives the reason. It used to say the file was missing.
- 30 December 2026: If a subfolder goes while `measure size` runs, it now gives the total for
  the rest of the folder. It used to leave the whole folder out.
- 30 December 2026: `measure size` now passes over files that disappear too. It reports how
  many files and subfolders it skipped on the affected folder's line and in `--json` as
  `skipped`. If the named folder goes away during the walk, the command now leaves it out
  with a reason and exits 1.
- 30 December 2026: `measure lines` and `measure words` now leave out a Word, PowerPoint or Excel
  file (`.docx`, `.pptx`, `.xlsx` and their kin), say why and exit 1. They used to count the bytes
  of the zip and print a number that meant nothing, with exit 0. Do not rely on an earlier count of
  such a file.
- 30 December 2026: `keep-save` now counts a `.ppsx`, `.ppsm`, `.potm`, `.xltm`, `.xlsb`, `.odt` or
  `.pages` file as arrived only when it opens as a zip. It used to keep a half-arrived one as a good
  copy: open any copy of these kinds that you kept earlier, to see that it is whole.
- 30 December 2026: `measure lines` and `measure words` now leave out zip archives under
  any name, including zipped `.odt`, `.pages` and `.zip` files. They also leave out downloads
  cut off at the end if they start with a zip header. They refuse `.ppsx`, `.ppsm`, `.potm`,
  `.xltm` and `.xlsb` files by name. They explain why, total the other files and exit 1.
  Earlier counts of archive bytes tell you nothing about the text inside.
- 30 December 2026: `measure count` now reports how many files and subfolders disappeared
  during the count, on the folder's line and in `--json` as `skipped`. Earlier counts could
  be short without warning.

## Contributing

Dev tooling only: `python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt` (pytest,
pytest-cov, ruff). Every change starts with a failing test.
