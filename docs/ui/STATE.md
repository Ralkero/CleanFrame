# State of phase 1.4B

@@INTRO@@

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

@@TESTS@@

### Not tested

- A person at a real screen, two screens with different scaling, dropping a file from the Explorer, touch and pens.
- Speech output. Names, roles and states of the controls were read as a screen reader gets them.
- Graphics cards other than an RX 9070 XT, and Windows' software renderer.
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
