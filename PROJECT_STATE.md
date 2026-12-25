# Project state

For whoever picks this up next, person or AI. Read this, then ARCHITECTURE.md and KNOWN_ISSUES.md.

**As of 25 December 2026: Phases 0, 1, 1.2, 1.3 and 1.4 are done, and one decision is open: should the new window become the
usual one?** 0.1.0 is on `main` and published at
<https://github.com/Ralkero/CleanFrame>. Phase 1.2 (finished areas stay finished) and 1.3 (Windows app, installer, setup,
releases) are on the branch `phase-1.3`, pushed but not merged. `0.3.0-beta.1` is ready to be tagged; nobody has tagged or
published it. RELEASING.md has the steps.

Phase 1.4 is on `phase-1.4-ui` (audit and two prototypes) and `phase-1.4b` (the new window, 0.4.0-preview.1), which contains all branches
before it. Pushed, not merged, not released. The classic window is still the usual one. Start with
[docs/ui/README.md](docs/ui/README.md); what was tested and how is in [docs/ui/STATE.md](docs/ui/STATE.md).

## Goal

A free, local desktop app that removes text, logos and objects from video, as simple as Cleanup.pictures but steady over
time. AMD GPUs come first: an RX 9070 XT, on Windows 11 and CachyOS. No cloud, no paid services, no CUDA assumptions.

## What works, and how that was checked

| | Checked by |
|---|---|
| Paint, preview, compare, undo, export, projects, masks as pictures | Tests that drive the real window and worker |
| Areas rendered, kept and reused separately; per-area settings, locks, undo | `test_incremental.py` counts engine calls; the same workflow at 4K with ProPainter |
| Results survive restarts, moved files and unsaved sessions; damage is found and repaired | `test_incremental.py`, `test_ui.py` |
| Storage: clearing with an estimate, shared results kept, moving the folder | `test_incremental.py`, `test_ui.py` |
| LaMa, STTN, ProPainter on the GPU | `tests/test_gpu.py`, and the benchmarks |
| ProPainter steadier than frame-by-frame filling | Two real clips and one generated clip, see BENCHMARKS.md |
| Timing, audio, subtitles, chapters, HDR10, rotation kept | `tests/test_media.py` |
| AMD H.264 and H.265 encoding, 8 and 10 bit | `test_gpu_encoders` |
| Resume, cancel, pause, worker crash, running out of GPU memory | `test_pipeline.py`, `test_worker.py`, `test_ui.py`, `test_gpu.py` |
| The new window: everything the classic one can do, and more | `test_quick.py`, `test_access.py`, `test_graphics.py`, `tools/acceptance.py` with real AI at 4K |
| Installer, portable version, update, removal, on paths with spaces and foreign letters | `packaging/test_app.py`, here and on GitHub |
| Setup with real downloads, stopped and continued; repair of damaged engines and models | By a program operating the packaged app, 24 December 2026 |
| Installing and using it without Python, Git or Visual C++ libraries | GitHub workflow, in a bare Windows container, AI on the processor |
| LaMa, STTN, ProPainter on the GPU in the packaged app; 4K with three areas; same speed and identical files as from source | RX 9070 XT, driver 26.11.2, 25 December 2026 |

Every test of 0.3 with its gaps: `docs/test-report-0.3.0-beta.1.md`.

**Not checked:** see the first part of KNOWN_ISSUES.md. Most important: other graphics cards, Windows 10, Linux, and a person
using the 0.3 and 0.4 windows on a real screen.

## Decisions to keep

- PyTorch for ROCm from AMD's own index, one code base for Windows and Linux. ONNX/DirectML lacks operators ProPainter needs.
- Inference in its own process; the window never imports PyTorch.
- Two windows, one set of rules: what both do alike is in `desk/`. The classic one stays for at least one release after a switch.
- The new window is Qt Quick inside the Python program, drawn on one thread. Rust was tried and was not enough better.
- What the screen shows as the mask comes from the function that makes the mask.
- Every area is reconstructed from the original on its own; never from another area's repair.
- Runs of frames lie on a fixed grid, so results never depend on where a preview starts.
- Finished results are never deleted automatically.
- Restricted models are downloaded by the user, never bundled. ProPainter is non-commercial.
- Samples outside the repaired area are never converted.
- Quality is measured on footage with an added caption, so the true picture is known.
- The Windows app never contains PyTorch, ROCm or models. It downloads pinned packages from their publishers.
- Nothing downloaded is executed while installing, and an engine counts as working only after a test on that computer.
- The app as a whole is under GPL-3.0 because of FFmpeg; the source code stays MIT.
- Releases are drafts until a person publishes them.
- GPU memory has a hard cap below what is physically free (`hardware.memory_budget`).

## Before a stable 0.3.0

Feedback from people with other computers, a signature (SignPath, see RELEASING.md), and an answer to the open questions in
THIRD_PARTY_LICENSES.md.

## Next: the new window

1. A person uses it for real work. The findings decide what is fixed before anything else.
2. The user decides about the switch: [docs/ui/FRONTEND_MIGRATION_PLAN.md](docs/ui/FRONTEND_MIGRATION_PLAN.md).
3. Sound during playback, the largest gap in both windows.

## Then: Phase 2, text detection

1. Run the tests on CachyOS and fix what breaks.
2. Add a detector interface next to `backends/`, starting with RapidOCR's detection model.
3. Group boxes over time into captions; show them as ordinary areas that can be switched off or edited.
4. Try ROSE as a high-quality engine without the non-commercial restriction.

## Places

- Models, results, logs, settings, recovery copies: `%USERPROFILE%\.cleanframe` or `~/.local/share/cleanframe`.
- `local/` in this folder is ignored by git: test clips, benchmark output, screenshots.
- `dist/`: built files. `build/`: environments, logs and test reports. Both are ignored by git.
- Commits use the repository's own git identity (`git config --local user.name`).
