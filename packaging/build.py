"""Builds the Windows app, the portable zip and the installer. ``scripts/*.ps1`` prepare the environment and call this.

    python packaging/build.py app | portable | installer | sources | checksums | notes | version

``app`` and ``portable`` also take ``--preview``. That makes a second app, in a folder and under a name of its own, that
opens the new window unless the classic one was chosen. It is for trying the new window next to the ordinary app.

Everything goes to ``dist/``, which Git ignores. BUILDING.md explains the whole.
"""

from __future__ import annotations

import argparse
import ast
import datetime
import hashlib
import importlib.metadata
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HERE, BUILD = ROOT / "packaging", ROOT / "build"
DIST = Path(os.environ.get("CLEANFRAME_DIST") or "dist")  # Another folder keeps an earlier build as it is.
DIST = DIST if DIST.is_absolute() else ROOT / DIST
PREVIEW = "--preview" in sys.argv
APP = DIST / ("CleanFrame-UI-Preview" if PREVIEW else "CleanFrame")
WORK = BUILD / ("pyinstaller-preview" if PREVIEW else "pyinstaller")
VERSION = re.search(r'^__version__ = "(.+)"$', (ROOT / "src/cleanframe/__init__.py").read_text("utf-8"), re.M)[1]
NAMES = {"portable": f"{APP.name}-Portable-{VERSION}-x64.zip", "installer": f"CleanFrame-Setup-{VERSION}-x64.exe",
         "sources": f"CleanFrame-ThirdParty-Sources-{VERSION}.zip"}
LIMIT = 2 << 30  # GitHub's for one file of a release.
# Everything of these ends up in the app. Their licence files are copied from the installed packages.
PACKAGES = ("numpy", "opencv-python-headless", "av", "PySide6-Essentials", "shiboken6", "psutil", "truststore",
            "pyinstaller")


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()


def commit_time() -> int:
    return int(git("log", "-1", "--format=%ct"))


def build_info() -> dict:
    changed = bool(git("status", "--porcelain", "--untracked-files=no"))
    when = datetime.datetime.fromtimestamp(commit_time(), datetime.UTC)
    return {"commit": git("rev-parse", "HEAD")[:12] + (" with local changes" if changed else ""),
            "date": when.strftime("%Y-%m-%d"), "number": os.environ.get("GITHUB_RUN_NUMBER", "local"),
            **({"preview": True} if PREVIEW else {})}


def app() -> None:
    import cleanframe

    installed = Path(cleanframe.__file__).parent
    if ROOT / "src" in installed.parents:
        sys.exit("The build environment must contain a normal installation. Use scripts/build_windows.ps1.")
    if cleanframe.__version__ != VERSION:
        sys.exit(f"The build environment has {cleanframe.__version__}, but the source is {VERSION}.")
    info = build_info()
    (installed / "build.json").write_text(json.dumps(info), "utf-8")
    shutil.rmtree(APP, ignore_errors=True)
    licence = (ROOT / "LICENSE").read_text("utf-8")
    python, windows = Path(sys.base_prefix), os.environ["SystemRoot"]
    env = {**os.environ, "CLEANFRAME_VERSION": VERSION, "PYTHONHASHSEED": "1",
           # PyInstaller also looks for DLLs in the search path and would take those of Git and other programs.
           "PATH": os.pathsep.join([str(python / "DLLs"), str(python), f"{windows}\\System32", windows]),
           "CLEANFRAME_PREVIEW": "1" if PREVIEW else "",
           "SOURCE_DATE_EPOCH": str(commit_time()),  # So that the same source gives the same programs.
           "CLEANFRAME_COPYRIGHT": re.search(r"^Copyright.*$", licence, re.M)[0]}
    BUILD.mkdir(exist_ok=True)
    try:
        subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN",
                        "--distpath", str(DIST), "--workpath", str(WORK),
                        str(HERE / "windows/cleanframe.spec")], env=env, check=True)
    finally:
        (installed / "build.json").unlink()
    check_origin(python)
    check_signatures()
    for program in APP.glob("*.exe"):
        sign(program)
    licenses()
    print(f"{APP}: {size_of(APP) / 1e6:.0f} MB, {info}")


# How to sign a file, for example: signtool sign /fd sha256 /tr http://timestamp.example /td sha256 /a $f
# Nothing is signed without it. RELEASING.md describes what a certificate needs.
SIGN = os.environ.get("CLEANFRAME_SIGN", "")


def sign(file: Path) -> None:
    if SIGN:
        subprocess.run(SIGN.replace("$f", f'"{file}"'), check=True)


