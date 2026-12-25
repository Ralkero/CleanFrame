"""Downloading files whose size and checksum are known beforehand.

Every download is written under another name, continued after an interruption, and only given its real name once its
checksum is right. Nothing that differs from what CleanFrame was tested with is ever installed.
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import shutil
import time
import urllib.error
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

from ..errors import CleanFrameError

Tick = Callable[[int], None]
"""Called with the number of new bytes, or a negative number when some have to be fetched again. May raise
``Cancelled``: what was downloaded so far is kept."""

CHUNK = 1 << 20
ATTEMPTS = 5  # In a row without receiving anything.
TIMEOUT = 30


def trouble() -> tuple[type[Exception], ...]:
    """What can go wrong with a connection. Python's network modules take a tenth of a second to load, so that waits
    until something is really downloaded."""
    import http.client
    import ssl

    return urllib.error.URLError, http.client.HTTPException, TimeoutError, ConnectionError, ssl.SSLError


class DownloadError(CleanFrameError):
    """A file could not be fetched. Trying again continues where it stopped."""


def open_url(url: str, headers: dict[str, str] | None = None, timeout: float = TIMEOUT):
    """HTTPS checked by Windows itself, which can fetch root certificates that a new computer does not have yet.
    Plain HTTP is only allowed from this computer, for tests."""
    import ssl
    import urllib.request

    import truststore

    parts = urlsplit(url)
    if parts.scheme != "https" and parts.hostname not in ("127.0.0.1", "localhost"):
        raise DownloadError("CleanFrame only downloads over a secure connection.", url)
    request = urllib.request.Request(url, headers={"User-Agent": "CleanFrame", **(headers or {})})
    context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT) if parts.scheme == "https" else None
    return urllib.request.urlopen(request, timeout=timeout, context=context)


def file_hash(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def partial_file(target: Path, sha256: str) -> Path:
    return target.with_name(f"{target.name}.{sha256[:8]}.part")


def need_space(folder: Path, size: int, what: str) -> None:
    free = shutil.disk_usage(folder).free
    if free < size:
        raise CleanFrameError(f"There is not enough free disk space for {what}.",
                              f"It needs {size / 1e9:.1f} GB, but only {free / 1e9:.1f} GB are free on the disk with "
                              f"{folder}. Free some space or choose another folder.")


@contextlib.contextmanager
def disk_errors(folder: Path):
    """Turns a full or read-only disk into an explanation."""
    try:
        yield
    except OSError as exc:
        if exc.errno == errno.ENOSPC or getattr(exc, "winerror", 0) in (39, 112):
            raise CleanFrameError("The disk is full.", f"Free some space on the disk with {folder}, then try again. "
                                                       "What was finished is kept.") from exc
        if isinstance(exc, PermissionError):
            raise CleanFrameError(f"CleanFrame may not write to {folder}.", "Choose another folder, or close programs "
                                  f"that use files in it, then try again.\n\nDetails: {exc}") from exc
        raise


def fetch(url: str, target: Path, size: int, sha256: str, tick: Tick = lambda n: None) -> None:
    """Make ``target`` exist with exactly these contents."""
    if target.is_file() and target.stat().st_size == size and file_hash(target) == sha256:
        tick(size)
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    with disk_errors(target.parent):
        _fetch(url, target, size, sha256, tick)


def _fetch(url: str, target: Path, size: int, sha256: str, tick: Tick) -> None:
    partial = partial_file(target, sha256)
    digest, have = hashlib.sha256(), 0
    if partial.is_file():
        if partial.stat().st_size > size:
            partial.unlink()
        else:
            with partial.open("rb") as f:
                while block := f.read(CHUNK):
                    digest.update(block)
                    have += len(block)
            tick(have)
    failures, last = 0, ""
    while have < size:
        before = have
        try:
            with open_url(url, {"Range": f"bytes={have}-"} if have else None) as response:
                if have and response.status != 206:  # The server starts over, so do the same.
                    tick(-have)
                    digest, have = hashlib.sha256(), 0
                with partial.open("ab" if have else "wb") as out:
                    while have <= size and (block := response.read(CHUNK)):
                        out.write(block)
                        digest.update(block)
                        have += len(block)
                        tick(len(block))
            last = "the connection was closed too early"
        except urllib.error.HTTPError as exc:
            if exc.code == 416:
                raise _wrong(target, partial) from exc
            if exc.code in (401, 403, 404, 410):
                raise DownloadError(f"{target.name} is no longer available where it was published.",
                                    f"A newer version of CleanFrame may know the new place.\n\n{url}\nHTTP {exc.code}"
                                    ) from exc
            last = f"HTTP {exc.code}"
        except trouble() as exc:
            last = str(getattr(exc, "reason", "") or exc) or type(exc).__name__
        if have >= size:
            break
        failures = 1 if have > before else failures + 1
        if failures >= ATTEMPTS:
            raise DownloadError(f"{target.name} could not be downloaded.", "Check your internet connection and try "
                                f"again. It continues where it stopped.\n\nDetails: {last}")
        for _ in range(2 ** failures * 2):
            time.sleep(0.25)
            tick(0)  # So that it can be cancelled while waiting.
    if have != size or digest.hexdigest() != sha256:
        raise _wrong(target, partial)
    partial.replace(target)


def _wrong(target: Path, partial: Path) -> DownloadError:
    partial.unlink(missing_ok=True)
    return DownloadError(f"The download of {target.name} did not match its expected checksum and was deleted.",
                         "Try again. If it keeps happening, the file was changed where it is published, or something "
                         "between you and the server alters downloads. CleanFrame will not install it.")
