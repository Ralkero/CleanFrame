"""Writes the licence texts of what is inside other packages into ``licenses/``, from their source archives.

    python tools/collect_licenses.py local/sources

Run it after changing packaging/sources.json, and commit the result. ``packaging/build.py sources`` downloads the
archives. The licences of the Python packages themselves are copied from those packages while building.
"""

import json
import re
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).parents[1]
OUT = ROOT / "licenses"
WHOLE = {"COPYING.GPLv2": "GPL-2.0.txt", "COPYING.GPLv3": "GPL-3.0.txt", "COPYING.LGPLv2.1": "LGPL-2.1.txt",
         "COPYING.LGPLv3": "LGPL-3.0.txt"}
# DLLs in _internal/av.libs, and which archive they come from.
PARTS = (
    ("avcodec, avdevice, avfilter, avformat, avutil, swresample, swscale", "FFmpeg", ("LICENSE.md",)),
    ("libx264", "x264", ()), ("libx265", "x265", ()), ("libmp3lame", "LAME", ("LICENSE",)),
    ("libopus", "Opus", ("COPYING",)), ("libdav1d", "dav1d", ("COPYING", "doc/PATENTS")),
    ("libSvtAv1Enc", "SVT-AV1", ("LICENSE.md", "LICENSE-BSD2.md", "PATENTS.md")),
    ("libvpx", "libvpx", ("LICENSE", "PATENTS")),
    ("libwebp, libwebpmux, libsharpyuv", "libwebp", ("COPYING", "PATENTS")),
    ("libopencore-amrnb, libopencore-amrwb", "opencore-amr", ("LICENSE", "opencore/NOTICE")),
    ("libvpl", "libvpl", ("LICENSE",)), ("libiconv", "libiconv", ()),
)
# Qt modules whose third-party parts are in the files that the app contains.
QT_MODULES = {"qtcore", "qtgui", "qtwidgets", "qtsvg", "qtqml", "qtquick"}


def members(archive: Path) -> dict[str, bytes]:
    with tarfile.open(archive) as t:
        return {m.name.split("/", 1)[1]: t.extractfile(m).read() for m in t
                if m.isreg() and "/" in m.name and (m.name.count("/") <= 2 or "qt" in archive.name)
                and re.search(r"licen[cs]e|copying|patents|notice|attribution", m.name, re.IGNORECASE)}


def text(data: bytes) -> str:
    return data.decode("utf-8", "replace").replace("\r\n", "\n").replace("\f", "\n").strip() + "\n"


def ffmpeg(files: dict[str, Path], listing: dict[str, dict]) -> None:
    contents = {name: members(files[name]) for _, name, _ in PARTS}
    for name, target in WHOLE.items():
        (OUT / target).write_text(text(contents["FFmpeg"][name]), "utf-8", newline="\n")
    out = ["Video libraries in the folder _internal\\av.libs",
           "",
           "They come unchanged with PyAV (BSD-3-Clause, see the folder \"av\"), which had them built by",
           "https://github.com/PyAV-Org/pyav-ffmpeg. FFmpeg is built there with x264 and x265, which are",
           "under the GNU General Public License. So this set, and CleanFrame for Windows together with it,",
           "may be passed on under the GNU General Public License, version 3. The source code of all of them",
           "is offered next to CleanFrame's own downloads, in CleanFrame-ThirdParty-Sources:",
           "https://github.com/Ralkero/CleanFrame/releases",
           ""]
    for dlls, name, _ in PARTS:
        entry = listing[name]
        out.append(f"{dlls}\n    {name} {entry['version']}: {entry['license']}")
    out += ["libgcc_s_seh, libstdc++",
            "    GCC runtime libraries: GPL-3.0-or-later with the GCC Runtime Library Exception",
            "libwinpthread\n    mingw-w64 winpthreads: MIT and BSD-3-Clause", "zlib1\n    zlib: Zlib",
            "Only headers, inside avcodec\n    nv-codec-headers (NVIDIA) and AMF headers (AMD): MIT", "",
            "The complete texts of the GPL and LGPL are in files of their own. The text of the GCC exception is in",
            "numpy\\LICENSE.txt. The other texts follow.", ""]
    for _, name, wanted in PARTS:
        for file in wanted:
            out += ["", "=" * 100, f"{name}: {file}", "=" * 100, "", text(contents[name][file])]
    (OUT / "FFmpeg.txt").write_text("\n".join(out), "utf-8", newline="\n")


def qt(*archives: Path) -> None:
    out = ["# Third-party parts of Qt", "",
           "Qt and PySide6 are used under the GNU Lesser General Public License, version 3. They are separate",
           "DLL files, which you may replace. Their source code is part of CleanFrame-ThirdParty-Sources. Qt",
           "itself contains the following, as recorded in its source code. Not all of it is used on Windows.", ""]
    texts, names = {}, set()
    for archive in archives:
        files = members(archive)
        texts |= {Path(n).stem: text(d) for n, d in files.items() if n.startswith("LICENSES/")}
        for name, data in sorted(files.items()):
            if not name.endswith("qt_attribution.json"):
                continue
            found = json.loads(re.sub(r"^\s*//.*$", "", data.decode("utf-8-sig"), flags=re.M),
                               strict=False)
            for part in found if isinstance(found, list) else [found]:
                if part.get("QDocModule") not in QT_MODULES or part["Name"] in names:
                    continue
                if re.search(r"\bexample\b", part.get("QtUsage", ""), re.IGNORECASE):
                    continue  # In Qt's source code, but in none of its libraries.
                names.add(part["Name"])
                notice = part.get("Copyright", "")
                notice = "\n".join(notice) if isinstance(notice, list) else notice
                out += [f"## {part['Name']} {part.get('Version', '')}".rstrip(), "",
                        f"{part.get('License', '')} ({part.get('LicenseId', '-')}). {part.get('Homepage', '')}", "",
                        *(f"    {line.strip()}" for line in notice.splitlines() if line.strip()), ""]
    out += ["# Texts of these licences", ""]
    for name, body in sorted(texts.items()):
        if name.startswith(("GPL", "LGPL", "GFDL", "LicenseRef-Qt", "Linux-syscall")):
            continue
        out += [f"## {name}", "", *(f"    {line}".rstrip() for line in body.splitlines()), ""]
    (OUT / "Qt parts.md").write_text("\n".join(out), "utf-8", newline="\n")
    print(len(names), "parts of Qt")


if __name__ == "__main__":
    sources = {a["name"]: a for a in json.loads((ROOT / "packaging/sources.json").read_text("utf-8"))["archives"]}
    where = {name: Path(sys.argv[1]) / a["file"] for name, a in sources.items()}
    ffmpeg(where, sources)
    qt(where["Qt Base"], where["Qt SVG"], where["Qt Declarative (Qt Quick)"])