def check_origin(python: Path) -> None:
    """Every file has to come from the pinned Python and packages, never from another program on this computer."""
    collected = ast.literal_eval((WORK / "cleanframe/COLLECT-00.toc").read_text("utf-8"))
    files = {Path(entry[1]).resolve() for part in collected if isinstance(part, list) for entry in part}
    places = [p.resolve() for p in (python, Path(sys.prefix), WORK)]
    strange = [str(f) for f in files if not any(p in f.parents for p in places)]
    if len(files) < 100 or strange:
        sys.exit(f"Files from other places would be included: {strange or 'the list could not be read'}")


def check_signatures() -> None:
    """Microsoft's libraries come from a package on PyPI that somebody else made, so make sure they are genuine."""
    script = "Get-ChildItem $env:FOLDER -Filter *140*.dll | ForEach-Object {" \
             " $s = Get-AuthenticodeSignature $_.FullName;" \
             " '{0}|{1}|{2}' -f $_.Name, $s.Status, $s.SignerCertificate.Subject }"
    done = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, text=True, check=True,
                          env={**{k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"},
                               "FOLDER": str(APP / "_internal")})  # Without what PowerShell 7 sets for itself.
    lines = done.stdout.split("\n")[:-1]
    bad = [line for line in lines if "|Valid|" not in line or "O=Microsoft Corporation" not in line]
    if len(lines) < 5 or bad:
        sys.exit(f"Not signed by Microsoft: {bad or lines}")


def licenses() -> None:
    out = APP / "licenses"
    shutil.copytree(ROOT / "licenses", out)
    shutil.copy2(ROOT / "LICENSE", out / "CleanFrame.txt")
    shutil.copy2(ROOT / "THIRD_PARTY_LICENSES.md", out / "0 Overview.md")
    shutil.copy2(HERE / "sources.json", out / "sources.json")
    for name in PACKAGES:
        found = importlib.metadata.distribution(name)
        texts = [f for f in found.files or [] if re.search(r"licen[cs]e|copying|notice", f.name, re.IGNORECASE)
                 and f.suffix.lower() in ("", ".txt", ".md", ".rst", ".apache", ".bsd")
                 and "Commercial" not in f.name and ".dist-info" in f.as_posix()]
        for text in texts:
            inner = f.as_posix().split(".dist-info/", 1)[1] if (f := text) else ""
            inner = re.sub(r"^licenses/", "", inner).replace("/", "-")
            target = out / found.metadata["Name"] / inner
            target.parent.mkdir(exist_ok=True)
            shutil.copy2(text.locate(), target.with_suffix(".txt") if target.suffix == "" else target)
    for name in ("INTER", "LUCIDE"):  # The new window's letters and icons.
        shutil.copy2(ROOT / f"src/cleanframe/quick/assets/{name}-LICENSE.txt", out / f"{name.title()} font.txt")
    python = Path(sys.base_prefix) / "LICENSE.txt"
    (out / "Python").mkdir()
    shutil.copy2(python, out / "Python/LICENSE.txt")


def size_of(folder: Path) -> int:
    return sum(f.stat().st_size for f in folder.rglob("*") if f.is_file())


def portable() -> None:
    """A zip to unpack anywhere. No folder inside it: Windows makes one when unpacking, and long paths are a problem."""
    target = DIST / NAMES["portable"]
    when = time.gmtime(commit_time())[:6]
    extra = {"portable.json": json.dumps({"data": "Data"}), "README.txt": (HERE / "windows/portable.txt").read_text(
        "utf-8").replace("@VERSION@", VERSION)}
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        def add(name: str, data: bytes) -> None:
            item = zipfile.ZipInfo(name, when)
            item.compress_type, item.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
            z.writestr(item, data)

        for file in sorted(p for p in APP.rglob("*") if p.is_file()):
            add(file.relative_to(APP).as_posix(), file.read_bytes())
        for name, text in extra.items():
            add(name, text.replace("\n", "\r\n").encode())
    done(target)


INNO = {"version": "7.1.1", "url": "https://github.com/jrsoftware/issrc/releases/download/is-7_1_1/"
                                   "innosetup-7.1.1-x64.exe",
        "sha256": "8a5a6711c3766a6e5fb74f280ba0e3551e719ce94538d901fdbd1f8f9920b3f0"}


def inno() -> Path:
    """The Inno Setup compiler, unpacked into ``build/`` and not installed on this computer."""
    folder = BUILD / f"inno-{INNO['version']}"
    found = next(folder.glob("ISCC.exe"), None)
    if not found:
        setup = BUILD / INNO["url"].rsplit("/", 1)[1]
        if not setup.is_file() or file_hash(setup) != INNO["sha256"]:
            urllib.request.urlretrieve(INNO["url"], setup)
        if file_hash(setup) != INNO["sha256"]:
            sys.exit(f"{setup} is not the expected file: {file_hash(setup)}")
        subprocess.run([setup, "/PORTABLE=1", "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CURRENTUSER",
                        f"/DIR={folder}"], check=True)
        found = folder / "ISCC.exe"
    return found


