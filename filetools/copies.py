"""The numbered copies of a file in a folder: which is last, and what the next is called."""

import re
import unicodedata


def _nfc(text):
    return unicodedata.normalize("NFC", text)


def _number(name, prefix, ext):
    """The number in NAME if it is PREFIX, ASCII digits, EXT exactly; else None."""
    pattern = re.escape(_nfc(prefix)) + r"([0-9]+)" + re.escape(_nfc(ext))
    match = re.fullmatch(pattern, _nfc(name))
    return match.group(1) if match else None


def last_copy(names, prefix, ext):
    """The name among NAMES with the highest number, or None if none is a numbered copy."""
    found = [(int(digits), name) for name in names
             if (digits := _number(name, prefix, ext)) is not None]
    return max(found)[1] if found else None


def next_copy(last, prefix, ext, start=1):
    """The name after LAST, at the same zero-padded width; START, unpadded, if LAST is None."""
    if last is None:
        return f"{prefix}{start}{ext}"
    digits = _number(last, prefix, ext)
    return f"{prefix}{int(digits) + 1:0{len(digits)}d}{ext}"
