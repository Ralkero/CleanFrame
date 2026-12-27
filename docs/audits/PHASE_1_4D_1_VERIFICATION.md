# Phase 1.4D.1: what was run, on what, and what was not

27 December 2026. Branch `phase-1.4d.1`, against the audited commit `427ebd2c53d9737747827ce0150f0bde24ebf505` (the end of
`phase-1.4d`, 0.4.0-preview.3). Companion to [PHASE_1_4D_1_CORRECTIVE_AUDIT.md](PHASE_1_4D_1_CORRECTIVE_AUDIT.md) (each
finding), [PHASE_1_4D_1_PATH_COVERAGE.md](PHASE_1_4D_1_PATH_COVERAGE.md) (every way to each promise) and
[PHASE_1_4D_1_BEHAVIOR_CHANGES.md](PHASE_1_4D_1_BEHAVIOR_CHANGES.md) (everything that behaves differently).

The computer: Ryzen 9 5950X, 32 GB, AMD Radeon RX 9070 XT with 16 GB, Windows 11 (build 26300), PyTorch with ROCm. "Linux"
below is GitHub's Ubuntu machine, without a graphics card. CleanFrame has never been run on CachyOS itself; nothing in
this document says anything about it.

Every number here was measured in this phase. Where something was not run, it is in the last section and not in a table.

The records that a program can read are in [evidence-1.4d.1](evidence-1.4d.1/): the output of the reproductions with both
sources, the 64 steps of the walkthrough, every measurement of speed and memory, the summaries of the visual regression
runs, the reports of the packaged tests, and the counts of the test suite. Folders of the test runs are written as
`<checkout>` and `<home>` there.

## Kinds of evidence

The same six kinds as in 1.4D, and they are still not worth the same.

| Kind | What it is | Where it was used in this phase |
|---|---|---|
| **Native, graphics card** | The real engines (LaMa, STTN, ProPainter) on the RX 9070 XT | Walkthrough steps 1 to 8 and 62; visual regression, routine and extended; the `gpu` tests; packaged test `ai_engine`; memory peaks |
| **Native, processor** | The real code with the basic fill, real files, real processes | Almost every test of the findings; the reproductions; exports, queue, reports |
| **Real window, not on screen** | The real Qt Quick window, driven by events on a hidden Windows desktop and drawn by the graphics card | The walkthrough; `packaging/test_app.py`; the window timings |
| **Software-rendered** | The window with `QT_QPA_PLATFORM=offscreen` | The window tests of the test suite, here and on Linux |
| **Stand-in** | A piece replaced on purpose, so that a rare event happens on demand | The list below |
| **Not executed** | Nobody ran it | The end of this document |

### Where something stands in for the real thing

| Where | What is not real | Why | What is real beside it |
|---|---|---|---|
| CF-08, `test_queue_durability.py`, walkthrough steps 10 to 14, reproduction `cf08` | Opening a `*.cleanframe` file for writing in the folder of the queue raises "No space left on device"; the list itself can be written | A disk that takes small files and refuses others cannot be had on demand. This is exactly the state the finding describes | Real processes that are ended between the steps of saving (A16 to A19); a real second start of the program in the walkthrough (step 18); real files and checksums throughout |
| CF-09 | Frames that cannot be read: a really damaged file (the bytes of chosen packets set to zero). Some tests use a reader that leaves out chosen frames, to place the gap exactly | A decoder decides for itself what it loses | The walkthrough uses only the damaged file (steps 21 to 30) |
| CF-10, `test_export_publication.py` | `os.link` and the rename that cannot replace are made to fail, to reach the copy way; `os.fsync`, `os.open` or `os.rename` raise at a chosen moment | Storage without hard links is not at hand on this computer, and a name cannot be taken by another program at an exact instant without help | A file that another program puts there just before the name is taken, at every point of every way (C03 to C07); on Linux the real `renameat2`, `link` and the copy way, required on GitHub; walkthrough step 43 runs the production function with the same two system calls made unavailable; step 45 uses a real other program that has the file open |
| CF-12, CF-13 | Files with a time twice, pictures out of order, a picture more or less: made with a real muxer by writing those times (`tests/clips.py`), then read back to see what the file really holds | No encoder produces them on demand | Healthy files of 15 pairs of encoder and container (K06) and of the kinds in F04 to F08, all real |
| CF-14 | Baselines and results written by the test (small JSON files); the graphics card's name given as text | The rule is about records, not about pictures | The whole command, run as a program of its own, in most tests of `test_baseline_enforcement.py`; the real routine and extended suites against the real baselines (below) |
| Window tests | The answer of a dialog is given by the test | A hidden window cannot be clicked by a person | The walkthrough answers the same dialogs through the window's own code path |

No AI model, encoder or decoder is replaced anywhere a result about pictures is claimed.

## The reproductions

`tools/audit_repro.py` shows each finding by what the program does, with calls that both versions have. It ends with 1 if
a defect was shown, 0 if none, 2 if a reproduction could not run.

| | Audited source `427ebd2` | This source |
|---|---|---|
| Windows, CF-08 to CF-14 | ends with **1**: 7 of 7 show the defect | ends with **0**: 7 of 7 ok |
| Windows, CF-01 to CF-07 (1.4D) | not run again against `e62e76e` in this phase | 6 ok, CF-07 "not shown on this system" (it never could be on Windows) |
| Linux (GitHub, required), CF-08 to CF-14 | has to end with exactly 1, and does | has to end with exactly 0, and does |
| Linux (GitHub, required), CF-01 to CF-07 against `e62e76e` | exactly 1 | exactly 0 |

What the audited source printed on Windows (shortened to the result lines):

```text
CF-08  DEFECT: the queue was called saved with nothing at risk, and the job cannot go on after a restart
CF-09  DEFECT: a quick check with a stand-in was used again although stand-ins are switched off; a result whose stand-in
       is farther away than now allowed was used again
CF-10  DEFECT: the finished video was deleted when no name could be given
       (Linux adds: another program's file was written over)
CF-11  DEFECT: a request without permissions was merged into one that has them; a request with another quality was merged
CF-12  DEFECT: the report says passed where the export says completed with warnings; a check that every frame is in the
       file is called passed with a frame missing
CF-13  DEFECT: two pictures with the same time left no trace; pictures that the decoder gives out of order left no trace;
       an export passed its checks with a picture more than its record says, at the time of another one
CF-14  one case against a baseline that has no such case: exit code 0
       DEFECT: it ended as a success although nothing was compared
```

