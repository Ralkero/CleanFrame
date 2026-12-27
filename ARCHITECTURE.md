# Architecture

```
 Window process (Qt, no PyTorch)              Worker process (PyTorch)
 ┌──────────────────────────────┐   JSON      ┌───────────────────────────────┐
 │ ui/  classic │ quick/  new   │  lines on   │ worker                        │
 │ ─────────────┴────────────── │◄──stdio────►│  pipeline/reconstruct ─► backends/*
 │ desk/results ──► Resolution  │             │  Resolution                   │
 │ desk/playback ─► Compositor  │             │  pipeline/export ─► Compositor│
 └──────────────┬───────────────┘             └───────────────┬───────────────┘
                └───── results folder: finished runs, by area ◄┘
```

## Decisions

**Two processes.** Model loading and GPU calls can block for a minute. A separate process keeps the window responsive,
survives a driver crash, and returns all GPU memory when it ends. `desk/engine.py` restarts it if it dies. At its start
the worker names the graphics card at once and tries it afterwards, which takes AMD's library about ten seconds.

**Two windows, one set of rules.** `ui/` is the classic window, `quick/` the new one, and only one of them runs at a time.
Whatever both must do alike is in `desk/`, without any drawing. The new window is described in
[docs/ui/FRONTEND_ARCHITECTURE.md](docs/ui/FRONTEND_ARCHITECTURE.md).

**Reconstruct and export are separate steps.** An engine writes finished pixels to disk. The preview, the export and any
re-export read from there. "What is finished?" is always answered by comparing the project with what is on disk
(`pipeline/resolve.py`), in the window and in the worker alike, so there is no separate "preview is valid" state that
could be wrong.

**Only touched samples change.** `Compositor` works in the video's own YUV planes. Everything outside the blend area is
copied, never converted, and 10-bit and HDR samples stay as they are. The re-encode afterwards is the only other change.

**Two masks.** The *removal mask* (hard edged, slightly grown) says what the engine must invent. The *blend mask* is
solid over the paint and fades out inside the removal mask, so it never reaches a pixel the engine did not fill. Both come
from one function, `masks.refined`, for the screen, the reconstruction and the export. **Protected** pixels are taken out of
both, after growing and softening, so nothing can reach them. They are part of the recipe below.

**Timing comes from the file.** `media/probe.py` indexes every packet's timestamp. All positions are frame numbers, and
the exporter writes the source's own timestamps, so variable frame rate survives.

## Finished results

**Areas are separate.** Each removal area is reconstructed on its own, from the original video. Its results are filed
under what decides their pixels, the *recipe*: video fingerprint, engine and weights, crop, pixels to invent, requested
window length and `ALGORITHM`. Names, order, times of other areas, visibility, locks, export settings, the memory limit
and the device are not in it, so changing those reuses everything. Undo is instant because the older recipe is still
on disk.

**Runs do not depend on the preview.** Temporal engines work on overlapping runs of frames. The runs lie on a fixed grid
counted from the first frame of the video, are cut at scene changes, and are the same whichever part is asked for. A
frame is finished when every run that covers it exists. Overlaps are blended when shown, not when saved. So a preview of
0 to 10 s and one of 5 to 15 s share what they have in common, and an export joins them without a seam. The price is
that overlapping frames are computed and stored twice, and that a preview renders a little past both its ends.

**Run length is chosen once per recipe**, on its first run, by trying it. It is saved in `recipe.json`; changing it later
would move the grid. If memory is short later, a run is processed in two halves instead. Clearing the results of an area
lets it be chosen again.

**Areas that meet.** Whatever other areas cover inside a crop is masked too, so an engine never copies one watermark into
the hole of another. For an area that already has results:

| The other area is | Effect |
|---|---|
| elsewhere, or active at another time | none |
| inside the same crop, but apart | none; the finished result stays |
| touching or overlapping (within 4 px at 1080p, 8 px at 4K) | the runs where both are active are made again |

Older runs stay on disk and return if the other area is moved or switched off. A **locked** area always keeps its
results; the other one is then blended over it.

Rejected: using a finished area as the *input* for the next one. Repairs of repairs lose quality with each step, the
order of areas would matter, and changing the first would invalidate all later ones.

### On disk

```
results/
  <video fingerprint>/
    scenes-2.npy                     how much each frame differs from the one before
    <recipe>/
      recipe.json                    run length, overlap, working scale, crop, settings
      <start>-<stop>-<first>-<last>-<others>-<bytes>.run
  projects/
    <project id>.json                recipes that a project has used, per area
    <project id>.place               where its file was saved
```

A `.run` file holds a header with checksums, then one zlib block per frame with only the pixels inside the hole. It is
written under another name, flushed, then renamed. The size in its name reveals a file that was cut short without
opening it; the checksums reveal anything else when it is read, and before an export every run is read in full. Damaged
files are set aside and only those runs are made again.

The fingerprint is a SHA-256 over all compressed video packets and their order. It costs no decoding, survives moving,
renaming and remuxing with the same packets, and differs if any picture differs.

**Nothing here is deleted automatically.** Deleting happens only through Storage or the Clear commands, and keeps
whatever another project has used. `temp/` holds what may go at any time: quick single-frame checks and unfinished files.

**Exports are strict.** Before encoding, every active area must be finished on every frame, otherwise the export stops.
A file that turns out to be damaged half way stops it too. The viewer instead shows what is there and says "Partly
cleaned".

## Pipeline

