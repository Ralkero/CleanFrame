# The new window

CleanFrame has two windows: the classic one, and a new one made with Qt Quick. The classic one is still the usual one. **Which should
be the usual one is not decided yet.**

![The new window](images/new-standard.webp)

## Trying it

- In CleanFrame: **More → Try the new window…**, and back with **CleanFrame → Switch to the classic window…**.
- The preview build starts with it: `dist\CleanFrame-UI-Preview\CleanFrame.exe`.
- From the source code:

```powershell
.venv\Scripts\python -m cleanframe --new
```

`--legacy` starts the classic window. Both use the same projects and finished results.

## Documents

| | |
|---|---|
| [USING.md](USING.md) | How to use it, all keys |
| [PARITY.md](PARITY.md) | What each of the four windows can do |
| [FRONTEND_BENCHMARKS.md](FRONTEND_BENCHMARKS.md) | Measurements of all four |
| [FRONTEND_ARCHITECTURE.md](FRONTEND_ARCHITECTURE.md) | How it is built, plan for sound |
| [TIMELINE_DESIGN.md](TIMELINE_DESIGN.md) | The timeline |
| [UI_DESIGN_SYSTEM.md](UI_DESIGN_SYSTEM.md) | Colours, sizes, behaviour |
| [UI_FEATURE_BACKLOG.md](UI_FEATURE_BACKLOG.md) | Done, next, not planned |
| [FRONTEND_MIGRATION_PLAN.md](FRONTEND_MIGRATION_PLAN.md) | Steps to the switch, compatibility, risks |
| [STATE.md](STATE.md) | Where the work stands, what was tested and how |
| [UI_UX_AUDIT.md](UI_UX_AUDIT.md), [FRONTEND_EVALUATION.md](FRONTEND_EVALUATION.md) | Phase 1.4A: what was wrong with the classic window, and why Qt Quick |

## Pictures

Taken in the window itself, with generated footage and real results from an RX 9070 XT. All of them: [PICTURES.md](PICTURES.md).

| | |
|---|---|
| ![Precise masking](images/new-precision.webp) What gets changed: paint, expansion, soft edge | ![Effective mask](images/new-effective.webp) How strongly each pixel is replaced |
| ![Single frames](images/new-frames.webp) The timeline at single frames | ![Large timeline](images/new-timeline.webp) The timeline arrangement |
| ![Original beside cleaned](images/new-side.webp) Original beside cleaned | ![Split](images/new-split.webp) Original and cleaned with a movable line |
| ![At work](images/new-working.webp) While the AI works | ![Queue](images/new-queue.webp) The queue |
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
