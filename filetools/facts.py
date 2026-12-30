"""The facts of one file: has it arrived, its hash, size, times and Office properties."""

import hashlib
import os
import re
import stat
import zipfile
from datetime import datetime, timedelta, timezone
from xml.etree import ElementTree
from zoneinfo import ZoneInfo

ZIP_BASED = {".docx", ".docm", ".dotx", ".dotm", ".pptx", ".pptm", ".potx",
             ".xlsx", ".xlsm", ".xltx", ".zip"}
# Zips too, so a save must open as one; no facts are read from these, and measure counts them.
CHECKED_ONLY = {".ppsx", ".ppsm", ".potm", ".xltm", ".xlsb", ".odt", ".pages"}
CP = "{http://schemas.openxmlformats.org/package/2006/metadata/core-properties}"
DCTERMS = "{http://purl.org/dc/terms/}"
W3CDTF = re.compile(r"(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)(?:\.(\d+))?(Z|[+-]\d\d:\d\d)")


def _ending(path):
    return os.path.splitext(str(path))[1].lower()


def is_office(path):
    return _ending(path) in ZIP_BASED - {".zip"}


def is_zip_based(path):
    return _ending(path) in ZIP_BASED


def arrival(path):
    """None if PATH has fully arrived; otherwise the reason it has not, in plain words."""
    try:
        info = os.stat(path)
    except FileNotFoundError:
        info = None
    return arrival_problem(info) or zip_arrival(path)


def arrival_problem(info):
    """Whether a stat result (None for a missing path) can describe an arrived save."""
    if info is None:
        return "it does not exist"
    if not stat.S_ISREG(info.st_mode):
        return "it is not a regular file"
    if info.st_size == 0:
        return "it is empty (0 bytes)"


def zip_arrival(path, handle=None):
    """Check zip completeness, using the open save when given one."""
    if is_zip_based(path) or _ending(path) in CHECKED_ONLY:
        try:
            with zipfile.ZipFile(handle if handle is not None else path) as archive:
                archive.namelist()
        except (zipfile.BadZipFile, EOFError):
            return "it does not open as a zip (an Office file is a zip): not complete yet?"
    return None


def _parse_time(text):
    match = W3CDTF.fullmatch((text or "").strip())
    if not match:
        return None
    year, month, day, hour, minute, second, fraction, offset = match.groups()
    micro = int((fraction or "0")[:6].ljust(6, "0"))
    if offset == "Z":
        zone = timezone.utc
    else:
        sign = 1 if offset[0] == "+" else -1
        zone = timezone(sign * timedelta(hours=int(offset[1:3]), minutes=int(offset[4:6])))
    try:
        when = datetime(int(year), int(month), int(day), int(hour), int(minute), int(second),
                        micro, tzinfo=zone)
    except ValueError:
        return None
    return when.astimezone(timezone.utc)


def core_properties(path, handle=None):
    """Revision, modified time (UTC) and last-modified-by from docProps/core.xml, or None when
    the file is not zip-based or has no readable core.xml. A missing element is None."""
    if not is_zip_based(path):
        return None
    try:
        with zipfile.ZipFile(handle if handle is not None else path) as archive:
            root = ElementTree.fromstring(archive.read("docProps/core.xml"))
    except (zipfile.BadZipFile, KeyError, OSError, EOFError, ElementTree.ParseError):
        return None

    def text(tag):
        element = root.find(tag)
        return element.text if element is not None else None

    return {
        "revision": text(CP + "revision"),
        "modified": _parse_time(text(DCTERMS + "modified")),
        "modified_by": text(CP + "lastModifiedBy"),
    }


class ReadFailed(OSError):
    """An open file could not be read to its end; filename is the file."""


def blocks(handle, path):
    """The rest of the open file HANDLE, a megabyte at a time; ReadFailed names it PATH."""
    while True:
        try:
            block = handle.read(1 << 20)
        except OSError as problem:
            raise ReadFailed(problem.errno, problem.strerror, str(path)) from None
        if not block:
            return
        yield block


def sha256_of(path):
    with open(path, "rb") as handle:
        return sha256_stream(handle, path)


def sha256_stream(handle, path):
    digest = hashlib.sha256()
    for block in blocks(handle, path):
        digest.update(block)
    return digest.hexdigest()


def thousands(number):
    return f"{number:,}"


def local_time(when, zone):
    """WHEN (an aware datetime) in ZONE, as YYYY-MM-DD HH:MM."""
    return when.astimezone(ZoneInfo(zone)).strftime("%Y-%m-%d %H:%M")
