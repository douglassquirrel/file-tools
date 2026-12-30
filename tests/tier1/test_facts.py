"""Tier 1: whether a file has arrived and what its facts are (PLAN.md, keep-save, 1 and 3)."""

import hashlib
import zipfile
from datetime import datetime, timezone

import pytest

from filetools.facts import arrival, core_properties, is_office, local_time, sha256_of, thousands

CORE = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
 xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/"
 xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<dc:creator>Ada Example</dc:creator><cp:lastModifiedBy>{by}</cp:lastModifiedBy>
<cp:revision>{revision}</cp:revision>
<dcterms:modified xsi:type="dcterms:W3CDTF">{modified}</dcterms:modified>
</cp:coreProperties>"""


def office(path, core=None, extra=("word/document.xml",)):
    """An invented Office-shaped zip: a content-types part, EXTRA parts, and CORE if given."""
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        for name in extra:
            z.writestr(name, "<x/>")
        if core is not None:
            z.writestr("docProps/core.xml", core)
    return path


# --- arrival -------------------------------------------------------------------------------------

def test_a_missing_file_has_not_arrived(tmp_path):
    assert arrival(tmp_path / "save.docx") == "it does not exist"


def test_an_empty_file_has_not_arrived(tmp_path):
    path = tmp_path / "save.docx"
    path.write_bytes(b"")
    assert arrival(path) == "it is empty (0 bytes)"


def test_a_folder_has_not_arrived(tmp_path):
    path = tmp_path / "save.docx"
    path.mkdir()
    assert arrival(path) == "it is not a regular file"


def test_a_truncated_docx_has_not_arrived(tmp_path):
    whole = office(tmp_path / "whole.docx").read_bytes()
    path = tmp_path / "save.docx"
    path.write_bytes(whole[: len(whole) // 2])
    assert arrival(path) == "it does not open as a zip (an Office file is a zip): not complete yet?"


def test_a_whole_docx_has_arrived(tmp_path):
    assert arrival(office(tmp_path / "save.docx")) is None


def test_zip_check_applies_to_pptx_xlsx_and_zip_in_any_case(tmp_path):
    for name in ["deck.pptx", "sheet.XLSX", "bundle.zip", "macro.docm"]:
        path = tmp_path / name
        path.write_bytes(b"not a zip at all")
        assert arrival(path).startswith("it does not open as a zip"), name


OTHER_ZIPS = ["show.ppsx", "show.PPSM", "deck.potm", "sheet.xltm", "sheet.xlsb", "text.Odt",
              "book.pages"]


@pytest.mark.xfail(strict=True, reason="waiting for the code")
@pytest.mark.parametrize("name", OTHER_ZIPS)
def test_zip_check_applies_to_the_other_zip_based_endings(tmp_path, name):
    whole = office(tmp_path / "whole.zip", core=None).read_bytes()
    path = tmp_path / name
    path.write_bytes(whole[: len(whole) // 2])
    assert arrival(path) == "it does not open as a zip (an Office file is a zip): not complete yet?"


@pytest.mark.parametrize("name", OTHER_ZIPS)
def test_a_whole_zip_of_another_kind_has_arrived_and_no_facts_are_read_from_it(tmp_path, name):
    core = CORE.format(by="Ada Example", revision="7", modified="2026-10-06T17:00:00Z")
    path = office(tmp_path / name, core=core)
    assert arrival(path) is None
    assert core_properties(path) is None
    assert not is_office(path)


def test_a_non_empty_text_file_has_arrived_without_a_zip_check(tmp_path):
    path = tmp_path / "notes.txt"
    path.write_text("not a zip, and need not be\n", encoding="utf-8")
    assert arrival(path) is None


# --- core.xml ------------------------------------------------------------------------------------

def test_reads_revision_modified_time_and_last_modified_by(tmp_path):
    path = office(tmp_path / "s.docx", CORE.format(by="Ada Example", revision="31",
                                                   modified="2026-10-06T17:00:00Z"))
    assert core_properties(path) == {
        "revision": "31",
        "modified": datetime(2026, 10, 6, 17, 0, tzinfo=timezone.utc),
        "modified_by": "Ada Example",
    }


def test_non_ascii_and_markup_characters_in_last_modified_by(tmp_path):
    path = office(tmp_path / "s.docx", CORE.format(by="Zoë &amp; &lt;Bob&gt; \"Q\" $x \\",
                                                   revision="3", modified="2026-01-02T03:04:05Z"))
    assert core_properties(path)["modified_by"] == "Zoë & <Bob> \"Q\" $x \\"


def test_a_missing_element_is_none(tmp_path):
    core = CORE.format(by="A", revision="7", modified="2026-01-02T03:04:05Z")
    core = core.replace("<cp:revision>7</cp:revision>", "")
    assert core_properties(office(tmp_path / "s.pptx", core))["revision"] is None


def test_an_unreadable_modified_time_is_none(tmp_path):
    core = CORE.format(by="A", revision="7", modified="last Tuesday")
    assert core_properties(office(tmp_path / "s.docx", core))["modified"] is None


def test_fractional_seconds_and_offsets_in_modified_time(tmp_path):
    core = CORE.format(by="A", revision="7", modified="2026-01-02T03:04:05.123+01:00")
    assert core_properties(office(tmp_path / "s.docx", core))["modified"] == datetime(
        2026, 1, 2, 2, 4, 5, 123000, tzinfo=timezone.utc)


def test_no_core_xml_part_means_no_properties(tmp_path):
    assert core_properties(office(tmp_path / "s.docx")) is None


def test_malformed_core_xml_means_no_properties(tmp_path):
    assert core_properties(office(tmp_path / "s.docx", "<cp:coreProperties")) is None


def test_a_plain_file_has_no_properties(tmp_path):
    path = tmp_path / "notes.txt"
    path.write_text("hello", encoding="utf-8")
    assert core_properties(path) is None


# --- hashing, sizes, times -----------------------------------------------------------------------

def test_sha256_of_a_file(tmp_path):
    path = tmp_path / "f.bin"
    data = bytes(range(256)) * 5000
    path.write_bytes(data)
    assert sha256_of(path) == hashlib.sha256(data).hexdigest()


def test_thousands_separators():
    assert [thousands(n) for n in (0, 999, 1000, 4321987)] == ["0", "999", "1,000", "4,321,987"]


def test_london_time_in_summer_is_an_hour_ahead_of_utc():
    when = datetime(2026, 10, 6, 17, 0, tzinfo=timezone.utc)
    assert local_time(when, "Europe/London") == "2026-10-06 18:00"


def test_london_time_after_the_clocks_go_back_is_utc():
    # 25 October 2026, 01:00 UTC: British Summer Time ends.
    assert local_time(datetime(2026, 10, 25, 0, 59, tzinfo=timezone.utc),
                      "Europe/London") == "2026-10-25 01:59"
    assert local_time(datetime(2026, 10, 25, 1, 1, tzinfo=timezone.utc),
                      "Europe/London") == "2026-10-25 01:01"


def test_another_zone():
    when = datetime(2026, 10, 6, 17, 0, tzinfo=timezone.utc)
    assert local_time(when, "America/New_York") == "2026-10-06 13:00"


def test_an_impossible_date_in_modified_time_is_none(tmp_path):
    core = CORE.format(by="A", revision="7", modified="2026-13-40T03:04:05Z")
    assert core_properties(office(tmp_path / "s.docx", core))["modified"] is None
