# Phase 1.4D: what was run, on what, and what was not

27 December 2026. Branch `phase-1.4d`, against the audited commit `e62e76e32bb1a51dbcb6f962b4bfae6a407c31b1` of
`phase-1.4c`. Companion to [PHASE_1_4D_INTEGRITY_AUDIT.md](PHASE_1_4D_INTEGRITY_AUDIT.md) (each finding) and
[PHASE_1_4D_BEHAVIOR_CHANGES.md](PHASE_1_4D_BEHAVIOR_CHANGES.md) (everything that behaves differently).

The computer: Ryzen 9 5950X, 32 GB, AMD Radeon RX 9070 XT with 16 GB, Windows 11 (build 26300), PyTorch 2.15.0 with ROCm
10.2. "Linux" below is GitHub's Ubuntu machine, without a graphics card.

## Kinds of evidence

Every statement in the three documents rests on one of these, and they are not worth the same.

| Kind | What it is | Where it was used |
|---|---|---|
| **Native, graphics card** | The real engines (LaMa, STTN, ProPainter) on the RX 9070 XT | Visual regression, routine and extended; the acceptance walkthrough; `tests/test_gpu.py` and the `gpu` tests of `test_visual_regression.py`; packaged test `ai_engine`; speed of the engines |
| **Native, processor** | The real code with the OpenCV fill, real files, real processes | Almost every test of the findings; the reproductions; export, queue and isolation tests |
| **Real window, not on screen** | The real Qt Quick window, driven by events on a hidden Windows desktop, drawn by the graphics card | The walkthrough, `packaging/test_app.py`, `packaging/acceptance.py`, frame timing |
| **Software-rendered** | The window with `QT_QPA_PLATFORM=offscreen`: no graphics card draws it | The window tests of the test suite (`test_quick.py`, `test_report.py`, the window parts of `test_queue_persistence.py` and others), here and on Linux |
| **Stand-in** | A piece replaced on purpose, so that a rare event happens on demand | See the list below |
| **Not executed** | Nobody ran it | See the end |

### Where something stands in for the real thing

Named so that nobody takes these for more than they are.

