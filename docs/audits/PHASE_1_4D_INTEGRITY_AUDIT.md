# Phase 1.4D: integrity audit

An independent review of CleanFrame at commit `e62e76e32bb1a51dbcb6f962b4bfae6a407c31b1` (branch `phase-1.4c`) reported seven
defects, CF-01 to CF-07. This document records, for each one, what was claimed, what was found when it was checked independently,
what was changed, and what is still true afterwards. It is written for a second reviewer who trusts nothing here and wants to
run everything again.

What changed in behaviour, category by category, is in [PHASE_1_4D_BEHAVIOR_CHANGES.md](PHASE_1_4D_BEHAVIOR_CHANGES.md).
What was measured (tests, speed, the packaged app, pictures) is in [PHASE_1_4D_VERIFICATION.md](PHASE_1_4D_VERIFICATION.md).

- Branch: `phase-1.4d`, started from the audited commit. Not merged, not tagged, not released.
- Every finding was treated as a claim to be checked. All seven were confirmed. Two were wider than reported (CF-06, CF-07),
  and three more defects were found on the way and are listed under [Found on the way](#found-on-the-way).

## Running it again

```powershell
git worktree add --detach ..\cleanframe-audited e62e76e32bb1a51dbcb6f962b4bfae6a407c31b1

# Each finding with the audited source: prints DEFECT and ends with 1
$env:CLEANFRAME_SOURCE = "..\cleanframe-audited\src"; .venv\Scripts\python tools\audit_repro.py; $env:CLEANFRAME_SOURCE = $null

# Each finding with this source: prints ok and ends with 0
.venv\Scripts\python tools\audit_repro.py

# The same as tests, and every other test of this phase, against either source
$env:CLEANFRAME_SOURCE = "..\cleanframe-audited\src"; .venv\Scripts\python -m pytest tests\test_audit_findings.py
.venv\Scripts\python -m pytest tests\test_audit_findings.py tests\test_scene_math.py tests\test_export_integrity.py tests\test_input_integrity.py tests\test_queue_recovery.py tests\test_queue_persistence.py tests\test_isolation_links.py tests\test_export_publish.py
```

`tools/audit_repro.py` works in new, empty folders and never in a person's CleanFrame data. `CLEANFRAME_SOURCE` makes
today's tools and tests import another version's `cleanframe` package; that is how "fails before, passes after" was
established without keeping two sets of tests.

| | With the audited source | With this source |
|---|---|---|
| `tools/audit_repro.py cf01` … `cf06` on Windows 11 | `DEFECT`, exit 1, each | `ok`, exit 0, each |
| `tools/audit_repro.py cf07` on Windows 11 | not shown on this system: Windows refuses to rename onto an existing name in every version | the same |
| `tools/audit_repro.py cf06`, `cf07` on Linux (GitHub runner, workflow `Linux`) | `DEFECT`, each | `ok`, each |
| `tests/test_audit_findings.py` on Windows 11 | 6 failed, 1 skipped (CF-07) | 6 passed, 1 skipped (CF-07) |
| `tests/test_scene_math.py` | 27 failed, 10 passed | 37 passed |
| `tests/test_export_integrity.py`, `tests/test_input_integrity.py` | cannot be loaded: they import `pipeline/integrity.py`, which the correction introduced. The defect is shown by `audit_repro.py` and `test_audit_findings.py` instead | pass |
| `tests/test_queue_recovery.py` | 8 failed, 5 passed, 4 skipped | pass |
| `tests/test_queue_persistence.py` | 13 failed, 7 errors | pass |
| `tests/test_isolation_links.py` | 113 failed, 58 passed, 48 skipped (see CF-06 for the skips) | pass, 48 skipped on this computer, none on Linux |
| `tests/test_export_publish.py` on Windows 11 | 3 failed, 11 passed, 5 skipped (POSIX only) | pass, 5 skipped |
| The tests that existed before (`tests/test_isolation.py`, 22 tests) | 22 passed | 22 passed |

The raw outputs are in `build/p14d/evidence/` on the development computer; that folder is not in the repository, and every
file in it can be made again with the commands above.

---

## CF-01: scene differences overflowed 16 bits

**Original finding.** Severity: High. `src/cleanframe/pipeline/scenes.py` converts HSV thumbnails to signed 16-bit numbers and
computes `np.minimum(hue, 180 - hue) * 2 * np.minimum(sat_a, sat_b) / 255`. The product can exceed 32,767. For HSV
`[0, 255, 255]` against `[90, 255, 255]` the result was about −25.668 instead of 60.0. Negative numbers also mean "not
examined yet" in the scene cache.

**Affected source (audited commit).** `pipeline/scenes.py` line 18 (`thumbnail`, `.astype(np.int16)`), line 24 (the product),
line 33 (the second place thumbnails are made, for the timeline), line 65 (`scenes.npy`).

**Independent investigation.** Confirmed exactly: −25.667973856209148. The largest product is 90 × 2 × 255 = 45,900. Of 2,000
random pairs of thumbnails, all 2,000 were wrong and all too low: the error is not confined to pure colours, because one
overflowing pixel lowers the mean. Both paths that make thumbnails (reconstruction and timeline) feed the same function.
The neighbouring operations were inspected: the brightness and saturation differences stay below 255 and cannot overflow;
the division happens in floating point after the overflow, so it never helped.

**Root cause.** NumPy keeps the type of its operands: `int16 * int * int16` is `int16`, and wraps without a warning.

**Reproduction.** `tools/audit_repro.py cf01`; `tests/test_scene_math.py::test_the_example_of_the_audit_is_60`.

**Before.** −25.668 for a true 60.0. A hard cut between two saturated shots scored below the threshold and was missed, so a
run of frames given to a temporal engine could span two shots. A negative score was indistinguishable from "unexamined", so
those frames were examined again on every start.

**Correction.** `difference()` promotes to 32 bits before multiplying. The mathematical definition is unchanged; results are
identical to the old ones wherever the old ones did not overflow. `Scenes.record()` refuses a number that no comparison can
produce (negative, above the maximum, NaN, infinite) with an error instead of storing or clamping it, and a cache file that
holds such numbers is not used. The cache file is now `scenes-2.npy`.

**After.** 60.0. 2,000 random pairs agree with an independent calculation in Python integers and `fractions.Fraction` to
within 1e-9. The hard cut is found; a fade and steady motion between strong colours are still not cuts.

**Commit.** `c653566`.

**Regression tests** (`tests/test_scene_math.py`, 15 functions, 37 cases with parameters): `test_the_example_of_the_audit_is_60`,
`test_the_same_picture_differs_by_nothing`, `test_grey`, `test_hue_goes_around`, `test_full_saturation_never_overflows`,
`test_random_pictures_against_exact_arithmetic`, `test_the_largest_possible_difference_is_in_range`,
`test_a_cut_between_strong_colours_is_found`, `test_a_fade_and_steady_motion_between_strong_colours_are_no_cut`,
`test_frames_that_do_not_differ_still_count_as_examined`, `test_a_number_that_cannot_be_right_is_refused_and_not_hidden`,
`test_what_an_older_version_examined_is_not_trusted_and_not_deleted`, `test_a_damaged_file_means_examining_again`,
`test_reconstruction_stops_at_a_cut_between_strong_colours`,
`test_results_made_across_a_cut_that_was_missed_are_kept_but_not_used`.

**Remaining limitations.** Scene detection is still a threshold on one number per pair of frames. A cut between two shots
that look alike can still be missed, and nothing in this phase changes that. Its consequence is now visible: the report of a
job lists the cuts that were found.

**Compatibility.** Old `scenes.npy` files cannot be repaired, because nothing in them says which numbers overflowed. They are
left on disk untouched and no longer read; each video is examined once more (a fraction of a second to a few seconds).
Result identities were deliberately **not** changed: a finished run is named by its first and last frame. A run that crossed
a cut which is found only now no longer matches what is planned, is not used, and is made again; its files stay on disk and
are listed in Storage. Results that never crossed such a cut are used as before.

**Performance.** One comparison: 37 to 39 µs before, 46 to 47 µs after (this computer, two runs of nine each). A two-hour
video at 24 frames per second has 172,800 comparisons: about 1.5 s more, once. Examining 360 frames, decoding included, took
1.20 s before and 1.21 s after.

---

## CF-02: an incomplete export could be saved as finished

**Original finding.** Severity: High. `src/cleanframe/pipeline/export.py` compares the number of frames in the output with
the number that were written. If the decoder passes over a frame, both agree. The timing check ran only when the counts
matched the source; otherwise the export was accepted with a note.

**Affected source (audited commit).** `pipeline/export.py` lines 405 to 419 (the final check): `len(new) != wrote.frames`
compares the file with itself; `if wrote.frames == stop - start:` guards the timing check; the `elif` only appends a note.

**Independent investigation.** Confirmed with a real file: 60 frames of HEVC with one damaged packet. FFmpeg's decoder returns
no picture for eight frames (22 to 25 and 27 to 30) and reports no error. The audited version saved 52 frames as a finished
export, with the note "The source has 60 frames but only 52 could be decoded", and for an export of a part of a video not
even that. Also found: nothing recorded *which* source frame each written frame was, so duplicates, reordering and a wrong
picture at the right time could not be noticed at all; and two different decoder behaviours had to be told apart (passing
over damage silently, and giving up with an error).

**Root cause.** The check asked "does the file contain what I wrote?" and never "did I write what was asked for?".

**Reproduction.** `tools/audit_repro.py cf02`.

**Before.** `the source has 60 frames, and the export was saved with 52`.

**Correction.** New module `pipeline/integrity.py`. Every frame handed to the encoder is recorded against its source frame.
Two modes:

- **Strict, the default.** The export stops at the first frame that is missing, repeated or out of order. Nothing is saved,
  an existing file with that name is left alone, finished AI results are kept, and the message names the frames.
- **Recovery, chosen for one export.** A box in the export dialog that is never remembered, "Export what can be read" on a
  refused job in the queue, or `--recover` on the command line. It writes what can be decoded at its original times, keeps
  the sound in step, and reports exactly which frames are missing. The job is shown as "saved with frames missing", with the
  state *completed with warnings*, never as a plain success.

The final check goes through the recorded mapping and has a state for each part: frame count, order, the time of every frame
in the source's own time base, sampled pictures, picture size and orientation, sound, subtitles, chapters. Variable frame
rate, fractional rates, non-zero first timestamps, exports of a part and stream copy are covered.

**After.** `refused: The video is damaged: frames 22 to 25 could not be read, so the export would not be complete.`

**Commit.** `cd6952f`.

**Regression tests** (`tests/test_export_integrity.py`, 21 functions): `test_a_healthy_video_passes_every_check`,
`test_strict_refuses_a_video_with_lost_frames` (first, middle, last, consecutive), `test_99_of_100_frames_is_not_a_finished_export`,
`test_recovery_leaves_out_what_is_lost_and_says_exactly_what`, `test_sound_stays_in_step_when_frames_are_missing`,
`test_repeated_and_swapped_frames`, `test_a_frame_at_the_wrong_time_is_found_although_none_is_missing`,
`test_a_wrong_picture_is_found`, `test_unusual_but_healthy_timing_passes`, `test_copying_the_pictures_is_checked_too`,
`test_an_existing_file_survives_a_failed_check`, `test_stopping_while_the_file_is_checked_saves_nothing`,
`test_recovery_of_a_healthy_video_is_a_plain_success`, `test_a_decoder_that_passes_over_damage_silently`,
`test_a_decoder_that_gives_up_on_damage`, `test_words_for_people`, `test_the_window_refuses_and_then_recovers_when_asked`,
`test_recovery_is_asked_for_each_export`, `test_the_dialog_never_suggests_recovery`,
`test_only_a_recoverable_failure_can_be_recovered`, `test_the_command_line`. Also `tests/test_audit_findings.py::test_the_finding_is_gone[cf02]`.

**Remaining limitations.**

- "The right picture" is checked on eight sampled frames (the first and the last among them), not on every frame: comparing
  every picture would decode the whole export a second time. Count, order and time are checked for every frame.
- A frame that the decoder returns *damaged but present* (a picture with visible corruption and no error) is a frame as far as
  CleanFrame can tell. This is true of every player as well.
- With stream copy the pictures are not decoded at all, so the picture check is *not applicable* there and says so.
- Sound is compared by counting its packets and their times, not by listening to it.

**Compatibility.** A video with undecodable frames that exported with a note before is now refused until recovery is chosen.
That is the one case in this phase where something that used to go through now needs a decision; see the behaviour document.
Export options, codecs, containers, subtitles, chapters, rotation, colour tags, bit depths: unchanged.

**Performance.** The record while writing is one small tuple per frame and does not show: encoding 480 frames in 4K took
10.83 s before and 10.80 s after. The check of the finished file compares eight pictures where it compared two, and takes
1.59 s instead of 0.56 s for that file. A whole export of it took 19.3 to 19.6 s before and 20.4 to 21.4 s after; an export of
a quarter is unchanged. See [PHASE_1_4D_VERIFICATION.md](PHASE_1_4D_VERIFICATION.md#speed-and-memory).

---

## CF-03: another frame silently stood in for an unreadable one

**Original finding.** Severity: Medium. `src/cleanframe/pipeline/reconstruct.py` contains `crops[i] = crops[near]`: when a
frame an engine needs cannot be read, a neighbour is used, and nothing records or reports it.

**Affected source (audited commit).** `pipeline/reconstruct.py` line 507.

**Independent investigation.** Confirmed with the damaged HEVC file of CF-02: the reconstruction finished, and neither the
job's summary nor the stored results mentioned the eight frames. The audited code also took the nearest readable frame at
*any* distance and without regard to scene cuts inside the run. Every other place where frames reach an engine was read:
the padding that temporal engines add at the ends of a run is part of their normal algorithm, uses frames that were really
decoded, and is a different thing; it is left alone and produces no warning.

**Root cause.** A recovery path written to keep long jobs alive, with no bookkeeping.

**Reproduction.** `tools/audit_repro.py cf03`.

**Before.** `what the job says about stand-ins: None entries; what the finished results say: 0 entries`.

**Correction.** Each stand-in is recorded with the frame asked for, the frame used, the distance, the reason, the area and
the run: in the job's summary, in the head of the finished result and in its file name (`-sN.run`), so it is known after a
restart without opening every file. A stand-in comes only from the same run and the same known scene, the earlier of two
equally near frames, and at most 5 frames away by default. Beyond that the reconstruction stops and names the frames.
The limit is a setting of the project ("Bridge unreadable frames"). "Only from frames that can be read" (strict input)
refuses stand-ins and does not use results that were made with them; those stay on disk and count again when it is switched
off. The preview and export messages, the Results panel and the job's report say how many frames and which.

Why 5: the engines that look at several frames fill each one from the five before and the five after it, and from a few
far ones (`NEIGHBOURS` in `backends/propainter.py` and `backends/sttn.py`). A stand-in at most five frames away is
therefore a picture the engine looks at closely for that frame anyway. One from farther away would be shown to it as a
close neighbour although it is not one. The number follows from how the engines are used here; it remains a judgement,
which is why it is a setting.

**After.** `what the job says about stand-ins: 8 entries; what the finished results say: 8 entries`, with each pair listed.

**Commit.** `3c0e091`. The report of Milestone H (`fc04cc8`) shows them per area.

**Regression tests** (`tests/test_input_integrity.py`, 16 functions): `test_stand_ins_are_what_the_engine_gets_and_what_is_written_down`,
`test_a_frame_of_another_scene_never_stands_in`, `test_too_far_is_refused_and_the_limit_can_be_changed`,
`test_a_run_of_which_nothing_can_be_read`, `test_strict_refuses_stand_ins_and_names_the_frames`,
`test_strict_does_not_use_results_made_with_stand_ins`, `test_what_was_written_down_is_there_after_starting_again`,
`test_only_the_affected_runs_are_made_again`, `test_a_quick_check_of_one_frame_says_it_too`, `test_run_names`,
`test_choosing_stand_ins`, `test_the_setting_travels_with_the_project`, `test_the_window_tells_and_offers_to_do_it_again`,
`test_healthy_videos_give_no_warnings`, `test_a_healthy_video_shows_nothing_of_this`, `test_the_film_says_which_frame_is_which`.

**Remaining limitations.**

- "The same scene" means the same scene *as detected*. A cut that scene detection missed does not stop a stand-in.
- Results made by 1.4C or earlier carry no record. They are used as before and the report calls their input *inconclusive*
  ("made by a version that did not write this down"), not passed.
- A version older than 1.4D does not know the `-sN.run` names and ignores such results; it makes them again.

**Compatibility.** The 5-frame limit is new. A damaged video whose gap is longer than that, which reconstructed silently
before, now stops with the frames named; raising the limit in the project restores the old behaviour, now recorded.
No model, parameter or resolution is changed to work around missing input.

**Performance.** None measurable on healthy video: the bookkeeping only runs when a frame is missing.

---

## CF-04: two windows could take over the same abandoned queue

**Original finding.** Severity: Medium. `src/cleanframe/desk/keep.py` finds queue files with a pattern, and takes an abandoned
one by renaming it to `original.json-NEWOWNER`. The renamed file still matches the pattern and still names the dead owner.
Two overlapping recoveries could both restore the same job.

**Affected source (audited commit).** `desk/keep.py` line 93 (`glob("*.json*")`), lines 114 to 116 (the rename), lines 126 to
127 (renaming back).

**Independent investigation.** Confirmed with two real processes started together: both ended with `job-1` and `job-2` in
their own lists on disk. The window was wider than the report said: between the rename and the moment the taken jobs were
written into the taker's own list, the taker could itself die, and the file then looked abandoned again with the *first*
dead owner's number in it.

**Root cause.** Ownership was a file name and a process number read from the file, and taking over was several steps with
nothing holding them together.

**Reproduction.** `tools/audit_repro.py cf04` (two processes and a barrier).

**Before.** `the first window has ['job-1', 'job-2']; the second window has ['job-1', 'job-2']`.

**Correction.** Each window holds an operating-system file lock beside its list for as long as its process lives
(`desk/lock.py`: `msvcrt.locking` on Windows, `flock` elsewhere). The system releases it when the process ends, however it
ends. To take a list over, a window must get that lock, writes the jobs into its own list on disk, and only then removes the
old one; nothing is renamed. One window at a time does this (a second lock held for the duration), so the two copies that a
crash can leave are found together and each job is counted once. A window that cannot write keeps what it took in memory
until it can. Several windows, each with its own queue, work as before: **nothing limits CleanFrame to one instance.**

**After.** `the first window has ['job-1', 'job-2']; the second window has []`.

**Commit.** `f0a9864`.

**Regression tests** (`tests/test_queue_recovery.py`, 12 functions, real processes that start together or stop at chosen
points): two and six windows at once, a death at each of five points during the take-over, an owner that is still open, a
reused process number, a damaged list with a good backup, a full disk, repeated opening and closing, two windows writing at
the same time. All of them run on Windows and on Linux. (With the audited source four are skipped with a reason: that version
has no such point to stop at, or only a process number to go by.)

**Remaining limitations.**

- A 1.4C window and a 1.4D window that recover the same dead queue at the same moment are not protected from each other: the
  old version takes no lock. Lists written by old versions are still judged by process number and start time, as before.
- File locks on some network file systems are advisory or unreliable. The queue folder is on the local disk by default.

**Compatibility.** The queue file format is unchanged and old lists are read. New `.lock` files appear beside the lists and
are removed when their list is.

**Performance.** One lock per window at start. Together with CF-05: saving a queue of 60 jobs took 9.7 ms before and 13.8 ms
after, saving and restoring it in a new program 22 ms and 29 ms, and a start with 60 jobs in the queue 2.02 s and 2.06 s.

---

## CF-05: a queue that could not be saved said nothing

**Original finding.** Severity: Medium. `src/cleanframe/quick/work.py` did `try: keep = Keep(paths.queue_dir()) except
OSError: keep = None` and went on with a queue in memory only. The result of the last save when closing was not checked.

**Affected source (audited commit).** `quick/work.py` lines 65 to 68; the closing path in `quick/studio.py`.

**Independent investigation.** Confirmed: with a queue folder that cannot be created, a job waited, nothing was on disk, the
window showed nothing, and it closed without a word. Also found: later write failures (disk full, folder removed) were
logged and otherwise invisible; opening a video failed outright when the queue folder could not be made; and the backup
copy of the list was written in place, so a failure half-way could damage it.

**Root cause.** "No place to save" was represented as "no saving", and failures of a background save had nowhere to go.

**Reproduction.** `tools/audit_repro.py cf05`.

**Before.** `what the window says about it: nothing; closing: closed without a word`.

**Correction.** The queue always has a place it tries to write to and knows three states apart: saved; latest changes not
saved (the list from before is still on disk); never saved since the window started. While jobs would be lost, the queue
panel, the status bar and the batch sheet say so, with three choices: try again, keep the queue in another folder
(remembered; "usual place" goes back), or go on without saving. Work is never blocked: a job whose project copy cannot be
kept with the queue runs from a temporary copy. Writing is tried again every 20 seconds and the warning ends by itself when
it works. Closing writes the final list first; if that fails and jobs would be lost, a question offers to try again, go
back, or close without saving. With an empty queue, or one that holds only finished jobs, nothing is asked. A failed write
leaves the last list and its backup byte for byte as they were.

**After.** The window says "The queue cannot be saved at all, so 1 job would be lost if CleanFrame closed. Work goes on…",
with the reason and the folder, and asks before closing.

**Commit.** `8885eae`.

**Regression tests** (`tests/test_queue_persistence.py`, 17 functions, 20 cases): the folder cannot be made, is missing, or
cannot be written; no room for the very first save; writing fails later and comes back by itself, with the earlier list
intact; nothing is said about an empty queue; each of the three choices; closing with waiting jobs, with nothing to lose,
after trying again, after "go on without it"; a window that starts where no queue folder can be made; jobs from last time
that cannot be taken into this window's list.

**Remaining limitations.**

- After "keep the queue in another folder", the old folder may still hold the list from before the failure. It is found
  again and taken over the next time that folder can be read; jobs are not duplicated, because a taken list is removed.
- The question on closing is new. It appears only when unsaved jobs would be lost.

**Compatibility.** A new setting names the chosen queue folder; without it the usual place is used. Queue format unchanged.

**Performance.** One retry every 20 seconds while a failure lasts; nothing otherwise.

---

## CF-06: the isolation guard did not follow links

**Original finding.** Severity: Medium. `src/cleanframe/guard.py` compares normalised absolute paths as text. A symbolic link
that points into a protected folder was not recognised. Earlier in the project a benchmark had modified the owner's real
preferences, which is why this guard exists.

**Affected source (audited commit).** `guard.py` lines 32 to 39 (`forbidden`): `path == f or path.startswith(f + os.sep)`.

**Independent investigation.** Confirmed with a Windows junction, which needs no special rights: overwriting, creating and
deleting through it all went ahead. Wider than reported:

- calls that name a path relative to an open folder (`dir_fd`) were judged by the relative name alone;
- `os.open` reports its `dir_fd` nowhere, so the audit event could not be used for it;
- Python reports "no folder" as a negative number in some events, which had to be told apart from a real one;
- several operations were not watched at all (copies, hard links, junction creation, `chown`, extended attributes,
  temporary files, SQLite, archives, `_winapi.CreateFile`);
- a child process started with an environment that leaves `CLEANFRAME_KEEP_OUT` out had no protection at all;
- Qt writes PNG files by itself, so "Save frame as" was never seen by the guard.

**Root cause.** A path as written is not the place it leads to.

**Reproduction.** `tools/audit_repro.py cf06` builds a made-up profile with recognisable files, a junction (Windows) or
symbolic link (elsewhere) to it, and tries three changes in a child process. It never touches real data.

**Before.** `overwrite a file through a junction: DONE, the protected folder changed` (and the same for creating and deleting).

**Correction.** A path is judged twice: as written, and as the physical place it leads to with every link and junction
followed for the part that exists. That covers links to links, a link to a folder above, relative paths, files that do not
exist yet, the `\\?\` form and short names on Windows, differing case where the system ignores case, and a protected folder
that is itself a link. `dir_fd` calls are resolved; `os.open` is wrapped for that purpose. More operations are watched.
Starting a program without the variable in its environment is refused. Pipes and other devices are never followed, because
resolving them would open them. `studio.save_frame` asks the guard before Qt writes.

A second, independent check was added, because the guard cannot see everything: `tools/isolated.py` records name, size,
time and rights of everything in the real data folders when a run starts and compares when it ends. A difference prints
`PROTECTED DATA CHANGED` and ends the program with exit code 3. It shares no code with the guard.

**After.** `refused`, three times; the made-up profile is byte for byte as before.

**Commits.** `9dedeff`; test corrections for Linux and for GitHub's Windows in `fc04cc8` and `4551933`.

**Regression tests** (`tests/test_isolation_links.py`, 15 functions, 219 cases on Windows): 26 kinds of change through 7 other
names for the folder (symbolic link, junction, three links deep, a link to the folder above, relative, upper case, `\\?\`);
calls from an open folder; child processes started four ways; FFmpeg writing by itself; the snapshot noticing a change the
guard did not make; pipes still working; reading models and writing elsewhere still allowed. All on made-up profiles under
the test's temporary folder.

**What ran where.** This Windows account may not create symbolic links, so the 26 symbolic-link cases are skipped here with
that reason; junction cases run. The 22 `dir_fd` cases need POSIX. All 48 run on the Linux runner in CI and pass.

**Remaining limitations.** The guard is a net under tests and tools, **not a security boundary**, and the code and
[DEVELOPMENT.md](../../DEVELOPMENT.md#what-the-guard-sees-and-what-it-does-not) say so with the whole list: native libraries
that write by themselves, other programs, a hard link from outside to a protected file, network shares and other names for
the same drive (`subst`, `\\?\GLOBALROOT\…`, volume names), files opened before the folders were named, a link swapped in
between check and use, memory-mapped writes. The snapshot exists for exactly these, but it reports afterwards, cannot undo,
and cannot tell who made a change: using the installed CleanFrame while a tool runs looks the same.
One limit is pinned by a test so that it is not forgotten: `test_what_python_cannot_see_the_second_check_finds` lets
FFmpeg write into the made-up profile, expects the guard not to notice, and expects the snapshot to name the new file.

**Compatibility.** The guard is only active when `CLEANFRAME_KEEP_OUT` is set, which the app never does by itself. The
installed application is unaffected.

**Performance.** Only in tests and tools. Resolving the physical path costs one `realpath` per watched call; the list of
protected folders is cached for a second.

---

## CF-07: a file could be replaced between "is the name free?" and the rename

**Original finding.** Severity: Low. On POSIX, when hard links are not available, `export.py` did `if out.exists(): raise
FileExistsError` and then `os.rename(partial, out)`. A file created in between is replaced although replacing was not
agreed to.

**Affected source (audited commit).** `pipeline/export.py` lines 168 to 179.

**Independent investigation.** Confirmed by reading and, on Linux, by a test that creates the file exactly between the two
steps. Not reproducible on Windows: `os.rename` there refuses an existing name in every version, which the tool says instead
of reporting "ok". Wider than reported: `out.exists()` is false for a symbolic link that leads nowhere, so such a link
counted as a free name and was replaced as well; and when the final name could not be given at all, the finished, verified
video was deleted with the other temporary files.

**Root cause.** Check, then act.

**Reproduction.** `tools/audit_repro.py cf07` on Linux (CI runs it with both sources).

**Before.** On Linux, with links unavailable: the other program's file is gone and the export is in its place.

**Correction.** Without "replace", the name is always taken by a step that fails if the name exists: Windows, `rename`, as
before; Linux, `renameat2` with `RENAME_NOREPLACE`; otherwise a hard link followed by removing the first name; and where
there are no links (FAT, some network storage), the name is reserved with an empty file made with `O_EXCL`, and the video
is moved onto it only while it is still that empty file. A taken name gives the next number, as before. Explicit replacing
is unchanged. If the name cannot be given at all, the video stays in the folder under its working name and the error says
which file that is.

**After.** The other program's file is intact, the export has the next free name.

**Commit.** `01b5a97`; a timing correction in its test in `fc04cc8`.

**Regression tests** (`tests/test_export_publish.py`, 18 functions): every way the system offers, with a file appearing right
before the decisive step; eight real processes publishing under one name at once; links refused in five ways; failing
clean-up; missing permission; being cut off half-way. The five POSIX-only ways are skipped on Windows with that reason and
pass on Linux in CI.

**Remaining limitations.**

- On a file system with neither `renameat2` nor hard links, one instant remains: a program that replaces the reserved empty
  file with its own between the last check and the move loses that file. No portable call closes this.
- macOS has `renamex_np` for this; it is not used, so macOS takes the hard-link way. CleanFrame is not built for macOS.
- An export that is cut off after its name was reserved and is started again gets the next number, "(2)".
- A video kept under its working name after a failed naming is not removed automatically.

**Compatibility.** Windows behaviour is unchanged. On Linux the result is the same file under the same name, by another call.

**Performance.** None measurable: one system call per export.

---

## Found on the way

| | What | Where it was fixed |
|---|---|---|
| 1 | The final check of an export compared the output with what was written, never with what was asked for, for exports of a *part* of a video as well; those did not even get the note | `cd6952f` (CF-02) |
| 2 | A finished, verified export was deleted when its final name could not be given | `01b5a97` (CF-07) |
| 3 | Running out of GPU memory and continuing with shorter runs or smaller pictures was only visible in the log; the number of pictures compared after an export was reported from the plan, not from what was compared | `fc04cc8` (reports) |
| 4 | The backup of the queue list was rewritten in place | `8885eae` (CF-05) |
| 5 | Opening a video failed when the queue's folder could not be created | `8885eae` (CF-05) |
| 6 | The test runner hid the graphics card from every test file but one, so the three AI tests of the visual regression skipped themselves and the total said 999 passed where 1002 could run | the last commit of the phase; see the verification document |
| 7 | `tools/measure.py` read a queue back in the program that had just written it, which CF-04 now forbids; the measuring program was corrected, not the rule | the same |

Two test failures on Linux that have nothing to do with this phase were seen in the informational run of the whole suite and
are recorded in [KNOWN_ISSUES.md](../../KNOWN_ISSUES.md): `tests/test_components.py::test_remove` and
`tests/test_setup.py::test_stop_and_continue`. CleanFrame for Linux is not released.

## Commits

| Commit | |
|---|---|
| `c653566` | CF-01 |
| `cd6952f` | CF-02 |
| `3c0e091` | CF-03 |
| `f0a9864` | CF-04 |
| `8885eae` | CF-05 |
| `9dedeff` | CF-06 |
| `01b5a97` | CF-07 |
| `9d8de65`, `62f54de` | A Linux job in CI for what depends on the system |
| `fc04cc8` | Reports (Milestone H) |
| `4551933` | Test corrections after the first runs on GitHub |
| `acb0f9b` | Visual regression framework (Milestone I) |
| `928fc35` | Reports: quality setting by its name, duration |
| `5f5c12c` | The seven reproductions as tests, and in CI against the audited code |
| `b85fc75` | Visual regression: full-size baseline, the control for cuts, results |
| `32ab709` | Tools: `measure_integrity.py`, `walkthrough.py` |
| `17009ca` | Version 0.4.0-preview.3, user documentation |
| the last commit | Test runner, verification document, these documents: see `git log e62e76e..phase-1.4d` |
