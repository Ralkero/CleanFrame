# State of phase 1.4B

25 December 2026, branch `phase-1.4b`, version 0.4.0-preview.1. It started from `phase-1.4-ui`, which holds the audit and the prototypes of
phase 1.4A. Nothing is merged or released, and the classic window is still the usual one.

| Milestone | State |
|---|---|
| Shared corrections: exact brush, masks as they are used, protection, playback | done, in both windows |
| New window: picture, areas, masks, preview, export, projects | done |
| Timeline: film, zoom to frames, tracks, markers, loop | done |
| Queue, comparison, recent files, search, workspaces | done |
| Finished 4K areas without skipped frames | done |
| Windows preview build | done, as a folder and a zip |
| Which window is the usual one | **open, the user's decision** |

## What was tested, and how

All of it was done by programs, on a desktop that nobody sees: real windows, real mouse and key messages, real drawing on the graphics card, real
AI. **No person has used the new window on a physical screen yet.**

| | Result |
|---|---|
| All automatic tests, `tools/test.py` | 352 passed, none skipped |
| Whole project at 4K, 27 steps, ProPainter, STTN and LaMa on the RX 9070 XT, `tools/acceptance.py` | all passed, in a complete run from an empty data folder |
| Every pixel of the drawn window, on the graphics card and with Windows' software renderer | as calculated; the old fault, put back on purpose, is noticed |
| 1280 × 720 to 3840 × 2160 at 100, 125, 150, 175, 200 and 250 % | nothing overlaps or is out of reach; a brush of one pixel paints that pixel. Windows below 840 × 430 units were left out |
| By keyboard only | every control can be reached in both directions, has a name and shows the focus |
| Contrast | 4.5 : 1 or more for all text |
| Packaged preview | content check and 15 tests, among them the zip, a read-only folder and working without a network; the self-test ran all three models on the RX 9070 XT |
| GitHub, without a graphics card | passed: tests of the source code, building and testing the app, and using it in a Windows without Python or anything else |

### Faults that were found on the way

They are fixed, and each has a test now:

- No key worked while the queue was open.
- Paint on a finished area was not visible until the mouse button was released.
- After switching to "Original", the masks came back only with the next frame.
- Masks of areas that are not active at a frame were drawn on it.
- The time left could say nine hours at the start of a five-minute job.
- Which sections of the inspector are folded was not remembered. Found in the first real use.
- A worker that ended while it prepared the graphics card was not replaced, and a forced stop took the next job with it.
- An old picture stayed on screen after a result changed (in the prototype).

### Not tested

- A person at a real screen, two screens with different scaling, dropping a file from the Explorer, touch and pens.
- Speech output. Names, roles and states of the controls were read as a screen reader gets them.
- Graphics cards other than an RX 9070 XT. With Windows' software renderer, only the drawing was checked, not the speed.
- Linux. The new window has no parts that only work on Windows, but it has never been started there.
- A graphics driver that restarts while the window is open.
- Cold starts, with nothing in Windows' file cache.

## Findings of phase 1.4A

All seven for the classic window are solved, and 19 of 21 in the new one: see the table in [UI_UX_AUDIT.md](UI_UX_AUDIT.md). Open are sound
and exporting a range. The fault with old pictures on screen, found in the prototype, is tested by comparing every pixel.

## Where to continue

1. Use the new window for real work, and write down what gets in the way.
2. Decide about the switch: [FRONTEND_MIGRATION_PLAN.md](FRONTEND_MIGRATION_PLAN.md).
3. Sound, then the installer with both windows, then CachyOS.

## For whoever works on this next

- Rules that both windows share belong in `src/cleanframe/desk`, never in one of the windows.
- A new action goes into `quick/commands.py`. It then has a key, a tooltip, a place in the search and a reason when it is not possible.
- After a change to a shader run `tools/shaders.py`, and `tools/check_pixels.py`.
- `tools/hidden_desktop.py` for everything that opens windows. See [DEVELOPMENT.md](../../DEVELOPMENT.md).
