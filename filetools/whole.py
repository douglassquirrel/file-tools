"""A file written whole beside its place, then given its name, never over another.

The flush to disk and the naming on a disk without hard links are taken from lobster-tools
(github.com/douglassquirrel/lobster-tools), lobstertools/whole.py: flush, held_back, put_if_free."""

import errno
import fcntl
import os
import signal
from contextlib import contextmanager, suppress
from uuid import uuid4

NO_LINKS = (errno.ENOTSUP, errno.EOPNOTSUPP, errno.EPERM, errno.ENOSYS, errno.EMLINK)
NO_FULL_FLUSH = (errno.EINVAL, errno.ENOTSUP, errno.EOPNOTSUPP, errno.ENOTTY)
STOPS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP, signal.SIGQUIT)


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


@contextmanager
def whole(target):
    """Yield the path of a hidden part file beside TARGET; when the caller has written and checked
    it, flush it and name it TARGET. Stopped before that, TARGET does not exist."""
    part = os.path.join(os.path.dirname(target), f".filetools-{uuid4().hex}.part")
    os.close(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644))
    try:
        yield part
        _flush(part)
        _publish(part, target)
    finally:
        with suppress(OSError):
            os.unlink(part)
