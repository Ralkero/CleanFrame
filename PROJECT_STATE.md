# Project state

For whoever picks this up next, person or AI. Read this, then ARCHITECTURE.md and KNOWN_ISSUES.md.

**As of 27 December 2026: Phases 0, 1, 1.2, 1.3 and 1.4 (A, B, C, D and D.1) are done. The new window is the one that opens.** 0.1.0 is on `main` and published at
<https://github.com/Ralkero/CleanFrame>. Phase 1.2 (finished areas stay finished) and 1.3 (Windows app, installer, setup,
releases) are on the branch `phase-1.3`, pushed but not merged. `0.3.0-beta.1` is ready to be tagged; nobody has tagged or
published it. RELEASING.md has the steps.

Phase 1.4 is on `phase-1.4-ui` (audit and two prototypes), `phase-1.4b` (the new window, 0.4.0-preview.1) and `phase-1.4c` (sound, export of
a part, lasting queue, many videos, 0.4.0-preview.2), which contains all branches before it. Pushed, not merged, not released. Start with
[docs/ui/README.md](docs/ui/README.md) and [docs/ui/STATE.md](docs/ui/STATE.md); what was tested and how is in
[docs/ui/TEST_RESULTS_1.4C.md](docs/ui/TEST_RESULTS_1.4C.md).

Phase 1.4D is on `phase-1.4d` (0.4.0-preview.3), which continues `phase-1.4c`. It adds no feature. An outside audit of commit
`e62e76e` named seven defects (CF-01 to CF-07): scene detection that wrapped around in 8-bit arithmetic, exports that could
lose frames without a word, engines that were given other frames than asked for, two windows taking over the same abandoned
jobs, a queue that could not be saved and said nothing, test isolation that links could walk around, and a moment in which an
export could replace a file. All seven were reproduced, corrected and are held by tests that fail on the audited code. Every
job now has a report. Pushed, not merged, not released. Read
[docs/audits/PHASE_1_4D_INTEGRITY_AUDIT.md](docs/audits/PHASE_1_4D_INTEGRITY_AUDIT.md) (each finding),
[docs/audits/PHASE_1_4D_BEHAVIOR_CHANGES.md](docs/audits/PHASE_1_4D_BEHAVIOR_CHANGES.md) (everything that behaves differently) and
[docs/audits/PHASE_1_4D_VERIFICATION.md](docs/audits/PHASE_1_4D_VERIFICATION.md) (what was run, on what, and what was not).

Phase 1.4D.1 is on `phase-1.4d.1` (0.4.0-preview.4), which continues `phase-1.4d`. It adds no feature either. The second
audit, of commit `427ebd2`, named seven more defects (CF-08 to CF-14). Most had one thing in common: the way that 1.4D had
corrected kept its promise and a way beside it did not. A queue was called saved while a job's copy of the project was
only in a temporary folder; a quick check made with a stand-in frame was used under strict input; an export could write
over a file that appeared at the last moment, and threw a finished video away when naming it failed; asking twice for a job
was decided by too little; a report said more than the export had found; pictures with the same time or out of order left
no trace; and a comparison with a baseline that compared nothing ended as a success. All seven were reproduced and
corrected, each with every other way to the same promise looked for, listed and tested. Pushed, not merged, not released.
Read [docs/audits/PHASE_1_4D_1_CORRECTIVE_AUDIT.md](docs/audits/PHASE_1_4D_1_CORRECTIVE_AUDIT.md) (each finding),
[docs/audits/PHASE_1_4D_1_PATH_COVERAGE.md](docs/audits/PHASE_1_4D_1_PATH_COVERAGE.md) (every way to each promise and its test),
[docs/audits/PHASE_1_4D_1_BEHAVIOR_CHANGES.md](docs/audits/PHASE_1_4D_1_BEHAVIOR_CHANGES.md) and
[docs/audits/PHASE_1_4D_1_VERIFICATION.md](docs/audits/PHASE_1_4D_1_VERIFICATION.md).
Another audit by somebody else is announced; nothing should be released before it. After it, the next phase may look at
working at full resolution and at graphics memory; none of that was begun here.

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
| Sound in step with the pictures, on this computer's real output | `tools/check_sync.py` records what Windows plays; `test_sound.py`, `test_wasapi.py` |
| Export of a part, exact to the frame and the sample | `test_range_export.py`, `test_range_window.py`, `packaging/acceptance.py` |
| Queue after closing, crashes and damaged files; many videos; long jobs | `test_queue.py`, `test_batch.py`, `test_long_work.py` |
| The finished app from the first film to the classic window and back, with real AI at 4K, 34 steps | `packaging/acceptance.py` |
| Tests and tools cannot change a person's data | `test_isolation.py`, `test_isolation_links.py`, and a list of all files before and after |
| Scene cuts found by arithmetic that cannot wrap around | `test_scene_math.py`, against a separate calculation in plain integers |
| An export has every frame or says exactly which are missing; nothing is saved in between | `test_export_integrity.py`, `test_export_publish.py` with real processes |
| Engines get the frames they ask for, or the stand-in is written down | `test_input_integrity.py` |
| Two programs never take over the same abandoned job; a queue that cannot be saved says so | `test_queue_recovery.py` with real processes at a barrier, `test_queue_persistence.py` |
| Every job has a report that says what was checked and what was not | `test_report.py` |
| The seven audit findings stay corrected | `test_audit_findings.py` runs `tools/audit_repro.py`; on GitHub the new tests are also run against the audited code and must fail there |
| A change in what CleanFrame paints is noticed | `test_visual_regression.py`, `tools/visual_regression.py`, [docs/VISUAL_REGRESSION.md](docs/VISUAL_REGRESSION.md) |
| The tests on Linux | GitHub workflow `linux.yml`, Ubuntu, without a graphics card |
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
- Two windows, one set of rules: what both do alike is in `desk/`. The new one opens. The classic one stays complete for at least one release,
  and only gets repairs.
- While there is sound, the sound output is the clock, and pictures follow it. Windows is asked when a sample is heard; nothing is assumed.
- The queue is kept in small files of its own, with a copy of the project for each job. After a restart nothing starts by itself.
- Whatever runs CleanFrame for testing uses `tools/isolated.py` and `CLEANFRAME_HOME`. The real data folder is never written.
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

## Next: a public beta

0. The third audit, of phase 1.4D.1, by somebody who did not write it. `tools/audit_repro.py` (CF-01 to CF-14, against any two sources) and the audit documents are made for that.
1. A person uses the preview for real work, with real speakers. The findings decide what is fixed before anything else.
2. Merge, tag and publish, if the user wants to. RELEASING.md has the steps.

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
