"""Tier 1: gathering a file's facts and the copies, and writing them out (PLAN.md, keep-save, 3,
4, 7 and 8)."""

import errno
import hashlib
import json
import os
import zipfile
from datetime import datetime, timezone

import pytest

from filetools.keep_save import copy_new, diary_line, gather, json_report, text_report

ZONE = "Europe/London"
CORE = ('<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/'
        'core-properties" xmlns:dcterms="http://purl.org/dc/terms/">'
        '<cp:lastModifiedBy>Ada Example</cp:lastModifiedBy><cp:revision>31</cp:revision>'
        '<dcterms:modified>2026-10-06T17:00:00Z</dcterms:modified></cp:coreProperties>')
# 6 October 2026, 16:58:30 UTC: the file's own modification time, two minutes before core.xml's.
MTIME = datetime(2026, 10, 6, 16, 58, 30, tzinfo=timezone.utc).timestamp()


def save(path, core=CORE, body="<w:document/>"):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", body)
        if core is not None:
            z.writestr("docProps/core.xml", core)
    os.utime(path, (MTIME, MTIME))
    return path


def folder(tmp_path, *names, content=b"old"):
    copies = tmp_path / "compare"
    copies.mkdir()
    for name in names:
        (copies / name).write_bytes(content)
    return copies


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_gathers_the_facts_of_an_office_file_and_its_copies(tmp_path):
    path = save(tmp_path / "Book.docx")
    copies = folder(tmp_path, "ms240.docx", "ms241.docx", "notes.txt")
    facts = gather(str(path), str(copies), "ms", 1)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    assert facts == {
        "file": str(path),
        "sha256": digest,
        "sha256_short": digest[:8],
        "size": path.stat().st_size,
        "file_time": datetime(2026, 10, 6, 16, 58, 30, tzinfo=timezone.utc),
        "office": True,
        "revision": "31",
        "modified": datetime(2026, 10, 6, 17, 0, tzinfo=timezone.utc),
        "modified_by": "Ada Example",
        "last_copy": os.path.join(str(copies), "ms241.docx"),
        "identical_to_last": False,
        "last_copy_empty": False,
        "last_copy_same_file": False,
        "next_copy": os.path.join(str(copies), "ms242.docx"),
    }


def test_knows_when_the_file_is_identical_to_the_last_copy(tmp_path):
    path = save(tmp_path / "Book.docx")
    copies = folder(tmp_path)
    (copies / "ms7.docx").write_bytes(path.read_bytes())
    assert gather(str(path), str(copies), "ms", 1)["identical_to_last"] is True


def test_with_no_copies_there_is_no_last_and_the_next_is_the_start(tmp_path):
    path = save(tmp_path / "Book.docx")
    facts = gather(str(path), str(folder(tmp_path)), "ms", 5)
    assert facts["last_copy"] is None
    assert facts["identical_to_last"] is None
    assert facts["next_copy"].endswith(os.sep + "ms5.docx")


def test_a_folder_named_like_a_copy_is_not_a_copy(tmp_path):
    path = save(tmp_path / "Book.docx")
    copies = folder(tmp_path, "ms3.docx")
    (copies / "ms9.docx").mkdir()
    assert gather(str(path), str(copies), "ms", 1)["last_copy"].endswith("ms3.docx")


def test_a_plain_file_has_no_office_facts(tmp_path):
    path = tmp_path / "notes.txt"
    path.write_text("hello\n", encoding="utf-8")
    facts = gather(str(path), str(folder(tmp_path)), "v", 1)
    assert (facts["office"], facts["revision"], facts["modified"], facts["modified_by"]) == (
        False, None, None, None)


def test_the_text_report_for_an_office_file(tmp_path):
    path = save(tmp_path / "Book.docx")
    copies = folder(tmp_path, "ms241.docx")
    facts = gather(str(path), str(copies), "ms", 1)
    d = facts["sha256"]
    assert text_report(facts, ZONE) == [
        f"file:        {path}",
        "arrived:     yes",
        f"sha256:      {d}",
        f"cited as:    {d[:8]}…",
        f"size:        {facts['size']:,} bytes",
        "file time:   2026-10-06 17:58 Europe/London",
        "revision:    31",
        "saved:       2026-10-06 18:00 Europe/London, by Ada Example",
        f"last copy:   {copies}{os.sep}ms241.docx (differs)",
        f"next copy:   {copies}{os.sep}ms242.docx",
    ]


def test_the_text_report_says_when_identical_and_when_there_is_no_copy(tmp_path):
    path = tmp_path / "notes.txt"
    path.write_text("hello\n", encoding="utf-8")
    copies = folder(tmp_path)
    lines = text_report(gather(str(path), str(copies), "v", 1), ZONE)
    assert "last copy:   none" in lines
    assert not any(line.startswith(("revision:", "saved:")) for line in lines)
    (copies / "v1.txt").write_text("hello\n", encoding="utf-8")
    lines = text_report(gather(str(path), str(copies), "v", 1), ZONE)
    assert f"last copy:   {copies}{os.sep}v1.txt (identical: this file is already kept)" in lines


