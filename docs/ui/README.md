# A new window for CleanFrame: phase 1.4A

An audit, two working prototypes and a comparison. The normal app is unchanged. **Recommendation: Qt Quick, inside the
Python program that exists.** Rust was tried seriously, works well and is a little faster, but not where it would be
noticed. Reasons in [FRONTEND_EVALUATION.md](FRONTEND_EVALUATION.md).

## Today and both prototypes

The same video in a window of 1440 × 900. In both prototypes the coloured shapes show what really gets changed.

| Today | Rust | Qt Quick |
|---|---|---|
| ![Today](images/existing-1440x900.png) | ![Rust](images/rust-main.png) | ![Qt Quick](images/quick-main.png) |

| | Today | Rust | Qt Quick |
|---|---|---|---|
| Effect of expansion and feather visible | no | yes | yes |
| Timeline with pictures, zoom and tracks | no | yes | yes |
| Hold a key to see the original | no | yes | yes |
| 4K at 60 fps | 21 frames skipped | none | none |
| Window visible after | 1.21 s | 0.55 s | 1.06 s |
| Real AI results and export | yes | yes | yes |
| Queue of jobs | no | yes | no |
| Setup, updates, components, storage | yes | no | today's windows open in it, not connected yet |

## Trying them

Double-click in `experiments\frontend`:

- **`Start CleanFrame Studio (Rust).cmd`**
- **`Start CleanFrame Quick (Qt).cmd`**

They write to `build\p14\try` only. More in [`experiments/frontend/README.md`](../../experiments/frontend/README.md).

Worth trying: paint over something and move "Expansion"; Ctrl + wheel over the timeline; hold **Q** for the original; **Z** for the
magnifier; **F1** for all keys (Rust).

## Documents

| | |
|---|---|
| [UI_UX_AUDIT.md](UI_UX_AUDIT.md) | What gets in the way today, measured, 25 workflows |
| [UI_FEATURE_BACKLOG.md](UI_FEATURE_BACKLOG.md) | Features by value and effort |
| [UI_DESIGN_SYSTEM.md](UI_DESIGN_SYSTEM.md) | Colours, sizes, keys |
| [TIMELINE_DESIGN.md](TIMELINE_DESIGN.md) | The timeline |
| [FRONTEND_EVALUATION.md](FRONTEND_EVALUATION.md) | Six technologies compared, recommendation |
| [FRONTEND_BENCHMARKS.md](FRONTEND_BENCHMARKS.md) | All measurements |
| [FRONTEND_ARCHITECTURE.md](FRONTEND_ARCHITECTURE.md) | How the prototypes are built, plan for sound |
| [FRONTEND_MIGRATION_PLAN.md](FRONTEND_MIGRATION_PLAN.md) | Steps, risks, way back |
| [STATE.md](STATE.md) | Where the work stands |

## Pictures

Made by `scripts/pictures.json` and `tools/quick.py --pictures`, with generated footage and real ProPainter results from an RX
9070 XT.

**Timeline zoomed in, with frame numbers** (Rust)
![Timeline zoomed to frames](images/rust-timeline-frames.png)

**Several tracks, large timeline** (Rust)
![Tracks](images/rust-tracks.png)

**What gets changed, at 600 %** (Rust, Qt Quick). Red is the paint, orange the expansion, yellow the feather.

| | |
|---|---|
| ![Rust](images/rust-precision.png) | ![Qt Quick](images/quick-precision.png) |

**Before and after** (Rust, Qt Quick)

| | |
|---|---|
| ![Rust](images/rust-split.png) | ![Qt Quick](images/quick-split.png) |

**While the AI works** (Rust, Qt Quick)

| | |
|---|---|
| ![Rust](images/rust-processing.png) | ![Qt Quick](images/quick-processing.png) |

**Small and large screens** (Rust: 1280 × 720 and 2560 × 1440)

| | |
|---|---|
| ![1280 × 720](images/rust-720p.png) | ![2560 × 1440](images/rust-1440p.png) |

**The present window at 600 %.** An expansion of 8 px and a feather of 6 px are set, but nothing shows them.
![Present window](images/existing-expansion-hidden.png)

**The Slint trial**
![Slint](images/slint-trial.png)

## Sizes and scales, as tested

Both windows at 1280 × 720, 1366 × 768, 1600 × 900, 1920 × 1080, 2560 × 1440 and 3840 × 2160, with 100 to 200 % where at least
960 × 600 units remain. Nothing is cut off. At 1280 × 720 the picture has 32 % (Rust) and 35 % (Qt Quick) of the window, less than the 46 %
of today, because the timeline is much larger. It can be made smaller or closed with one key. In Rust, a brush of 40 px paints the same pixels at 150 % as at 100 %. All
controls have names for screen readers, read through Windows' UI Automation; in the Qt Quick prototype plain texts such as the
status line are still missing there. Not tested: real speech output, two screens with different
scales, Linux.
