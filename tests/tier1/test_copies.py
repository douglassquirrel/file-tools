"""Tier 1: finding the last numbered copy and naming the next (PLAN.md, keep-save, 4)."""

from filetools.copies import last_copy, next_copy


def test_finds_the_highest_number_among_ms203_to_ms241():
    names = [f"ms{n}.docx" for n in range(203, 242)]
    assert last_copy(names, "ms", ".docx") == "ms241.docx"


def test_the_copy_after_ms241_is_ms242():
    assert next_copy("ms241.docx", "ms", ".docx") == "ms242.docx"


def test_the_copy_after_ms9_is_ms10():
    assert next_copy("ms9.docx", "ms", ".docx") == "ms10.docx"


def test_the_copy_after_ms099_is_ms100():
    assert next_copy("ms099.docx", "ms", ".docx") == "ms100.docx"


def test_keeps_the_width_of_zero_padded_numbers():
    assert next_copy("ms007.docx", "ms", ".docx") == "ms008.docx"


def test_compares_numbers_not_names():
    assert last_copy(["ms9.docx", "ms10.docx"], "ms", ".docx") == "ms10.docx"


def test_ignores_other_prefixes_extensions_and_shapes():
    names = ["ms5.docx", "draft99.docx", "ms99.pptx", "ms99.docx.bak", "msx.docx",
             "ms.docx", "xms99.docx", "ms9 9.docx", "ms12.DOCX"]
    assert last_copy(names, "ms", ".docx") == "ms5.docx"


def test_no_copies_means_no_last_copy():
    assert last_copy(["notes.txt"], "ms", ".docx") is None


def test_with_no_copies_the_first_is_the_start_number_unpadded():
    assert next_copy(None, "ms", ".docx") == "ms1.docx"
    assert next_copy(None, "ms", ".docx", start=203) == "ms203.docx"
    assert next_copy(None, "ms", ".docx", start=0) == "ms0.docx"


def test_a_file_with_no_extension_numbers_names_with_none():
    assert last_copy(["ms3", "ms4", "ms5.txt"], "ms", "") == "ms4"
    assert next_copy("ms4", "ms", "") == "ms5"


def test_prefix_and_extension_are_matched_literally_not_as_patterns():
    names = ["a.b1.c+d", "aXb2.c+d", "a.b3.cccd"]
    assert last_copy(names, "a.b", ".c+d") == "a.b1.c+d"


def test_non_ascii_prefix():
    assert next_copy("épreuve12.pdf", "épreuve", ".pdf") == "épreuve13.pdf"


def test_matches_a_prefix_whatever_its_unicode_normal_form_and_returns_the_name_as_found():
    import unicodedata
    nfd = unicodedata.normalize("NFD", "épreuve7.pdf")
    nfc_prefix = unicodedata.normalize("NFC", "épreuve")
    assert last_copy([nfd], nfc_prefix, ".pdf") == nfd


def test_only_ascii_digits_count_as_a_number():
    assert last_copy(["ms٣.docx", "ms2.docx"], "ms", ".docx") == "ms2.docx"
