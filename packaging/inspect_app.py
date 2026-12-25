"""Looks through a finished app folder for things that must not be shipped or that are missing.

    python packaging/inspect_app.py dist/CleanFrame [--engine FOLDER] [--report FILE]

- Nothing private: no name of the person or computer that built it, no logs, settings, videos or credentials.
- No PyTorch, no AI engine and no model: those have licences and sizes of their own and come from their publishers.
- Every DLL that a program needs is included or part of every Windows 10 and 11. The computer that builds the app has
  more installed than that, so trying it there proves nothing. ``--engine`` checks an installed AI engine too.
- The licences of everything are there.
"""

from __future__ import annotations

import argparse
import getpass
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import pefile

# Part of Windows 10 and 11 themselves. Not msvcp140, vcruntime140, vcomp140 or concrt140, which have to be included.
WINDOWS = set("""
advapi32 authz avicap32 avrt bcrypt bcryptprimitives cabinet cfgmgr32 comctl32 comdlg32 combase crypt32 cryptbase
d2d1 d3d10_1 d3d11 d3d12 d3d9 d3dcompiler_47 dbgeng dbghelp dcomp dnsapi dwmapi dwrite dxcore dxgi dxva2 gdi32 gdi32full
gdiplus glu32 hid imm32 iphlpapi kernel32 kernelbase mf mfplat mfreadwrite mfuuid mpr msimg32 msvcrt mswsock ncrypt
netapi32 normaliz ntdll odbc32 ole32 oleacc oleaut32 opengl32 pdh powrprof propsys psapi rpcrt4 secur32 setupapi
shcore shell32 shlwapi synchronization ucrtbase uiautomationcore user32 userenv usp10 uxtheme version wevtapi winhttp
wininet winmm winspool.drv wintrust wldap32 ws2_32 wsock32 wtsapi32 rstrtmgr ksuser icuuc mscms msi
""".split())
FORBIDDEN = re.compile(
    r"(^|/)(torch|torchvision|_rocm|rocm_|amdhip|site-packages)|(^|/)\.git|settings\.|password|\.(pth|pt|safetensors|onnx"
    r"|ckpt|mp4|mkv|mov|avi|log|ini|pdb|cleanframe|env|pem|key|pfx|bak|orig)$", re.IGNORECASE)
ALLOWED = re.compile(r"^_internal/(certifi/cacert\.pem)$")
LICENSES = ("CleanFrame.txt", "0 Overview.md", "GPL-3.0.txt", "GPL-2.0.txt", "LGPL-3.0.txt", "LGPL-2.1.txt",
            "FFmpeg.txt", "Qt parts.md", "Python/LICENSE.txt", "numpy/LICENSE.txt", "av/LICENSE.txt",
            "opencv-python-headless/LICENSE-3RD-PARTY.txt", "Inter font.txt", "Lucide font.txt")


def private_words() -> list[bytes]:
    words = {getpass.getuser(), Path.home().name, str(Path.home()), str(Path(__file__).parents[1])}
    if Path.home().name.lower() == "runneradmin":  # GitHub's machines, where NumPy was built too.
        words.remove(str(Path.home()))
    out = []
    for word in words:
        if len(word) > 3 and word.lower() not in ("user", "runner", "runneradmin", "admin", "administrator", "root"):
            for form in {word, word.replace("\\", "/"), word.replace("\\", "\\\\")}:
                out += [form.lower().encode(), form.lower().encode("utf-16-le")]
    return out


def python_code(program: Path):
    """File names recorded in the Python code inside a program, which would show where it was built."""
    from PyInstaller.archive.readers import CArchiveReader

    archive = CArchiveReader(str(program))
    pyz = archive.open_embedded_archive("PYZ.pyz")
    for name in pyz.toc:
        code = pyz.extract(name)
        if code is not None and hasattr(code, "co_filename"):
            yield name, code.co_filename


def imports(folder: Path) -> dict[str, set[str]]:
    """What each DLL and program needs at the start, and what it only needs when a certain function is used."""
    out = defaultdict(set)
    for file in folder.rglob("*"):
        if file.suffix.lower() in (".dll", ".pyd", ".exe"):
            pe = pefile.PE(str(file), fast_load=True)
            pe.parse_data_directories([pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"]])
            for entry in getattr(pe, "DIRECTORY_ENTRY_IMPORT", []):
                out[entry.dll.decode().lower()].add(file.name)
            pe.close()
    return out


def missing_libraries(folder: Path, also: set[str] = frozenset()) -> dict[str, list[str]]:
    have = {f.name.lower() for f in folder.rglob("*") if f.is_file()} | set(also)
    return {name: sorted(users)[:5] for name, users in sorted(imports(folder).items())
            if name not in have and not name.startswith(("api-ms-win-", "ext-ms-"))
            and name.removesuffix(".dll") not in WINDOWS}


def inspect(app: Path, engine: Path | None = None) -> tuple[list[str], dict]:
    problems = []
    files = [f for f in app.rglob("*") if f.is_file()]
    names = [f.relative_to(app).as_posix() for f in files]
    problems += [f"should not be included: {n}" for n in names if FORBIDDEN.search(n) and not ALLOWED.match(n)]
    words = private_words()
    for file, name in zip(files, names, strict=True):
        content = file.read_bytes().lower()
        problems += [f"contains the name or folder of who built it: {name}" for w in words if w in content][:1]
    for program in app.glob("*.exe"):
        odd = [f"{name}: {where}" for name, where in python_code(program) if re.match(r"[A-Za-z]:|/|\\\\", where)]
        problems += [f"{program.name} records where it was built: {o}" for o in odd[:3]]
    problems += [f"needs {n}, which Windows may not have: {u}" for n, u in missing_libraries(app).items()]
    if engine:  # clinfo.exe is a tool that CleanFrame does not use.
        have = {f.name.lower() for f in app.rglob("*") if f.is_file()}
        problems += [f"the AI engine needs {n}, which Windows may not have: {u}"
                     for n, u in missing_libraries(engine, have).items() if u != ["clinfo.exe"]]
    problems += [f"licence missing: {n}" for n in LICENSES if not (app / "licenses" / n).is_file()]
    longest = max(names, key=len)
    sizes = Counter()
    for file, name in zip(files, names, strict=True):
        sizes["/".join(name.split("/")[:2]) if "/" in name else name] += file.stat().st_size
    return problems, {"files": len(files), "bytes": sum(sizes.values()), "longest_path": [len(longest), longest],
                      "largest": dict(sizes.most_common(12)), "problems": problems}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("app", type=Path)
    parser.add_argument("--engine", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    problems, report = inspect(args.app.resolve(), args.engine)
    if args.report:
        args.report.write_text(json.dumps(report, indent=1), "utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "problems"}, indent=1))
    print("\n".join(f"PROBLEM: {p}" for p in problems) or "No problems found.")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
