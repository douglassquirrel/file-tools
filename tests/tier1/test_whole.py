"""Publishing a whole file without replacing any entry at its destination."""

import errno
import fcntl
import os
import signal
import stat

import pytest


@pytest.fixture(params=[True, False], ids=["hard-link", "no-hard-links"])
def publish(tmp_path, monkeypatch, request):
    from filetools.whole import whole

    if not request.param:
        def unsupported(*args):
            raise OSError(errno.ENOTSUP, "hard links unsupported")

        monkeypatch.setattr(os, "link", unsupported)
    target = tmp_path / "numbered"
    return whole(target), target


def test_publish_only_when_whole(publish):
    writing, target = publish
    with writing as part:
        with open(part, "wb") as out:
            out.write(b"whole")
        assert not target.exists()
    assert target.read_bytes() == b"whole"
    assert list(target.parent.iterdir()) == [target]


def test_publish_refuses_a_name_taken_at_the_last_moment(publish):
    writing, target = publish
    with pytest.raises(FileExistsError), writing as part:
        with open(part, "wb") as out:
            out.write(b"whole")
        target.symlink_to("missing")
    assert os.readlink(target) == "missing"
    assert list(target.parent.iterdir()) == [target]


def test_failed_write_never_publishes(tmp_path):
    from filetools.whole import whole

    target = tmp_path / "numbered"
    with pytest.raises(OSError, match="disk full"), whole(target) as part:
        with open(part, "wb") as out:
            out.write(b"partial")
        raise OSError(errno.ENOSPC, "disk full")
    assert list(tmp_path.iterdir()) == []


@pytest.fixture
def no_links(monkeypatch):
    """What an exFAT disk answers: no hard links, and no exclusive rename either."""
    def unsupported(*args):
        raise OSError(errno.ENOTSUP, "operation not supported")

    monkeypatch.setattr(os, "link", unsupported)
    monkeypatch.setattr("filetools.whole._rename_exclusive", unsupported, raising=False)


def put(target, data=b"whole"):
    from filetools.whole import whole

    with whole(str(target)) as part, open(part, "wb") as out:
        out.write(data)


def test_publishes_on_a_disk_without_hard_links_or_exclusive_rename(tmp_path, no_links):
    put(tmp_path / "numbered")
    assert (tmp_path / "numbered").read_bytes() == b"whole"
    assert list(tmp_path.iterdir()) == [tmp_path / "numbered"]


def test_without_hard_links_a_taken_name_is_still_refused(tmp_path, no_links):
    target = tmp_path / "numbered"
    target.symlink_to("missing")
    with pytest.raises(FileExistsError):
        put(target)
    assert os.readlink(target) == "missing"
    assert list(tmp_path.iterdir()) == [target]


def test_without_hard_links_a_stop_before_the_rename_leaves_no_empty_file(
        tmp_path, no_links, monkeypatch):
    def stop(*args):
        raise KeyboardInterrupt

    monkeypatch.setattr(os, "replace", stop)
    with pytest.raises(KeyboardInterrupt):
        put(tmp_path / "numbered")
    assert list(tmp_path.iterdir()) == []


def test_without_hard_links_stops_wait_until_the_name_has_the_file(
        tmp_path, no_links, monkeypatch):
    real, held = os.replace, []

    def watching(one, other):
        held.append(signal.pthread_sigmask(signal.SIG_BLOCK, []))
        real(one, other)

    monkeypatch.setattr(os, "replace", watching)
    put(tmp_path / "numbered")
    assert {signal.SIGTERM, signal.SIGINT, signal.SIGHUP, signal.SIGQUIT} <= held[0]
    assert signal.SIGTERM not in signal.pthread_sigmask(signal.SIG_BLOCK, [])


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_the_data_is_flushed_before_the_naming_and_the_folder_after_it(tmp_path, monkeypatch):
    target = tmp_path / "numbered"
    real, seen = os.fsync, []

    def watching(descriptor):
        seen.append((stat.S_ISDIR(os.fstat(descriptor).st_mode), target.exists()))
        real(descriptor)

    monkeypatch.setattr(os, "fsync", watching)
    put(target)
    assert seen == [(False, False), (True, True)]


def folder_flush_answers(monkeypatch, code):
    real = os.fsync

    def answer(descriptor):
        if stat.S_ISDIR(os.fstat(descriptor).st_mode):
            raise OSError(code, os.strerror(code))
        real(descriptor)

    monkeypatch.setattr(os, "fsync", answer)


@pytest.mark.parametrize("code", [errno.EINVAL, errno.ENOTSUP, errno.EOPNOTSUPP, errno.ENOTTY,
                                  errno.EACCES])
def test_a_folder_that_cannot_be_flushed_is_let_pass(tmp_path, monkeypatch, code):
    folder_flush_answers(monkeypatch, code)
    put(tmp_path / "numbered")
    assert (tmp_path / "numbered").read_bytes() == b"whole"


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_a_folder_flush_that_fails_is_told(tmp_path, monkeypatch):
    folder_flush_answers(monkeypatch, errno.EIO)
    with pytest.raises(OSError) as raised:
        put(tmp_path / "numbered")
    assert raised.value.filename == str(tmp_path / "numbered")
    assert list(tmp_path.iterdir()) == [tmp_path / "numbered"]


def test_a_part_file_that_cannot_be_tidied_does_not_undo_the_success(tmp_path, monkeypatch):
    def stuck(path):
        raise PermissionError(errno.EACCES, "permission denied")

    monkeypatch.setattr(os, "unlink", stuck)
    put(tmp_path / "numbered")
    assert (tmp_path / "numbered").read_bytes() == b"whole"


def test_an_empty_file_already_gone_is_not_reported_as_left(tmp_path, no_links, monkeypatch):
    def gone(target):
        os.unlink(target)
        raise FileNotFoundError(errno.ENOENT, "no such file")

    def broken(*args):
        raise OSError(errno.EIO, "input/output error")

    monkeypatch.setattr(os, "replace", broken)
    monkeypatch.setattr(os, "remove", gone)
    with pytest.raises(OSError) as raised:
        put(tmp_path / "numbered")
    assert type(raised.value) is OSError and raised.value.errno == errno.EIO
    assert list(tmp_path.iterdir()) == []


@pytest.mark.skipif(not hasattr(fcntl, "F_FULLFSYNC"), reason="only a Mac has the full flush")
@pytest.mark.parametrize("code, published", [(errno.ENOTSUP, True), (errno.EIO, False)])
def test_a_disk_may_lack_the_full_flush_but_not_fail_it(tmp_path, monkeypatch, code, published):
    def answer(*args):
        raise OSError(code, os.strerror(code))

    monkeypatch.setattr(fcntl, "fcntl", answer)
    if published:
        put(tmp_path / "numbered")
    else:
        with pytest.raises(OSError):
            put(tmp_path / "numbered")
    assert list(tmp_path.iterdir()) == ([tmp_path / "numbered"] if published else [])
