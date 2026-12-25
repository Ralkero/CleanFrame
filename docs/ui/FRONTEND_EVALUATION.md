# Which technology for the new window?

> **Decided on 25 December 2026: Qt Quick**, as recommended here. Phase 1.4B built it in `src/cleanframe/quick`; see
> [README.md](README.md). The prototypes and the figures below are from phase 1.4A.

December 2026. Six ways were looked at. Two became working prototypes, a third (Slint) a small trial. Figures come from
[FRONTEND_BENCHMARKS.md](FRONTEND_BENCHMARKS.md) and were measured on one computer: Windows 11, Ryzen 9 5950X, RX 9070 XT.
Where something was read and not tried, it says so.

## Recommendation

**Build the new window with Qt Quick, in the Python program that exists. Do not move the window to Rust now.**

1. **What the new window gains comes from the design and from drawing on the graphics card, not from the language.** Both
   prototypes play 4K at 60 frames per second without a skipped frame, where today's window skips 21 of 291. Both show
   what a mask really changes. Both have the zoomable timeline.
2. **Rust is measurably faster, but mostly where nobody notices.** Stepping a frame takes 2 ms instead of 4, a brush
   movement 2 ms instead of 4. Jumping in a long video takes 41 ms against 38, because decoding decides that. The first
   picture appears after 1.2 s in both.
3. **Qt Quick can be introduced piece by piece.** Export, storage, AI components and "About" from today's app opened over
   the Qt Quick prototype without a changed line, while its video went on playing
   ([`tools/together.py`](../../experiments/frontend/tools/together.py)). In Rust these windows, 1,763 lines with setup and
   updates, have to be written again, plus sound and recovery.
4. **Rust adds a second language, a second copy of the mask and blending rules, a helper program and a library that
   changes its interface every 6 to 10 weeks.** For a project of this size that is a lasting price.

What speaks against this recommendation: the Rust prototype is the more complete one today (queue, history, lasso,
protected regions, command search), it opens its window half a second sooner, its rhythm is the steadiest, and Qt Quick
with Python has a trap that Rust does not have (next section but one). If a separate, very light program matters more
than the shorter way, Rust with egui is a sound choice too: nothing in the tests spoke against its feasibility.

**Where Rust may still come in:** as a small module inside Python for single hot spots. The best candidate is blending
finished 4K areas (a step takes 51 ms in Qt Quick, 20 ms in Rust). The Rust code for it exists and is equal to the last
bit. This keeps one window and one program.

## Three questions kept apart

| | Answer |
|---|---|
| Does the **language** Rust help? | Yes for work on every pixel of the window's side: a 4K video with finished areas needs 122 % of a processor thread instead of 291 %. No for AI, which is PyTorch in any case. No for jumps and opening, where FFmpeg does the work in both |
| Does the **framework** help? | egui and Qt Quick both reach the goal. Qt brings text input, screen readers, file dropping under Wayland and high-DPI handling that are older and more complete. egui gives full control over every pixel and simple testing |
| Does the **design** help? | Most of all. Visible expansion and feather, thumbnails, tracks, one place for settings: none of this depends on the technology. Seven findings of the [audit](UI_UX_AUDIT.md) can even be fixed in today's window |

## The trap in Qt Quick with Python

Qt Quick usually draws on a thread of its own. If Python calls a window function that waits for this thread, and the
thread runs Python code (it does, to upload video), both wait for ever. It happened twice here: with Qt's test functions
and when `quit()` was called from Python. Closing the window by hand was fine, 15 of 15 times.

The remedy is Qt's other mode, in which everything is drawn on one thread (`QSG_RENDER_LOOP=basic`). Measured, it costs
nothing: 4K at 60 frames per second without a skipped frame, equal jumps, slightly less processor load. **The real window
should use this mode**, and the prototype does.

## Two smaller weaknesses of Qt Quick, measured

- Zooming the timeline usually takes 6 ms, but single steps took 47 to 152 ms while thumbnails were being decoded,
  because Python runs one thing at a time. Decoding thumbnails in a separate process would solve it. Rust stays below 3 ms.
- Playback of finished areas in 4K uses 2.4 times the processor time of Rust (1.4 times with everything on one thread).

## All candidates

**R** Rust prototype, **Q** Qt Quick prototype, **S** Slint trial: tried here. Everything else was read in the sources at
the end.

