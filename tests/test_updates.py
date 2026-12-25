"""Finding new versions, against made-up answers. And what a bug report gives away."""

import json
import re

import pytest

from cleanframe import __version__, about, paths, updates
from cleanframe.components import downloads

from .test_components import DATA, server, sha  # noqa: F401


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("CLEANFRAME_HOME", str(tmp_path / "home"))


def release(tag, *, prerelease=False, draft=False, assets=("Setup", "Portable"), **more):
    v = tag.removeprefix("v")
    ends = {"Setup": "exe", "Portable": "zip"}
    return {"tag_name": tag, "prerelease": prerelease, "draft": draft, "body": f"Notes for {v}",
            "published_at": "2027-01-01T00:00:00Z",
            "assets": [{"name": f"CleanFrame-{k}-{v}-x64.{ends[k]}", "size": 100, "state": "uploaded",
                        "digest": "sha256:" + "a" * 64,
                        "browser_download_url": f"{about.REPOSITORY}/releases/download/{tag}/CleanFrame-{k}-{v}-x64"}
                       for k in assets], **more}


def test_versions_are_ordered_as_semver_says():
    order = ["0.2.9", "0.3.0-alpha", "0.3.0-alpha.1", "0.3.0-alpha.beta", "0.3.0-beta", "0.3.0-beta.2",
             "0.3.0-beta.11", "0.3.0-rc.1", "0.3.0", "0.3.1", "0.10.0", "1.0.0"]
    keys = [updates.parse(v) for v in order]
    assert keys == sorted(keys) and len(set(keys)) == len(keys)
    assert updates.parse("v1.2.3+build.5") == updates.parse("1.2.3")
    for bad in ("", "latest", "1.2", "v1.2.3.4", None, 5, "1.2.3-", "1.2.3 "[:-1] + "x"):
        assert updates.parse(bad) is None, bad


def test_this_version_is_valid():
    assert updates.parse(__version__) is not None


def test_betas_are_only_offered_to_those_who_use_them():
    found = updates.read([release("v0.4.0-beta.1", prerelease=True), release("v0.3.0"), release("v9.0.0", draft=True)])
    assert [r.version for r in found] == ["0.4.0-beta.1", "0.3.0"], "drafts are not releases"
    assert updates.newer(found, "0.3.0-beta.1").version == "0.4.0-beta.1"
    assert updates.newer(found, "0.2.0").version == "0.3.0"
    assert updates.newer(found, "0.3.0") is None
    assert updates.newer(found, "0.3.0", betas=True).version == "0.4.0-beta.1"
    assert updates.newer(found, "0.3.0-beta.1", betas=False).version == "0.3.0", "from a beta to the finished version"
    assert updates.newer(found, "1.0.0", betas=True) is None, "never offer an older version"


def test_the_right_file_is_chosen():
    raw = release("v1.0.0")
    raw["assets"] += [{"name": "SHA256SUMS.txt", "size": 5,
                       "browser_download_url": f"{about.REPOSITORY}/releases/download/v1.0.0/SHA256SUMS.txt"},
                      {"name": "CleanFrame-Setup-0.9.0-x64.exe", "size": 5,
                       "browser_download_url": f"{about.REPOSITORY}/releases/download/v1.0.0/old"}]
    assets = updates.read([raw])[0].assets
    assert assets["installed"].name == "CleanFrame-Setup-1.0.0-x64.exe"
    assert assets["portable"].name == "CleanFrame-Portable-1.0.0-x64.zip"


def test_odd_answers_do_no_harm():
    elsewhere = release("v2.0.0")
    for a in elsewhere["assets"]:
        a["browser_download_url"] = "https://example.com/evil.exe"
    half = release("v3.0.0")
    for a in half["assets"]:
        a["state"] = "starter"
    odd = [None, 5, {}, {"tag_name": 3}, {"tag_name": "nightly"}, {"tag_name": "v4.0.0", "assets": None, "body": None},
           elsewhere, half, {"tag_name": "v5.0.0", "assets": [None, {"name": 1}, {"name": "x", "size": "9"}]}]
    found = {r.version: r for r in updates.read(odd)}
    assert set(found) == {"2.0.0", "3.0.0", "4.0.0", "5.0.0"} and not any(r.assets for r in found.values())
    for bad in ({"message": "no"}, None, "text"):
        with pytest.raises(updates.UpdateError):
            updates.read(bad)


