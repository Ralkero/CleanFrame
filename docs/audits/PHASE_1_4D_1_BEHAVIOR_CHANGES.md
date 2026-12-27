# Phase 1.4D.1: what changed in behaviour

Everything that CleanFrame does differently at the end of branch `phase-1.4d.1` compared with the audited commit
`427ebd2c53d9737747827ce0150f0bde24ebf505` (0.4.0-preview.3), by category. Where nothing changed, that is stated. The
reasons are in [PHASE_1_4D_1_CORRECTIVE_AUDIT.md](PHASE_1_4D_1_CORRECTIVE_AUDIT.md).

**Not introduced, in any form:** classification or moderation of what a video shows; filtering by subject; anything specific
to watermarks; reductions of reconstruction quality; substitution of one AI model for another; limits on the videos that
are supported; telemetry or reporting to anywhere outside the computer; new confirmation dialogs (one existing question was
reworded, see [Confirmation dialogs](#confirmation-dialogs)).

## By category

### Application defaults

- `export()` in `pipeline/export.py` no longer replaces an existing file unless told to (`replace` was `True` by default
  and is `False`). Both windows always said which they meant; the classic window and the command line did not, and so
  replaced silently. **Why:** CF-10 and the review of its paths; a default must not grant a permission.
- Nothing else. The stand-in limit (5), strict input (off), encoder, quality and every other default are as they were.

### Processing settings

Unchanged. No setting was added, removed or renamed. `strict_input` and `stand_in_limit` (both from 1.4D) now also decide
which finished results are used, see below.

### Inference eligibility

Unchanged for fresh work: which frames an engine is given, and when a stand-in is allowed, is the rule of 1.4D.

### Reconstruction cache compatibility

Changed (CF-09). A finished result is used only if `Piece.admits` allows it under the project's two settings:

| Setting | Kept out |
|---|---|
| Strict input on | Results in which a frame stood in; results that do not say (versions before 0.4.0-preview.3); results whose record cannot be read. Quick checks included, which the audited version let through |
| Stand-in limit N > 0 | Results in which a frame stood in from more than N frames away, or across a scene cut found since; results whose record cannot be read |
| Stand-in limit 0 | As for N, and results that do not say whether a frame stood in |

A result that is kept out stays on disk and counts again when the setting is changed back. It is replaced when a job has
made the same stretch again and the new result is on disk, as "render again" always replaced a result; the new one counts
wherever the old one did (test B21). Changing either setting never deletes anything and never invalidates results that
the rule does not concern.

**Previously succeeded, now makes work again or fails:** a job that the audited version answered from a result that the
settings forbid now makes those frames again, or, if the video still cannot be read there, fails with the frames named and
the way on (raise the limit, or switch strict input off). That is the purpose of the settings.

### Legacy result handling

Changed, as in the table: results of versions before 0.4.0-preview.3 are used as ever under the default settings, and kept
out under strict input or a limit of 0. The report counts them ("runs without a record").

### Scene detection

Unchanged.

### Mask processing

Unchanged.

### Model selection

Unchanged. No engine, weight file or choice of model was touched.

### Automatic quality reduction

Unchanged. The rules by which an engine works at a smaller size when memory is short are those of 1.4C.

### Export recovery

- A recovery export that **copies** the pictures (no encoding) of a video in which a time occurs twice is refused, with the
  way on (choose a codec). The audited version wrote all pictures, recorded one fewer and passed every check (found with a
  real file while working on CF-13). **Why:** a copy cannot leave a picture out, so its record would be wrong.
- Otherwise unchanged: what is left out, and how the sound follows, is the rule of 1.4D.

### Export publication

Changed (CF-10):

- Where the system has no single step that takes a name only if it is free, the video is copied into a newly created file
  (`O_EXCL`) through its handle, and compared. The audited version reserved the name, looked whether it still owned it, and
  renamed onto it.
- A file that is complete and checked is renamed to `<name>.finished-<id>.<ext>` before it gets its final name, and the
  queue records it at once. From then on it is never deleted by CleanFrame: not when naming fails, not at the next start,
  not when the job is taken off the list (the user is told where it stays).
- A video that could not be named can be saved later, under the same or another name, without decoding, reconstructing or
  encoding anything ("Try again", "Save elsewhere…" on the job).

**Previously succeeded, now a failure of its own kind:** none that succeeded. What the audited version *lost* (a finished
video, when no name could be given) is now kept and reported as "finished, not saved under its name".

**Previously failed as "stopped", now otherwise:** an export that is stopped, or whose engine ends, after the video was
checked ends as done (if it had its name) or as failed-with-a-kept-video (if not), not as stopped. **Why:** "stopped" let
the finished video be forgotten.

### Replacement permissions

- The default, above.
- The command line has a new flag `--replace` for `clean`. Without it an existing output file and its project file are
  kept and the new ones get a number. **Previously succeeded, now different:** `CleanFrameWorker clean in.mp4 out.mp4`
  run twice wrote over `out.mp4`; it now writes `out (2).mp4`.
- The classic window passes its dialog's answer on. **Previously:** it replaced whatever the dialog had said.
- "Save elsewhere" replaces only a name the file dialog asked about, not a name the queue numbered afterwards.

### Job identity

Changed (CF-11). Two requests are one job only if a checksum over everything that decides what the job makes and what it
may do is the same. New in it, compared with what `Queue.twin` compared before: leave to replace, leave to drop frames,
cleaned or as it is, encoder and quality, which finished runs are made again, the paint, protection and repair settings of
every area the job is given (also the neighbours' and the locks), engine, device, memory limits, the rule for unreadable
frames, and the video by content, place, size and date.

**Previously merged, now two jobs:** any two requests that differ in one of these. The second one is queued instead of
being answered with "already in the list".

### Queue persistence

Changed (CF-08). "Saved" means the list and every unfinished job's copy of the project are on disk and whole. A copy that
could only be made in a temporary folder leaves the job in the list, visibly not saved, and every save tries again.

**Previously silent, now a warning:** a queue folder that takes the list and not the copies. The window names the jobs;
closing asks, and offers another folder.

**Previously ran, now refused:** a job whose copy of the project is missing, shorter, or not the bytes the list names is
restored as failed with that reason instead of being run from whatever is there.

### Snapshot storage

- A job's copy is written once and never replaced. A second copy of the same job (after "refresh") gets a name with a part
  of its checksum: `<job>.<12 hex>.cleanframe`.
- A copy is removed only when no list and no backup of a list names it.
- Lists of exceptional records that a report cuts off after 60 entries are written whole to `<job>.records` beside the list.

### Queue serialization

- List format 2 (was 1): each unfinished job names its copy with size and SHA-256. Format 1 is read; its copies are described
  on first use. **Compatibility:** 0.4.0-preview.3 and earlier show a format-2 list as "left by a newer version" and do not
  run its jobs; they do not damage it.
- Each job carries its identity (version 2), what was asked (`asked`), and for a finished export that waits for a name
  where it is and what it should contain.
- A list written by this version before the review of its paths (identity version 1, never released) is read; such jobs are
  "the same as no other" until they are queued again.

### Project serialization

Unchanged. Project files of 0.4.0-preview.3 open as they are (walkthrough step 56), and this version's open there.

### Diagnostic reporting

Changed (CF-12). One record (`integrity.Frames.report`, format 2) and one place that words it (`integrity.findings`).

- Three checks that were one: every frame asked for is in the file (`source`), what reading brought (`decoding`), every frame
  given to the encoder is in the file (`frames`). A fourth is new: the file got its name (`publication`).
- Each check says what it rests on: counted, every frame, a sample of n of m pictures, measured at n places, or nothing.
- **Previously "passed", now not:** a recovery export in which the decoder refused a piece and every frame still came
  ("completed with warnings": the piece is told); "Every frame is in the file" with frames missing (the check about the
  frames asked for does not pass); sound that is silent where it is listened to (inconclusive).
- Records of the format before are read for what they say, in the words of what that version checked.
- A frame check says when another frame stood in, also when the picture was made earlier.

### Timestamp indexing

Changed (CF-13). The list of frames is as it was: each time once, in order. Beside it the index now keeps an audit of what
the file gave before the list was made (`FrameIndex.audit`). Healthy files are read the quick way as before.

- **Previously opened without a word, now a warning:** a video in which a time occurs twice, or pictures come out of order.
- **Previously "no readable frames", now its own reason:** a video whose pictures have no times at all.
- Every picture of a source is decoded to establish the facts only when the file's own list cannot answer (it shows a time
  twice or missing, or an order no codec produces).

### Validation thresholds

Unchanged in number: the allowed timing difference, the picture comparison and the sound comparison are those of 1.4D.
Added checks without a threshold (they are exact): the number of pictures in the new file, decoded and stored, is the
number written; none shares a time, lacks one or is out of order. With a codec that reorders pictures the new file is
decoded once more for this, which takes time (see the verification document).

### Regression benchmark behavior

Changed (CF-14). With `--baseline`, every planned case is accounted for; exit codes 3 (incomplete) and 4 (no comparison
possible) are new; `--allow-partial-baseline` and `--cross-hardware` are new and give PARTIAL, never passed. A baseline
is checked before anything is measured. `--resume` holds kept cases to the exact checks. The allowed differences are
unchanged. Without `--baseline` the tool does what it did.

**Previously ended with 0, now with 3 or 4:** a run against a baseline of other cases, of another graphics card, or of
a file that is not there.

### User-facing warnings

New or reworded, each for a reason given above:

- Queue: "… is not saved" with the jobs named and which part is missing; on closing if the last save fails.
- Results: which finished results the settings keep out and why, beside the results and in the report.
- Export: "Finished, not saved under its name" with the place of the kept video; "There already was a file named …".
- Video: times twice or out of order; no times at all.
- Report: what each check rests on; "not to be had" for uncut lists of jobs done before this version.

### Confirmation dialogs

None added. The question on closing with unsaved jobs (1.4D) now names the jobs and has a third answer, "Keep the queue in
another folder". The classic window's export dialog is unchanged; its answer about replacing is now honoured.

### Existing compatibility

- Projects: unchanged, both ways.
- Finished results: all are kept. Results of 0.4.0-preview.3 are used as they are (step 57). Older ones as in the table.
- Queue: lists of earlier versions are taken over (format 1 → 2). The other way: an earlier version leaves a format-2 list alone.
- Exported files: unchanged in content. Verified per engine by the visual regression comparison with the baselines of 1.4D.

### Platform-specific functionality

- Windows: publication is the system's one-step rename, as before.
- Linux: `renameat2`, then links, as in 1.4D; the last fallback is new (above).
- The Linux test job requires this phase's tests and reproductions. Two tests that failed there in the informational job
  were corrected at their cause (one asserted Windows' file locking, one raced a download).
- Known gap, deferred: on Linux an AI engine that is in use can be removed (the open files stay readable; CleanFrame does not
  notice). The Linux build is unreleased.

## Intentional differences between the two windows

| | New window | Classic window |
|---|---|---|
| Queue | yes | no (as before) |
| A finished video that could not be named | kept; "Try again", "Save elsewhere…" on the job, also after a restart | kept; the message says where the file is. No button: the file can be renamed by hand |
| Reports | sheet, text, JSON | the export's message, from the same record |
| Replace | asked by the file dialog | asked by the file dialog (now honoured) |

## Previously supported behaviour that is no longer available

- Overwriting an output file from the command line without `--replace`.
- Copying the pictures (no encoding) of a damaged video in which a time occurs twice, in recovery mode.

Nothing else. No kind of video, mask, engine, preset, format or export that worked before is refused now.

## Files

`git diff --stat 427ebd2c53d9737747827ce0150f0bde24ebf505` at the commit that adds this document: 87 files changed, 14290 insertions(+), 406 deletions(-).
No file was moved or deleted.

| File | | Lines added | Lines removed |
|---|---|---:|---:|
| `.github/workflows/linux.yml` | changed | 58 | 5 |
| `CHANGELOG.md` | changed | 25 | 0 |
| `DEVELOPMENT.md` | changed | 3 | 1 |
| `KNOWN_ISSUES.md` | changed | 33 | 5 |
| `PROJECT_STATE.md` | changed | 17 | 3 |
| `docs/VISUAL_REGRESSION.md` | changed | 70 | 7 |
| `docs/audits/PHASE_1_4D_1_BEHAVIOR_CHANGES.md` | added | 359 | 0 |
| `docs/audits/PHASE_1_4D_1_CORRECTIVE_AUDIT.md` | added | 505 | 0 |
| `docs/audits/PHASE_1_4D_1_PATH_COVERAGE.md` | added | 183 | 0 |
| `docs/audits/PHASE_1_4D_1_VERIFICATION.md` | added | 575 | 0 |
| `docs/audits/evidence-1.4d.1/packaged-app-a.json` | added | 36 | 0 |
| `docs/audits/evidence-1.4d.1/packaged-app-b.json` | added | 38 | 0 |
| `docs/audits/evidence-1.4d.1/packaged-app-d.json` | added | 60 | 0 |
| `docs/audits/evidence-1.4d.1/performance.json` | added | 790 | 0 |
| `docs/audits/evidence-1.4d.1/performance.md` | added | 38 | 0 |
| `docs/audits/evidence-1.4d.1/reproductions-windows-audited-source.txt` | added | 54 | 0 |
| `docs/audits/evidence-1.4d.1/reproductions-windows-this-source.txt` | added | 175 | 0 |
| `docs/audits/evidence-1.4d.1/test-groups.json` | added | 60 | 0 |
| `docs/audits/evidence-1.4d.1/test-suite-windows.txt` | added | 35 | 0 |
| `docs/audits/evidence-1.4d.1/tests-of-the-findings-on-the-audited-source.md` | added | 9 | 0 |
| `docs/audits/evidence-1.4d.1/visual-regression-extended.md` | added | 121 | 0 |
| `docs/audits/evidence-1.4d.1/visual-regression-routine-first-attempt-against-a-record-with-other-scenes.md` | added | 141 | 0 |
| `docs/audits/evidence-1.4d.1/visual-regression-routine.md` | added | 87 | 0 |
| `docs/audits/evidence-1.4d.1/visual-regression-same-case-both-versions.json` | added | 448 | 0 |
| `docs/audits/evidence-1.4d.1/walkthrough-steps.json` | added | 858 | 0 |
| `docs/audits/evidence-1.4d.1/walkthrough.md` | added | 72 | 0 |
| `docs/ui/EXPORT_RANGE.md` | changed | 5 | 0 |
| `docs/ui/QUEUE.md` | changed | 19 | 2 |
| `packaging/test_app.py` | changed | 9 | 3 |
| `src/cleanframe/__init__.py` | changed | 1 | 1 |
| `src/cleanframe/__main__.py` | changed | 16 | 3 |
| `src/cleanframe/desk/forecast.py` | changed | 2 | 2 |
| `src/cleanframe/desk/keep.py` | changed | 94 | 4 |
| `src/cleanframe/desk/playback.py` | changed | 9 | 5 |
| `src/cleanframe/desk/previews.py` | changed | 9 | 1 |
| `src/cleanframe/desk/queue.py` | changed | 477 | 71 |
| `src/cleanframe/desk/report.py` | changed | 147 | 51 |
| `src/cleanframe/desk/results.py` | changed | 4 | 2 |
| `src/cleanframe/evaluation/regression.py` | changed | 259 | 2 |
| `src/cleanframe/media/probe.py` | changed | 136 | 11 |
| `src/cleanframe/media/reader.py` | changed | 6 | 1 |
| `src/cleanframe/pipeline/composite.py` | changed | 9 | 0 |
| `src/cleanframe/pipeline/diagnostics.py` | changed | 79 | 12 |
| `src/cleanframe/pipeline/export.py` | changed | 333 | 60 |
| `src/cleanframe/pipeline/integrity.py` | changed | 303 | 15 |
| `src/cleanframe/pipeline/reconstruct.py` | changed | 12 | 2 |
| `src/cleanframe/pipeline/resolve.py` | changed | 106 | 17 |
| `src/cleanframe/pipeline/store.py` | changed | 16 | 0 |
| `src/cleanframe/quick/attention.py` | changed | 14 | 4 |
| `src/cleanframe/quick/batch.py` | changed | 2 | 2 |
| `src/cleanframe/quick/dialogs.py` | changed | 11 | 6 |
| `src/cleanframe/quick/studio.py` | changed | 10 | 2 |
| `src/cleanframe/quick/ui/Inspector.qml` | changed | 1 | 0 |
| `src/cleanframe/quick/ui/QueuePanel.qml` | changed | 7 | 5 |
| `src/cleanframe/quick/work.py` | changed | 54 | 13 |
| `src/cleanframe/ui/dialogs.py` | changed | 2 | 1 |
| `src/cleanframe/ui/window.py` | changed | 14 | 5 |
| `src/cleanframe/worker.py` | changed | 45 | 6 |
| `tests/clips.py` | changed | 47 | 0 |
| `tests/durability_actors.py` | added | 42 | 0 |
| `tests/publish_actors.py` | changed | 6 | 2 |
| `tests/test_adversarial.py` | added | 176 | 0 |
| `tests/test_baseline_enforcement.py` | added | 547 | 0 |
| `tests/test_cache_policy.py` | added | 725 | 0 |
| `tests/test_components.py` | changed | 13 | 3 |
| `tests/test_diagnostics_truth.py` | added | 710 | 0 |
| `tests/test_export_integrity.py` | changed | 3 | 1 |
| `tests/test_export_publication.py` | added | 726 | 0 |
| `tests/test_export_publish.py` | changed | 49 | 13 |
| `tests/test_incremental.py` | changed | 9 | 1 |
| `tests/test_isolation_links.py` | changed | 8 | 0 |
| `tests/test_media.py` | changed | 9 | 3 |
| `tests/test_queue_durability.py` | added | 757 | 0 |
| `tests/test_queue_identity.py` | added | 370 | 0 |
| `tests/test_range_export.py` | changed | 4 | 1 |
| `tests/test_report.py` | changed | 18 | 5 |
| `tests/test_review_paths.py` | added | 381 | 0 |
| `tests/test_setup.py` | changed | 4 | 1 |
| `tests/test_tidy.py` | changed | 4 | 1 |
| `tests/test_timing_audit.py` | added | 545 | 0 |
| `tools/audit_repro.py` | changed | 437 | 4 |
| `tools/benchmark.py` | changed | 2 | 2 |
| `tools/measure_corrective.py` | added | 371 | 0 |
| `tools/measure_integrity.py` | changed | 1 | 1 |
| `tools/visual_regression.py` | changed | 144 | 37 |
| `tools/walkthrough.py` | changed | 2 | 1 |
| `tools/walkthrough_d1.py` | added | 1119 | 0 |

## Review of the whole diff

The whole diff against `427ebd2c53d9737747827ce0150f0bde24ebf505` was read once more at the end, file by file, with three
questions: does every change belong to a finding or to its verification; is anything changed that nobody asked for; and
is there formatting that only moves text about.

- **`src/` (29 files).** Every change is named in the categories above. Seven files have lines that differ in indentation
  only (`queue.py`, `report.py`, `export.py`, `resolve.py`, `worker.py`, and two outside `src`): in each case code moved
  into a new `try`, `with` or `if`. No file was reformatted, no import order or quote style changed, nothing renamed for
  its own sake.
- **Small changes in files that no finding names** were each checked for being needed: `desk/forecast.py`,
  `quick/batch.py` and `desk/results.py` pass the two settings of CF-09 on to the one rule instead of "strict" alone;
  `desk/playback.py` does not show a picture prepared with a result that has been withdrawn since (CF-09, in-memory
  prepared frames); `media/reader.py` counts pictures it passed over (CF-12, exports of a part); `pipeline/reconstruct.py`
  records stand-ins of results that a quick check shows without making them (CF-09); `tools/benchmark.py`,
  `tools/measure_integrity.py` and one test helper say `replace=True` where they mean to write over their own output
  (CF-10, the default changed); `tools/walkthrough.py` reads the version instead of naming 0.4.0-preview.3.
- **Not changed:** the engines, the models and their loading, scene detection, masks, the choice of working resolution,
  encoders and their settings, project files, the setup, updates, sound, the timeline, shaders. `git diff --stat` shows no
  file under `src/cleanframe/backends`, `masks`, `models` or `components`.
- **Version:** `0.4.0-preview.3` to `0.4.0-preview.4` (`src/cleanframe/__init__.py`).
- **Nothing was removed from the repository**, and no test was deleted. The tests that were changed are listed, with the
  reason for each, in the verification document.
- **No personal data:** the diff was searched for user names, home folders and names of private files before every
  commit; the walkthrough's output, which contains folders of the test run, is shortened where it is quoted.

One unintended thing was found by this review and removed: a comment that promised more than the code does (see "Comments
that promise something" in the corrective audit). Nothing else was reverted, because nothing else was found that does
not belong to a finding.