| Test | What is not real | Why | What is real beside it |
|---|---|---|---|
| `test_queue_persistence.py`: full disk, drive gone, file that cannot be replaced, backup that cannot be written | `Path.open`, `Path.mkdir`, `shutil.copyfile` or `replace_file` raise the error the system would | A disk cannot be filled or unplugged on demand | The walkthrough, steps 20 and 21: a real obstacle (a file where the queue's folder belongs), no patch |
| `test_export_publish.py`, some cases | `os.link` or the rename are made to fail, to reach the fallback paths | File systems without hard links are not at hand | The same file with two real processes racing for one name; on Linux the real `renameat2` |
| `test_input_integrity.py`, `test_export_integrity.py`: frames that cannot be read | Mostly a really damaged HEVC file (bytes of one packet set to zero). Some cases use a reader that leaves out chosen frames, to place the gap exactly | A decoder decides for itself what it loses | The damaged file is used in the tests named `*damaged*`, in `tools/audit_repro.py cf02`/`cf03` and in the walkthrough, steps 12 to 16 |
| `test_visual_regression.py`: engines that return the picture unchanged, or work at half size | Deliberately wrong engines | To show that the measurement notices them | |
| `test_input_integrity.py`, memory events | An engine that raises "out of memory" on its first call | Running out of graphics memory on demand is not repeatable | A real memory event happened in the extended suite and in the walkthrough (4K, ProPainter), and was reported |
| Window tests: dialogs | The answer of a dialog is given by the test | A hidden window cannot be clicked by a person | The dialogs' own tests |

No AI model, no encoder and no decoder is replaced anywhere a result about pictures is claimed.

## The reproductions

`tools/audit_repro.py` shows each defect in a few seconds. It ends with 1 if the defect is there.

```powershell
# This version: every finding "not shown"
.venv\Scripts\python tools\audit_repro.py

# The audited version: every finding shown
git worktree add ..\cleanframe-audited e62e76e32bb1a51dbcb6f962b4bfae6a407c31b1
$env:CLEANFRAME_SOURCE = "..\cleanframe-audited\src"; .venv\Scripts\python tools\audit_repro.py; $env:CLEANFRAME_SOURCE = $null
```

| | Audited code | This version | Where it can be shown |
|---|---|---|---|
| CF-01 scene arithmetic | shown | not shown | everywhere |
| CF-02 export loses frames | shown | not shown | everywhere |
| CF-03 other frames than asked for | shown | not shown | everywhere |
| CF-04 two windows, one abandoned job | shown | not shown | everywhere; real processes |
| CF-05 queue that cannot be saved | shown | not shown | everywhere |
| CF-06 isolation and links | shown | not shown | Windows and Linux; the cases differ, see the audit document |
| CF-07 a file appearing during publication | **not shown on Windows** | not shown | Linux only: on Windows the old code's rename already refused. On Linux the audited code replaces the file (GitHub, job "Linux", step "The new tests fail with the audited version") |

The same as tests: `tests/test_audit_findings.py`. Kept output of the new tests run against the audited code is in
`build/p14d/evidence/*-on-audited-code.txt` on the development computer (not in Git):

| | New tests on the audited code, Windows |
|---|---|
| CF-01 | 27 failed, 10 passed |
| CF-02, CF-03 | cannot be loaded: what they test (`pipeline/integrity.py`) did not exist. Their reproductions show the defect instead |
| CF-04 | 8 failed, 5 passed, 4 skipped |
| CF-05 | 13 failed, 7 errors |
| CF-06 | 113 failed, 58 passed, 48 skipped (cases for the other system). The 22 isolation tests that existed before pass on both |
| CF-07 | 3 failed, 11 passed, 5 skipped. The replacing itself only shows on Linux |
| The seven reproductions as tests | 6 failed, 1 skipped (CF-07, Windows) |

GitHub repeats this on Linux at every push and fails the build if a test of a finding passes on the audited code.

## The test suite

```powershell
.venv\Scripts\python tools\test.py          # in parallel parts, about two and a half minutes
.venv\Scripts\ruff check src packaging tools tests
```

Result on the development computer, 27 December 2026, the last run before the last commit:

| | Number | |
|---|---:|---|
| Passed | 1002 | |
| Failed | 0 | |
| Errors | 0 | |
| Skipped | 54 | every one because the case belongs to the other operating system, listed below |
| Unavailable | 0 | every engine and model the tests ask for is installed here |
| Inconclusive | 0 | |
| Lint (`ruff`) | clean | |

Of the 1002, the tests marked `gpu` (`tests/test_gpu.py`, the AI engines' exact rules in `test_visual_regression.py`, one in
`test_graphics.py`) ran on the RX 9070 XT. The window tests ran software-rendered. Everything else is plain code on the
processor with real files and, for CF-04 and CF-07, real processes.

The skipped tests, by their own words:

| Tests | File | Reason | Run where |
|---:|---|---|---|
| 26 | `test_isolation_links.py` | This Windows account may not make symbolic links (that needs Developer Mode or an administrator). The junction cases, which are the Windows form of the same attack, run here | GitHub, Linux and Windows |
| 22 | `test_isolation_links.py` | Windows has no calls that take a path from an open folder (`dir_fd`) | GitHub, Linux |
| 5 | `test_export_publish.py` | Each is about the way one system takes a file name: `renameat2` and reserving on Linux, one step on Windows; one needs symbolic links | GitHub, Linux |
| 1 | `test_audit_findings.py` | CF-07 cannot be shown on Windows in any version | GitHub, Linux |

On Linux the mirror image is skipped (junctions, Windows calls, everything that needs a graphics card or a sound device),
each with its reason in the log of the workflow.

**A fault of the test runner, found and corrected at the end.** `tools/test.py` hides the graphics card from most of its
parallel parts, because AMD's libraries take ten seconds to start in each. It gave the card only to `tests/test_gpu.py`, so
the three AI tests of `test_visual_regression.py` skipped themselves with "no usable GPU": the earlier runs of this phase said
999 passed and 57 skipped. The runner now gives the card to every test marked `gpu`. Nothing had been claimed from those
three tests that the visual regression suites had not shown separately, but a test that is silently not run is exactly what
this phase is about.

No existing test was removed, skipped or weakened. Three existing test files were touched, each for a stated reason:
`tests/test_queue.py` (one line: a test that plays two programs in one process now lets go of the first one's lock, as the
system does when a process ends), `tests/test_isolation.py` (the made-up profile is where Linux keeps it too, and the test
program uses the same source as the run) and `packaging/test_app.py` (the sound test lets its two-second clip repeat, because
GitHub's machine reached the end before it could press Pause; found on the first run there).

## Visual regression

All of it is in [docs/VISUAL_REGRESSION.md](../VISUAL_REGRESSION.md). In short:

| Suite | Cases | Exact rules broken | Could not run | Spread between repeats |
|---|---:|---:|---:|---:|
| tests: 320 × 180, OpenCV, processor. Windows and Linux | 16 | 0 | 0 | 0 |
| routine: 480 × 270, four engines, RX 9070 XT | 64 | 0 | 0 | 0 |
| extended: 1080p (all scenes, all engines) and 4K (a selection), RX 9070 XT | 80 | 0 | 0 | 0 |

The exact rules are: every frame there and at its time, no sample outside the effective mask changed, no protected pixel
changed. One thing stood out and was followed up: a streak after the cut with ProPainter at 4K. It is not a leak across the
cut; the second shot reconstructed alone gives the same error frame for frame (`tools/cut_control.py`).

There is no visual comparison of this version with 1.4C, engine by engine, and none was needed for the claim made here:
no engine, model, parameter, mask rule or blending step was changed (see the behaviour document), and the speed measurements
below ran both versions on the same videos. What did change is which frames an engine is given at scene cuts (CF-01) and for
unreadable frames (CF-03); both are tested directly.

## Speed and memory

Both versions were measured one after the other on 27 December 2026, on the same computer, with the same programs and
videos, the audited source through `CLEANFRAME_SOURCE` or `--src`. Nothing else heavy was running. Figures are the median
of several runs unless a range is given; where the two versions differ by less than their own runs differ, the table says
"same".

```powershell
python tools\hidden_desktop.py python experiments\frontend\tools\bench.py OUT --only new            # window: 9 videos
python tools\hidden_desktop.py python experiments\frontend\tools\bench.py OUT --only new --starts 6 --clips 1080p24
python tools\hidden_desktop.py python tools\measure.py OUT.json --only export,queue,close,ai
python tools\measure_integrity.py OUT.json                                                             # twice each
```

For the audited version, add `--src <its src>` to `measure.py` and set `CLEANFRAME_SOURCE` or `PYTHONPATH` for the others.

| | 1.4C (audited) | 1.4D | |
|---|---|---|---|
| Window there, median and worst of six starts | 1.64 / 1.66 s | 1.68 / 1.69 s | **0.04 s slower**: more modules are loaded |
| First picture of a 1080p video | 2.43 / 2.45 s | 2.46 / 2.47 s | 0.03 s slower, the same cause |
| First picture of a 4K video | 2.54 s | 2.57 s | |
| Playing, nine videos up to 4K at 60 fps, with and without finished areas: frames skipped | 0 | 0 | same |
| Gap between frames, 4K at 60 fps (16.7 is ideal): median / 95 % / worst | 16.7 / 17.3 / 18.1 ms | 16.6 / 17.3 / 18.0 ms | same |
| Playing finished areas (cached preview), 4K at 24 fps | 41.7 / 43.6 / 44.6 ms | 41.6 / 44.1 / 44.4 ms | same |
| Next frame, 1080p / 4K, median | 2.6 / 6.8 ms | 2.6 / 6.6 ms | same |
| Jump to any frame, 1080p: median / 95 % / worst | 35 / 53 / 53 ms | 34 / 52 / 53 ms | same |
| Jump to any frame, 4K | 93 / 143 / 146 ms | 91 / 142 / 144 ms | same |
| Jump to any frame, 4K with finished areas | 123 / 156 / 170 ms | 103 / 144 / 148 ms | not slower; the difference is not explained by any change and is not claimed as a gain |
| Zooming the timeline, 1080p | 5.5 / 6.3 / 14.4 ms | 5.6 / 6.5 / 11.8 ms | same |
| Scrolling the timeline | 5.4 / 6.3 / 8.1 ms | 5.4 / 5.7 / 7.7 ms | same |
| All thumbnails in view, 1080p / 4K | 434 / 1171 ms | 422 / 1190 ms | same |
| Brush stroke, 1080p / 4K, median | 2.7 / 3.7 ms | 2.7 / 3.8 ms | same |
| Changing the expansion until the mask is redrawn, 1080p / 4K | 21 / 44 ms | 23 / 42 ms | same |
| Memory of the window at rest, 1080p / 4K at 60 fps | 358 / 727 MB | 357 / 717 MB | same |
| Graphics memory of the window, 1080p / 4K | 81 / 122 MB | 79 / 122 MB | same |
| Examining 360 frames in 720p for scene cuts | 1.20 s | 1.21 s | same |
| One comparison of two frames, of which examining makes one per frame | 37 to 39 µs | 46 to 47 µs | **9 µs slower** (CF-01: wider numbers). Decoding the frame takes 3.3 ms, so it does not show above |
| Saving a queue of 60 jobs | 9.7 ms | 13.8 ms | **4 ms slower** (CF-04, CF-05: lock, check of what was written) |
| Saving it and restoring it in a new program | 22 ms | 29 ms | 7 ms slower, the same cause |
| Start with 0 / 20 / 60 jobs in the queue | 1.90 / 2.01 / 2.02 s | 1.92 / 2.05 / 2.06 s | 0.02 to 0.04 s slower |
| Export of 480 frames in 4K, areas finished, four runs | 19.3 to 19.6 s | 20.4 to 21.4 s | **about 1 s (5 %) slower**, see below |
| Export of a quarter of it, finished, four runs | 6.4 to 6.5 s | 6.4 to 6.5 s | same |
| Export of a quarter, nothing finished (Fast method) | 17.9 / 18.1 s | 17.7 / 18.0 s | same |
| Cleaning 480 frames in 4K with the Fast method | 32.8 / 33.8 s | 33.0 / 33.4 s | same |
| ProPainter, 72 frames in 1080p, after the first run | 39.5 s | 39.6 s | same |
| STTN, the same | 19.3 s | 19.1 s | same |
| LaMa, the same | 6.4 s | 6.0 s | same |
| ProPainter, 72 frames in 4K (at 70 % size in both) | 63.1 s | 63.1 s | same |
| Most memory of the process: LaMa / STTN / ProPainter, 48 frames in 1080p, reconstruction and export | 2.4 / 2.9 / 3.2 GB | 2.5 / 2.9 / 3.3 GB | same |
| Most graphics memory in use by PyTorch, the same | 1.15 / 1.28 / 4.78 GB | 1.15 / 1.28 / 4.78 GB | identical |
| Collecting what a job did, for its report (three areas) | – | 2.4 ms | new; once per job |
| Making the report from it | – | 0.08 ms | new; when it is looked at |
| Size of what a job keeps for its report | – | 3.9 KB | in the queue's file, per job |
| Closing with a video open / while the AI engine loads | 0.29 / 3.27 s | 0.29 / 3.27 s | same |

**The export.** The second was looked for with a profiler on the 4K export without areas, old and new. Encoding takes the
same time (10.83 and 10.80 s for 480 frames). The check of the finished file takes 1.59 s instead of 0.56 s, because it now
compares eight pictures spread over the file with what was meant to be there, where the audited version compared the first
and the last (CF-02). Reading eight places of a 4K file means decoding from eight key frames. It is the price of the check
and was left as it is; a short export pays less because its key frames are near.

**First runs.** The first run of an engine after a start is not in the table. It includes loading the model and, on this
card, MIOpen trying out its methods, and it varied between 115 and 142 s for the same version and the same 4K job.

**What was not measured:** other computers, other graphics cards, and Linux.

## The graphics card

Real inference on the RX 9070 XT, driver as installed, PyTorch 2.15.0+rocm10.2.0:

- Extended and routine visual regression: 128 cases with LaMa, STTN and ProPainter, on `cuda` according to each result.
- The walkthrough: ProPainter on a 4K video with three areas; LaMa by the audited version; STTN on the damaged video.
- `tests/test_gpu.py` and the `gpu` tests of the suite.
- The packaged app's `ai_engine` test.
- Speed and memory above.

Nothing ran on the processor in place of the card without saying so: every result records its device, the report has a
check for it, and the walkthrough's step 4 requires `cuda`.

## The packaged app

Built into a folder of its own, `dist/CleanFrame-0.4.0-preview.3`; earlier builds in `dist` were not touched.

| File | Size | SHA-256 |
|---|---:|---|
| `CleanFrame-Setup-0.4.0-preview.3-x64.exe` | 76.5 MB | `9ba5ef49213d073673dfed021c32be6bebcd39c54e87280953f9038b3f9b964c` |
| `CleanFrame-Portable-0.4.0-preview.3-x64.zip` | 120.0 MB | `ec3f28e8eb1d80e5004fb901d0ce5b2e70cc467b7962c6fc50516b3114a46f3c` |
| `CleanFrame-ThirdParty-Sources-0.4.0-preview.3.zip` | 178.6 MB | `8695a253aae8a78f2a67a2f35d721e9b3285591018e73240c9c84774c359f0b8` |

The installer was built and not run: installing would replace the app that is installed on this computer. The installer's
own tests (`--setup`) therefore count as not executed here; GitHub runs them in a bare Windows container at every push.

What was run against the built app, with `build/testenv` (an environment that does not contain CleanFrame's source) and a
made-up user profile for each test:

| | Result |
|---|---|
| `packaging/test_app.py`: window, basic_workflow, new_window, which_window, worker_crash, sound | passed |
| terminal, export_from_terminal (three encoders, sound compared), sound_first, first_start, about, broken_install, portable, portable_read_only | passed |
| ai_engine (LaMa, STTN, ProPainter on the RX 9070 XT, 99 s with empty caches), offline | passed |
| `packaging/acceptance.py`: the 34 steps of 1.4C in the packaged app, with real AI at 4K, sound measured from what Windows plays, queue interrupted and continued, classic window | all ok |
| Walkthrough step 25: `CleanFrameWorker.exe` alone, with no Python variables set: a strict export, the refusal of the damaged video ("frames 22 to 25 could not be read"), and the recovery with 52 of 60 frames | ok |
| Installer run, update, removal (`--setup`) | **not executed here**, see above; on GitHub |

The engines and models for `ai_engine` were read from the installed CleanFrame data folder; nothing was written there (see
"A person's data").

## The acceptance walkthrough

`tools/walkthrough.py`, in the real window on a hidden desktop, with generated videos only: a 4K video with three overlays,
a 1080p video with four shots in pure colours, a video with one damaged packet, and a project and finished results made by
the audited version. Each demonstration has a data folder of its own.

```powershell
python tools\hidden_desktop.py python tools\walkthrough.py all --out build\walk --old ..\cleanframe-audited\src `
    --app dist\CleanFrame-0.4.0-preview.3\CleanFrame --tests build\tests.txt
```

Result: **27 of 27 steps shown, none wrong, none left out.** The whole output with every number is `walkthrough.md` in the
output folder, with pictures of the window and each report as text and JSON.

| | Step | What was found |
|---:|---|---|
| 1 | Launching | The new window of 0.4.0-preview.3 with its engine |
| 2 | A healthy 4K video | 3840 × 2160, 48 frames at 24 fps |
| 3 | Several independent areas | Three, far apart, no pixel in common |
| 4 | A real AI preview | ProPainter on `cuda`, 144 frames (48 for each area), 154 s |
| 5 | Using it again | Asked again: 144 frames used, 0 made, no file touched |
| 6 | The report | "Completed with warnings", and rightly: the largest area was worked at 80 % of its size to fit the graphics memory, after one memory event. Engine, model and device as asked |
| 7 | Saturated scene transitions | Cuts drawn at frames 12, 24, 36; found at 12, 24, 36 |
| 8 | Scene boundaries | Frames given to the engine together: 0–12, 12–24, 24–36, 36–48. After each cut the result is 9 to 12 levels from its own shot and 108 to 118 from the shot before |
| 9 | A strict export | Saved; frames, order, timing, pictures, size and sound passed; nothing missing |
| 10 | Counted from outside | 48 frames, largest difference in time 0 ms, 95 sound packets byte for byte the same, error inside the areas 70.8 before and 36.6 after |
| 11 | A selected range | Frames 12 to 36: exactly 24, at their distances, the same pictures as in the whole export |
| 12 | A damaged source | One packet of an HEVC video overwritten with zeros |
| 13 | Strict rejection | "The video is damaged: frames 22 to 25 could not be read". Nothing saved; the file that was there has its content |
| 14 | Optional recovery | The button of the message: 52 of 60 frames saved |
| 15 | Recovery diagnostics | "Completed with warnings"; missing: frames 22 to 25 and 27 to 30, exactly the ones not in the file |
| 16 | Recorded substitutions | STTN: eight frames stood in, each written down with the frame used (20 for 21 to 24, 25 for 26 to 29). With "Only from frames that can be read" the same job is refused |
| 17 | Several queued jobs | A reconstruction and two exports wait, and are in the file on disk |
| 18 | Closing and restoring | The same three, by their ids; nothing starts by itself; "Go on" runs all three to the end |
| 19 | Simultaneous recovery | Two real programs released at the same instant, two abandoned jobs: one program has both, the other none |
| 20 | A queue-storage failure | A file where the queue's folder belongs: the window says the queue cannot be saved and how many jobs would be lost; work goes on |
| 21 | Recovering from it | Obstacle removed, "Try to save the queue again": saved, warning gone, the waiting job runs |
| 22 | Destination conflict | The same name again: saved as "09 whole (3).mp4"; the existing file has the same bytes and the same date |
| 23 | Protected data | The real CleanFrame folder was compared at the end of every part: no difference |
| 24 | A compatible project | Made by the audited source (0.4.0-preview.2): opens with its three areas and their engine |
| 25 | The packaged preview | See "The packaged app" |
| 26 | Cached results stay usable | The 18 result files of the audited version: 0 frames made again, no file touched, the export passes its checks. Its report is "inconclusive" for input, model and memory, because that version recorded none of them, and says so for 6 of the files it looked at |
| 27 | The regression suites | The summary line of the test suite, read from its output |

Two things in it are worth a second look. Step 6: a 4K area of 1920 × 560 does not fit this card at full size with
ProPainter; that is 1.4C's planner, unchanged, and what is new is only that the report says it. Step 10: the error inside the
areas is halved, not removed, because a hole of that size over a slow picture is beyond what the model can fill (the
[visual regression](../VISUAL_REGRESSION.md) shows the same). The walkthrough checks integrity, not beauty.

## Linux and GitHub

Linux was never run on the development computer. Everything about Linux comes from the workflow `linux.yml` on GitHub
(Ubuntu, Python 3.12, no graphics card, window tests software-rendered):

- the tests of the seven findings and of reports, the sixteen scenes with their exact rules and the comparison with the
  baseline made on Windows;
- the same tests against the audited source, which have to fail;
- the rest of the suite, as information: two older tests fail there (`test_components.py::test_remove`,
  `test_setup.py::test_stop_and_continue`), both about the downloading of AI engines, neither touched by this phase. They
  are in KNOWN_ISSUES.md.

The Windows workflow builds the app, tests it and installs it in a bare Windows container.

Runs of this phase, at <https://github.com/Ralkero/CleanFrame/actions?query=branch%3Aphase-1.4d>:

A run belongs to a push, and is named by the last commit of that push.

| Push ending at | Linux | Windows |
|---|---|---|
| `62f54de` (the Linux job is added) | **failed** | **failed** |
| `fc04cc8` (reports, and the first corrections for Linux) | **failed**: one expectation about `os.spawnve` in a new test was wrong for POSIX | **failed**: 26 errors in the new link tests (a relative path across two drives of the runner), and the packaged sound test missed its two-second clip |
| `acb0f9b` (the corrections of `4551933`, and visual regression) | passed, including the comparison with the baseline made on Windows | passed |
| `17009ca` (version 0.4.0-preview.3) | passed | passed |

The failures were faults of new tests and of the new workflow on systems they had not run on yet, not of the corrections:
the first run on Linux found tests that assumed Windows (put right in `fc04cc8`), the second the three things in the table
(put right in `4551933`). This document is part of the last commit, so it cannot contain that commit's own result; the
page above has it.

## A person's data

Every tool and test runs with a data folder of its own (`tools/isolated.py`), and the guard refuses writes to the real one.
Before the phase began, every file of the real folder outside `models` and `runtime` was listed with size and time; the
same list was made at the end.

Result at the end: **the two lists are the same, line for line** (1,617 files: settings, queue, projects, recovery copies,
finished results). No file under `models` or `runtime` has a date of this phase. Besides that, every part of the
walkthrough and every tool compares a snapshot of the real folder from its start with one at its end and ends with an
error if they differ; none did.

The installed models were read, never written. No test of the protection writes to real data: they use made-up profiles
with marked files (`tests/test_isolation_links.py`).

## Not executed, not verified

- **CachyOS, and any Linux with a graphics card.** Nothing of this phase ran there.
- **macOS.** Never run. The publication of exports uses a hard link there and not `renamex_np`.
- **Other graphics cards, NVIDIA and Intel included, and other drivers.** One card, one driver.
- **Windows 10.**
- **The installer on this computer**, see above.
- **A person using the window on a real screen with real speakers.** All window tests run hidden or software-rendered.
- **A full disk, a removed drive, a network drive, a file system without hard links**: reached only through stand-ins.
- **Two different versions of CleanFrame recovering the same abandoned queue at once.** 1.4C does not know the lock.
- **Long jobs under the new checks**: the longest job of this phase was 480 frames in 4K. Nothing of several hours was run.
- **The AI engines' numbers on a second computer.** The visual baseline of the engines is for this card only.
- **A visual comparison with 1.4C, engine by engine**, see "Visual regression".
- **HDR, interlaced and variable-frame-rate sources through the new export check with real damage.** The existing tests of
  those formats pass; none of them has a damaged file.