With this source the same lines read `ok`, and CF-14 says "exit code 4". The half of CF-10 that needs storage without an
exclusive rename and without links (a file written over) can only be shown on Linux, and is: by the reproduction on
GitHub, with the audited source.

### The tests of each finding, run against the audited source

Each file was run with `CLEANFRAME_SOURCE` pointing at the audited source. A test that fails there fails either on what the
program does, or because it asks about something that did not exist yet (a record, a function, a setting). The second kind
shows less, which is why the reproductions above use only what both versions have.

| Finding | File | Tests | Fail on the audited source | … on what the program does | … because what they ask about did not exist | Pass there | Skipped |
|---|---|---:|---:|---:|---:|---:|---:|
| CF-08 | `tests/test_queue_durability.py` | 36 | 32 | 21 | 11 | 4 | 0 |
| CF-09 | `tests/test_cache_policy.py` | 30 | 26 | 12 | 14 | 4 | 0 |
| CF-10 | `tests/test_export_publication.py` | 43 | 36 | 26 | 10 | 3 | 4 |
| CF-11 | `tests/test_queue_identity.py` | 34 | 26 | 24 | 2 | 8 | 0 |
| CF-12 | `tests/test_diagnostics_truth.py` | 37 | 37 | 11 | 26 | 0 | 0 |
| CF-13 | `tests/test_timing_audit.py` | 49 | 46 | 9 | 37 | 3 | 0 |
| CF-14 | `tests/test_baseline_enforcement.py` | 80 | 80 | 13 | 67 | 0 | 0 |

