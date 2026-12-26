"""AI engines: PyTorch and what it needs, as pinned packages in a folder that belongs to CleanFrame.

The packaged app contains Python but not PyTorch, which takes several GB and depends on the graphics card. An engine
is a list of ordinary Python packages from ``runtimes.json``. They are fetched from their publishers, checked, and
unpacked together into one folder:

    runtime/
      active.json                 which one to use
      <revision>/                 goes on Python's search path
      <revision>/installed.json   every file with size and checksum; written last, so without it, it is not finished
      <revision>/progress.json    what is unpacked already, until then

The revision changes when the contents do, so app versions with the same engine share it, and a new engine is installed
next to the old one. No package is ever executed to install it. The names are short because AMD's are very long, and
Windows allows only 259 characters for a whole path.
"""

from __future__ import annotations

import contextlib
import functools
import importlib.machinery
import importlib.util
import json
import os
import py_compile
import shutil
import sys
import tarfile
import time
import zipfile
import zlib
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from .. import paths
from ..errors import Cancelled, CleanFrameError
from . import downloads

Progress = Callable[[str, int, int], None]
"""``(what, bytes done, bytes in total)``. May raise ``Cancelled``."""

MAX_PATH = 259  # Windows' limit for programs that did not ask for more, which includes some of the libraries.


@dataclass(frozen=True)
class Package:
    file: str
    url: str
    size: int
    sha256: str


@dataclass(frozen=True)
class Runtime:
    id: str
    name: str
    summary: str
    versions: str
    publisher: str
    license: str
    license_url: str
    device: str  # "cuda" also means AMD, as in PyTorch.
    targets: tuple[str, ...]  # GPU architectures it was made and tested for.
    revision: str
    python: str
    installed_size: int
    longest_path: int
    skip: tuple[str, ...]
    packages: tuple[Package, ...]

    @property
    def folder(self) -> str:
        return self.revision

    @property
    def download_size(self) -> int:
        return sum(p.size for p in self.packages)

    @property
    def space_needed(self) -> int:
        """While installing. Packages are deleted as soon as they are unpacked, so only the largest one counts."""
        return self.installed_size + max(p.size for p in self.packages) + (200 << 20)


@functools.cache
def catalog() -> dict[str, Runtime]:
    data = json.loads(Path(__file__).with_name("runtimes.json").read_text("utf-8"))
    return {key: Runtime(id=key, **{**r, "targets": tuple(r["targets"]), "skip": tuple(r["skip"]),
                                    "packages": tuple(Package(**p) for p in r["packages"])})
            for key, r in data["runtimes"].items()}


def managed() -> bool:
    """Whether CleanFrame looks after PyTorch itself. A source checkout uses the one in its Python environment."""
    return paths.frozen() or bool(os.environ.get("CLEANFRAME_MANAGED"))


def for_target(target: str) -> Runtime | None:
    return next((r for r in catalog().values() if target in r.targets), None)


def location(runtime: Runtime) -> Path:
    return paths.runtime_dir() / runtime.folder


def _read(file: Path) -> dict | None:
    try:
        found = json.loads(file.read_text("utf-8"))
        return found if isinstance(found, dict) else None
    except (OSError, ValueError):
        return None


def _write(file: Path, data: dict) -> None:
    partial = file.with_name(file.name + ".new")
    partial.write_text(json.dumps(data), "utf-8")
    partial.replace(file)


def installed(runtime_id: str) -> bool:
    """Complete when it was installed. ``check`` looks at every file, which takes a while."""
    folder = location(catalog()[runtime_id])
    return (folder / "installed.json").is_file() and (folder / "torch/__init__.py").is_file()


def _usable(folder: Path) -> bool:
    about = _read(folder / "about.json") or {}
    return (folder / "installed.json").is_file() and about.get("python") == _python_tag()


def _python_tag() -> str:
    return f"cp{sys.version_info.major}{sys.version_info.minor}"


def active() -> Path | None:
    """The folder of the engine in use. It may be older than the one in the catalog, until that is installed."""
    name = (_read(paths.runtime_dir() / "active.json") or {}).get("folder", "")
    folder = paths.runtime_dir() / name if name and Path(name).name == name else None
    return folder if folder and _usable(folder) else None


def active_id() -> str:
    folder = active()
    return _id(folder) if folder else ""


def _id(folder: Path) -> str:
    return (_read(folder / "about.json") or {}).get("id", "")


def outdated() -> str:
    """The id of the engine in use if this version of CleanFrame comes with a newer one."""
    folder, name = active(), active_id()
    return name if folder and name in catalog() and catalog()[name].folder != folder.name else ""