1. `masks/`: painted areas, each with a frame range, a lock and optionally its own settings.
2. `pipeline/shape.py`: paint plus settings becomes one or more crops with a hole and a soft edge.
3. `pipeline/resolve.py`: matches those with the results on disk: what is finished, damaged, or affected by a neighbour.
4. `pipeline/scenes.py`: hard cuts near the requested frames, because an engine must not borrow across them.
5. `pipeline/plan.py`: crops (rounded to 64 px so GPU tuning is reused) and the grid of runs.
6. `pipeline/reconstruct.py`: `Job` renders the missing runs, grouped so that each model is loaded once, starting with
   the one already loaded.
7. `pipeline/composite.py`: blends every area's pixels into the original frame.
8. `pipeline/export.py`: encodes to a temporary file, copies the other tracks, checks the result (frame count, timing,
   every audio packet), then renames it into place. It refuses to write over the source.

In the window, `desk/results.py` does step 3 on its own thread after every change. `desk/session.py` keeps a recovery copy
of unsaved work. `desk/queue.py` gives each job a copy of the project, so painting can go on, and `desk/keep.py` keeps the list on disk
([docs/ui/QUEUE.md](docs/ui/QUEUE.md)). For a part of a video, `media/cut.py` decides what happens to sound, subtitles and chapters
([docs/ui/EXPORT_RANGE.md](docs/ui/EXPORT_RANGE.md)). Sound during playback: [docs/ui/AUDIO.md](docs/ui/AUDIO.md).

## Adding an engine

Subclass `Backend` (`backends/base.py`), or `TorchBackend` for PyTorch:

- `inpaint(frames, masks, tick)`: RGB `uint8` in and out, `T×H×W×3`. Pixels outside the mask must be returned unchanged.
- `sizing(height, width, budget)`: window length, overlap and scale that fit in the given bytes.
- `unavailable_reason(device)`: empty if it can run, else a sentence for the user.

Register it in `backends/registry.py` and describe its download and licence in `models/catalog.py`.

## Moving masks later

`MaskLayer` has one job: `mask_at(frame)`. `StaticMask` returns the same bitmap for a range. Keyframed, tracked and
detected masks are new subclasses; the planner, engines and compositor already ask per frame. The project file has a
version number and a `migrate` step.

## The Windows app

```
CleanFrame.exe ──starts──► CleanFrameWorker.exe ──adds to its path──► <data>/runtime/<revision>/
   window, no console         worker, terminal commands                  PyTorch and ROCm, downloaded
            └──────────── _internal: Python, Qt, FFmpeg, OpenCV, NumPy ─────────┘
```

**The AI engine is not part of the app.** It is ten times as large, belongs to AMD and PyTorch, depends on the graphics
card, and changes on its own schedule. The app stays 67 MB, works without it, and an update of the app keeps it.

`components/runtimes.json` names each engine by a *revision*, a hash over its exact packages, and lists every package with
address, size and SHA-256. `components/runtimes.py` installs one:

1. Download each package (`components/downloads.py`: continues where it stopped, checks size and hash).
2. Unpack it into the final folder, only paths that stay inside it. Nothing from a package is executed: no `pip`, no
   setup scripts.
3. Write `installed.json` last. A folder without it is unfinished and is never used.
4. The worker restarts with the new engine and runs every model on a few frames (`selftest.py`). If that fails, the
   engine used before is put back into use. It is only deleted after its replacement has passed.

A packaged Python does not keep compiled code by itself. `runtimes.activate` turns that on for the engine's folder only;
otherwise PyTorch's thousands of files are compiled at every start of the worker. `check` deletes it, as it may be damaged
too.

So "installed", "in use" and "works on the graphics card" are three different things, and the app shows which one is true.
A second app version, or a portable copy that shares the folder, finds the same revision and downloads nothing.

**To support other hardware**, add an engine to `runtimes.json` with `tools/pin_runtime.py` and say in `hardware.advise`
which cards it is for. The setup, downloads, tests and repair need no change.

**Data folders** are decided in `paths.py`: `CLEANFRAME_HOME`, else `Data` next to a portable app, else
`%USERPROFILE%\.cleanframe`. The setup and `forget.py` delete only files that CleanFrame itself made.

**Updates** (`updates.py`) read GitHub's public list of releases, at most once a day and only if allowed. A download is
checked against GitHub's hash, and starting the setup is always a click by the user.

## Files

| Path | Role |
|---|---|
| `media/` | Probing, exact seeking, colour conversion, encoders, sound, waveform, cutting out a part |
| `masks/` | Areas: paint, times, settings, locks, undo |
| `backends/` | The engines behind one interface |
| `models/` | Pinned downloads, checksums, licences |
| `pipeline/` | Planning, finished results, reconstruction, blending, export. `integrity.py`: which frames an export or an engine really got, and the rule for stand-ins. `diagnostics.py`: what a job did, collected for its report |
| `components/` | AI engines: the list, downloads, installing, repairing |
| `updates.py`, `about.py` | Looking for new versions; version details and the report for bug reports |
| `evaluation/` | Test footage and metrics. `scenarios.py` and `regression.py`: sixteen drawn scenes with a known truth, see [docs/VISUAL_REGRESSION.md](docs/VISUAL_REGRESSION.md) |
| `desk/` | What both windows share: the worker, the queue, opening, recovery, playing in time, sound output, many videos, masks as pictures. `lock.py`: who owns a list of jobs, between programs. `report.py`: the report of a job as data and as text |
| `guard.py` | Keeps tests and tools away from a person's data |
| `ui/` | The classic window: `chrome.py` is layout, `window.py` behaviour. Also the dialogs both windows use, and `app.py`, which starts one of them |
| `quick/` | The new window: Python objects that decide, and `ui/*.qml` that show |
| `worker.py` | The inference process |
| `project.py` | `.cleanframe` files (a zip of JSON and PNG masks). Format 3 only if there is protection, a marker, a loop range or an export range, otherwise 2 |
