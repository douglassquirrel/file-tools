"""A file written whole beside its place, then given its name, never over another.

The flush to disk, the folder's flush and the naming on a disk without hard links are taken from
lobster-tools (github.com/douglassquirrel/lobster-tools), lobstertools/whole.py: flush, settle,
held_back, put_if_free. Left out of settle's surroundings: replacing a file and undoing a set."""

import errno
import fcntl
import os
import signal
from contextlib import contextmanager, suppress
from uuid import uuid4

NO_LINKS = (errno.ENOTSUP, errno.EOPNOTSUPP, errno.EPERM, errno.ENOSYS, errno.EMLINK)
NO_FULL_FLUSH = (errno.EINVAL, errno.ENOTSUP, errno.EOPNOTSUPP, errno.ENOTTY)
NO_FOLDER_FLUSH = (*NO_FULL_FLUSH, errno.EACCES)
STOPS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP, signal.SIGQUIT)
DENIED = (errno.EACCES, errno.EPERM)


class Unsettled(OSError):
    """The file has its name, but its folder could not be flushed to disk; filename is the file."""


class EmptyLeft(OSError):
    """The file could not be given its name, and the empty file holding that name could not be
    removed; filename is that file."""


def _flush(path):
    """Have PATH's data written to the disk; on a Mac fsync alone does not make the drive write."""
    held = os.open(path, os.O_RDONLY)
    try:
        os.fsync(held)
        if hasattr(fcntl, "F_FULLFSYNC"):
            try:
                fcntl.fcntl(held, fcntl.F_FULLFSYNC)
            except OSError as problem:
                if problem.errno not in NO_FULL_FLUSH:
                    raise
    finally:
        os.close(held)


def _rename_onto_empty(part, target):
    """For a disk without hard links (exFAT): take the name with an empty file, then rename PART
    onto it. Stops wait meanwhile; only a kill -9, a power cut or a drive that drops out here can
    leave the empty file."""
    held = signal.pthread_sigmask(signal.SIG_BLOCK, STOPS)
    try:
        os.close(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644))
        try:
            os.replace(part, target)
        except BaseException as first:
            try:
                os.remove(target)
            except FileNotFoundError:
                pass
            except OSError:
                if isinstance(first, OSError):
                    raise EmptyLeft(first.errno, first.strerror, target) from None
            raise
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, held)


def _publish(part, target):
    """Give PART the name TARGET; FileExistsError if anything has that name."""
    try:
        os.link(part, target)
    except OSError as problem:
        if problem.errno not in NO_LINKS:
            raise
        _rename_onto_empty(part, target)


def _settle(target):
    """Have the name TARGET written to the disk; a disk that cannot flush a folder writes it in
    its own time."""
    try:
        _flush(os.path.dirname(target) or ".")
    except OSError as problem:
        if problem.errno not in NO_FOLDER_FLUSH:
            raise Unsettled(problem.errno, problem.strerror, target) from None


def write_advice(problem):
    """What to do about a write that failed with PROBLEM, in a sentence."""
    if problem.errno in DENIED:
        return "Check the folder's permissions."
    if problem.errno in (errno.ENOSPC, errno.EDQUOT):
        return "Make room, then run again."
    return "Check that disk, then run again."


@contextmanager
def whole(target):
    """Yield the path of a hidden part file beside TARGET; when the caller has written and checked
    it, flush it, name it TARGET and flush the folder. Stopped before the naming, TARGET does not
    exist."""
    part = os.path.join(os.path.dirname(target), f".filetools-{uuid4().hex}.part")
    os.close(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644))
    try:
        yield part
        _flush(part)
        _publish(part, target)
        _settle(target)
    finally:
        with suppress(OSError):
            os.unlink(part)