def choose(folder: Path | None) -> None:
    paths.runtime_dir().mkdir(exist_ok=True)
    _write(paths.runtime_dir() / "active.json", {"folder": folder.name if folder else ""})


def ready() -> bool:
    """Whether PyTorch should be there. Only the worker finds out whether it runs."""
    return active() is not None if managed() else importlib.util.find_spec("torch") is not None


def activate() -> Path | None:
    """Let this process import the engine in use. Its packages come after the app's own."""
    folder = active() if managed() else None
    if folder:
        sys.path.append(str(folder))
        if sys.dont_write_bytecode:
            _keep_compiled(folder)
        _offer_runtime_libraries()
    return folder


class _Loader(importlib.machinery.SourceFileLoader):
    """Loads a file of the engine and keeps it compiled, wherever that can be written."""

    def get_code(self, name: str):
        source = self.get_filename(name)
        if not os.path.exists(importlib.util.cache_from_source(source)):
            with contextlib.suppress(OSError, py_compile.PyCompileError):
                py_compile.compile(source, doraise=True)
        return super().get_code(name)


def _keep_compiled(folder: Path) -> None:
    """A packaged Python keeps no compiled code, so PyTorch's thousands of files would be compiled at every start, which
    takes seconds. Changing that for all of Python would leave files in the app's own folder, so do it for this one."""
    inside = os.path.normcase(folder)

    def finder(path: str) -> importlib.machinery.FileFinder:
        if os.path.normcase(path) != inside and not os.path.normcase(path).startswith(inside + os.sep):
            raise ImportError("not part of the engine")
        kinds = importlib.machinery
        return kinds.FileFinder(path, (kinds.ExtensionFileLoader, kinds.EXTENSION_SUFFIXES),
                                (_Loader, kinds.SOURCE_SUFFIXES), (kinds.SourcelessFileLoader, kinds.BYTECODE_SUFFIXES))

    sys.path_hooks.insert(0, finder)
    sys.path_importer_cache.pop(str(folder), None)


def _offer_runtime_libraries() -> None:
    """PyTorch needs Microsoft's C++ runtime, which a new Windows does not have. The packaged app contains it, but
    Windows only finds it there for other DLLs once it is loaded."""
    inside = getattr(sys, "_MEIPASS", None)
    if inside and sys.platform == "win32":
        import ctypes

        os.add_dll_directory(inside)
        for library in sorted(Path(inside).glob("*140*.dll")):
            ctypes.WinDLL(str(library))


# -- installing
def _safe_name(name: str) -> str | None:
    """Where a file from a wheel belongs, or None if it is not needed. Refuses anything that could land elsewhere."""
    parts = PurePosixPath(name).parts
    if not parts or name.startswith("/") or "\\" in name or ":" in name or ".." in parts or "\0" in name:
        raise CleanFrameError("A downloaded package contains an unsafe file name, so it was not installed.", name)
    if parts[0].endswith(".data"):  # Programs and manuals, except for these two, which are ordinary contents.
        return "/".join(parts[2:]) if parts[1:2] in (("purelib",), ("platlib",)) else None
    return "/".join(parts)


def _skipped(name: str, patterns: tuple[str, ...]) -> bool:
    return any(name.startswith(p[:-1]) if p.endswith("/*") else name == p for p in patterns)


def _unpack_source(archive: Path, site: Path, tick: Callable[[int], None]) -> list[list]:
    """AMD publishes one small package, which is plain Python, only as ``name-version/src/...`` in a tar file."""
    files = []
    with tarfile.open(archive) as tar:
        for item in tar:
            name = "/".join((_safe_name(item.name) or "").split("/")[2:])
            if not name or item.isdir() or item.name.split("/")[1] != "src" or ".egg-info/" in name:
                continue
            if not item.isreg():
                raise CleanFrameError("A downloaded package contains a link, so it was not installed.", name)
            data = tar.extractfile(item).read()
            (site / name).parent.mkdir(parents=True, exist_ok=True)
            (site / name).write_bytes(data)
            tick(len(data))
            files.append([name, len(data), zlib.crc32(data)])
    return files


def unpack(wheel: Path, site: Path, skip: tuple[str, ...], tick: Callable[[int], None]) -> list[list]:
    """Extract a package. Nothing in it is executed. Returns ``[path, size, crc]`` for every file."""
    if wheel.name.endswith(".tar.gz"):
        return _unpack_source(wheel, site, tick)
    files = []
    with zipfile.ZipFile(wheel) as archive:
        for item in archive.infolist():
            name = _safe_name(item.filename)
            if item.is_dir() or name is None or _skipped(name, skip):
                continue
            if (item.external_attr >> 28) == 0xA:
                raise CleanFrameError("A downloaded package contains a link, so it was not installed.", name)
            target = site / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(item) as source, target.open("wb") as out:  # Reading checks the CRC.
                while block := source.read(downloads.CHUNK):
                    out.write(block)
                    tick(len(block))
            files.append([name, item.file_size, item.CRC])
    return files