The tests written for the two reviews (`tests/test_review_paths.py` and the later cases of the files above) were run
against commit `16cd9d9`, the state before the review's corrections: 45 of the 54 selected failed there. The nine that
passed are the halves of a pair that say what was already right (for instance H02, "stopped by hand when it was saved
already").

`tests/test_adversarial.py` is different on purpose: its 22 tests pass with this source because the corrections held
against them. They are scenarios that were thought of afterwards and tried, not reproductions.

## The test suite

```powershell
.venv\Scripts\python tools\test.py
```

Final run, on commit `28f31b0`, the last commit that changes a test of the suite, Windows, 229 s. (The run before it, on `3be727d`, which is the one that step 64 of the walkthrough read, had the same counts.)

| | Tests |
|---|---:|
| Collected | 1422 |
| **Passed** | **1363** |
| **Failed** | **0** |
| **Skipped** | **59**, each with its reason, below |
| Inconclusive (expected failures, flaky reruns) | 0: the suite has no `xfail` and reruns nothing |
| Did not execute | 0: 1363 + 59 = 1422, and the runner compares the two |

The same tests by what they use. A test can be in several groups, so these do not add up to the total. The groups are counted from each test's own source and fixtures by a script of this phase (a search for what the test calls), so they are close counts and not a property that pytest knows:

| Group | Tests | Counted by |
|---|---:|---|
| GPU (marked `gpu`; ran on the RX 9070 XT) | 10 | pytest's mark |
| Platform-specific (skips or branches by system) | 122 | `skipif`, `pytest.skip`, `os.name`, `sys.platform` in the test |
| Software-rendered (a window with `QT_QPA_PLATFORM=offscreen`) | 295 | the window fixtures |
| Multiprocessing (starts or ends other processes) | 345 | `subprocess`, actors, `os._exit` |
| Real media (real video files, written and read by FFmpeg) | 783 | clips, `probe`, `av.open` |
| Fault injection (a call made to fail, or a file damaged) | 473 | `monkeypatch`, damaged files, raised `OSError` |

Tests of this phase, as pytest counts them (a parametrised test counts once per case):

| File | For | Tests |
|---|---|---:|
| `tests/test_queue_durability.py` | CF-08 | 36 |
| `tests/test_cache_policy.py` | CF-09 | 30 |
| `tests/test_export_publication.py` | CF-10 | 43 |
| `tests/test_queue_identity.py` | CF-11 | 34 |
| `tests/test_diagnostics_truth.py` | CF-12 | 37 |
| `tests/test_timing_audit.py` | CF-13 | 49 |
| `tests/test_baseline_enforcement.py` | CF-14 | 80 |
| `tests/test_review_paths.py` | the ways beside, from the reviews | 23 |
| `tests/test_adversarial.py` | against the grain | 22 |
| **Together** | | **354** |

The tests of the first audit are all still there and all still pass:

| File | For | Tests |
|---|---|---:|
| `tests/test_audit_findings.py` | CF-01 to CF-07, one each | 7 |
| `tests/test_scene_math.py` | CF-01 | 37 |
| `tests/test_export_integrity.py` | CF-02 | 56 |
| `tests/test_input_integrity.py` | CF-03 | 24 |
| `tests/test_queue_recovery.py` | CF-04 | 17 |
| `tests/test_queue_persistence.py` | CF-05 | 20 |
| `tests/test_isolation_links.py` | CF-06 | 220 |
| `tests/test_export_publish.py` | CF-07 | 31 |

The 59 skipped tests. None is skipped silently, and none is a test of this phase's corrections that has no counterpart running here:

| Tests | File | Reason, as the test gives it | Where it runs instead |
|---:|---|---|---|
| 1 | `tests/test_audit_findings.py` | CF-07 is about renaming on POSIX; Windows refuses an existing name in every version | GitHub, Linux (required job) |
| 3 | `tests/test_export_publication.py` | Windows has its own step, which cannot be missing | GitHub, Linux (required job): the ways of taking a name that Windows does not have |
| 1 | `tests/test_export_publication.py` | Windows moves the file in one step; there is no second name to tidy away | GitHub, Linux (required job): the ways of taking a name that Windows does not have |
| 1 | `tests/test_export_publish.py` | Windows has one way, see the next test | GitHub, Linux (required job): the ways of taking a name that Windows does not have |
| 2 | `tests/test_export_publish.py` | Windows takes a name in one step and has no reserving | GitHub, Linux (required job): the ways of taking a name that Windows does not have |
| 2 | `tests/test_export_publish.py` | needs the right to make symbolic links, which this is not about on Windows | GitHub, Linux (required job) |
| 1 | `tests/test_export_publish.py` | renameat2 is a call of Linux | GitHub, Linux (required job) |
| 22 | `tests/test_isolation_links.py` | Windows has no calls that take a path from an open folder; see the test below | GitHub, Linux (required job) |
| 26 | `tests/test_isolation_links.py` | this Windows account may not make symbolic links (needs Developer Mode or an administrator); the junction cases run here, and GitHub's runners run this one | GitHub, Linux (required job) |

`tools/test.py` splits the suite over several processes. It ends with an error if a part ends without pytest's own summary,
and if any collected test is reported by no part, so a test that silently did not run is a failure and not a smaller
number. On GitHub the required Linux job runs the files of both audits by name and requires for each file, run against the
audited source, exit code 1 exactly: 0 (nothing failed), 2 and up (could not run) and 5 (nothing collected) all fail the
job.

### Existing tests that were changed, and why

No existing test was removed, skipped or loosened to let a correction pass. These were changed:

| Test | What changed | Why |
|---|---|---|
| `test_export_publish.py`, the "reserve" way (2 tests and the list of ways) | The swap and the refusal now happen at the moment that exists in the new copy way; one test no longer asks that no empty file stays behind | CF-10 removed the step these tests were written around (an empty file holds the name, the video is renamed onto it). What can still be promised is asserted: the failure is told, the video is whole where it was, and what has the name holds nothing of it. The "reserve" way is now tested on Windows too |
| `test_export_integrity.py`, `test_range_export.py`, `test_report.py` (4 assertions) | The names and words of checks | CF-12 gave "every frame asked for", "what reading brought" and "the file got its name" checks of their own, and corrected a sentence that claimed more than was measured. The old expectations were the defect |
| `test_export_integrity.py::run`, one test | Passes `replace=True` where it means to replace, and asserts that without it the file stays | The function replaced by default; that default was the review finding H08 |
| `test_media.py` (stream copy) | A video with a duplicate time is refused for copying in recovery mode | CF-13: the copy would carry the fault along unnoticed |
| `test_components.py::test_remove` | Says for Windows and for other systems what is true of each | It asserted on Linux what only Windows does, and failed there since it was written |
| `test_setup.py::test_stop_and_continue` | The slow download is slow for as long as needed | A fast machine finished before "Stop" was clicked. Seen on Linux |
| `test_isolation_links.py` (one test) | Waits until the file system's clock has moved | It failed about every second run on Windows, also before this phase |
| `packaging/test_app.py`, `sound` | The clip is set to repeat in the form the app reads, and "Pause" is looked for only after more than the clip's length | The setting was written in a form the app ignores, so the test passed or failed by the speed of the machine. It failed once on GitHub's Windows machine; reproduced here |
| `test_incremental.py` 18, `test_tidy.py` | Damages a picture, not "the middle of the file"; waits half as long again for a five-second timer | Both depended on chance; found on GitHub's Linux machine, see the corrective audit |

Tests added in this phase that later had to be corrected themselves (D14, D18, F15, F16, E20, G05, G11, G18, C08, C18): each
was changed because a review showed that it asserted the wrong thing or too little; the corrective audit names them with
the review finding they belong to.

## Visual regression

The baselines of 1.4D were not changed: `tests/baselines/visual-extended-rx9070xt.json` and
`tests/baselines/visual-tests-opencv.json` are byte for byte those of the audited commit. The routine suite has no baseline
in the repository; it was compared with the record of the 1.4D run on this computer.

**Routine suite**, exit code 0, compared with the record of the routine run of 0.4.0-preview.3 on this computer (`results.json` of that run; not in the repository):

- cases run: 64 of 64 planned
- exact checks failed: 0
- engines not run: none
- cases that could not run: 0
- exact checks: passed
- historical comparison: passed, all 64 cases were judged against the baseline
- baseline: results.json, made 2026-12-27 04:21 with CleanFrame 0.4.0-preview.3 on AMD Radeon RX 9070 XT
- judged against the baseline: 64 of 64 planned cases
- worse than the baseline allows: 0
- planned and not in the baseline: 0
- planned, in the baseline and not measured in this run: 0
- in the baseline, made on other hardware, not judged: 0
- in the baseline and not planned in this run: 0
- largest difference between repeated runs: not measured (one run each)
- cases whose six judged numbers are exactly those of 1.4D: 64 of 64
- largest difference in any case: psnr 0, ssim 0, error 0, edge_error 0, flicker 0, cut_leak_percent 0
- device of each case, as the result says: cpu 16, cuda 48

**Extended suite**, exit code 1, compared with `tests/baselines/visual-extended-rx9070xt.json`:

- cases run: 80 of 80 planned
- exact checks failed: 0
- engines not run: none
- cases that could not run: 0
- exact checks: passed
- historical comparison: REGRESSION, 4 numbers worse than the baseline allows
- baseline: visual-extended-rx9070xt.json, made 2026-12-27 04:10 with CleanFrame 0.4.0-preview.2 on AMD Radeon RX 9070 XT
- judged against the baseline: 80 of 80 planned cases
- worse than the baseline allows: 4
- planned and not in the baseline: 0
- planned, in the baseline and not measured in this run: 0
- in the baseline, made on other hardware, not judged: 0
- in the baseline and not planned in this run: 0
- largest difference between repeated runs: not measured (one run each)
- cases whose six judged numbers are exactly those of 1.4D: 78 of 80
- largest difference in any case: psnr 1.14, ssim 0.012, error 1.952, edge_error 0.167, flicker 0.496, cut_leak_percent 0
- device of each case, as the result says: cpu 19, cuda 61

**The extended suite did not end with 0, and that is reported as it is.** 78 of its 80 cases give the judged numbers of
1.4D exactly. Eight cases, all of them ProPainter, were given a different number of frames per call than when the
baseline was made (the tool lists them under "judged, with settings that are not the same as in the baseline"), and in
six of those eight the numbers are the same all the same. Two differ, both `big_logo`: at 1080p four numbers are worse
than the baseline allows (PSNR 16.79 against 17.33), and at 4K four are better and one, the error at edges, is 0.17
higher, which is within what is allowed.

ProPainter takes the number of frames per call, and at 4K its working size, from the graphics memory that is free when
the job starts. The baseline was made at 04:10 at night. How much memory was free then was not recorded, but the 53
frames per call it records at 1080p need more than was free during this run: right after it, other programs on the
computer held about 3 GB of the card's memory. A large area on a still shot is the case where an engine that looks across
time depends most on how many frames it sees at once.

That reading was not taken on trust. The audited version (0.4.0-preview.3, from its own source and with its own tool) and
this version were run on `big_logo` one after the other, under today's conditions:

- at 1080p both were given 42 frames per call and both give PSNR 16.79, SSIM 0.8409, error 22.631: identical, and both
  "worse" than the baseline by the same amount;
- at 4K both worked at half size and give identical numbers (they were given 43 and 40 frames per call, which made no
  difference there).

So with the same free memory the two versions reconstruct the same pictures, and the audited version would not pass its own
baseline today either. The difference is the state of the graphics card, not anything this phase changed: no file of the
engines, of the choice of frames per call or of the memory budget is in the diff. It is still a real property of
CleanFrame that this run made visible: **what ProPainter produces depends on how much graphics memory other programs
leave free**. It was already listed as a limit for the working resolution; it is now listed for the result as well
(`KNOWN_ISSUES.md`). Making results independent of free memory belongs to the work on graphics memory that is planned
next and was not begun here. The baseline was not rewritten to make this run pass.

The first attempt at the routine comparison is also kept as it happened: it was pointed at a record from earlier in 1.4D,
made before six scenes were renamed. Of 64 planned cases 40 were in that record; the tool judged those (none worse),
called the comparison **incomplete** and ended with 3. The audited version ends such a comparison with 0, which is the
finding. That is CF-14's correction at work in earnest. The run above is the repeat against the right record.

| | Version | Frames per call | Scale | PSNR | SSIM | Error | Edge error | Flicker |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `big_logo`, ProPainter, 1080p, 48 frames: the baseline, made at 04:10 | 0.4.0-preview.2 | 53 | 1.0 | 17.33 | 0.8529 | 21.126 | 1.375 | 4.007 |
| `big_logo`, ProPainter, 1080p, 48 frames: today, one after the other | 0.4.0-preview.3 | 42 | 1.0 | 16.79 | 0.8409 | 22.631 | 1.399 | 4.275 |
| `big_logo`, ProPainter, 1080p, 48 frames: today, one after the other | 0.4.0-preview.4 | 42 | 1.0 | 16.79 | 0.8409 | 22.631 | 1.399 | 4.275 |
| `big_logo`, ProPainter, 4K, 24 frames: the baseline, made at 04:10 | 0.4.0-preview.2 | 31 | 0.55 | 15.26 | 0.8675 | 26.732 | 1.493 | 5.614 |
| `big_logo`, ProPainter, 4K, 24 frames: today, one after the other | 0.4.0-preview.3 | 43 | 0.5 | 16.4 | 0.8733 | 24.78 | 1.66 | 5.118 |
| `big_logo`, ProPainter, 4K, 24 frames: today, one after the other | 0.4.0-preview.4 | 40 | 0.5 | 16.4 | 0.8733 | 24.78 | 1.66 | 5.118 |

That is the evidence that healthy input gives the same reconstruction as in 1.4D: the same scenes through the whole
pipeline with each engine, measured against the true picture, and the numbers compared with those of 1.4D case by case.
It was not concluded from the engines' files being unchanged.

## Speed and memory

One computer, nothing else running that used the graphics card, the two versions one after the other, the same script
(`tools/measure_corrective.py`, and `experiments/frontend/tools/bench.py` for the window). The audited version is run from
its source with `CLEANFRAME_SOURCE`. Queue, results and reports: the mean of two runs, each of them the median of its
repetitions. Exports: the median of three.

| What | 0.4.0-preview.3 (audited) | 0.4.0-preview.4 | Change | Why, where it changed |
|---|---:|---:|---:|---|
| Application startup: until the window is there (5 starts after the first, median) | 1.84 s | 1.84 s | -0 % |  |
| Opening a 4K video: until its first picture is shown, from the start of the program (same 5 starts) | 2.74 s | 2.73 s | -0 % |  |
| Frame stepping at 4K (29 steps after the first, median) | 5.77 ms | 5.57 ms | -3 % |  |
| Random seeking at 4K (30 jumps, median) | 91.5 ms | 96.3 ms | +5 % |  |
| Random seeking at 4K (slowest of 30) | 155 ms | 157 ms | +1 % |  |
| Cached preview lookup: showing a finished frame, 1080p | 111 ms | 115 ms | +4 % |  |
| Quick check of one frame, 1080p, basic fill | 154 ms | 158 ms | +3 % |  |
| Which results count (240 frames), usual input | 6.16 ms | 6.30 ms | +2 % |  |
| Which results count (240 frames), strict input | 6.45 ms | 8.85 ms | +37 % | reads how each result was made |
| Queue: saving the list with 1 job | 10.5 ms | 11.2 ms | +7 % |  |
| Queue: adding a job with its copy of the project | 21.1 ms | 27.9 ms | +33 % | the copy is written to the folder of the queue and flushed to disk |
| Queue: saving the list with 60 jobs | 17.9 ms | 21.9 ms | +22 % |  |
| Queue recovery: taking over 60 jobs after a crash | 68.7 ms | 103 ms | +50 % | every copy is read and its checksum compared |
| Queue migration: 60 jobs in the format of 0.4.0-preview.3, once | not in that version  | 1268 ms |  | once per list: 60 copies are read, described and written to disk |
| Full 4K export, 480 frames, H.264 (median of 3) | 21.6 s | 22.5 s | +4 % |  |
| … of which checking the finished file and naming it | 1.70 s | 2.63 s | +55 % | the file is decoded to learn the order of its pictures |
| … peak memory of the process | 2226 MB | 2233 MB | +0 % |  |
| Partial 4K export, 120 frames (median of 3) | 6.56 s | 6.92 s | +5 % |  |
| … of which checking the finished file and naming it | 0.82 s | 1.11 s | +35 % | the file is decoded to learn the order of its pictures |
| … peak memory of the process | 2239 MB | 2229 MB | -0 % |  |
| Report: collecting what a job did (200 frames, 65 stand-ins) | 2.37 ms | 1.99 ms | -16 % |  |
| Report: making it | 0.02 ms | 0.02 ms | +8 % |  |
| Report as text | 0.09 ms | 0.14 ms | +58 % |  |
| Report as JSON | 1.18 ms | 0.95 ms | -19 % |  |
| Report as JSON with the uncut lists (65 exceptional records in 2 lists) | not in that version  | 2.27 ms |  |  |
| Collecting and writing the uncut lists with the job | not in that version  | 4.53 ms |  |  |
| STTN, 1080p, 48 frames: time (one run) | 33.9 s | 33.9 s | +0 % |  |
| STTN, 1080p, 48 frames: peak system memory | 3351 MB | 3053 MB | -9 % |  |
| STTN, 1080p, 48 frames: peak graphics memory in use | 2.08 GB | 2.08 GB | +0 % |  |
| STTN, 1080p, 48 frames: peak graphics memory reserved | 2.95 GB | 2.95 GB | +0 % |  |
| ProPainter, 4K, 24 frames: time (one run) | 42.7 s | 32.0 s | -25 % |  |
| ProPainter, 4K, 24 frames: peak system memory | 3552 MB | 3558 MB | +0 % |  |
| ProPainter, 4K, 24 frames: peak graphics memory in use | 6.39 GB | 6.39 GB | +0 % |  |
| ProPainter, 4K, 24 frames: peak graphics memory reserved | 9.12 GB | 9.12 GB | +0 % |  |
| Window with a 4K video open, idle: memory | 759 MB | 769 MB | +1 % |  |
| Window with a 4K video open, idle: graphics memory | 122 MB | 120 MB | -2 % |  |

What changed, and why:

- **Checking an exported file** costs 0.9 s more for 480 frames of 4K (and 0.3 s for 120): the file is decoded once to learn
  the order in which its pictures are shown, which its list of pictures cannot say for a codec that reorders them (CF-13).
  For the whole export that is 4 to 5 %. It is the price of the check and was not optimised away.
- **Strict lookup** reads what each result says about how it was made: 2.4 ms more for 240 frames. The usual lookup is
  unchanged.
- **Adding a job** writes its copy of the project into the folder of the queue, flushes it to disk and reads it back: 7 ms
  more. **Saving a list with 60 jobs** compares what the folder holds with what the list names: 4 ms more.
- **Taking over 60 jobs after a crash** reads all 60 copies and compares their checksums: 103 ms instead of 69 ms.
- **A list of 0.4.0-preview.3 with 60 waiting jobs** is described once: 1.27 s, about 21 ms per job, almost all of it the
  flush to disk of each copy. It happens once per list, at the first start after the update.
- **Reports**: unchanged within what two runs differ by (the report as text measured 0.09 and 0.18 ms in the two runs of
  this version). The uncut lists are new: 4.5 ms to collect and write them for a job with 65 exceptional records.
- **Starting, opening a 4K video, stepping, seeking, showing a finished frame, quick checks**: within 5 %, in both
  directions. Nothing here was changed on purpose and nothing measurable changed.
- **Memory**: the peaks of graphics memory are the same to a hundredth of a gigabyte, those of system memory within what
  runs differ by.

The one large difference in the table is not one: ProPainter at 4K took 42.7 s with the audited version and 32.0 s with this one, in the first series, where the audited version ran first after other work on the graphics card. Run again later, one after the other: 31.9 s (audited) and 31.7 s (this version). Single runs of an engine differ by that much; no change of speed in either direction is claimed.

No material regression was found that is not one of the checks this phase added on purpose.

## The graphics card

Everything in this phase that says "AI" ran on the RX 9070 XT (`cuda` through ROCm), and says so itself: walkthrough step 4
records the device of every run, step 6 the report's check "device", step 62 the packaged app's results. Peak graphics
memory was 6.39 GB in use and 9.12 GB reserved for ProPainter at 4K (working at 0.7 of full size, which CleanFrame chose
and reported), and 2.08 / 2.95 GB for STTN at 1080p; the same in both versions. No run fell back to the processor. The
basic fill (OpenCV) always runs on the processor and is named as such wherever it was used.

## The packaged app

`dist/CleanFrame-0.4.0-preview.4/` (not in the repository): the app folder, `CleanFrame-Portable-0.4.0-preview.4-x64.zip`
(120.1 MB), `CleanFrame-Setup-0.4.0-preview.4-x64.exe` (76.6 MB), the third-party sources, `SHA256SUMS.txt`,
`build-report.json` and release notes. It was built twice. The second build is the one described here; it was made after
the last change to `src/` (commit `da79032`), and the app's own `build.json` says `da7903298b5c`. The build report, written
some minutes later, adds "with local changes": at that moment five documents (`KNOWN_ISSUES.md`, `PROJECT_STATE.md`,
`DEVELOPMENT.md`, `docs/ui/QUEUE.md`, `docs/ui/EXPORT_RANGE.md`) were edited and not yet committed. None of them goes into
the app. Commits after `da79032` change documents and two tests (E23 and the packaged test `sound`, see
[Linux and GitHub](#linux-and-github)); the packaged tests below were run before that change, and `sound` again after it.

```text
6bbc620357813c98567d77bd58ab1467eb5e56c856decf47877935cc3952a0a2  CleanFrame-Portable-0.4.0-preview.4-x64.zip
3b06bc5898e566e72b48a6a6021c5a942d702eece936f53fd163aed9b21db0a1  CleanFrame-Setup-0.4.0-preview.4-x64.exe
80cf60080bc53f5cd63ff6df37704bd45ea3459d0b3da8fd0f7e7acc94a50ed9  CleanFrame-ThirdParty-Sources-0.4.0-preview.4.zip
```

Nothing was installed on this computer, the installed CleanFrame was not touched, and no earlier folder in `dist` was
changed. The installer was run where that harms nobody: on GitHub's bare Windows machine, by the workflow.

`packaging/test_app.py` starts the finished programs from a copy outside the checkout, with data folders of its own, on a hidden desktop, and checks what they do (windows by their content, exports by reading the file):

| Test | Result | Seconds |
|---|---|---:|
| `window` | passed | 4.7 |
| `basic_workflow` | passed | 5.4 |
| `new_window` | passed | 12.9 |
| `which_window` | passed | 6.7 |
| `sound` | passed | 4.5 |
| `worker_crash` | passed | 5.4 |
| `terminal` | passed | 2.0 |
| `export_from_terminal` | passed | 3.7 |
| `sound_first` | passed | 1.2 |
| `first_start` | passed | 7.2 |
| `about` | passed | 2.1 |
| `broken_install` | passed | 3.8 |
| `portable` | passed | 13.1 |
| `portable_read_only` | passed | 4.9 |
| `ai_engine` | passed | 95.1 |
| `offline` | passed | 48.6 |

16 of 16 passed. `ai_engine` runs the packaged engine's own self-test with every AI engine on the graphics card, with empty caches, and requires that every engine reports the same device; `offline` cleans a video with the network refused. The setup test (`--setup`), which installs the app, was not run here.

Numbers from these runs: first start s 2.73; second start s 1.08; new first start s 3.56; new second start s 1.58; self test with empty caches s 95.1.

## The acceptance walkthrough

`tools/walkthrough_d1.py all`: 64 steps in 16 parts, each part a process of its own, in the real window on a hidden desktop
(the classic window for steps 59 and 60, the packaged app for 61 and 62), with data folders of its own. A step is `ok`
only if its assertion ran and held; a step whose part ended early is "not performed", and the tool ends with an error if
any step is not `ok`.

Result of the last run, with the build described above: **64 of 64 steps shown, 0 wrong, not reached or not performed.** It was run twice in full (once with each build), with the same result.

| Step | What has to be so | State | What was found (shortened; folders of the test run left out) |
|---:|---|---|---|
| 1 | the new CleanFrame window is started, with its engine | ok | `{"version": "0.4.0-preview.4"}` |
| 2 | controlled 4K footage is open | ok | `{"frames": 48, "fps": 24.0}` |
| 3 | three areas are painted, apart from each other | ok | `{"pixels": [146160, 111888, 325920]}` |
| 4 | a real AI preview was rendered on the graphics card | ok | `{"frames_made": 144, "devices": ["cuda"], "gpu": {"gpu": "AMD Radeon RX 9070 XT", "cpu": "AMD Ryzen 9 5950X 16-Core Processor", "system": "Windows 11 (build 26300), AMD64", "ram_gb": 31.9, "torch": "2.15.0+rocm10.2.0"}, …` |
| 5 | the finished preview is used again: nothing is made a second time | ok | `{"said": "All selected areas are ready.", "files": 5, "frames_used_again": [144]}` |
| 6 | its report says what ran, on what, and at what size | ok | `{"report": "completed with warnings", "checks": {"job": "passed", "input": "passed", "engine": "passed", "model": "passed", "device": "passed", "scale": "completed with warnings", "memory": "completed with warnings", "scenes": …` |
| 7 | a strict export of the whole video is saved, and every check of the file passed | ok | `{"report": "completed with warnings", "checks": {"job": "passed", "input": "passed", "engine": "passed", "model": "passed", "device": "passed", "scale": "completed with warnings", "memory": "completed with warnings", "scenes": …` |
| 8 | counted again with a plain decoder: as many pictures as the source, each once, at the same times | ok | `{"pictures": 48, "stored": 48, "largest_time_difference_ms": 0.0}` |
| 9 | three jobs are queued | ok | `{"jobs": [["rest", "waiting"], ["export", "waiting"], ["export", "waiting"]]}` |
| 10 | the folder takes the list of jobs and not their copies of the project | ok | `{"list_on_disk": 3, "copies_on_disk": [], "why": ["No space left on device"]}` |
| 11 | the window says that the work is not saved, and whose | ok | `{"said": "The list of jobs is saved, but the copy of the project of “Clean the whole video”, “Export “20 first.mp4””, “Export “20 second.mp4”, 0:00.41 – 0:01.25” could not be kept with it. That is needed to go on after a restart, …` |
| 12 | closing asks first, names the jobs, and 'Go back' keeps the window open | ok | `{"asked": [3, "No space left on device (… Projects\\cleanframe-dev\\build\\p14d1\\walk\\home-unsaved\\queue)", "the copy of the project of “Clean the whole video”, “Export “20 first.mp4””, “Export “20 second.mp4”, 0:00.41 – …` |
| 13 | the folder takes files again | ok | `{}` |
| 14 | saving again works, and the warning ends | ok | `{"said": "The queue is saved."}` |
| 15 | each job's copy of the project is on disk: whole, with the checksum the list names, and loadable | ok | `{"copies": ["6b4ddc8c.cleanframe", "b616f236.cleanframe", "44def0af.cleanframe"]}` |
| 16 | now the window closes without a question | ok | `{}` |
| 17 | the closed window's temporary folder is gone | ok | `{"removed_here": false, "folder": "cleanframe-eh37mvay"}` |
| 18 | CleanFrame is started again, as a new program | ok | `{"process": 45256}` |
| 19 | the three jobs are back as they were queued, and nothing started by itself | ok | `{"jobs": [["6b4ddc8c", "rest", "waiting"], ["b616f236", "export", "waiting"], ["44def0af", "export", "waiting"]]}` |
| 20 | 'Go on' runs them to the end, and the videos are whole | ok | `{"jobs": [["rest", "done"], ["export", "done"], ["export", "done"]]}` |
| 21 | a quick check of a frame that cannot be read is made from a frame beside it | ok | `{"pairs": [[26, 25], [27, 25], [28, 25], [29, 25]], "listed_as_made_that_way": 4}` |
| 22 | 'Only from frames that can be read' is switched on | ok | `{}` |
| 23 | the same frame is asked for again | ok | `{}` |
| 24 | the quick check made with a stand-in is refused: the job fails, and it is not shown as a result | ok | `{"said": "Frames 27 to 30 of the video cannot be read.", "kept_out": {"stand_in": [27]}}` |
| 25 | back to the usual way | ok | `{}` |
| 26 | the whole video is reconstructed; some frames stood in from more than one frame away | ok | `{"stand_ins": 41, "farthest": 4}` |
| 27 | the distance a stand-in may have is lowered to 1 | ok | `{}` |
| 28 | the same is asked for again, without 'render again' | ok | `{}` |
| 29 | the results made from farther away are not used: the job says so and makes nothing from them | ok | `{"said": "Frames 23 to 25 of the video cannot be read, and no readable frame of the same scene is within 1 frame.", "hint": "“Area 1” needs them to reconstruct frames 1 to 25. The file may be damaged. A frame from farther away …` |
| 30 | results that never had a stand-in are still used: nothing is made again there, no file is touched | ok | `{"frames_used_again": 32, "files": 12, "said": "Done in 18 s. Press C to compare with the original. ⚠ 41 frames of the video could not be read, so the nearest readable frame stood in while reconstructing (frames 22 to 25, 27 to …` |
| 31 | the same export twice is one job; with 'leave out what cannot be read' it is asked for once more | ok | `{"jobs": 2}` |
| 32 | they stay two jobs, each with its own setting and its own name | ok | `{"names": ["31 same name.mp4", "31 same name (2).mp4"]}` |
| 33 | with leave to replace a file it is a third job, and the leave is not handed to the others | ok | `{"jobs": [["31 same name.mp4", false, false], ["31 same name (2).mp4", false, true], ["31 same name (3).mp4", false, false]]}` |
| 34 | another quality and another codec are jobs of their own | ok | `{"jobs": 5}` |
| 35 | damaged footage is exported the strict way | ok | `{}` |
| 36 | it is refused: the frames are named, the checks say what failed, the file that was there is as it was | ok | `{"said": "The video is damaged: frames 22 to 25 could not be read, so the export would not be complete.", "checks": {"job": "failed", "reconstruction": "not applicable", "source": "failed", "decoding": "not performed", "frames": …` |
| 37 | asked for, the export leaves out what cannot be read and is saved | ok | `{"file": "35 damaged.mp4", "notes": ["8 frames of the source could not be read and are not in the file: frames 22 to 25, 27 to 30.", "The frames that are there were checked against the source: they are in order and at their …` |
| 38 | the engine's record, the window, the list of jobs and the saved JSON say the same | ok | `{"report": "completed with warnings", "row": ["Saved with frames missing"]}` |
| 39 | frames that are missing are nowhere called present | ok | `{"missing": [[21, 25], [26, 30]], "pictures_in_the_file": 52, "said": "52 of 60 frames asked for. Frames 22 to 25, 27 to 30 could not be read and are not in the file."}` |
| 40 | a piece of the file that the decoder refused is told in the record, the window, the text and the JSON | ok | `{"pieces": 1, "missing": [[23, 24]], "said": "1 damaged piece of the file was refused by the decoder.", "recovery": "Chosen, and used: 1 frame of the source could not be read and is not in the file: frame 24; damaged pieces of …` |
| 41 | while the export is written, another program takes its name | ok | `{"other_program": "claimed", "asked_for": "film.mp4", "saved_as": "film (2).mp4"}` |
| 42 | the other program's file is as it was, and the video is beside it under a numbered name | ok | `{"record": {"state": "published", "name": "film (2).mp4", "asked": "film.mp4", "later": false}}` |
| 43 | where a file system lacks the usual single steps, the name is still taken without replacing | ok | `{"found": {"no hard links": {"saved_as": "43 theirs (2).mp4", "whole": true, "theirs_unchanged": true, "left_over": []}, "no hard links and no exclusive rename": {"saved_as": "43 theirs (2).mp4", "whole": true, …` |
| 44 | the finished video is not lost: it is kept beside the name, and the job says how to save it | ok | `{"said": "The video is finished, but it could not be saved as “locked.mp4”: Access is denied.", "kept": "locked.finished-gmlu0maf.mp4", "checks": {"job": "failed", "input": "passed", "engine": "passed", "model": "not applicable", …` |
| 45 | after closing and starting again the job still has its finished video, and offers to save it | ok | `{"said": "The video is finished, but it could not be saved as “locked.mp4”: Access is denied."}` |
| 46 | 'Save elsewhere' puts it in another folder: the same video, nothing made again | ok | `{"saved_as": "46 another folder\\wanted.mp4", "record": {"state": "published", "name": "wanted.mp4", "asked": "wanted.mp4", "later": true}}` |
| 47 | the report of a healthy job: passed, and each check says what it rests on | ok | `{"checks": {"job": "passed", "input": "passed", "engine": "passed", "model": "not applicable", "device": "passed", "scale": "passed", "memory": "passed", "scenes": "not applicable", "complete": "passed", "stored": "not …` |
| 48 | the report of a recovered job: completed with warnings, with what was left out | ok | `{"missing": 65, "checks": {"job": "passed", "input": "completed with warnings", "engine": "passed", "model": "passed", "device": "passed", "scale": "passed", "memory": "passed", "scenes": "passed", "complete": "passed", "stored": …` |
| 49 | the report of a failed job: failed, with the reason, and no check of a file that was never made | ok | `{"said": "The video is damaged: frames 22 to 25 could not be read, so the export would not be complete.", "checks": {"job": "failed", "reconstruction": "not performed", "source": "failed", "decoding": "not performed", "frames": …` |
| 50 | a report with more than 60 exceptional records: the first 60 are shown, the count is true, and the whole list is kept beside the queue | ok | `{"records": 65, "shown": 60, "whole_list": "6173d644.records"}` |
| 51 | reports are saved as text and as JSON | ok | `{"text_characters": 9772, "json_records": 65}` |
| 52 | what a person reads and what a program reads say the same, for all three | ok | `{"compared": ["window", "text", "JSON", "the export's own record"]}` |
| 53 | visual regression against a baseline that fits: every case is judged, and the run ends with 0 | ok | `{"said": "- historical comparison: passed, all 2 cases were judged against the baseline", "result": "RESULT 0: ended well"}` |
| 54 | the same against baselines that do not fit: none of its cases, and only one of two | ok | `{"exit_codes": [4, 3], "said": ["- historical comparison: UNAVAILABLE, no case of this run could be judged against the baseline", "- historical comparison: INCOMPLETE, 1 of 2 cases were judged"]}` |
| 55 | neither ends with 0 or is called passed, whatever is allowed on the command line | ok | `{"exit_codes": [4, 3, 4], "said": ["- historical comparison: UNAVAILABLE, no case of this run could be judged against the baseline", "- historical comparison: INCOMPLETE, 1 of 2 cases were judged", "- historical comparison: …` |
| 56 | a project saved by phase 1.4D opens, with its areas | ok | `{"areas": ["Logo", "Clock", "Banner"], "made_by": "VERSION 0.4.0-preview.3 from … Projects\\cleanframe-dev\\build\\p14d1\\old\\src\\cleanframe"}` |
| 57 | its finished results are used as they are: nothing is made again, no file is touched | ok | `{"files": 33, "frames_used_again": 144}` |
| 58 | results of a version before 0.4.0-preview.3 do not say how they were made: they are used as ever, the report says that nothing is recorded for them; under 'Only from frames that can be read' they are kept out and not touched, and a result goes only when the job has made that stretch again | ok | `{"made_by": "VERSION 0.4.0-preview.2 from … Projects\\cleanframe-dev\\build\\p14d\\old\\src\\cleanframe", "usual_way_made_again": 0, "without_record": 5, "untouched_while_kept_out": true, "strict_made_again": 36, …` |
| 59 | the classic window is started | ok | `{"title": "CleanFrame"}` |
| 60 | what both windows share holds here too: an export does not replace a file without leave, tells what the engine tells on its way without an error, and is called what its record says | ok | `{"saved_as": "60 classic (2).mp4", "called": "Saved with frames missing", "news_on_the_way": ["area", "busy", "finished", "id", "note", "partial", "validated"], "said": []}` |
| 61 | the packaged preview starts by itself, outside the checkout: its window and its engine | ok | `{"version": "0.4.0-preview.4", "app": "… Projects\\cleanframe-dev\\dist\\CleanFrame-0.4.0-preview.4\\CleanFrame", "window_stayed_open_seconds": 12}` |
| 62 | the packaged preview does real AI work on the graphics card, without the source: a strict export, the same again beside it and not over it, a refusal, a recovery | ok | `{"version": "0.4.0-preview.4", "its_results_say": [["0.4.0-preview.4", "lama", "cuda"]], "results": 8, "it_says_of_itself": ["gpu AMD Radeon RX 9070 XT", "gpu_arch gfx1201", "lama cuda ready"], "second_export_saved_as": "62 …` |
| 63 | the real CleanFrame data of this computer is as it was | ok | `{"protected": 1, "changed": [], "note": "also compared when each part ended; a difference ends a part with exit code 3"}` |
| 64 | every regression suite ran to its end | ok | `{"said": "1363 passed, 59 skipped of 1422, 0 parts with problems, 223 s", "file": "tests-final-2.txt"}` |

## Linux and GitHub

Results for commit `53764e4`, the last commit that changes anything but these documents (Linux run 52177628175,
Windows run 52177627969). The run of `3be727d`, before the two corrections of tests described below, had the same
counts in every job. A commit that only brings this paragraph up to date follows it; its run can only be listed in
the report that accompanies this phase and on GitHub, not in a document that is part of it.

| Workflow | Job | Required | Result | What ran |
|---|---|---|---|---|
| Linux | Tests that depend on the system | yes | **success** | Style check; isolation, 275 passed and 81 skipped (cases of other systems); the files of both audits by name, 465 passed and 6 skipped; visual regression with the basic fill against the baseline made on Windows, 56 passed and 3 skipped (no graphics card); the reproductions CF-01 to CF-07 against `e62e76e` and CF-08 to CF-14 against `427ebd2`, each required to end with exactly 1 there and exactly 0 here; each finding's test file against the audited source, required to end with exactly 1 |
| Linux | The whole test suite (for information) | no | **success**: 1329 passed, 100 skipped, 0 failed | Everything, in one process, with a software-rendered window. This job failed for two tests in the first runs of this phase and in 1.4D; both were faults of the tests and are corrected (see the corrective audit) |
| Windows | Tests of the source code | yes | **success**: 1372 passed, 45 skipped, 0 failed | The whole suite in one process. No graphics card: the tests marked `gpu` skip there with that reason. Symbolic links may be made there, so the cases that are skipped on the development computer run |
| Windows | Build and test the app | yes | **success** | Builds the app, the portable ZIP and the installer, and runs `packaging/test_app.py`: 15 of 15 passed, including the installer |
| Windows | Install and use on a bare Windows | yes | **success** | Installs with the installer on a machine that has never had CleanFrame, uses it, and removes it |
| Windows | Prepare a draft release | | skipped | Runs for version tags only. No tag was made |

Each job collects a different number of tests because some are parametrised by system (the ways of taking a name are
three on Linux and two on Windows, for instance): 1422 on the development computer, 1417 on GitHub's Windows, 1429 on Linux.

On Linux the tests of the findings fail against the audited source as follows (the job requires exit code 1 for each):
`test_queue_durability.py` 32 failed and 4 passed; `test_cache_policy.py` 26 and 4; `test_export_publication.py` 37 and 6;
`test_queue_identity.py` 26 and 8; `test_diagnostics_truth.py` 37 and 0; `test_timing_audit.py` 45 and 3 (1 skipped);
`test_baseline_enforcement.py` 80 and 0.

Runs that show as cancelled on GitHub were replaced by the run of a later push before they finished; none was cancelled
to hide a result. Two runs early in this phase failed and are part of the record: a style error and four tests of the copy
way that had never run on Linux (run of `d587753`), and a reproduction that called itself without end on Linux
(run of `963ed55`). Both were corrected in the tests and tools, not by allowing the failure.

One more, on the commit that first added these documents (`34bcb12`): the informational Linux job failed in one test of this
phase, E23 in `tests/test_diagnostics_truth.py`. It compares the text of the report that the window shows with the text of
a report made a moment later, and a report says when it was written, to the second; on that run a second ended between
the two. The required jobs passed. It is a fault of the test, which now compares the two as written at the same moment
(the commit after `34bcb12`). The other tests of this phase were searched for the same pattern; there is none.

And on the commit that corrected it (`28f31b0`) the required Windows job "Build and test the app" failed in the packaged
test `sound`, a test of 1.4D that this phase had not touched: "waited 20 s in vain for: Pause". The code under test was
the same as in the run of `3be727d`, where it passed. The test plays a clip of 1.7 seconds and had been given the setting
`loop=video` so that a slow machine cannot run past its end; but the app stores that setting as a quoted text and ignores
the bare word, so the clip never repeated, and the test passed only where "Pause" was pressed within the clip's length.
On that run the machine was slower. This was reproduced here on purpose (the old setting, with "Pause" looked for after
3 seconds: the same failure), and corrected in the test: the setting is written as the app writes it, and "Pause" is
looked for only after more than the clip's length on every computer, so the repeat is really tested and the result no
longer depends on speed. Nothing in the app was wrong or changed. With the corrected test the job passed on the next
commit (`53764e4`): `sound` in 6.5 s, 15 of 15.

The Linux workflow does not allow a failure anywhere in its required job. The whole suite also runs there in a second job
"for information", which is allowed to fail without failing the workflow; it is listed here with its real result and not
hidden behind the green of the first.

Native CachyOS: not executed.

## A person's data

Every script and test enters `tools/isolated.py` first, which gives it data folders of its own and refuses to write
anywhere else (the protection that CF-06 of 1.4D was about). The installed engines and models were opened for reading.
Before the first step of this phase every file of the real data folder outside `models` and `runtime` was listed with size
and time; the same listing at the end:

```text
files before: 1617    files after: 1617    added: 0    removed: 0    changed in size or time: 0
```

The folders in `dist` of earlier versions (0.3.0-beta.1, 0.4.0-preview.1 to preview.3 and the UI previews) have their dates
from before this phase.

No video, project or picture of a person was opened, by a tool or by me. All footage was generated.

## Not executed, not verified

- **CachyOS, or any Linux with a graphics card.** Linux evidence is GitHub's Ubuntu machine, processor only.
- **A person in front of the window.** As before: real events, a real window, a hidden desktop.
- **The installer on this computer**, by request. On GitHub's machine only.
- **Storage that really has no hard links and no exclusive rename** (FAT, some network shares). The copy way was reached
  by making the two system calls fail, on Windows and Linux, and by the real thing nowhere.
- **A disk that really is full**, or that takes some files and refuses others. The refusal was injected.
- **A power cut.** Processes were ended at chosen points, which tests the order of writes and not what a drive does with
  its cache.
- **The reproductions of CF-01 to CF-07 against `e62e76e` on Windows** in this phase. They run on GitHub (Linux) with
  every push, and ran on Windows in 1.4D.
- **A file in which a muxer dropped a packet while copying**, for the comparison of a copy with its source (B11 in the
  coverage table has no such fixture; none could be made).
- **Exports of several hours, and lists of thousands of jobs.** The largest list measured has 60 jobs, the longest video
  480 frames of 4K.
- **Two CleanFrame versions writing to one folder of the queue at the same moment.** Format 2 is left alone by earlier
  versions, which was tested in one direction at a time.
- **Other graphics cards and drivers.** The visual baselines are for this card.
