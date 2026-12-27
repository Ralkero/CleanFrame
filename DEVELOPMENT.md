# Development

```powershell
uv sync --extra rocm
```

```powershell
.venv\Scripts\python -m pytest
```

```powershell
.venv\Scripts\ruff check src packaging tools tests
```

`pytest -m "not gpu"` skips the AI engines. The UI tests run without showing a window and use the real worker process.
On Windows set `PYTHONUTF8=1` if you print file names.

## Tests

| File | Covers |
|---|---|
| `test_media.py` | Exact seeking, colour, timing, tracks, HDR tags, rotation, damaged files |
| `test_pipeline.py` | Paint, blending, planning, scene cuts, resume, running out of memory, projects |
| `test_incremental.py` | Reuse of finished results. An engine that records its calls proves what was really run |
| `test_worker.py` | The process protocol, cancelling queued jobs |
| `test_ui.py` | The app driven by mouse events: areas, previews, undo, export, storage, recovery of unsaved work |
| `test_components.py` | Engines from a local test server: stopped downloads, wrong files, repair, moving, failed tests |
| `test_setup.py` | The setup and components windows, on made-up hardware |
| `test_updates.py` | Version order, betas, wrong or missing answers, the report without private details |
| `test_desk.py`, `test_blending.py`, `test_pace.py` | What both windows share: exact brush, masks, playing in time, the queue, the time left, blending |
| `test_quick.py` | The new window, used with clicks, drags, keys and wheel turns, and the real worker |
| `test_access.py` | The new window without a mouse: every control reachable, named and visibly focused; contrast |
| `test_graphics.py` | Every pixel of the drawn window against a calculation of its own, on the graphics card and in software |
| `test_launcher.py` | Which window starts, switching, and falling back to the classic one |
| `test_sound.py`, `test_wasapi.py`, `test_waveform.py` | Sound in step with a pretended output, every sample handed to Windows, the waveform |
| `test_range_export.py`, `test_range_window.py`, `test_targets.py` | Exports of a part: every kind of sound, subtitles, chapters; names and places |
| `test_queue.py`, `test_batch.py`, `test_long_work.py` | The queue after crashes and damage, many videos, time left, notifications |
| `test_scenes.py` | Scene cuts and jumping between them |
| `test_isolation.py`, `test_isolation_links.py` | That nothing here can change a person's data, also through links, junctions, open folders and programs it starts |
| `test_scene_math.py` | The difference between two pictures against a calculation in higher precision; old scene files |
| `test_export_integrity.py`, `test_export_publish.py` | An export is complete or is not saved; recovery says what is missing; a name is never taken from another file |
| `test_input_integrity.py` | Frames that stand in for unreadable ones: recorded, limited, refusable |
| `test_queue_recovery.py`, `test_queue_persistence.py` | Real processes taking over a dead window's queue; a queue that cannot be written |
| `test_report.py` | The report of a job: no check is called passed that did not run or was not written down |
| `test_visual_regression.py` | Sixteen made-up scenes through the whole pipeline, see [docs/VISUAL_REGRESSION.md](docs/VISUAL_REGRESSION.md) |
| `test_gpu.py` | Each engine on the GPU, and that ProPainter is steadier than LaMa |

`python tools/test.py` runs them all in about two minutes, in parts at the same time. It fails if any test is missing, skipped
without a reason, or if a part ends early.

The finished Windows files have their own tests, see [BUILDING.md](BUILDING.md).

### The new window

Start it with `.venv\Scripts\python -m cleanframe`. How it is built: [docs/ui/FRONTEND_ARCHITECTURE.md](docs/ui/FRONTEND_ARCHITECTURE.md).

| Tool | |
|---|---|
| `tools/isolated.py` | Folders of their own for everything below |
| `tools/hidden_desktop.py` | Runs a program on a desktop that nobody sees. Everything below is meant to run in it |
| `tools/quick_driver.py` | Uses the window like a person. The tests and all tools here are built on it |
| `tools/check_pixels.py` | Compares the drawn window with what it should be. `--stale` breaks it on purpose |
| `tools/check_sizes.py` | One Windows scaling at every screen size: overlaps, missing controls, exact painting |
| `tools/acceptance.py` | A whole project at 4K with the AI engines: 27 steps in three programs |
| `tools/check_sync.py`, `tools/loopback.py` | How far sound and picture are apart, recorded from Windows' output. Plays very quiet beeps |
| `packaging/acceptance.py` | The same with the finished app and 34 steps, see [BUILDING.md](BUILDING.md) |
| `tools/screenshots.py` | The pictures in the documents |
| `tools/shaders.py` | Compiles the shaders. The results are in the repository, so this is only needed after a change |
| `tools/measure.py` | Playing, sound, waveforms, exports, the queue, closing and the AI engines. `--src FOLDER` measures another version |
| `tools/visual_regression.py` | Reconstructs scenes whose true picture is known and measures the result, see [docs/VISUAL_REGRESSION.md](docs/VISUAL_REGRESSION.md) |
| `tools/audit_repro.py` | Shows each finding of both audits (CF-01 to CF-14), or that it is gone. `CLEANFRAME_SOURCE=<src of another version>` runs it, and any test, against that version. Ends with 0 (none shown), 1 (shown) or 2 (could not run) |
| `tools/walkthrough_d1.py` | The 64 steps of the 1.4D.1 acceptance walkthrough, in the real window, the classic one and the packaged app |
| `tools/measure_corrective.py` | What the corrections of 1.4D.1 cost: results, queue, exports, reports, memory. Runs against another version the same way |
| `experiments/frontend/tools/bench.py` | Measures all four windows |

