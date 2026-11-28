"""Tier 1: the pure parts of measure (PLAN.md, measure, 2, 4, 5)."""

from datetime import datetime, timedelta, timezone

import pytest

from filetools import measure

NOW = datetime(2026, 11, 28, 7, 30, 0, tzinfo=timezone.utc)
UTC = timezone.utc


# --- 2: the times --newer-than takes --------------------------------------------------------------

@pytest.mark.parametrize("text, when", [
    ("2026-11-27T08:12:00Z", datetime(2026, 11, 27, 8, 12, 0, tzinfo=UTC)),
    ("2026-11-27T08:12:30Z", datetime(2026, 11, 27, 8, 12, 30, tzinfo=UTC)),
    ("2026-11-27T08:12Z", datetime(2026, 11, 27, 8, 12, tzinfo=UTC)),
    ("2026-11-27T09:12:00+01:00", datetime(2026, 11, 27, 8, 12, tzinfo=UTC)),
    ("2026-11-27T03:12-05:00", datetime(2026, 11, 27, 8, 12, tzinfo=UTC)),
    ("2026-11-27", datetime(2026, 11, 27, tzinfo=UTC)),
    ("08:12Z", datetime(2026, 11, 28, 8, 12, tzinfo=UTC)),
    ("08:12:05Z", datetime(2026, 11, 28, 8, 12, 5, tzinfo=UTC)),
])
def test_a_time_is_read_as_utc(text, when):
    assert measure.utc_time(text, NOW) == when
    assert measure.utc_time(text, NOW).utcoffset() == timedelta(0)


@pytest.mark.parametrize("text", ["2026-11-27T08:12:00", "2026-11-27T08:12", "08:12"])
def test_a_time_with_no_zone_is_refused(text):
    with pytest.raises(ValueError, match="has no time zone: add Z for UTC"):
        measure.utc_time(text, NOW)


@pytest.mark.parametrize("text", ["yesterday", "2026-13-01", "2026-11-27T25:00Z", "", "27/11/2026",
                                  "2026-11-27T08:12:00+0100"])
def test_anything_else_is_not_a_time(text):
    with pytest.raises(ValueError, match="is not a time"):
        measure.utc_time(text, NOW)


# --- 5: lines and words ---------------------------------------------------------------------------

@pytest.mark.parametrize("content, lines", [
    (b"", 0),
    (b"\n", 1),
    (b"one", 1),
    (b"one\n", 1),
    (b"one\ntwo", 2),
    (b"one\ntwo\n", 2),
    (b"\n\n\n", 3),
    (b"caf\xc3\xa9\nna\xefve\n\xff\xfe", 3),
    (b"x" * (3 << 20) + b"\ny", 2),
])
def test_lines_count_a_last_line_with_no_newline(tmp_path, content, lines):
    path = tmp_path / "text.txt"
    path.write_bytes(content)
    assert measure.count_lines(path) == lines


@pytest.mark.parametrize("content, words", [
    (b"", 0),
    (b"   \n\t ", 0),
    (b"one", 1),
    (b"one two\tthree\nfour  five", 5),
    ("Grüße aus Köln, café".encode(), 4),
    (b"bad \xff\xfe bytes", 3),
    ("non breaking".encode(), 2),
])
def test_words_are_what_str_split_separates(tmp_path, content, words):
    path = tmp_path / "text.txt"
    path.write_bytes(content)
    assert measure.count_words(path) == words


# --- 4: playing times -----------------------------------------------------------------------------

@pytest.mark.parametrize("seconds, shown", [
    (0, "0:00:00.0"),
    (12.5, "0:00:12.5"),
    (205.43, "0:03:25.4"),
    (59.96, "0:01:00.0"),
    (3723.06, "1:02:03.1"),
    (36000, "10:00:00.0"),
])
def test_a_playing_time_is_shown_as_hours_minutes_seconds(seconds, shown):
    assert measure.clock(seconds) == shown


@pytest.mark.parametrize("text, seconds", [
    ("12.500000\n", 12.5),
    ("  3723.06  ", 3723.06),
    ("0", 0.0),
    ("N/A\n", None),
    ("", None),
    ("-1.0", None),
    ("nan", None),
    ("inf", None),
    ("12.5\n13.0\n", None),
])
def test_ffprobes_answer_is_a_duration_or_none(text, seconds):
    assert measure.duration(text) == seconds
