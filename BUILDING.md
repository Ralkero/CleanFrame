# Building the Windows app

You need Windows 10 or 11 (64-bit), Git, PowerShell 7 and [uv](https://docs.astral.sh/uv/). No compiler, no installed
Python, no graphics card. Everything else is downloaded into `build/`, with fixed versions and checksums, and nothing on
your computer is changed. Allow 5 GB of disk space.

```powershell
scripts/build_all.ps1 -Clean
```

This takes about 5 minutes and makes, in `dist/`:

| File | |
|---|---|
| `CleanFrame/CleanFrame.exe` | The app itself, ready to start |
| `CleanFrame-Setup-<version>-x64.exe` | Installer |
| `CleanFrame-Portable-<version>-x64.zip` | Portable version |
| `CleanFrame-ThirdParty-Sources-<version>.zip` | Source code of FFmpeg, Qt and others, as their licences ask |
| `SHA256SUMS.txt`, `build-report.json` | Checksums; versions of everything that went in |

Logs are in `build/logs`, test reports and pictures in `build/reports`.

To keep an earlier build, or one that you are using, give the new one a folder of its own:

```powershell
scripts/build_all.ps1 -To dist/CleanFrame-0.4.0-preview.3
```

The scripts for single steps take it from the variable `CLEANFRAME_DIST`.

## Step by step

| Script | |
|---|---|
| `scripts/build_windows.ps1` | Prepares `build/env`, makes `dist/CleanFrame`. `-Clean` starts from nothing |
| `scripts/build_portable.ps1` | Packs that folder as a zip |
| `scripts/build_installer.ps1` | Packs it as an installer, with Inno Setup from `build/` |
| `scripts/test_packaged_app.ps1` | Inspects the content and tests the finished files |
| `packaging/build.py sources`, `checksums`, `notes`, `version` | The rest, run with `build/env/Scripts/python` |

### The preview of the new window

```powershell
scripts/build_windows.ps1 -Preview
```

makes `dist/CleanFrame-UI-Preview`, and leaves `dist/CleanFrame` alone. It is the same program with the same two windows. The only
differences are its name and its place in the task bar. It is meant to lie beside an installed
CleanFrame and has no installer. `build_portable.ps1 -Preview` packs it, `test_packaged_app.ps1 -Preview` tests it.

### Tests of the finished files

They run with a made-up user profile and a search path that has only Windows in it, operate the real window with the mouse,
and stay on a desktop of their own, so nothing appears on your screen.

```powershell
scripts/test_packaged_app.ps1 -Install -Engine "$env:USERPROFILE\.cleanframe"
```

- `-Install` really installs, updates and removes the app for the current user. It refuses if CleanFrame is installed.
- `-Engine` names a data folder that has an AI engine and models. It is only read, except for the self-test's note and
  tuning caches. Use a copy if you do not want that.
- `-Only window,portable` runs only some.

A whole project, from opening a 4K film to a series of videos and back to the classic window, with real AI and sound at very low volume. It needs
a graphics card, a sound output and about a quarter of an hour:

```powershell
build/testenv/Scripts/python tools/hidden_desktop.py build/testenv/Scripts/python packaging/acceptance.py --app dist/CleanFrame --films FILMS --out OUT
```

`tools/acceptance_films.py FILMS` makes the films. `OUT` has to be new.

## How it is put together

- **PyInstaller, as a folder.** A single .exe would unpack 256 MB at every start. `packaging/windows/cleanframe.spec` makes two
  programs that share `_internal`: `CleanFrame.exe` (the window) and `CleanFrameWorker.exe` (everything heavy, and the
  terminal commands).
- **The AI engine is not in it.** `src/cleanframe/components/runtimes.json` lists exact packages with their checksums,
  and the app downloads them from AMD, PyTorch and PyPI. PyInstaller therefore cannot see what PyTorch imports, so the whole
  standard library is included.
- **Only the parts of Qt Quick in use.** `cleanframe.spec` names them, otherwise PyInstaller brings all of them. If the new
  window needs another one, add it to `QUICK_DLLS` or `QUICK_MODULES`; `test_new_window` notices what is missing.
- **Files only from known places.** `check_origin` stops the build if a file would come from another program on this
  computer. PyInstaller had once taken OpenSSL from Git's folder.
- **Microsoft's C++ libraries** come from the package `msvc-runtime`, and their signatures are checked.
- **UTF-8 in the manifest.** Without it, AMD's libraries cannot open files if a folder has letters that are not in the
  system's own language.

## Changing versions

| | |
|---|---|
| CleanFrame's version | `src/cleanframe/__init__.py`, nowhere else |
| Python packages | `pyproject.toml`, then `uv lock` |
| AI engine | `tools/pin_runtime.py`, which writes `runtimes.json`. Test it on a real card |
| Libraries whose source is offered | `packaging/sources.json`, then `tools/collect_licenses.py` |
| Python, uv, Inno Setup | `scripts/env.ps1`, `.github/workflows/windows.yml`, `packaging/build.py` |

## Is the result always the same?

Nearly. Versions are fixed and timestamps come from the commit, but PyInstaller and Inno Setup do not promise identical
files, so compare `build-report.json`, not checksums.
