# Architecture

```
 Window process (Qt, no PyTorch)              Worker process (PyTorch)
 ┌──────────────────────────────┐   JSON      ┌───────────────────────────────┐
 │ ui/window  ui/panel          │  lines on   │ worker                        │
 │ ui/viewport  ui/timeline     │◄──stdio────►│  pipeline/reconstruct ─► backends/*
 │ ui/player ──► Compositor     │             │  pipeline/export ─► Compositor│
 └──────────────┬───────────────┘             └───────────────┬───────────────┘
                └──────── ResultStore: filled crops on disk ◄─┘
```

## Decisions

**Two processes.** Model loading and GPU calls can block for a minute. A separate process keeps the window responsive,
survives a driver crash, and returns all GPU memory when it ends. `ui/engine.py` restarts it if it dies.

**Reconstruct and export are separate steps.** An engine writes filled crops to a `ResultStore`. The preview, the
export and any re-export read from it. Its folder name is a hash of everything that affects pixels, so an interrupted
job resumes, undoing a change brings its result back, and results that no longer match are never shown.

**Only touched samples change.** `Compositor` works in the video's own YUV planes. Everything outside the blend area is
copied, never converted, and 10-bit and HDR samples stay as they are. The re-encode afterwards is the only other change.

**Two masks.** The *removal mask* (hard edged, slightly grown) says what the engine must invent. The *blend mask* is
solid over the paint and fades out inside the removal mask, so it never reaches a pixel the engine did not fill.

**Timing comes from the file.** `media/probe.py` indexes every packet's timestamp. All positions are frame numbers, and
the exporter writes the source's own timestamps, so variable frame rate survives.

## Pipeline

1. `masks/`: painted layers, each with a frame range, become a `MaskTimeline`.
2. `pipeline/scenes.py`: hard cuts are found, because an engine must not borrow across them.
3. `pipeline/plan.py`: crops around the paint (rounded to 64 px so GPU tuning is reused) and overlapping frame windows.
   Up to 10 clean frames before and after the paint are included, since they may show the real background.
4. `pipeline/reconstruct.py`: runs windows, crossfades overlaps, saves each finished frame. If memory runs out it halves
   the window, then lowers the resolution, and reports it.
5. `pipeline/export.py`: blends, encodes to a temporary file, copies the other tracks, checks the result (frame count,
   timing, tracks), then renames it into place. It refuses to write over the source.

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

## Files

| Path | Role |
|---|---|
| `media/` | Probing, exact seeking, colour conversion, encoders |
| `masks/` | Paint, undo, grow and feather |
| `backends/` | The engines behind one interface |
| `models/` | Pinned downloads, checksums, licences |
| `pipeline/` | Planning, reconstruction, blending, export |
| `evaluation/` | Test footage and metrics |
| `ui/` | The desktop app: `chrome.py` is layout, `window.py` behaviour |
| `worker.py` | The inference process |
| `project.py` | `.cleanframe` files (a zip of JSON and PNG masks) |