def _from_another(package: Package, site: Path, tick: Callable[[int], None]) -> list[list] | None:
    """Take the files from another installed engine that has the same package, without using more disk space."""
    for other in paths.runtime_dir().iterdir():
        files = ((_read(other / "installed.json") or {}).get("packages") or {}).get(package.sha256)
        if not files:
            continue
        try:
            for name, size, _crc in files:
                source, target = other / name, site / name
                if source.stat().st_size != size:
                    break
                target.parent.mkdir(parents=True, exist_ok=True)
                target.unlink(missing_ok=True)
                try:
                    os.link(source, target)
                except OSError:
                    shutil.copyfile(source, target)
                tick(size)
            else:
                return files
        except OSError:
            continue
    return None


def fits(components: Path, runtime: Runtime) -> bool:
    """Whether an engine in that folder stays below Windows' limit for paths."""
    return len(str(components / "runtime" / runtime.folder)) + 1 + runtime.longest_path <= MAX_PATH


def install(runtime_id: str, progress: Progress = lambda what, done, total: None) -> Path:
    """Fetch and unpack an engine, continuing an earlier attempt. Does not start using it: see ``choose``."""
    runtime = catalog()[runtime_id]
    root, site = paths.runtime_dir(), location(runtime)
    if not root.parent.is_dir():
        raise CleanFrameError(f"The folder for AI components is not available: {paths.components_dir()}",
                              "Reconnect that drive, or choose another folder.")
    if runtime.python != _python_tag():
        raise CleanFrameError("This AI engine was made for another version of CleanFrame.")
    if installed(runtime_id):
        return site
    if not fits(paths.components_dir(), runtime):
        raise CleanFrameError("The folder for AI components has a path that is too long for Windows.",
                              f"Choose a folder with a shorter path than\n{paths.components_dir()}")
    site.mkdir(parents=True, exist_ok=True)
    (site / "installed.json").unlink(missing_ok=True)
    state = site / "progress.json"
    done: dict[str, list] = _read(state) or {}
    total = runtime.download_size + runtime.installed_size
    count = 0

    def tick(n: int, what: str) -> None:
        nonlocal count
        count += n
        progress(what, min(count, total), total)

    unpacked = sum(size for files in done.values() for _, size, _ in files)
    downloads.need_space(root, runtime.space_needed - unpacked, runtime.name)
    with downloads.disk_errors(root):
        for package in runtime.packages:
            label = package.file.split("-")[0].replace("_", "-")
            if package.sha256 in done:
                tick(package.size, f"Downloading {label}")
                tick(sum(size for _, size, _ in done[package.sha256]), f"Unpacking {label}")
                continue
            files = _from_another(package, site, lambda n, w=label: tick(n, f"Copying {w}"))
            if files is None:
                wheel = root / package.file
                downloads.fetch(package.url, wheel, package.size, package.sha256,
                                lambda n, w=label: tick(n, f"Downloading {w}"))
                files = unpack(wheel, site, runtime.skip, lambda n, w=label: tick(n, f"Unpacking {w}"))
                wheel.unlink()
            else:
                tick(package.size, f"Downloading {label}")
            done[package.sha256] = files
            _write(state, done)
        missing = [name for files in done.values() for name, size, _ in files
                   if not (p := site / name).is_file() or p.stat().st_size != size]
        if missing:
            shutil.rmtree(site, ignore_errors=True)
            raise CleanFrameError("Some files of the AI engine disappeared while it was being installed.",
                                  f"Another program, such as a virus scanner, may have removed them. For example:\n"
                                  f"{missing[0]}\n\nTry again.")
        _write(site / "about.json", {"id": runtime.id, "python": runtime.python, "versions": runtime.versions})
        _write(site / "installed.json", {"packages": done})
        state.unlink()
    return site


# -- looking after it
def check(folder: Path, progress: Progress = lambda what, done, total: None) -> list[str]:
    """Read every file and compare it. Returns the names of missing or damaged ones.

    Code that Python compiled is not in the list and could be damaged as well, so it is deleted. Python makes it again.
    """
    for cache in list(folder.rglob("__pycache__")):
        shutil.rmtree(cache, ignore_errors=True)
    packages = (_read(folder / "installed.json") or {}).get("packages")
    if not packages:
        return ["installed.json"]
    files = [f for fs in packages.values() for f in fs]
    total, done, bad = sum(f[1] for f in files), 0, []
    for name, size, crc in files:
        found = 0
        try:
            with (folder / name).open("rb") as f:
                while block := f.read(downloads.CHUNK):
                    found = zlib.crc32(block, found)
                    done += len(block)
                    progress("Checking files", min(done, total), total)
        except Cancelled:
            raise
        except OSError:
            found = -1
        if found != crc and not (size == 0 and found == 0):
            bad.append(name)
    return bad


