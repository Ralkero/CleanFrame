"""Looking for a newer CleanFrame on GitHub. Reads public release data, sends nothing about the user, installs nothing.
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
from dataclasses import dataclass
from pathlib import Path

from . import __version__, about, paths
from .components import downloads
from .errors import CleanFrameError

API = "https://api.github.com/repos/Ralkero/CleanFrame/releases?per_page=30"
EVERY = 24 * 3600
LIMIT = 4 << 20  # No sensible answer is larger.
ASSETS = {"installed": re.compile(r"CleanFrame-Setup-(.+)-x64\.exe"),
          "portable": re.compile(r"CleanFrame-Portable-(.+)-x64\.zip")}
_VERSION = re.compile(r"v?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?(?:\+[0-9A-Za-z.-]+)?")


class UpdateError(CleanFrameError):
    """The check did not work. Nothing else is affected."""


def parse(version: str) -> tuple | None:
    """A sort key by the rules of semver.org, or None if it is not a version. 1.0.0-beta.2 < 1.0.0-beta.10 < 1.0.0."""
    m = _VERSION.fullmatch(version.strip()) if isinstance(version, str) else None
    if not m:
        return None
    parts = tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in m[4].split(".")) if m[4] else ()
    return int(m[1]), int(m[2]), int(m[3]), not parts, parts


@dataclass(frozen=True)
class Asset:
    name: str
    url: str
    size: int
    sha256: str  # Empty if GitHub did not give one.


@dataclass(frozen=True)
class Release:
    version: str
    beta: bool
    notes: str
    page: str
    published: str
    assets: dict[str, Asset]  # By kind: "installed" and "portable".


def _asset(raw: dict) -> Asset | None:
    name, url, size = raw.get("name"), raw.get("browser_download_url"), raw.get("size")
    if not isinstance(name, str) or not isinstance(url, str) or not isinstance(size, int) or size <= 0:
        return None
    if raw.get("state", "uploaded") != "uploaded" or not url.startswith(about.REPOSITORY + "/releases/download/"):
        return None
    digest = raw.get("digest") or ""
    known = re.fullmatch(r"sha256:([0-9a-f]{64})", digest) if isinstance(digest, str) else None
    return Asset(name, url, size, known[1] if known else "")


def read(raw: object) -> list[Release]:
    """Releases that make sense, newest version first. Drafts and anything malformed are left out."""
    if not isinstance(raw, list):
        raise UpdateError("The answer about new versions could not be understood.")
    out = []
    for entry in raw:
        if not isinstance(entry, dict) or entry.get("draft") or parse(entry.get("tag_name")) is None:
            continue
        version = entry["tag_name"].strip().removeprefix("v")
        assets = {}
        for item in entry.get("assets") or []:
            asset = _asset(item) if isinstance(item, dict) else None
            for kind, pattern in ASSETS.items():
                m = pattern.fullmatch(asset.name) if asset else None
                if m and m[1] == version:
                    assets[kind] = asset
        out.append(Release(version, bool(entry.get("prerelease")) or "-" in version, str(entry.get("body") or ""),
                           f"{about.RELEASES}/tag/{entry['tag_name'].strip()}", str(entry.get("published_at") or ""),
                           assets))
    return sorted(out, key=lambda r: parse(r.version), reverse=True)


def newer(releases: list[Release], current: str = __version__, betas: bool | None = None) -> Release | None:
    """The newest release above this version. Betas only for those who use one, unless said otherwise."""
    if betas is None:
        betas = "-" in current
    return next((r for r in releases if parse(r.version) > parse(current) and (betas or not r.beta)), None)


def _state_file() -> Path:
    return paths.home() / "updates.json"


def _state() -> dict:
    try:
        found = json.loads(_state_file().read_text("utf-8"))
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def _remember(**values) -> None:
    try:
        _state_file().write_text(json.dumps({**_state(), **values}), "utf-8")
    except OSError:
        pass  # Then it is asked again next time.


def due(now: float | None = None) -> bool:
    """Whether an automatic check may be made. At most once a day, also after a failure."""
    now = now or time.time()
    last = _state().get("asked", 0)
    return not isinstance(last, (int, float)) or not 0 <= now - last < EVERY


def check(api: str = API, now: float | None = None) -> list[Release]:
    """Ask GitHub. Raises ``UpdateError`` with a reason for the user."""
    now = now or time.time()
    state = _state()
    wait = state.get("wait", 0)
    if isinstance(wait, (int, float)) and now < wait < now + 7200:
        raise _busy(wait - now)
    _remember(asked=now)
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if state.get("etag") and state.get("answer") is not None:
        headers["If-None-Match"] = state["etag"]  # An unchanged answer does not count against the limit.
    try:
        with downloads.open_url(api, headers, timeout=15) as response:
            body = response.read(LIMIT + 1)
            if len(body) > LIMIT:
                raise UpdateError("The answer about new versions could not be understood.")
            raw = json.loads(body)
            found = read(raw)
            _remember(etag=response.headers.get("ETag") or "", answer=raw)
            return found
    except urllib.error.HTTPError as exc:
        if exc.code == 304:
            return read(state["answer"])
        if exc.code in (403, 429):
            seconds = _seconds(exc.headers, now)
            _remember(wait=now + seconds)
            raise _busy(seconds) from exc
        raise UpdateError("GitHub could not answer just now.", f"HTTP {exc.code}. Try again later.") from exc
    except downloads.trouble() as exc:
        raise UpdateError("New versions could not be looked up.", "Check your internet connection. Everything else in "
                                                                  "CleanFrame works without one.") from exc
    except ValueError as exc:
        raise UpdateError("The answer about new versions could not be understood.") from exc


def _seconds(headers, now: float) -> float:
    try:
        if headers.get("retry-after"):
            return min(max(float(headers["retry-after"]), 60), 3600)
        return min(max(float(headers["x-ratelimit-reset"]) - now, 60), 3600)
    except (KeyError, TypeError, ValueError):
        return 60


def _busy(seconds: float) -> UpdateError:
    return UpdateError("GitHub has answered too many questions from your network for now.",
                       f"Try again in {max(1, round(seconds / 60))} minutes.")


def fetch(asset: Asset, tick: downloads.Tick) -> Path:
    """Download an update and check it. It is not started: that is up to the user."""
    if not asset.sha256:
        raise UpdateError("This file cannot be checked, because GitHub gave no checksum for it.",
                          "Download it from the release page instead.")
    folder = paths.updates_dir()
    downloads.need_space(folder, asset.size, asset.name)
    target = folder / asset.name
    downloads.fetch(asset.url, target, asset.size, asset.sha256, tick)
    try:  # Let Windows treat it like any download from a browser, with all its checks.
        Path(f"{target}:Zone.Identifier").write_text(f"[ZoneTransfer]\r\nZoneId=3\r\nHostUrl={asset.url}\r\n", "ascii")
    except OSError:
        pass
    for old in folder.iterdir():
        if old != target and (old.name.startswith("CleanFrame-")):
            old.unlink(missing_ok=True)
    return target