To use the app's own AI engines instead of the ones in `.venv`, set `CLEANFRAME_MANAGED=1`.

## Isolation

**No test, measurement, screenshot or script may use a person's CleanFrame data.** Setting `CLEANFRAME_HOME` alone is not
enough: a forgotten script falls back to the real folder, and Qt keeps files of its own elsewhere. All tools therefore share
`tools/isolated.py`:

```python
import isolated                      # tools/ has to be on sys.path

home = isolated.enter()              # a new folder, deleted at the end
home = isolated.enter(folder)        # one that stays
home = isolated.enter(models=True)   # with the installed AI engine and models, which are only read
```

- Call it **before** importing anything of CleanFrame or Qt. For a program you start yourself, pass
  `isolated.variables(folder)` as part of its environment.
- It moves settings, recent files, recovery copies, the queue, results, caches, waveforms, downloads, logs and temporary files into
  that folder, and Qt's cache and compiled GPU kernels into `build/dev-cache`. The worker, a second window and the packaged app
  inherit all of it.
- It also names the real folders in `CLEANFRAME_KEEP_OUT`. `cleanframe.guard` then watches every file that Python opens
  or changes. The first attempt to change something there **ends the program**, and fails the test, even if it happened in
  another thread or process. Reading is allowed. Code that gives a path to a library that writes by itself calls `guard.check(path)`.
- In `tests/`, `conftest.py` does all this for every test. Tests marked `gpu` see the installed models, all others an
  empty folder.
- `packaging/test_app.py` additionally gives each test a user profile of its own.
- Export into the test's own folder, and generate footage with `evaluation/synth.py` or `experiments/frontend/tools/footage.py`.
- Never try the protection on real data. `tests/test_isolation.py` does it on made-up profiles, and also fails if a script in
  `tools/`, `packaging/` or `experiments/frontend/tools/` runs CleanFrame without the helper.

### What the guard sees, and what it does not

`cleanframe.guard` is a net under tests, **not a security boundary**. It hears what Python reports before it opens or changes a
file (audit events), and nothing else.

It recognises a protected folder under another name: as written or as the place on disk the path leads to, with every symbolic
link and Windows junction followed for the part that exists. So a link, a link to a link, a link to a folder above, a relative
path, `\\?\C:\…`, a short 8.3 name, other upper and lower case where the system ignores it, a file that does not exist yet,
and a path given relative to an open folder (`dir_fd`) all count. It also refuses to start a program whose environment leaves
`CLEANFRAME_KEEP_OUT` out.

It does **not** see:

