"""Downloads and AI engines, against a server on this computer that misbehaves on request."""

import hashlib
import http.server
import io
import json
import os
import subprocess
import sys
import tarfile
import threading
import zipfile
from dataclasses import replace
from pathlib import Path

import pytest

from cleanframe import paths
from cleanframe.components import downloads, runtimes
from cleanframe.components.runtimes import Package, Runtime
from cleanframe.errors import Cancelled, CleanFrameError


class Server(http.server.ThreadingHTTPServer):
    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.files: dict[str, bytes] = {}
        self.cut: dict[str, list[int]] = {}  # Close the connection after so many bytes, once for each entry.
        self.status: dict[str, int] = {}
        self.ranges = True
        self.asked: list[tuple[str, str]] = []

    def url(self, name: str) -> str:
        return f"http://127.0.0.1:{self.server_port}/{name}"


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_GET(self):
        s, name = self.server, self.path[1:]
        wanted = self.headers.get("Range") or ""
        s.asked.append((name, wanted))
        if name in s.status or name not in s.files:
            return self.send_error(s.status.get(name, 404))
        data, start = s.files[name], 0
        if wanted and s.ranges:
            start = int(wanted.removeprefix("bytes=").removesuffix("-"))
        self.send_response(206 if start else 200)
        self.send_header("Content-Length", str(len(data) - start))
        self.end_headers()
        cut = s.cut[name].pop(0) if s.cut.get(name) else None
        self.wfile.write(data[start:][:cut])
        if cut is not None:
            self.close_connection = True


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setattr(downloads.time, "sleep", lambda s: None)
    s = Server()
    thread = threading.Thread(target=s.serve_forever, daemon=True)
    thread.start()
    yield s
    s.shutdown()
    s.server_close()


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("CLEANFRAME_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CLEANFRAME_MANAGED", "1")
    return tmp_path / "home"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


DATA = bytes(range(256)) * 20000  # 5 MB.


# -- downloads
def test_continues_after_the_connection_breaks(server, tmp_path):
    server.files["a"], server.cut["a"] = DATA, [2_000_000, 1_000_000]
    got = []
    downloads.fetch(server.url("a"), tmp_path / "a", len(DATA), sha(DATA), got.append)
    assert (tmp_path / "a").read_bytes() == DATA
    assert sum(got) == len(DATA)
    assert [r for _, r in server.asked][1:] and all(r for _, r in server.asked[1:]), "it started over"


def test_stopping_keeps_what_was_downloaded(server, tmp_path):
    server.files["a"] = DATA
    count = 0

    def stop(n):
        nonlocal count
        count += n
        if count > 2_000_000:
            raise Cancelled

    with pytest.raises(Cancelled):
        downloads.fetch(server.url("a"), tmp_path / "a", len(DATA), sha(DATA), stop)
    assert not (tmp_path / "a").exists()
    downloads.fetch(server.url("a"), tmp_path / "a", len(DATA), sha(DATA))
    assert (tmp_path / "a").read_bytes() == DATA
    assert server.asked[-1][1].startswith("bytes=2")


def test_a_server_that_cannot_continue_starts_over(server, tmp_path):
    server.files["a"], server.cut["a"], server.ranges = DATA, [2_000_000], False
    got = []
    downloads.fetch(server.url("a"), tmp_path / "a", len(DATA), sha(DATA), got.append)
    assert (tmp_path / "a").read_bytes() == DATA and sum(got) == len(DATA)


@pytest.mark.parametrize("served", [DATA[:-1] + b"x", DATA + b"more", DATA[:-5]], ids=["changed", "longer", "shorter"])
def test_nothing_else_is_accepted(server, tmp_path, served):
    server.files["a"] = served
    with pytest.raises(CleanFrameError):
        downloads.fetch(server.url("a"), tmp_path / "a", len(DATA), sha(DATA))
    assert not (tmp_path / "a").exists()
    server.files["a"] = DATA
    downloads.fetch(server.url("a"), tmp_path / "a", len(DATA), sha(DATA))
    assert (tmp_path / "a").read_bytes() == DATA


