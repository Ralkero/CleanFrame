# The new window

CleanFrame has two windows: a new one made with Qt Quick, and the classic one. **Since 0.4.0-preview.2 the new one opens.** The classic one
stays, complete, and whoever chose a window keeps it. None of this is in a public release yet.

![The new window](images/new-standard.webp)

## Trying it

- **CleanFrame → Switch to the classic window…**, and there **More → Switch to the new window…**.
- As a program: [build it](../../BUILDING.md), it takes a few minutes.
- From the source code:

```powershell
.venv\Scripts\python -m cleanframe
```

`--legacy` starts the classic window, `--new` the new one, whatever was chosen. If the new one cannot start, the classic one opens and says why. Both use the same projects and finished results.

## Documents

| | |
|---|---|
| [USING.md](USING.md) | How to use it, all keys |
| [PARITY.md](PARITY.md) | What each of the four windows can do |
| [FRONTEND_BENCHMARKS.md](FRONTEND_BENCHMARKS.md) | Measurements of all four |
| [FRONTEND_ARCHITECTURE.md](FRONTEND_ARCHITECTURE.md) | How it is built |
| [AUDIO.md](AUDIO.md) | Sound: how it stays in step, what was measured, the waveform |
| [EXPORT_RANGE.md](EXPORT_RANGE.md) | Exporting a part: pictures, sound, subtitles |
| [QUEUE.md](QUEUE.md) | The queue on disk, recovery, many videos, long jobs |
| [TIMELINE_DESIGN.md](TIMELINE_DESIGN.md) | The timeline |
| [UI_DESIGN_SYSTEM.md](UI_DESIGN_SYSTEM.md) | Colours, sizes, behaviour |
| [UI_FEATURE_BACKLOG.md](UI_FEATURE_BACKLOG.md) | Done, next, not planned |
| [FRONTEND_MIGRATION_PLAN.md](FRONTEND_MIGRATION_PLAN.md) | Steps of the switch, compatibility, risks |
| [STATE.md](STATE.md) | Where the work stands |
| [TEST_RESULTS_1.4C.md](TEST_RESULTS_1.4C.md) | What was tested in phase 1.4C, how, and what was not |
| [UI_UX_AUDIT.md](UI_UX_AUDIT.md), [FRONTEND_EVALUATION.md](FRONTEND_EVALUATION.md) | Phase 1.4A: what was wrong with the classic window, and why Qt Quick |

## Pictures

Taken in the window itself, with generated footage and real results from an RX 9070 XT. All of them: [PICTURES.md](PICTURES.md).

| | |
|---|---|
| ![Precise masking](images/new-precision.webp) What gets changed: paint, expansion, soft edge | ![Effective mask](images/new-effective.webp) How strongly each pixel is replaced |
| ![Single frames](images/new-frames.webp) The timeline at single frames | ![Large timeline](images/new-timeline.webp) The timeline arrangement |
| ![Original beside cleaned](images/new-side.webp) Original beside cleaned | ![Split](images/new-split.webp) Original and cleaned with a movable line |
| ![At work](images/new-working.webp) While the AI works | ![Queue](images/new-queue.webp) The queue |
| ![Sound](images/new-sound.webp) Sound, with its waveform on the timeline | ![Export range](images/new-range.webp) Only a part is exported |
| ![Queue after a restart](images/new-restored.webp) The queue after closing and starting again | ![More videos](images/new-batch.webp) The same areas for more videos |
| ![Markers](images/new-markers.webp) Markers with notes | ![Small window](images/new-compact.webp) 1280 × 720, compact |

## Before, prototypes, now

The same footage in 1440 × 900.

| Classic, before phase 1.4 | Rust prototype |
|---|---|
| ![Classic](images/existing-1440x900.png) | ![Rust](images/rust-main.png) |

| Qt Quick prototype | New window |
|---|---|
| ![Prototype](images/quick-main.png) | ![New](images/new-standard.webp) |

The prototypes stay in [`experiments/frontend`](../../experiments/frontend/README.md).
