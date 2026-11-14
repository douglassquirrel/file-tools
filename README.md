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

## Requirements

- macOS with the Python 3 that comes with it (`/usr/bin/python3`, 3.9 or later). It is written to
  run under Linux's Python 3.10 too, but hasn't been tried there yet.
- Nothing else: standard library only, no packages to install, no Homebrew.

## Installation

```bash
git clone https://github.com/douglassquirrel/file-tools.git
cd file-tools
./keep-save --help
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

## Errors and exit codes

Exit **0**: done. Exit **1**: refused, or FILE has not arrived; nothing was changed. Exit **2**:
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

## Testing

```bash
.venv/bin/pytest          # the whole suite, with coverage
.venv/bin/ruff check .    # lint
```

The suite needs no network and no outside programs. Every fixture is invented and made inside the
test. `tests/tier1/` tests the pure parts (numbering, arrival, `core.xml`, times, reports).
`tests/tier2/` runs each command as it is typed, in-process (`run`), as the real script in a fresh
Python (`script`), or with an injected clock for `--wait` (`call`). Coverage: **100%** (97 tests, 14
November 2026). The whole suite runs in about a second, with no slow tests.

**Tier 3, by hand, read-only.** On a real save and its copies folder: run `keep-save status` there
(it writes nothing), then `keep-save keep` with `--copies` pointing at a scratch folder outside the
project, and compare the diary line with one typed by hand from the same save. Done 14 November
2026 against a real 5 MB manuscript: the facts matched the hand-typed record exactly, and nothing in
its folder changed.

## Known limitations and non-goals

- `keep-save` does not compare the contents of two saves or check what is in a Word file. Other
  tools do that.
- It does not move a fresh download into place, and it does not keep a record of hashes between
  sessions.
- There is no `--dry-run` flag: `status` is `keep`'s dry run.
- Times are shown to the minute.

## Notes for users

- 14 November 2026: `keep-save` added.

## Contributing

Dev tooling only: `python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt` (pytest,
pytest-cov, ruff). Every change starts with a failing test.
