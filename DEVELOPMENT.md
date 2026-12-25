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
| `test_gpu.py` | Each engine on the GPU, and that ProPainter is steadier than LaMa |

The finished Windows files have their own tests, see [BUILDING.md](BUILDING.md).

To use the app's own AI engines instead of the ones in `.venv`, set `CLEANFRAME_MANAGED=1`.

## Changing what is stored

- **Raise `ALGORITHM`** in `pipeline/resolve.py` when the same inputs would give different pixels. Existing results then
  stay on disk but are no longer used; Storage lists them as earlier versions.
- **Raise `FORMAT`** in `pipeline/store.py` when the files themselves change. Files of an unknown format are ignored,
  never deleted.
- A new setting that affects pixels must reach `recipe_key` or the region digest. One that does not must stay out of it.
- **Projects** have their own `FORMAT` in `project.py`. Add a step to `migrate`, and keep `save` making its copy
  "(before update)", because older versions cannot open newer files.
- Tests must not touch real results: `conftest.py` redirects `CLEANFRAME_RESULTS`, `CLEANFRAME_TEMP` and
  `CLEANFRAME_CACHE`. `CLEANFRAME_HOME` moves everything, including models.

**Version 0.1:** its projects open and are updated on saving. Its cached results are not used, because their runs were
counted from the start of each preview and would show seams next to new ones. They are not deleted either; Storage shows
their size.

## Benchmarks

```powershell
.venv\Scripts\python tools\benchmark.py local\bench --footage FOLDER_OF_FRAMES
```

`tools/watch.ps1 -Log <file>` shows its progress in a window if you redirect its output to a file.

## Things that cost time to find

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