def test_the_text_report_for_an_office_file_without_core_xml(tmp_path):
    path = save(tmp_path / "Book.docx", core=None)
    lines = text_report(gather(str(path), str(folder(tmp_path)), "ms", 1), ZONE)
    assert "properties:  none readable in docProps/core.xml" in lines
    assert not any(line.startswith(("revision:", "saved:")) for line in lines)


def test_the_text_report_with_core_xml_lacking_time_and_author(tmp_path):
    core = CORE.replace("<cp:lastModifiedBy>Ada Example</cp:lastModifiedBy>", "").replace(
        "2026-10-06T17:00:00Z", "soon")
    path = save(tmp_path / "Book.docx", core=core)
    lines = text_report(gather(str(path), str(folder(tmp_path)), "ms", 1), ZONE)
    assert "saved:       unknown" in lines


def test_the_diary_line_for_an_office_file_uses_the_core_xml_time(tmp_path):
    path = save(tmp_path / "Book.docx")
    facts = gather(str(path), str(folder(tmp_path)), "ms", 1)
    facts["file"] = "Book-final.docx"
    assert diary_line(facts, "tools/compare/ms242.docx", ZONE) == (
        f"`Book-final.docx` saved 18:00, SHA-256 `{facts['sha256'][:8]}…`, revision 31, "
        f"{facts['size']:,} bytes. Kept as `tools/compare/ms242.docx`.")


def test_the_diary_line_for_a_plain_file_uses_its_own_time_and_has_no_revision(tmp_path):
    path = tmp_path / "notes.txt"
    path.write_bytes(b"x" * 1234)
    os.utime(path, (MTIME, MTIME))
    facts = gather(str(path), str(folder(tmp_path)), "v", 1)
    facts["file"] = "notes.txt"
    assert diary_line(facts, "c/v1.txt", ZONE) == (
        f"`notes.txt` saved 17:58, SHA-256 `{facts['sha256'][:8]}…`, 1,234 bytes. "
        "Kept as `c/v1.txt`.")


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_the_json_report_carries_every_fact_with_times_in_the_zone(tmp_path):
    path = save(tmp_path / "Book.docx")
    copies = folder(tmp_path, "ms241.docx")
    facts = gather(str(path), str(copies), "ms", 1)
    data = json.loads(json_report(facts, ZONE))
    assert data == {
        "file": str(path),
        "arrived": True,
        "sha256": facts["sha256"],
        "sha256_short": facts["sha256"][:8],
        "size": facts["size"],
        "file_time": "2026-10-06T17:58:30+01:00",
        "office": True,
        "revision": "31",
        "modified": "2026-10-06T18:00:00+01:00",
        "modified_by": "Ada Example",
        "last_copy": str(copies / "ms241.docx"),
        "identical_to_last": False,
        "last_copy_empty": False,
        "last_copy_same_file": False,
        "next_copy": str(copies / "ms242.docx"),
        "zone": ZONE,
    }


def test_the_json_report_adds_kept_and_diary_and_keeps_text_as_data(tmp_path):
    # A file name cannot hold "/", so "</script>" goes in the kept path and the diary line.
    path = tmp_path / 'od"d $x\\ \n <script> é.txt'
    path.write_text("x", encoding="utf-8")
    facts = gather(str(path), str(folder(tmp_path)), "v", 1)
    kept, diary = 'c/</script>"\\$é', "`d` \n </script>"
    data = json.loads(json_report(facts, ZONE, kept=kept, diary=diary))
    assert (data["file"], data["kept"], data["diary"], data["modified"]) == (
        str(path), kept, diary, None)


def test_the_text_report_for_core_xml_without_a_revision(tmp_path):
    core = CORE.replace("<cp:revision>31</cp:revision>", "")
    path = save(tmp_path / "Book.docx", core=core)
    lines = text_report(gather(str(path), str(folder(tmp_path)), "ms", 1), ZONE)
    assert not any(line.startswith("revision:") for line in lines)
    assert "saved:       2026-10-06 18:00 Europe/London, by Ada Example" in lines


def test_a_copy_that_fails_part_way_leaves_nothing(tmp_path):
    from filetools.whole import whole

    class Failing:
        def seek(self, position):
            pass

        def read(self, size):
            raise OSError(errno.EIO, "input/output error")

    with pytest.raises(OSError, match="input/output"), whole(str(tmp_path / "ms1.docx")) as part:
        copy_new(Failing(), part)
    assert list(tmp_path.iterdir()) == []
