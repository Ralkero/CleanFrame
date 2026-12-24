# Development

```powershell
uv sync --extra rocm
```

```powershell
.venv\Scripts\python -m pytest
```

```powershell
.venv\Scripts\ruff check src tests tools
```

`pytest -m "not gpu"` skips the AI engines. The UI tests run without showing a window and use the real worker process.
On Windows set `PYTHONUTF8=1` if you print file names.

## Tests

| File | Covers |
|---|---|
| `test_media.py` | Exact seeking, colour, timing, tracks, HDR tags, rotation, damaged files |
| `test_pipeline.py` | Paint, blending, planning, scene cuts, resume, running out of memory, projects |
| `test_worker.py` | The process protocol, cancelling queued jobs |
| `test_ui.py` | The app driven by mouse events: paint, preview, undo, export, crash recovery |
| `test_gpu.py` | Each engine on the GPU, and that ProPainter is steadier than LaMa |

## Benchmarks

```powershell
.venv\Scripts\python tools\benchmark.py local\bench --footage FOLDER_OF_FRAMES
```

`tools/watch.ps1 -Log <file>` shows its progress in a window if you redirect its output to a file.

## Things that cost time to find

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
- Raise `ALGORITHM` in `pipeline/reconstruct.py` when a change alters results, or old caches will be reused.
