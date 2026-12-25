# Migration

How to get from the present window to the new one without a day on which CleanFrame does not work. Applies to the
recommendation in [FRONTEND_EVALUATION.md](FRONTEND_EVALUATION.md). Nothing here has been started.

## Rules

1. The Python window stays in the repository and in the installer until the new one can do everything on the list below,
   and for one release after that.
2. Both use the same project files and the same results folder. Going back is starting the other program.
3. The AI worker, its protocol and the installer's update path change only by addition.
4. Every step ends in something that can be released.

## Steps

The recommended way, with Qt Quick inside the present program:

| Step | Content | Done when | Size |
|---|---|---|---|
| **B1. Improve the present window** | Findings A1, A2, A3, A7, A13, A18, A19 of the [audit](UI_UX_AUDIT.md) | released as 0.3.x | small |
| **B2. New window beside the old one** | The Qt Quick prototype moves to `src/cleanframe/quick`. Everything is drawn on one thread. Today's windows for export, storage, components, updates, setup and "About" are opened from it unchanged. Started with `cleanframe --new` | a real project goes from opening to export in it | medium |
| **B3. What the Rust prototype showed** | Lasso, protected regions, queue and history, markers, loop, five compare views, command search, recent files, workspaces. Project format 3 for markers and loop. Recovery copy | everything on the two lists below is there | large |
| **B4. Speed where measured** | Thumbnails made in a process of their own. If finished 4K areas are still too slow: the blending of the Rust prototype as a Python module | timeline zoom always below 16 ms | small |
| **B5. Honest progress** | The worker reports one percentage for the whole job, with loading and scene search as small parts of it | the bar never goes back | small |
| **C. Sound** | See [FRONTEND_ARCHITECTURE.md](FRONTEND_ARCHITECTURE.md#playback-and-sound) | stays in step for ten minutes | medium |
| **D. Packaging** | Installer and update test with both windows, "CleanFrame" and "CleanFrame (classic)". Linux package on CachyOS | update from 0.3 and back tested | medium |
| **E. Switch** | The new window is the usual one, the old one stays for one release | one release without a serious fault | small |
| **F. Clean up** | Old window removed, its dialogs restyled one by one | | small |

If you decide for Rust instead, B1 stays the same. Then come: version numbers and tests for the results service, all of
the missing parts below, the six dialogs again, sound, recovery from a lost graphics device, one installer with both, the
switch. **My estimate is about twice the work of the Qt Quick way**, mostly for the dialogs and because every rule about masks and
results has to be right in two languages.

## What the prototypes still lack

| | Rust | Qt Quick |
|---|---|---|
| Recovery copy of unsaved work | missing | missing |
| Check of a single frame, update all previews, clearing results | missing | missing |
| Setup, AI components, storage, updates, "About" | missing | today's windows can be used; not connected yet |
| Format, quality and subtitles for export | missing | today's window can be used; not connected yet |
| Paint as a picture, device and memory limit | missing | missing |
| Sound | missing | missing |
| Lasso, protected regions, straight lines | there | missing |
| Queue, history, details of a running job | there | missing |
| Markers, loop, cutting and moving ranges | there | moving only |
| Side by side and horizontal split | there | missing |
| Command search, own keys list, workspaces, recent files, named undo | there | missing |
| Exact brush | there | needs the fix of A2 |

## Compatibility, as tested

| | Result |
|---|---|
| Project saved by CleanFrame 0.3 opens in both prototypes, with paint, areas, settings and previews | Yes. Tested with three areas, a range, a lock, an area switched off, settings of its own and a preview |
| Project saved by the prototypes opens in CleanFrame 0.3 | Yes. Paint, areas, settings, previews and identity are exactly the same after saving in either prototype |
| Results made by one are found by the others | Yes. Made by today's worker, shown by both prototypes, and by today's window after saving in a prototype |
| Masks and blending are the same | equal to the last bit in 84 combinations |

## Risks

| Risk | How likely | What is done about it |
|---|---|---|
| Python and Qt's drawing thread wait for each other | certain with two threads | draw on one thread, measured as equally fast; closing and resizing are part of the tests |
| Python's lock causes short pauses | seen, up to 152 ms | thumbnails in a process of their own; measure again after each step |
| QRhi, which draws the video, may change between Qt versions | low to medium | pin the version, all of it is in one file of about 200 lines |
| Graphics drivers behave differently | medium | Qt can use Direct3D 11 and 12, Vulkan and OpenGL; test Intel, NVIDIA and AMD |
| Two windows have to be cared for at the same time | certain for a while | the old one gets only fixes after B1 |
| "What the Rust prototype showed" takes longer than expected | likely | B1 already helps the present window, so nothing waits for it |

Risks of the Rust way: egui changes its interface with every release (every 6 to 10 weeks); two implementations of masks
and blending can drift apart (the comparison test guards this); dropping files does not work under Wayland yet; input of
Chinese, Japanese and Korean is untested.

## Going back

Each step can be undone by itself: B1 is ordinary fixes, B2 to D leave the old window in place, and after E the classic window
starts from the Start menu with the same files. The one thing it does not keep is markers and loop ranges, if a project
of format 3 is saved with version 0.3. B1 should therefore let 0.3.x carry unknown entries along.
