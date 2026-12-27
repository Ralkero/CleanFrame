# State of phase 1.4C

26 December 2026, branch `phase-1.4c`, version 0.4.0-preview.2. It continues `phase-1.4b`, where the new window was made. Nothing is merged or
released.

| Milestone | State |
|---|---|
| Tests and tools cannot reach a person's data | done, [DEVELOPMENT.md](../../DEVELOPMENT.md#isolation) |
| Sound in step with the pictures, controls, waveform | done, [AUDIO.md](AUDIO.md) |
| Export of a part | done, [EXPORT_RANGE.md](EXPORT_RANGE.md) |
| Queue that survives closing and crashes, many videos, long jobs | done, [QUEUE.md](QUEUE.md) |
| Timeline: overview, scene cuts, menus | done, [TIMELINE_DESIGN.md](TIMELINE_DESIGN.md) |
| The new window opens first, the classic one stays | done, [FRONTEND_MIGRATION_PLAN.md](FRONTEND_MIGRATION_PLAN.md) |
| Installer, portable version | done, in `dist/CleanFrame-0.4.0-preview.2`, not published |

What was tested, how, and what was not: [TEST_RESULTS_1.4C.md](TEST_RESULTS_1.4C.md). Speed against 1.4B:
[FRONTEND_BENCHMARKS.md](FRONTEND_BENCHMARKS.md#phase-14c-against-14b).

## Findings of phase 1.4A

All 21 are solved in the new window. The last two were sound and exporting a range: see the table in [UI_UX_AUDIT.md](UI_UX_AUDIT.md).

## Where to continue

1. A person uses it for real work, with speakers and with wireless headphones, and writes down what gets in the way.
2. CachyOS. The sound output there goes through Qt and has never run.
3. Phase 2, finding text by itself.

## For whoever works on this next

- Rules that both windows share belong in `src/cleanframe/desk`, never in one of the windows. The classic window only gets repairs.
- A new action goes into `quick/commands.py`. It then has a key, a tooltip, a place in the search and a reason when it is not possible.
- The sound output is the clock while there is sound. Never move the sound to fit the pictures. [AUDIO.md](AUDIO.md) says why.
- Everything that runs CleanFrame outside of `pytest` starts with `tools/isolated.py`.
- After a change to a shader run `tools/shaders.py`, and `tools/check_pixels.py`. After a change to playback or sound run `tools/check_sync.py`.
- `tools/hidden_desktop.py` for everything that opens windows. See [DEVELOPMENT.md](../../DEVELOPMENT.md).