| | Qt Quick (PySide6) | egui / eframe | Slint | iced | Tauri | Widgets, modernised |
|---|---|---|---|---|---|---|
| Version looked at | 6.12.1 | 0.38.1 | 1.19.1 | 0.14.0 | 2.13.1 | 6.12.1 |
| Appearance and freedom | full (Q) | full, everything drawn by oneself (R) | full, own design language (S) | full | full, CSS | limited, style sheets |
| Video on the graphics card | yes, `QQuickRhiItem` (Q) | yes, wgpu callback (R) | yes, wgpu textures, interface marked unstable (S) | yes, shader widget | difficult: a 4K picture must cross into the browser part | only with a separate GPU widget |
| 4K at 60 fps | 60.0, none skipped (Q) | 60.0, none skipped (R) | 294 frames in 5 s, none late (S) | not tried | not tried, doubtful | 55.5, 21 skipped (today's window) |
| Frame to the graphics card, 4K | 0.06 ms for the call | 1.3 ms until it has arrived (R) | as egui, same code | as egui | 12 to 33 MB per frame through the browser | none, the processor draws |
| Timeline as an own control | yes (Q) | yes (R) | yes, simple one tried (S) | yes, canvas | yes, canvas in the browser | yes, drawn by the processor |
| Mask tools, brush | yes, 4 to 6 ms (Q) | yes, 2 ms (R) | open: free drawing is an open wish (#432), own shader works | shader | canvas or WebGL | yes, 3 ms |
| High DPI | per monitor (Q: 100, 150, 200 %) | yes (R: 100 to 200 %) | yes | yes | yes | yes |
| Several windows and monitors | yes | yes | yes | yes | yes | yes |
| Keyboard, menus, tooltips | complete | complete, menus by oneself (R) | complete, menus included | basic | browser | complete |
| Dropping files | yes, also Wayland | Windows and X11; Wayland open (#1563) | not in the released version | Windows and X11 | yes | yes, also Wayland |
| Screen readers | UI Automation, AT-SPI | AccessKit | AccessKit | none yet (#1849) | the browser's | best |
| Windows and Linux | yes | yes | yes | yes | yes; WebKitGTK lacks WebGPU | yes |
| AMD | D3D11 (Q) | Vulkan (R) | wgpu (S) | wgpu | browser | processor only |
| NVIDIA needed | no | no | no | no | no | no |
| Works with the AI code | same program (Q) | through pipes and shared memory (R) | as egui | as egui | as egui | same program |
| Program size | up to 52 MB of Qt libraries more | 19.5 MB, plus 163 MB FFmpeg libraries if not shared | 19.2 MB, plus FFmpeg | about 18 MB (others' installers) | below 1 MB on Windows, 70 MB and more on Linux | nothing more |
| Window visible | 1.06 s (Q) | 0.55 s (R) | not comparable | – | – | 1.21 s |
| Memory playing 1080p | 385 MB (Q) | 706 MB with helper (R) | – | – | – | 248 MB |
| Lines for what was built here | 1,830 | 9,092, much more complete | 360, a trial | – | – | – |
| Finding faults | QML messages, Python; hangs are hard to read | compiler finds most; script driver and pictures simple | compiler, live preview | compiler | browser tools | Python |
| Age and stability | very mature, stable interface; QRhi may change | mature, but changes with every release | stable since 1.0 | calls itself experimental; no release for a year | mature, version 3 in preparation | very mature |
| Licence | LGPL 3 for the parts used | MIT / Apache | GPL 3, or free with a visible notice, or paid | MIT | MIT / Apache | LGPL 3 |
| Cost for CleanFrame | none | none | none with a notice | none | none | none |

### Why the others were not chosen

- **Slint** carries the same video pipeline: the trial reused the Rust prototype's decoder and shader, showed 4K at 60
  frames per second and a scrolling, zooming timeline in 360 lines, and its markup is the most pleasant to read. Against
  it: dropping files onto the window is missing, the way to share the graphics card is explicitly unstable, freely
  drawn shapes are limited, and it has the same second-language price as egui. **Among the Rust frameworks it is the one
  to watch.**
- **iced** has had no release for a year and no support for screen readers.
- **Tauri** would put a browser between the decoder and the screen. That is the wrong tool for exact pixels at 60 frames
  per second, and Linux and Windows would behave differently.
- **Widgets, modernised** would be the smallest step, but the picture is drawn by the processor: 10 of its 32 threads are busy
  during 4K at 60 frames per second. Fixing that means putting a GPU control inside, which is half of the way to Qt Quick.

## What is not known

- Everything was measured on one computer with one graphics card, on a screen that nobody sees, with the wait for the
  screen's refresh switched off. Intel and NVIDIA cards, a second monitor with another scale, and Linux were **not** tested.
- A start with a cold disk cache was not measured. The first start of the day will be slower in all three.
- Screen readers were not tried with real speech output. Names and roles were checked in the audit only for today's window.
- The Qt Quick prototype does less. Some of its lead in simplicity will shrink as it grows.

## Sources

[Qt licensing](https://doc.qt.io/qt-6/licensing.html) · [Qt high DPI](https://doc.qt.io/qt-6/highdpi.html) ·
[QQuickRhiItem](https://doc.qt.io/qtforpython-6/PySide6/QtQuick/QQuickRhiItem.html) ·
[PySide6](https://pypi.org/project/PySide6/) · [egui](https://github.com/emilk/egui) ·
[egui drop under Wayland](https://github.com/emilk/egui/issues/1563) ·
[egui paint callbacks](https://docs.rs/egui-wgpu/0.38.1/egui_wgpu/trait.CallbackTrait.html) ·
[Slint and wgpu](https://docs.rs/slint/1.19.1/slint/wgpu_30/) ·
[Slint free licence](https://github.com/slint-ui/slint/blob/master/LICENSES/LicenseRef-Slint-Royalty-free-2.0.md) ·
[Slint drawing](https://github.com/slint-ui/slint/issues/432) · [Slint file drop](https://github.com/slint-ui/slint/pull/12294) ·
[iced](https://github.com/iced-rs/iced) · [iced accessibility](https://github.com/iced-rs/iced/pull/1849) ·
[Tauri transfer](https://github.com/orgs/tauri-apps/discussions/11915) ·
[Tauri shared buffer](https://github.com/tauri-apps/wry/issues/1110) ·
[AppImage size](https://v2.tauri.app/distribute/appimage/) ·
[WebGPU in WebKitGTK](https://bugs.webkit.org/show_bug.cgi?id=335316) · [AccessKit](https://github.com/AccessKit/accesskit)