| What | Why | What stands in its place |
|---|---|---|
| A native library that writes by itself: Qt (`QSettings`, `QImage.save`, its caches), FFmpeg through PyAV, PyTorch, SQLite's journal | No Python call is made | Code that hands such a library a path calls `guard.check(path)` first; Qt's own files are moved by `tools/isolated.py`; the snapshot below |
| Another program, or a child that was started in a way Python does not report | It is not this process | Children started through `subprocess`, `os.exec*`, `os.spawn*` and `os.posix_spawn` must carry the variable; the snapshot |
| A second hard link to a protected file that lies outside the folder | Both names are the same file, and neither leads through the folder | The snapshot (the file's size and time change) |
| A network share or another name for the same drive: `\\localhost\C$\…`, `subst`, a second mount, `\\?\GLOBALROOT\…`, `\\?\Volume{…}\…` | Nothing in the path says where it leads, and the last two are taken for devices | The snapshot |
| A file that was opened before the folders were named, or a link that is put in place between the check and the use | The check is made once, at the call | Call `isolated.enter()` first; the snapshot |
| Memory-mapped writes, and what the file system does by itself | Not reported | The snapshot |

**The snapshot** is the second check and shares no code with the guard. `isolated.enter()` records name, size, time and rights of
everything in the real data folders (installed engines and models are only listed by folder), and when the program ends it looks
again. A difference is printed as `PROTECTED DATA CHANGED` with the names, and the program ends with exit code 3. It cannot
tell *who* made the change: if you use your installed CleanFrame while a tool runs, that looks the same. It also cannot undo
anything; it only makes sure that it is not missed.

**What it cannot prevent:** Windows itself remembers the last files and folders of its file dialogs, in the registry of whoever is signed in
(`Explorer\ComDlg32`). `pytest` and the tools never open those dialogs. `packaging/acceptance.py` does, because a person does, too: afterwards
the names of its test films are in the lists that Windows offers in "Open" windows. CleanFrame's own data is not affected.

## Changing what is stored

- **Raise `ALGORITHM`** in `pipeline/resolve.py` when the same inputs would give different pixels. Existing results then
  stay on disk but are no longer used; Storage lists them as earlier versions.
- **Raise `FORMAT`** in `pipeline/store.py` when the files themselves change. Files of an unknown format are ignored,
  never deleted.
- A new setting that affects pixels must reach `recipe_key` or the region digest. One that does not must stay out of it.
- **Projects** have their own `FORMAT` in `project.py`. Add a step to `migrate`, and keep `save` making its copy
  "(before update)", because older versions cannot open newer files.
- Tests and tools must not touch real data, see [Isolation](#isolation).

**Version 0.1:** its projects open and are updated on saving. Its cached results are not used, because their runs were
counted from the start of each preview and would show seams next to new ones. They are not deleted either; Storage shows
their size.

## Benchmarks

```powershell
.venv\Scripts\python tools\benchmark.py local\bench --footage FOLDER_OF_FRAMES
```

`tools/watch.ps1 -Log <file>` shows its progress in a window if you redirect its output to a file.

## Visual regression

```powershell
.venv\Scripts\python tools\visual_regression.py local\visual --suite routine
```

Sixteen made-up scenes, each engine, measured against the picture that is known to be right. What is measured, what is exact,
where the allowed differences come from and what the suite cannot see: [docs/VISUAL_REGRESSION.md](docs/VISUAL_REGRESSION.md).

## Things that cost time to find

- **Qt switches off the window's shortcuts while a `Popup` is open**, even one that is not modal. A panel that stays open must
  be an ordinary item.
- **Python deletes unused objects in any thread**, and Qt ends the program if one of its own is among them. `desk/tidy.py` leaves that to the
  window's thread. Only tests in one long process showed it: run `pytest` as a whole now and then, not only `tools/test.py`.
- **A test of the state is not a test of the picture.** The window once showed an old picture while every value was right.
- **On a desktop without a screen, Direct3D 11 waits for a refresh that never comes** unless `QT_D3D_NO_VBLANK_THREAD=1`.
- **AMD's library needs about 10 s at its first use in each process.** Tests that do not need it hide the card
  (`HIP_VISIBLE_DEVICES=-1`).
- **AMD's libraries cannot open files in folders with foreign letters** unless the program's manifest sets UTF-8. Python's
  own `python.exe` does not, so this remains a problem when running from source.
- **PyTorch needs `vcruntime140_threads.dll` and `msvcp140_atomic_wait.dll`**, which a new Windows does not have.
- **PyInstaller looks for DLLs in the search path** and finds those of Git and other programs.
- **Pressing a button through UI Automation is not a click.** Qt then sends `toggled` but not `clicked`.

- **Never read standard input directly in the worker.** On Windows, loading numpy waits forever while another thread is
  reading a pipe on it. `worker.main` reads from a private copy.
- **Start the worker with `python.exe`**, even when the app runs under `pythonw.exe`.
- **`%LOCALAPPDATA%` is not reliable** when the parent is a packaged (MSIX) app: it gets a private copy.
- **Windows never says "out of GPU memory".** Past the physical limit it moves memory to system RAM and everything runs
  3 to 8 times slower. PyTorch reports memory used by other programs as free, so `hardware.memory_budget` reads Windows'
  own counters and sets a hard cap. With smaller motion batches, that made ProPainter 4 to 5 times faster on 1440p video.
- **Hardware encoders have a minimum size** (H.265 fails at 320×240), so `supports()` must test the real size.
- **AMD's convolution library tunes itself once per picture size**, which can take a minute. Its caches are kept in the
  data folder. Crops are rounded to 64 px so sizes repeat. A new process still spends about 10 s loading it.
- **Dilated convolutions** on `gfx1201` fall back to a slow general path. See `DilatedConv` in `sttn_net.py`.
- **ProPainter's version check** cannot read `2.15.0+rocm10.2.0`, so the version is masked while it is imported.
- **AMD's Linux PyTorch needs `triton`, the Windows one does not**; `override-dependencies` handles it.
- **A preview must never depend on where it starts.** Anything that decides pixels has to come from the recipe or the
  fixed grid of runs, see ARCHITECTURE.md. `test_11` compares pieces with one uninterrupted run, bit for bit.
