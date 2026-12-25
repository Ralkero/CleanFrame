# State of phase 1.4A

25 December 2026, branch `phase-1.4-ui`, started from the state of 0.3.0-beta.1. Nothing is merged or released.

| Milestone | State |
|---|---|
| Audit of the present window | done: [UI_UX_AUDIT.md](UI_UX_AUDIT.md) |
| Research on tools and frameworks | done: [FRONTEND_EVALUATION.md](FRONTEND_EVALUATION.md) |
| Rust prototype with real AI | done |
| Qt Quick prototype with real AI | done, smaller |
| Slint trial | done: video, timeline and measurement only |
| Comparison of all three windows | done: [FRONTEND_BENCHMARKS.md](FRONTEND_BENCHMARKS.md) |
| Display sizes, scales, names for screen readers | done on one simulated screen |
| Migration plan | done: [FRONTEND_MIGRATION_PLAN.md](FRONTEND_MIGRATION_PLAN.md) |
| Decision which way to go | **open, the user's** |

## Where to continue

1. Decide between Qt Quick (recommended) and Rust.
2. Step B1 of the plan: seven small improvements of the present window. They are right in either case.
3. Then step B2, or the first Rust step.

## Not done, on purpose or because it was not possible here

- Linux, Intel and NVIDIA cards, two screens with different scales, real speech output: not tested.
- Cold starts: not measured.
- Sound: planned, not built. See [FRONTEND_ARCHITECTURE.md](FRONTEND_ARCHITECTURE.md#playback-and-sound).
- Neither prototype has a recovery copy of unsaved work. **Do not use them for work that would be missed.**
- The Rust window does not recover when the graphics driver restarts.

## For whoever works on this next

- `src/cleanframe` was not changed. Everything new is in `experiments/frontend` and `docs/ui`.
- All tests: `pwsh experiments/frontend/tools/check.ps1`, about three minutes. Test windows open on a desktop of their own.
- `experiments/frontend/tools/compat.py` and `together.py` check that projects and results travel between the programs, and that today's
  dialogs work with Qt Quick. `names.ps1` reads both windows as a screen reader does.
- Build products, test footage and measurements are in `build/p14`, which git ignores.
- Ending a Qt program with `os._exit` while its threads work can crash. The test tools therefore end themselves through
  Windows; the program itself ends normally.
