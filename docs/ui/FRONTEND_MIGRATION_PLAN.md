# Migration

How CleanFrame gets from the classic window to the new one without a day on which it does not work. **Steps B1 to B5 are done, and so is the
Windows part of D without its installer.** The switch (E) is for the user to decide.

## Rules

1. The classic window stays in the repository and in the installer until the new one is the usual one, and for at least one release
   after that.
2. Both use the same project files and the same results folder. Going back is starting the other window.
3. The AI worker, its protocol and the installer's update path change only by addition.
4. Every step ends in something that can be released.

## Steps

| Step | Content | State |
|---|---|---|
| **B1. Improve the classic window** | Findings A1, A2, A3, A7, A13, A18, A19 of the [audit](UI_UX_AUDIT.md) | done |
| **B2. New window beside the old one** | `src/cleanframe/quick`, one thread, `cleanframe --new`, the classic dialogs opened from it | done; a 4K project from opening to export is `tools/acceptance.py` |
| **B3. What the Rust prototype showed** | Lasso, protection, queue and history, markers, loop, comparisons, search, recent files, workspaces, project format 3, recovery copy | done, except scene cuts and overview strip |
| **B4. Speed where measured** | Timeline in one item, thumbnails that wait for playback, six helpers for blending | done; [measured](FRONTEND_BENCHMARKS.md) |
| **B5. Honest progress** | One percentage for the whole job, time left from the latest stretch | done |
| **C. Sound** | See [FRONTEND_ARCHITECTURE.md](FRONTEND_ARCHITECTURE.md#playback-and-sound) | open |
| **D. Packaging** | Both windows in one program. `CleanFrame UI Preview` as a folder and a zip | done for Windows; installer with the new window not made or tested, Linux open |
| **E. Switch** | The new window becomes the usual one, the classic one stays for a release | **the user's decision** |
| **F. Clean up** | Classic window removed, its dialogs restyled one by one | after E |

## The switch itself

It is one line: the usual value in `_choice` in `src/cleanframe/ui/app.py`. Before that, in this order:

1. A person uses the new window for real work, on a real screen. No test here has replaced that.
2. The list in [KNOWN_ISSUES.md](../../KNOWN_ISSUES.md) is looked through again.
3. The installer is built with it, and the update from 0.3 and the way back are tested.

Whoever has chosen a window keeps it.

## Compatibility, as tested

| | Result |
|---|---|
| Project of 0.3 opened in the new window | Paint, areas, settings, previews and finished results are there |
| Project of the new window opened in the classic one of this version | Everything is kept, also after saving there. Markers and loop ranges are not shown, and a line says so. Protection is respected and drawn |
| The same in CleanFrame 0.3 | Works while the project has no protection, marker or loop range. Otherwise 0.3 refuses it as too new; the copy "(for CleanFrame 0.3)", made beside it at the first saving, still opens, without the later changes |
| Results made in one window | found by the other, nothing is made again |

## Risks that remain

| Risk | What is done about it |
|---|---|
| QRhi, which draws the video, may change between Qt versions | version is pinned; all of it is in `quick/video.py` |
| Graphics drivers behave differently | Direct3D 11 on one AMD card and Windows' software renderer were tested, others not. If the window cannot start, the classic one opens |
| Two windows have to be cared for | shared rules are in `desk/`; the classic one gets only fixes |