def repair(folder: Path, bad: Iterable[str], progress: Progress = lambda what, done, total: None) -> None:
    """Fetch the packages with damaged files again and unpack them over what is there."""
    runtime = next((r for r in catalog().values() if r.folder == folder.name), None)
    packages = (_read(folder / "installed.json") or {}).get("packages")
    if runtime is None or not packages:
        raise CleanFrameError("This AI engine cannot be repaired.", "Remove it and install it again.")
    bad = set(bad)
    broken = [p for p in runtime.packages if any(f[0] in bad for f in packages[p.sha256])]
    total, count = sum(p.size for p in broken), 0
    with downloads.disk_errors(folder):
        for package in broken:
            def tick(n: int) -> None:
                nonlocal count
                count += n
                progress("Repairing", min(count, total), total)

            wheel = paths.runtime_dir() / package.file
            downloads.fetch(package.url, wheel, package.size, package.sha256, tick)
            unpack(wheel, folder, runtime.skip, lambda n: progress("Repairing", min(count, total), total))
            wheel.unlink()


def remove(folder: Path) -> None:
    """Delete an engine. Nothing may be using it."""
    if active() == folder:
        choose(None)
    if not folder.exists():
        return
    doomed = folder.with_name("~" + folder.name[1:])  # Not longer, or the files in it could not be reached.
    shutil.rmtree(doomed, ignore_errors=True)
    with downloads.disk_errors(folder):
        folder.rename(doomed)  # Fails as a whole while a file is in use, instead of leaving half an engine.
    shutil.rmtree(doomed, ignore_errors=True)


def remove_replaced() -> int:
    """Delete older revisions of the engine in use, and leftovers. Call it once the new one is known to work."""
    keep, removed = active(), 0
    if keep is None:
        return 0
    known = {r.folder for r in catalog().values()}
    for folder in paths.runtime_dir().iterdir():
        # An unfinished one that is still in the catalog may be continued, and another kind of engine may be wanted.
        if folder.is_dir() and folder != keep and folder.name not in known and _id(folder) in ("", active_id()):
            shutil.rmtree(folder, ignore_errors=True)
            removed += 1
    return removed


def others() -> list[Path]:
    """Installed engines that are not in use."""
    root = paths.runtime_dir()
    return [f for f in root.iterdir() if f != active() and _usable(f)] if root.is_dir() else []


def note_result(folder: Path, result: dict) -> None:
    """Remember that the engine really worked here, with which graphics card and driver."""
    from .. import guard

    if not guard.forbidden(folder, guard.active()):  # Tests may use an installed engine, but not change it.
        _write(folder / "verified.json", {**result, "when": time.time()})


def move(target: Path, progress: Progress = lambda what, done, total: None) -> None:
    """Copy engines and models to another folder, use that from now on, then delete the old copies."""
    source = paths.components_dir()
    if target.resolve() == source.resolve():
        return
    if target.resolve().is_relative_to(source.resolve()):
        raise CleanFrameError("Choose a folder outside the current one.")
    target.mkdir(parents=True, exist_ok=True)
    folders = [source / name for name in ("models", "runtime") if (source / name).is_dir()]
    files = [f for folder in folders for f in folder.rglob("*") if f.is_file()]
    total, done = sum(f.stat().st_size for f in files), 0
    longest = max((len(str(f.relative_to(source))) for f in files), default=0)
    if len(str(target)) + 1 + longest > MAX_PATH:
        raise CleanFrameError("The path of that folder is too long for Windows.", "Choose one with a shorter path.")
    downloads.need_space(target, total + (200 << 20), "the AI components")
    with downloads.disk_errors(target):
        for file in files:
            goal = target / file.relative_to(source)
            size = file.stat().st_size
            if not (goal.is_file() and goal.stat().st_size == size):
                goal.parent.mkdir(parents=True, exist_ok=True)
                partial = goal.with_name(goal.name + ".~")
                shutil.copyfile(file, partial)
                partial.replace(goal)
            done += size
            progress("Moving AI components", done, total)
    paths.set_components_dir(target)
    for folder in folders:
        shutil.rmtree(folder, ignore_errors=True)


def last_result(folder: Path | None) -> dict:
    return (_read(folder / "verified.json") or {}) if folder else {}