def test_asking(server):  # noqa: F811
    server.files["r"] = json.dumps([release("v99.0.0")]).encode()
    assert updates.due()
    assert updates.check(server.url("r"))[0].version == "99.0.0"
    assert not updates.due(), "at most once a day"
    assert updates.due(now=__import__("time").time() + updates.EVERY + 5)
    server.files["r"] = b"<html>not json"
    with pytest.raises(updates.UpdateError, match="understood"):
        updates.check(server.url("r"))


def test_offline_and_errors(server):  # noqa: F811
    server.status["r"] = 500
    with pytest.raises(updates.UpdateError, match="could not answer"):
        updates.check(server.url("r"))
    with pytest.raises(updates.UpdateError, match="could not be looked up"):
        updates.check("http://127.0.0.1:9/nothing-listens-here")


def test_too_many_questions(server):  # noqa: F811
    server.status["r"] = 403
    with pytest.raises(updates.UpdateError, match="too many"):
        updates.check(server.url("r"))
    asked = len(server.asked)
    with pytest.raises(updates.UpdateError, match="too many"):
        updates.check(server.url("r"))
    assert len(server.asked) == asked, "it asked again before it was allowed to"


def test_an_update_is_checked_but_not_started(server):  # noqa: F811
    server.files["u"] = DATA
    name = "CleanFrame-Setup-9.0.0-x64.exe"
    (paths.updates_dir() / "CleanFrame-Setup-8.0.0-x64.exe").write_bytes(b"old")
    good = updates.Asset(name, server.url("u"), len(DATA), sha(DATA))
    file = updates.fetch(good, lambda n: None)
    assert file.read_bytes() == DATA and [p.name for p in paths.updates_dir().iterdir()] == [name]
    if __import__("os").name == "nt":
        with open(f"{file}:Zone.Identifier") as f:
            assert "ZoneId=3" in f.read(), "Windows should check it like any other download"
    file.unlink()
    with pytest.raises(downloads.DownloadError, match="checksum"):
        updates.fetch(updates.Asset(name, server.url("u"), len(DATA), "0" * 64), lambda n: None)
    with pytest.raises(updates.UpdateError, match="cannot be checked"):
        updates.fetch(updates.Asset(name, server.url("u"), len(DATA), ""), lambda n: None)


PRIVATE = [
    r"Opened C:\Users\annasmith\Videos\Holiday in Rome.mp4 ok",
    "Could not read “Holiday with Anna 2024.mkv”: bad",
    r"\\NAS\media\Anna, Bob\x.mkv failed", "C:/Users/annasmith/a b/c.txt: gone",
    r"D:\Films (new)\Anna; Bob\clip.mp4", "/home/annasmith/Videos/Anna.mov", "/run/media/annasmith/disk/Bob.webm",
    r'{"path": "D:\\Films\\Anna\\Rome.mp4"}', "Reading ANNA.MP4", "by annasmith on ANNAS-PC",
    "token ghp_abcdef1234567890 for anna@example.com", "Bob's film.cleanframe", r"open('D:\Bob's films\Anna\x.txt')",
]


@pytest.mark.parametrize("line", PRIVATE)
def test_reports_leave_out_private_details(line, monkeypatch):
    monkeypatch.setattr(about.getpass, "getuser", lambda: "annasmith")
    monkeypatch.setenv("COMPUTERNAME", "ANNAS-PC")
    out = about.redact(line)
    assert not re.search(r"anna|bob|rome|holiday|films|ghp_|NAS", out, re.IGNORECASE), out


def test_reports_keep_what_helps(monkeypatch):
    monkeypatch.setattr(about.getpass, "getuser", lambda: "annasmith")
    text = "2026-12-24 16:02:30,240 ERROR cleanframe.worker: torch 2.15.0+rocm10.2.0, RX 9070 XT: out of memory"
    assert about.redact(text) == text
    (paths.logs_dir() / "worker.log").write_text(f"Reading {paths.home()}\\results\\x\nSomething broke\n", "utf-8")
    report = about.report({"gpu": "Some card"})
    assert __version__ in report and "Something broke" in report and "Some card" in report
    assert str(paths.home()) not in report