def installer() -> None:
    numbers = VERSION.split("-")[0] + ".0"
    subprocess.run([inno(), "/Qp", f"/DVersion={VERSION}", f"/DNumbers={numbers}", f"/DSource={APP}", f"/O{DIST}",
                    f"/F{Path(NAMES['installer']).stem}", f"/DInstalledSize={size_of(APP)}",
                    *(["/DSign", f"/Ssign={SIGN}"] if SIGN else []),
                    HERE / "windows/installer.iss"], check=True)
    done(DIST / NAMES["installer"])


def sources() -> None:
    """The source code that the GPL and LGPL ask to be offered next to the app."""
    listing = json.loads((HERE / "sources.json").read_text("utf-8"))
    cache = Path(os.environ.get("CLEANFRAME_SOURCES") or BUILD / "sources")
    cache.mkdir(parents=True, exist_ok=True)
    target = DIST / NAMES["sources"]
    DIST.mkdir(exist_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_STORED) as z:
        for entry in listing["archives"]:
            file = cache / entry["file"]
            if not file.is_file() or file_hash(file) != entry["sha256"]:
                print("downloading", entry["url"], flush=True)
                request = urllib.request.Request(entry["url"], headers={"User-Agent": "CleanFrame-build"})
                with urllib.request.urlopen(request, timeout=120) as r, file.open("wb") as out:
                    shutil.copyfileobj(r, out)
            if file_hash(file) != entry["sha256"]:
                sys.exit(f"{file.name} is not the expected file: {file_hash(file)}")
            z.write(file, file.name)
        z.writestr("README.txt", (HERE / "windows/sources.txt").read_text("utf-8").replace("@VERSION@", VERSION))
        z.write(HERE / "sources.json", "sources.json")
    done(target)


def file_hash(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def done(target: Path) -> None:
    size = target.stat().st_size
    if size >= LIMIT:
        sys.exit(f"{target.name} is {size / 1e9:.2f} GB. GitHub accepts less than 2 GB for one file.")
    print(f"{target}: {size / 1e6:.1f} MB")


def checksums() -> None:
    """``SHA256SUMS.txt`` in the format of ``sha256sum``, and a report about the build."""
    files = [DIST / n for n in NAMES.values() if (DIST / n).is_file()]
    if not files:
        sys.exit("Nothing was built yet.")
    lines = [f"{file_hash(f)}  {f.name}" for f in sorted(files)]
    (DIST / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", "utf-8", newline="\n")
    report = {
        "version": VERSION, **build_info(), "python": platform.python_version(),
        "packages": {d.metadata["Name"]: d.version for d in sorted(importlib.metadata.distributions(),
                                                                   key=lambda d: d.metadata["Name"].lower())},
        "files": {f.name: {"size": f.stat().st_size, "sha256": file_hash(f)} for f in files},
        "programs": {f.name: {"size": f.stat().st_size, "sha256": file_hash(f)} for f in sorted(APP.glob("*.exe"))},
        "app_folder": {"size": size_of(APP), "files": sum(1 for f in APP.rglob("*") if f.is_file())},
        "signed": bool(SIGN),
    }
    (DIST / "build-report.json").write_text(json.dumps(report, indent=1), "utf-8")
    print("\n".join(lines))


def notes() -> None:
    """The text of the release: the template and this version's part of the changelog."""
    changelog = (ROOT / "CHANGELOG.md").read_text("utf-8")
    part = re.search(rf"^## {re.escape(VERSION)}\b.*?\n(.*?)(?=^## |\Z)", changelog, re.M | re.S)
    if not part:
        sys.exit(f"CHANGELOG.md has no part about {VERSION}.")
    values = {"VERSION": VERSION, "TAG": f"v{VERSION}", "CHANGES": part[1].strip()}
    for name, file in NAMES.items():
        values |= {name.upper(): file, f"{name.upper()}_MB": f"{(DIST / file).stat().st_size / 1e6:.0f}"}
    text = (HERE / "release-notes.md").read_text("utf-8")
    text = re.sub(r"@([A-Z_]+)@", lambda m: values[m[1]], text)
    (DIST / "release-notes.md").write_text(text, "utf-8", newline="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=["app", "portable", "installer", "sources", "checksums", "notes", "version"])
    parser.add_argument("--preview", action="store_true", help="build the app with a name of its own")
    what = parser.parse_args().what
    if PREVIEW and what not in ("app", "portable"):
        parser.error("--preview is only for app and portable")
    print(VERSION) if what == "version" else globals()[what]()