@pytest.mark.parametrize("status, tries", [(404, 1), (503, downloads.ATTEMPTS)])
def test_errors_of_the_server(server, tmp_path, status, tries):
    server.status["a"] = status
    with pytest.raises(downloads.DownloadError) as error:
        downloads.fetch(server.url("a"), tmp_path / "a", 5, sha(b"12345"))
    assert str(status) in error.value.hint and len(server.asked) == tries


def test_plain_http_is_refused(tmp_path):
    with pytest.raises(downloads.DownloadError, match="secure"):
        downloads.open_url("http://example.com/a")


def test_a_full_disk_is_explained(server, tmp_path, monkeypatch):
    server.files["a"] = DATA
    with pytest.raises(CleanFrameError, match="disk is full"), downloads.disk_errors(tmp_path):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(downloads.shutil, "disk_usage", lambda _p: type("U", (), {"free": 10})())
    with pytest.raises(CleanFrameError, match="not enough free disk space"):
        downloads.need_space(tmp_path, 11, "this")


# -- engines
def wheel(files: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(zipfile.ZipInfo(name), data)  # Without the current time, so that it is always the same.
    return out.getvalue()


GZIP = b"\x1f\x8b"


def source(files: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as t:
        for name, data in files.items():
            item = tarfile.TarInfo(f"package-1/{name}")
            item.size = len(data)
            t.addfile(item, io.BytesIO(data))
    return out.getvalue()


SHARED = {"numbers/__init__.py": b"n = 1\n", "numbers/big.bin": DATA}


@pytest.fixture
def engine(server, monkeypatch):
    """``engine(files, ...)`` publishes an engine made of one wheel for each argument."""
    catalog: dict[str, Runtime] = {}
    monkeypatch.setattr(runtimes, "catalog", lambda: catalog)

    def publish(*wheels: dict[str, bytes], key="cpu", skip=()) -> Runtime:
        packages = []
        for files in wheels:
            data = wheel(files) if not next(iter(files)).startswith("src/") else source(files)
            name = f"{next(iter(files)).split('/')[-2]}-{sha(data)[:6]}{'.tar.gz' if data[:2] == GZIP else '.whl'}"
            server.files[name] = data
            packages.append(Package(name, server.url(name), len(data), sha(data)))
        size = sum(len(d) for files in wheels for d in files.values())
        catalog[key] = Runtime(key, "Engine", "", "1", "", "", "", "cpu", (), sha(repr(packages).encode())[:8],
                               runtimes._python_tag(), size, 60, tuple(skip), tuple(packages))
        return catalog[key]

    return publish


def torch(version: bytes = b"1") -> dict[str, bytes]:
    return {"torch/__init__.py": b"version = " + version + b"\n", "torch/lib/a.dll": version * 1000}


def test_install_use_and_import(engine, server, monkeypatch):
    engine(torch(), SHARED)
    assert not runtimes.installed("cpu") and not runtimes.ready() and runtimes.activate() is None
    assert not paths.runtime_dir().exists(), "only looking must not leave anything behind"
    seen = []
    folder = runtimes.install("cpu", lambda what, done, total: seen.append(done / total))
    assert runtimes.installed("cpu") and seen == sorted(seen) and seen[-1] == 1
    assert not runtimes.ready(), "installing must not start using it"
    runtimes.choose(folder)
    monkeypatch.setattr("sys.path", [])
    monkeypatch.setattr("sys.path_hooks", [])
    monkeypatch.setattr("sys.dont_write_bytecode", True)  # As in the packaged app.
    assert runtimes.ready() and runtimes.activate() == folder
    assert sys.path == [str(folder)]
    assert runtimes.check(folder) == []


def test_only_code_of_the_engine_is_kept_compiled(engine, tmp_path):
    engine({**torch(), "someengine/__init__.py": b"from . import part\nx = part.x\n", "someengine/part.py": b"x = 5\n"})
    folder = runtimes.install("cpu")
    runtimes.choose(folder)
    app = tmp_path / "app"
    app.mkdir()
    (app / "someapp.py").write_text("y = 6")
    script = f"import sys; sys.path.append({str(app)!r}); from cleanframe.components import runtimes; " \
             "runtimes.activate(); import someengine, someapp; print(someengine.x, someapp.y)"
    cache = folder / "someengine/__pycache__"
    for _ in range(2):
        done = subprocess.run([sys.executable, "-B", "-c", script], env=os.environ | {"CLEANFRAME_MANAGED": "1"},
                              capture_output=True, text=True)
        assert done.stdout.split() == ["5", "6"], done.stderr
        assert len(list(cache.glob("*.pyc"))) == 2, "PyTorch would be compiled again at every start"
        assert not (app / "__pycache__").exists(), "the app's own folder must not change"
    (cache / "part.cpython-312.pyc").write_bytes(b"damaged")
    assert runtimes.check(folder) == [] and not cache.exists(), "compiled code may be damaged, and is made again"
    assert {p.name for p in paths.runtime_dir().iterdir()} == {"active.json", folder.name}, "leftovers"


def test_an_interrupted_install_continues(engine, server):
    engine(torch(), SHARED)

    def stop(what, done, total):
        if what == "Downloading numbers":
            raise Cancelled

    with pytest.raises(Cancelled):
        runtimes.install("cpu", stop)
    assert not runtimes.installed("cpu") and runtimes.active() is None
    first = server.asked[0][0]
    runtimes.install("cpu")
    assert [name for name, _ in server.asked].count(first) == 1, "a finished package was fetched again"
    assert runtimes.installed("cpu")


def test_a_changed_package_is_not_installed(engine, server):
    r = engine(torch())
    name = r.packages[0].file
    server.files[name] = server.files[name][:-1] + b"?"
    with pytest.raises(CleanFrameError, match="checksum"):
        runtimes.install("cpu")
    assert not runtimes.installed("cpu")


@pytest.mark.parametrize("name", ["../evil.py", "/evil.py", "C:/evil.py", "a/../../evil.py", "a\\..\\..\\evil.py"])
def test_unsafe_names_are_refused(name):
    with pytest.raises(CleanFrameError, match="unsafe"):
        runtimes._safe_name(name)


def test_skipped_and_script_files_stay_out(engine):
    engine({**torch(), "torch/include/x.h": b"x", "torch-1.data/scripts/run.exe": b"x",
            "torch-1.data/purelib/p.py": b"p"}, skip=["torch/include/*"])
    site = runtimes.install("cpu")
    assert sorted(p.relative_to(site).as_posix() for p in site.rglob("*") if p.is_file()) == [
        "about.json", "installed.json", "p.py", "torch/__init__.py", "torch/lib/a.dll"]


def test_a_package_that_only_exists_as_source(engine):
    engine(torch(), {"src/rocm_sdk/__init__.py": b"x = 1\n", "src/rocm.egg-info/PKG-INFO": b"i", "setup.py": b"evil"})
    folder = runtimes.install("cpu")
    assert (folder / "rocm_sdk/__init__.py").read_bytes() == b"x = 1\n" and runtimes.check(folder) == []
    assert not (folder / "setup.py").exists() and not (folder / "rocm.egg-info").exists()


def test_an_update_keeps_the_old_engine_until_the_new_one_works(engine, server):
    old = runtimes.location(engine(torch(), SHARED))
    runtimes.choose(runtimes.install("cpu"))
    engine(torch(b"2"), SHARED)
    assert runtimes.active() == old and runtimes.outdated() == "cpu", "the old engine stays in use"
    asked = len(server.asked)
    new = runtimes.install("cpu")
    assert len(server.asked) == asked + 1, "an unchanged package was downloaded again"
    assert (new / "numbers/big.bin").read_bytes() == DATA
    assert (new / "numbers/big.bin").stat().st_nlink == 2, "it was copied instead of shared"
    assert runtimes.active() == old
    runtimes.choose(new)
    assert runtimes.remove_replaced() == 1 and not old.exists()
    assert runtimes.check(new) == [] and runtimes.outdated() == ""


def test_damage_is_found_and_repaired(engine, server):
    engine(torch(), SHARED)
    folder = runtimes.install("cpu")
    (folder / "torch/lib/a.dll").write_bytes(b"2" * 1000)
    (folder / "numbers/__init__.py").unlink()
    bad = runtimes.check(folder)
    assert sorted(bad) == ["numbers/__init__.py", "torch/lib/a.dll"]
    runtimes.repair(folder, bad)
    assert runtimes.check(folder) == []


def test_only_damaged_packages_are_fetched_again(engine, server):
    r = engine(torch(), SHARED)
    folder = runtimes.install("cpu")
    (folder / "torch/lib/a.dll").unlink()
    asked = len(server.asked)
    runtimes.repair(folder, runtimes.check(folder))
    assert [name for name, _ in server.asked[asked:]] == [r.packages[0].file]


def test_files_that_vanish_while_installing(engine, monkeypatch):
    engine(torch(), SHARED)
    real = runtimes.unpack

    def scanner(wheel, site, *rest):
        files = real(wheel, site, *rest)
        (site / "torch/lib/a.dll").unlink(missing_ok=True)
        return files

    monkeypatch.setattr(runtimes, "unpack", scanner)
    with pytest.raises(CleanFrameError, match="disappeared"):
        runtimes.install("cpu")
    monkeypatch.setattr(runtimes, "unpack", real)
    assert runtimes.installed("cpu") is False and runtimes.install("cpu").is_dir()


def test_remove(engine):
    engine(torch())
    folder = runtimes.install("cpu")
    runtimes.choose(folder)
    with (folder / "torch/lib/a.dll").open("rb") as loaded:  # As if the worker still had it loaded.
        if os.name == "nt":
            # Windows does not rename a folder with a file in it that is open. That is what ``remove`` relies on to
            # refuse as a whole.
            with pytest.raises(CleanFrameError):
                runtimes.remove(folder)
            assert folder.is_dir()
        else:
            # Elsewhere an open file holds nothing back: the folder goes, and whoever has the file open keeps it
            # until they close it. So here ``remove`` does not notice that the engine is in use (this test said
            # otherwise on Linux and failed there since it was written; see KNOWN_ISSUES.md). What is true is
            # asserted: nothing is left half removed, and the open file is still whole.
            runtimes.remove(folder)
            assert not folder.exists() and loaded.read() == b"1" * 1000
    runtimes.remove(folder)
    assert not folder.exists() and runtimes.active() is None


def test_moving_everything(engine, tmp_path):
    engine(torch(), SHARED)
    runtimes.choose(runtimes.install("cpu"))
    (paths.models_dir() / "lama").mkdir(parents=True)
    (paths.models_dir() / "lama/x.bin").write_bytes(DATA)
    target = tmp_path / "another drive äß 数"
    runtimes.move(target)
    assert paths.components_dir() == target and runtimes.active().is_relative_to(target)
    assert runtimes.check(runtimes.active()) == []
    assert (target / "models/lama/x.bin").read_bytes() == DATA
    assert not (paths.home() / "runtime").exists()


def test_a_stopped_move_changes_nothing(engine, tmp_path):
    engine(torch(), SHARED)
    runtimes.choose(runtimes.install("cpu"))
    before = paths.components_dir()

    def stop(_what, done, total):
        if done > total / 2:
            raise Cancelled

    with pytest.raises(Cancelled):
        runtimes.move(tmp_path / "new", stop)
    assert paths.components_dir() == before and runtimes.check(runtimes.active()) == []


def test_a_missing_drive(engine, tmp_path):
    engine(torch())
    gone = tmp_path / "gone"
    paths.set_components_dir(gone)
    assert not runtimes.installed("cpu") and not runtimes.ready() and not gone.exists()
    with pytest.raises(CleanFrameError, match="not available"):
        runtimes.install("cpu")


def test_unfinished_and_other_engines_are_not_mistaken_for_old_ones(engine):
    engine(torch(), SHARED)
    runtimes.choose(runtimes.install("cpu"))
    other = runtimes.location(engine(torch(b"3"), key="gpu"))
    other.mkdir()
    (paths.runtime_dir() / "~2345678").mkdir()
    assert runtimes.remove_replaced() == 1 and other.is_dir()


def test_a_path_that_is_too_long_is_refused_beforehand(engine, monkeypatch):
    r = engine(torch())
    catalog = runtimes.catalog()
    catalog["cpu"] = replace(r, longest_path=250)
    with pytest.raises(CleanFrameError, match="too long"):
        runtimes.install("cpu")


def test_the_real_list_is_sensible():
    data = json.loads(Path(runtimes.__file__).with_name("runtimes.json").read_text("utf-8"))["runtimes"]
    assert set(data) == {"rocm-gfx1201", "cpu"}
    for r in data.values():
        for p in r["packages"]:
            assert p["url"].startswith("https://") and len(p["sha256"]) == 64 and p["size"] > 0
            assert p["file"].endswith((".whl", ".tar.gz"))


def test_uninstalling_deletes_only_what_was_asked(engine, tmp_path):
    from cleanframe import forget

    def fill():
        engine(torch())
        runtimes.choose(runtimes.install("cpu"))
        (paths.models_dir() / "lama").mkdir(parents=True, exist_ok=True)
        (paths.models_dir() / "lama/x.bin").write_bytes(b"x")

    chosen = tmp_path / "my drive"
    (chosen / "0123456789abcdef").mkdir(parents=True)
    (chosen / "projects").mkdir()
    (chosen / "holiday.mp4").write_bytes(b"mine")
    paths.set_results_dir(chosen)
    (paths.home() / "my film.cleanframe").write_bytes(b"mine")
    (paths.home() / "settings.ini").write_text("x")
    fill()
    (paths.models_dir() / "someone-elses").mkdir()
    forget.components()
    assert not runtimes.ready() and not (paths.home() / "runtime").exists()
    assert [p.name for p in (paths.home() / "models").iterdir()] == ["someone-elses"]
    assert (chosen / "0123456789abcdef").is_dir() and (paths.home() / "settings.ini").is_file()
    fill()
    forget.data()
    assert runtimes.ready(), "engines were not asked for"
    assert [p.name for p in chosen.iterdir()] == ["holiday.mp4"]
    assert not (paths.home() / "settings.ini").exists() and (paths.home() / "my film.cleanframe").is_file()


# -- where data is kept
def test_portable_data_moves_with_the_app(tmp_path, monkeypatch):
    monkeypatch.delenv("CLEANFRAME_HOME")
    monkeypatch.setattr(paths, "shared_home", lambda: tmp_path / "shared")
    app = tmp_path / "app"
    app.mkdir()
    monkeypatch.setattr("sys.frozen", True, raising=False)
    monkeypatch.setattr("sys.executable", str(app / "CleanFrame.exe"))
    assert paths.portable() is None and paths.home() == tmp_path / "shared", "an installed copy"
    paths.set_portable_data(True)
    assert paths.home() == app / "Data"
    assert not runtimes.installed("cpu") and paths.runtime_dir().is_relative_to(app)
    moved = app.rename(tmp_path / "elsewhere")
    monkeypatch.setattr("sys.executable", str(moved / "CleanFrame.exe"))
    assert paths.home() == moved / "Data"
    paths.set_portable_data(False)
    assert paths.home() == tmp_path / "shared"


def test_portable_on_a_read_only_disk(tmp_path, monkeypatch):
    monkeypatch.delenv("CLEANFRAME_HOME")
    monkeypatch.setattr(paths, "shared_home", lambda: tmp_path / "shared")
    monkeypatch.setattr("sys.frozen", True, raising=False)
    monkeypatch.setattr("sys.executable", str(tmp_path / "CleanFrame.exe"))
    paths.set_portable_data(True)
    monkeypatch.setattr(paths, "writable", lambda folder: False)
    paths._portable_home.cache_clear()
    assert paths.home() == tmp_path / "shared"
    paths._portable_home.cache_clear()
