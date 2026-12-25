# Two prototypes of a new CleanFrame window

Experiments of phase 1.4A. The normal app in `src/` is unchanged and stays the one to work with. What was learned is in
[`docs/ui`](../../docs/ui/README.md).

| | Start on Windows | Made with |
|---|---|---|
| **CleanFrame Studio** | `Start CleanFrame Studio (Rust).cmd` | Rust, egui, wgpu, FFmpeg. AI and finished results through CleanFrame's Python code |
| **CleanFrame Quick** | `Start CleanFrame Quick (Qt).cmd` | Python, Qt Quick, with CleanFrame's Python code inside. The recommended way, though it can do less so far |

Double-click one of the files, then open or drop a video. Both can run at the same time as the installed CleanFrame.

- Results and temporary files go to `build\p14\try`, not to the folders of the installed app. Delete that folder to get
  rid of everything the prototypes made.
- AI models are read from `local\home` if it exists, otherwise from the normal CleanFrame folder.
- The original video is never written to.
- A project saved by a prototype opens in CleanFrame 0.3. Markers and loop ranges are lost when 0.3 saves it again, so
  **give copies of existing projects a new name**.

## Building

```powershell
pwsh experiments/frontend/tools/setup.ps1
```

It needs the project's `.venv` (see the main README) and, for the Rust window, [rustup](https://rustup.rs) with the
Microsoft C++ build tools. FFmpeg and everything else is put into the git-ignored `build\p14`. No system setting changes.

## Testing and measuring

```powershell
pwsh experiments/frontend/tools/check.ps1
```

```powershell
.venv\Scripts\python experiments\frontend\tools\footage.py --out build\p14\media
```

```powershell
.venv\Scripts\python tools\hidden_desktop.py .venv\Scripts\python experiments\frontend\tools\bench.py build\p14\out\bench
```

```powershell
.venv\Scripts\python experiments\frontend\tools\bench.py --table build\p14\out\bench
```

The first runs all tests. The others make the test videos (about ten minutes, once), measure all three windows and print
the figures. Everything happens on a desktop of its own that never appears on a screen.

## What is where

| | |
|---|---|
| `rust/` | The Rust window. `src/lib.rs` lists the modules |
| `quick/` | The Qt Quick window: `studio.py` connects it to CleanFrame, `video.py` draws video, `ui/` is the interface |
| `service/` | The small Python program that finds finished results for the Rust window |
| `assets/` | Colours and sizes for both, Inter (OFL) and Lucide (ISC) |
| `slint/` | A small trial with Slint: video, timeline and a measurement (`cargo run --release -- VIDEO --measure`) |
| `scripts/` | Tests of the Rust window as lists of clicks, keys and expectations |
| `tools/` | Setup, tests, test footage, measurements, the audit of the present window |
