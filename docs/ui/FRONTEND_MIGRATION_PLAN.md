# Migration

How CleanFrame gets from the classic window to the new one without a day on which it does not work. **Everything up to E is done on the branch
`phase-1.4c`, for Windows.** It is not released.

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
| **B3. What the Rust prototype showed** | Lasso, protection, queue and history, markers, loop, comparisons, search, recent files, workspaces, project format 3, recovery copy | done; scene cuts and overview since 1.4C |
| **B4. Speed where measured** | Timeline in one item, thumbnails that wait for playback, six helpers for blending | done; [measured](FRONTEND_BENCHMARKS.md) |
| **B5. Honest progress** | One percentage for the whole job, time left from the latest stretch | done |
| **C. Sound** | See [AUDIO.md](AUDIO.md) | done on Windows; on Linux never tried |
| **D. Packaging** | Both windows in one program, as an installer and a zip | done for Windows, Linux open |
| **E. Switch** | The new window becomes the usual one, the classic one stays for a release | done in 0.4.0-preview.2, approved by the user |
| **F. Clean up** | Classic window removed, its dialogs restyled one by one | after E |

## The switch itself

It is in `_choice` in `src/cleanframe/ui/app.py`: the new window, unless the user chose the classic one, or `--legacy` is given. If the new one cannot
start, the classic one opens and says why. Whoever used the classic one before gets one message about the change, with the way back.

The classic window gets no new features. **Only in the new one:** sound and waveform, export of a part, the queue, many videos, timeline, markers and
loop, protection brush, comparison in more ways, search, workspaces, keys of one's own. What the classic one cannot show, it keeps when saving.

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
