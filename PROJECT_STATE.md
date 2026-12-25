# Project state

For whoever picks this up next, person or AI. Read this, then ARCHITECTURE.md and KNOWN_ISSUES.md.

**As of 24 December 2026: Phases 0, 1 and 1.2 are done.** 0.1.0 is on `main` and published at
<https://github.com/Ralkero/CleanFrame>. 0.2.0 (Phase 1.2: finished areas stay finished) is on branch `phase-1.2`, not
merged, pushed or released yet.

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

**Not checked:** Linux, other GPUs, long videos, a disk that is really full, real captioned downloads, and the 0.2 window on a
real screen (it was tested drawn off screen).

## Decisions to keep

- PyTorch for ROCm from AMD's own index, one code base for Windows and Linux. ONNX/DirectML lacks operators ProPainter needs.
- Inference in its own process; the window never imports PyTorch.
- Every area is reconstructed from the original on its own; never from another area's repair.
- Runs of frames lie on a fixed grid, so results never depend on where a preview starts.
- Finished results are never deleted automatically.
- Restricted models are downloaded by the user, never bundled. ProPainter is non-commercial.
- Samples outside the repaired area are never converted.
- Quality is measured on footage with an added caption, so the true picture is known.
- GPU memory has a hard cap below what is physically free (`hardware.memory_budget`).

## Next: Phase 2, text detection

1. Run the tests on CachyOS and fix what breaks.
2. Add a detector interface next to `backends/`, starting with RapidOCR's detection model.
3. Group boxes over time into captions; show them as ordinary areas that can be switched off or edited.
4. Try ROSE as a high-quality engine without the non-commercial restriction.

## Places

- Models, results, logs, settings, recovery copies: `%USERPROFILE%\.cleanframe` or `~/.local/share/cleanframe`.
- `local/` in this folder is ignored by git: test clips, benchmark output, screenshots.
- Commits use the repository's own git identity (`git config --local user.name`).
