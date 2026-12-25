# PyInstaller: one folder with two programs that share everything. Run through packaging/build.py.
#
# PyTorch is not part of it. The app installs it into its data folder and adds that to the search path, so PyInstaller
# cannot see what PyTorch will import. Therefore the whole standard library and all of NumPy are included.
import os
import re
import sys
from importlib.util import find_spec
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules
from PyInstaller.utils.win32 import winmanifest
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo)

HERE = Path(SPECPATH)
VERSION, ENTRY = os.environ["CLEANFRAME_VERSION"], ("app", "worker")

NEVER = {"antigravity", "this", "idlelib", "turtledemo", "turtle", "tkinter", "_tkinter", "test", "lib2to3", "ensurepip"}
# Some of these do not exist on Windows.
library = sorted(m for m in sys.stdlib_module_names if m not in NEVER | {"curses"} and find_spec(m))
hidden = [*library, *(s for m in library for s in collect_submodules(m)),
          *collect_submodules("numpy", filter=lambda n: ".tests" not in n and ".conftest" not in n),
          *collect_submodules("cleanframe"), "PySide6.QtSvg"]
# No window needs these, and nothing in the app reads video through OpenCV or draws with OpenGL. Qt Quick itself needs
# the libraries for OpenGL and networks, whether they are used or not.
UNUSED = ("opencv_videoio_ffmpeg", "opengl32sw", "qt6pdf", "qt6virtualkeyboard", "qt6openglwidgets",
          "qtvirtualkeyboardplugin", "qpdf", "networkinformation", "/tls/", "qtuiotouchplugin", "qmltooling",
          "sqldrivers", "qt6sql", "qt6test", "/designer/", "designhelpers", "designsupport", "vectorimageformats",
          "platforms/qminimal", "platforms/qdirect2d", "ucrtbase", "api-ms-win")
# Qt Quick comes with many styles and extras. These are what src/cleanframe/quick/ui imports, and what that needs.
QUICK_DLLS = {"qt6qml", "qt6qmlmeta", "qt6qmlmodels", "qt6qmlworkerscript", "qt6quick", "qt6quickcontrols2",
              "qt6quickcontrols2basic", "qt6quickcontrols2basicstyleimpl", "qt6quickcontrols2impl", "qt6quickdialogs2",
              "qt6quickdialogs2quickimpl", "qt6quickdialogs2utils", "qt6quicklayouts", "qt6quickshapes",
              "qt6quicktemplates2", "qt6labsfolderlistmodel"}
QUICK_MODULES = re.compile(r"pyside6/qml/(qtqml/(?!localstorage|network|xmllistmodel|statemachine).*|qtquick/[^/]+"
                           r"|qtquick/(controls/(basic/.*|impl/.*|[^/]+)|(dialogs|layouts|shapes|templates|window)/.*)"
                           r"|qt/labs/folderlistmodel/.*|[^/]+)")
# One current copy of Microsoft's C++ runtime for everything, instead of the older ones of Python and Qt. The AI engine
# needs all of these too. build.py checks that they are signed by Microsoft.
RUNTIME = [str(Path(sys.prefix) / "Scripts" / f"{name}.dll") for name in (
    "concrt140", "msvcp140", "msvcp140_1", "msvcp140_2", "msvcp140_atomic_wait", "msvcp140_codecvt_ids", "vcomp140",
    "vcruntime140", "vcruntime140_1", "vcruntime140_threads")]
assert all(Path(f).is_file() for f in RUNTIME), RUNTIME


def wanted(entry):
    name = entry[0].replace("\\", "/").lower()
    if re.fullmatch(r"(.*/)?(msvcp|vcruntime|concrt|vcomp)140[^-]*\.dll", name):
        return False
    if (found := re.fullmatch(r".*/(qt6(?:quick|qml|labs)\w*)\.dll", name)) and found[1] not in QUICK_DLLS:
        return False
    if "pyside6/qml/" in name and (not QUICK_MODULES.fullmatch(name[name.index("pyside6/qml/"):])
                                   or name.endswith(".qmltypes")):
        return False
    return not any(u in name for u in UNUSED) and "pyside6/translations" not in name


# AMD's libraries open files with old Windows calls that only know the letters of one language. A user folder such as
# C:\\Users\\Jürgen or 数 then stops the AI. With this setting those calls take all letters (Windows 10 1903 and later).
MANIFEST = winmanifest._DEFAULT_MANIFEST_XML.decode()
SPOT = "</longPathAware>"
assert MANIFEST.count(SPOT) == 1
MANIFEST = MANIFEST.replace(SPOT, SPOT + '<activeCodePage xmlns="http://schemas.microsoft.com/SMI/2019/WindowsSettings">'
                                         "UTF-8</activeCodePage>")


PREVIEW = " UI Preview" if os.environ.get("CLEANFRAME_PREVIEW") else ""


def about(description, file):
    parts = [int(p) for p in VERSION.split("-")[0].split(".")] + [0]
    text = [StringStruct("FileDescription", description), StringStruct("ProductName", "CleanFrame" + PREVIEW),
            StringStruct("FileVersion", VERSION), StringStruct("ProductVersion", VERSION),
            StringStruct("InternalName", file), StringStruct("OriginalFilename", f"{file}.exe"),
            StringStruct("LegalCopyright", os.environ["CLEANFRAME_COPYRIGHT"])]
    return VSVersionInfo(ffi=FixedFileInfo(filevers=tuple(parts), prodvers=tuple(parts)),
                         kids=[StringFileInfo([StringTable("040904B0", text)]),
                               VarFileInfo([VarStruct("Translation", [0x409, 1200])])])


programs = []
for script, file, description, console in (
        ("app.py", "CleanFrame", "CleanFrame" + PREVIEW, False),
        ("worker.py", "CleanFrameWorker", "CleanFrame processing engine", True)):
    a = Analysis([str(HERE / script)], hiddenimports=hidden, excludes=["torch", "torchvision", "scipy", "PIL", *NEVER],
                 datas=collect_data_files("cleanframe"), noarchive=False)
    a.binaries = [b for b in a.binaries if wanted(b)] + [(Path(f).name, f, "BINARY") for f in RUNTIME]
    a.datas = [d for d in a.datas if wanted(d)]
    exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name=file, console=console, upx=False,
              icon=str(HERE / "CleanFrame.ico"), version=about(description, file), manifest=MANIFEST)
    programs += [exe, a.binaries, a.datas]
COLLECT(*programs, name="CleanFrame" + PREVIEW.replace(" ", "-"), upx=False)
