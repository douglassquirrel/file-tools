"""Tier 2: each command run as a user runs it. keep-save and changes call no outside program, so they
need no stubs. `run` calls the command's main() in this process with the arguments as typed; `script` starts
the real script in a fresh Python; `call` runs main() with the clock and the pause injected."""

import hashlib
import os
import subprocess
import sys
import zipfile

import pytest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


class Result:
    def __init__(self, code, out, err):
        self.code, self.out, self.err = code, out, err


@pytest.fixture
def script(tmp_path):
    """script(command, *args, cwd=None): the real script in the repository, in a fresh Python,
    from CWD (default tmp_path): proves the entry point works as a user runs it."""
    def go(command, *args, cwd=None):
        proc = subprocess.run([sys.executable, os.path.join(REPO, command), *map(str, args)],
                              check=False, capture_output=True, text=True,
                              cwd=cwd or tmp_path,
                              env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
        return Result(proc.returncode, proc.stdout, proc.stderr)
    return go


@pytest.fixture
def run(tmp_path, capsys, monkeypatch):
    """run(command, *args, cwd=None): the same, but the command's main() in this process (so
    coverage sees it), from CWD; an argparse exit becomes the exit code, as in the script."""
    from filetools import changes, keep_save, measure
    mains = {"keep-save": keep_save.main, "changes": changes.main, "measure": measure.main}

    def go(command, *args, cwd=None):
        monkeypatch.chdir(cwd or tmp_path)
        capsys.readouterr()
        try:
            code = mains[command]([str(a) for a in args])
        except SystemExit as leaving:
            code = leaving.code
        out, err = capsys.readouterr()
        return Result(code, out, err)
    return go


@pytest.fixture
def call(capsys):
    """call(main, argv, **injected): main(argv, **injected) here, with what it printed."""
    def go(main, argv, **injected):
        code = main([str(a) for a in argv], **injected)
        out, err = capsys.readouterr()
        return Result(code, out, err)
    return go


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def snapshot(*folders):
    """Every file under FOLDERS with its SHA-256: what a run must leave as it found it."""
    seen = {}
    for folder in folders:
        for root, dirs, files in os.walk(folder):
            for name in dirs:
                seen[os.path.join(root, name)] = "dir"
            for name in files:
                path = os.path.join(root, name)
                seen[path] = sha(path)
    return seen


def make_docx(path, revision="12", modified="2026-10-06T17:00:00Z", body="<w:document/>"):
    """An invented Word-shaped file: nothing in it comes from any real document."""
    core = ('<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/'
            'metadata/core-properties" xmlns:dcterms="http://purl.org/dc/terms/">'
            f'<cp:lastModifiedBy>Ada Example</cp:lastModifiedBy><cp:revision>{revision}'
            f'</cp:revision><dcterms:modified>{modified}</dcterms:modified></cp:coreProperties>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", body)
        z.writestr("docProps/core.xml", core)
    return path


STUBS = os.path.join(REPO, "tests", "stubs")


@pytest.fixture
def ffprobe(tmp_path_factory, monkeypatch):
    """The stand-in ffprobe (tests/stubs/ffprobe) linked into a folder first on PATH, with only the
    system's folders after it, so no real ffprobe is reached. Returns a function giving the calls
    it logged, each a list of its arguments."""
    folder = tmp_path_factory.mktemp("bin")   # apart from the test's files, so its log is not theirs
    os.symlink(os.path.join(STUBS, "ffprobe"), folder / "ffprobe")
    monkeypatch.setenv("PATH", f"{folder}:/usr/bin:/bin")

    def calls():
        log = folder / "ffprobe.log"
        lines = log.read_text(encoding="utf-8").split("\n") if log.exists() else []
        found, current = [], []
        for line in lines[:-1]:
            if line == "--":
                found.append(current)
                current = []
            else:
                current.append(line)
        return found
    return calls


@pytest.fixture(scope="session", autouse=True)
def stand_ins_are_never_written_over():
    """The shared stand-ins are files in the repository: check at the end that none was changed."""
    before = {name: sha(os.path.join(STUBS, name)) for name in os.listdir(STUBS)}
    yield
    assert {name: sha(os.path.join(STUBS, name)) for name in os.listdir(STUBS)} == before
