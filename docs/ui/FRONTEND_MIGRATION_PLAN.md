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

| Step | Content | Done when | Size |
|---|---|---|---|
| **B. Improve the present window** | Findings A1, A2, A3, A7, A13, A18, A19 of the [audit](UI_UX_AUDIT.md) | released as 0.3.x | small |
| **C. Firm ground** | Version number in the worker's protocol. Results service moves to `src/cleanframe`, with tests. Project format 3 with markers and loop, readable by 0.3 as far as it knows the content. Workspace layout of the Rust project, continuous integration for Windows and Linux | both windows pass one shared set of test projects | medium |
| **D. Daily work** | Everything that the prototype lacks (list below). Recovery from a lost graphics device. Sound | the user edits real projects in it for two weeks | large |
| **E. Packaging** | One installer with both windows, "CleanFrame" and "CleanFrame (classic)". Start menu, file type, updates, Linux package | update from 0.3 and back tested on clean Windows and CachyOS | medium |
| **F. Switch** | The new window is the usual one, the old one stays | one release without a serious fault | small |
| **G. Clean up** | The Widgets window is removed | | small |

## What the Rust prototype still lacks

- Recovery copy of unsaved work
- Quick check of a single frame
- "Update all previews" and the commands for clearing results
- Windows for setup, AI components, storage, updates and "About"
- Choice of format, quality and subtitles for export (it exports with the usual ones)
- Import and export of paint as a picture
- Device and memory limit
- Sound
- Recovery when the graphics driver restarts

## Compatibility, as tested

| | Result |
|---|---|
| Project saved by CleanFrame 0.3 opens in both prototypes, with paint, areas, settings and previews | COMPAT1 |
| Project saved by the prototypes opens in CleanFrame 0.3 | COMPAT2 |
| Results made by one are found by the others | COMPAT3 |
| Masks and blending are the same | equal to the last bit in 84 combinations |

## Risks

| Risk | How likely | What is done about it |
|---|---|---|
| egui changes its interface with every release (every 6 to 10 weeks) | certain | pin versions, update twice a year, keep own controls in one file (`theme.rs`) |
| Two implementations of masks and blending drift apart | medium | the comparison test runs with every change |
| Graphics drivers behave differently | medium | wgpu can use DirectX 12 and Vulkan on Windows; offer the choice; test Intel, NVIDIA and AMD |
| Dropping files does not work under Wayland | certain today | "Open" always works; winit is working on it |
| Input of Chinese, Japanese and Korean in names | possible | test before step D; only names of areas and markers need it |
| The step "Daily work" takes longer than expected | likely | step B already helps the present window, so nothing waits for it |
| One person has to know Python and Rust | certain | the border is a documented protocol, and each side can be tested alone |

## Going back

Each step can be undone by itself: B is ordinary fixes, C only adds, D and E leave the old window in place. After F, the
classic window starts from the Start menu with the same files. The one thing it does not keep is markers and loop
ranges if a project of format 3 is saved with version 0.3; step C therefore lets 0.3.x carry unknown entries along.
