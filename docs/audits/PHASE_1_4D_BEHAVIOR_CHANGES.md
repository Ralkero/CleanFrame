# Phase 1.4D: what changed in behaviour

Everything that CleanFrame does differently at the end of branch `phase-1.4d` compared with the audited commit
`e62e76e32bb1a51dbcb6f962b4bfae6a407c31b1`, by category. Where nothing changed, that is stated. The reasons are in
[PHASE_1_4D_INTEGRITY_AUDIT.md](PHASE_1_4D_INTEGRITY_AUDIT.md).

**Not introduced, in any form:** classification or moderation of what a video shows; restrictions on kinds of video or
picture; anything specific to watermarks; reductions of reconstruction quality; substitution of one AI model for another;
changes to model weights or to which model a setting selects; reductions of processing resolution; limits on duration,
picture size, number of frames or size of a mask; telemetry or reporting to anywhere outside the computer. The only code in
this phase that can stop a job is listed under [User-facing restrictions](#user-facing-restrictions), and each stop names
its reason and has a way on.

## By category

### Default application settings
- **New, default off:** *Only from frames that can be read* (project setting `strict_input`). Off means: as before, a
  neighbouring frame may stand in for an unreadable one, now recorded and limited.
- **New, default 5:** *Bridge unreadable frames* (project setting `stand_in_limit`): how many frames away a stand-in may be.
  Before, any distance was accepted.
- **New, default empty:** the folder of the queue, if the person chose another one after a failure (`queue_folder`), and the
  folder last used for saving a report (`report_folder`).
- No existing default was changed: engine, quality setting, expansion, feathering, context, device, export codec and
  quality, memory limits, autoplay, loop and everything else are as they were.

### Export behavior
- **Changed (CF-02):** an export in which a frame is missing, repeated or out of order is refused by default. Nothing is
  saved and an existing file is not touched. Before, it was saved with a note.
- **New (CF-02):** *Leave out frames that cannot be read*, per export, in both windows' export dialogs, on a refused job in
  the queue ("Export what can be read") and as `--recover` on the command line. Never remembered.
- **Changed (CF-02):** the final check covers every frame's presence, order and time, eight sampled pictures, size and
  orientation, sound, subtitles and chapters, each with its own state. Before: count against itself, timing only when the
  count matched, first and last picture.
- **Changed (CF-07):** without "replace", the final name is taken by a single step that cannot replace a file, on every
  system. On Windows this is the same call as before.
- **Changed (CF-07):** if the final name cannot be given, the finished video stays under its working name and the error
  names it. Before, it was deleted.
- Unchanged: codecs, quality levels, containers, stream copy, exports of a part, sound handling, subtitles, chapters,
  rotation, colour tags, pixel aspect ratio, bit depths, variable frame rate, numbering of taken names, hardware encoders.

### Recovery behavior
- **Changed (CF-03):** a stand-in frame is recorded, comes only from the same run and detected scene, and is at most
  `stand_in_limit` frames away. Beyond that the reconstruction stops and names the frames.
- **Changed (CF-04):** a queue left by a window that ended is taken over by exactly one window, under a file lock.
- **Changed (CF-05):** a queue that cannot be written is announced; closing asks before unsaved jobs are lost.
- **New (CF-02):** export recovery mode, see above.
- Unchanged: recovery of unsaved paint and settings (sessions), resuming a reconstruction after a stop or crash, repair of
  damaged result files, restart of a worker that died.

### Model selection
Unchanged. Each quality setting selects the same engine as before; an area's engine is the one chosen for it; there is no
fallback from one engine to another, before or after. The job report states the engine asked for beside the engine recorded
in the results, so that this can be checked.

### Model parameters
Unchanged. No weight file, checkpoint, precision, neighbour stride, reference spacing, iteration count or other parameter
of OpenCV fill, LaMa, STTN or ProPainter was touched. `git diff e62e76e phase-1.4d -- src/cleanframe/backends` is empty.

### Classification rules
Unchanged, and there are none: CleanFrame does not look at what a video shows.

### Processing order
Unchanged: areas, runs within an area, and the order of decode, inference, storing and blending are as before.

### Mask generation
Unchanged: paint, protection, expansion, feathering and the effective mask (`masks/`, `pipeline/shape.py`) were not
touched. The visual regression suite now measures the effective mask from outside; it does not alter it.

### Scene detection
- **Changed (CF-01):** the difference between two frames is computed in 32 bits. Scores are identical wherever the old
  ones did not overflow, and correct where they did. The threshold and the definition are unchanged.
- **Consequence:** cuts between strongly coloured shots that were missed are now found. Runs of frames no longer span them.
- **Changed:** a score that cannot be right is refused with an error instead of being stored.

### Inference inputs
- **Changed (CF-03):** the frames an engine receives are the same as before for a healthy video. For a damaged one, a
  stand-in is now chosen by a stated rule (same run, same scene, earlier of two equally near, within the limit) instead of
  "nearest at any distance", and is recorded.
- Unchanged: crop, context, colour conversion, padding at the ends of a run.

### Temporal windows
Unchanged in how they are chosen. Because cuts are found that were missed (CF-01), some runs are now shorter than before:
they end at the cut. A reduction of the window after running out of memory happens as before and is now written into the
result and the report (`what: "window"`, with the size before and after).

### Processing resolution
Unchanged. The automatic reduction after running out of GPU memory happens under the same conditions as before; it is now
written down when it happens and shown in the report as "smaller pictures", with the scale. Nothing was added that lowers
resolution, and the report check "Size the engines worked at" is *passed* only when every recorded result says full size.

### Memory-related behavior
Unchanged in what is done. New: each event (run cut in two, shorter runs, smaller pictures, nothing smaller left) is
recorded with the job and, for results, in their heads, up to 200 events per job with a count of the rest.

### Frame handling
- **Changed (CF-02):** each exported frame is tied to its source frame; see Export.
- **Changed (CF-03):** stand-ins; see Recovery.
- Unchanged: decoding, exact seeking, frame timing, blending, the guarantee that samples outside the blended pixels are
  bit-identical to the source (now also measured by `tests/test_visual_regression.py`).

### Cache identity and invalidation
- **Changed (CF-01):** the scene cache is `scenes-2.npy`. `scenes.npy` of earlier versions is left on disk and not read.
- **New (CF-03):** a result made with stand-ins has `-sN` in its file name. Older versions do not match that name and
  ignore the file.
- **New (reports):** the head of a result also holds engine, model identity, frames per run, planned scale, memory retries
  and the version that made it. `recipe.json` of an area also holds the sizing first planned. No time of day is stored:
  making the same result twice still gives the same bytes.
- **Unchanged:** `ALGORITHM` in `pipeline/resolve.py`, `FORMAT` in `pipeline/store.py`, the recipe key and the region
  digest. Results of 1.4C are found and used exactly as before. A result is no longer used in two cases only: it spans a
  cut that is found only now (it no longer matches a planned run), or strict input is on and it was made with stand-ins.
  In both cases the files stay on disk.
- Nothing is deleted by this phase, in any case.

### Project format
Unchanged (`FORMAT` in `project.py`). Two optional keys were added to the process settings (`strict_input`,
`stand_in_limit`). Older versions ignore keys they do not know; projects of older versions open with the defaults.

### Queue format
Unchanged version. A job may carry three new optional fields: `recover` (this export may leave out unreadable frames),
`only` (repeat just these runs), `details` (more about a failure). Lists of 1.4C are read. A `.lock` file now lies beside
each list; a 1.4C window ignores it, see the limitation under CF-04.

### Configuration schema
`settings.ini`: two new optional keys, `queue_folder` and `report_folder`. Nothing was renamed or removed. No environment
variable changed its meaning; `CLEANFRAME_SOURCE` (tools only) and `CLEANFRAME_KEEP_OUT_REPORT` (tests only) are new.

### Validation thresholds
| Rule | Before | Now | Why |
|---|---|---|---|
| Scene score must be a possible number | not checked | finite and from 0 to 255 | CF-01 |
| Scene-cut threshold | as is | unchanged | |
| Exported frames against requested frames | not compared | must be the same frames, in order (strict) | CF-02 |
| Time of each exported frame | compared only when the counts matched | always, through the frame mapping; tolerance unchanged (one tick of the coarser time base, at least 1 ms, plus 1 %) | CF-02 |
| Pictures compared after an export | first and last | eight, the first and the last among them | CF-02 |
| Distance of a stand-in frame | unlimited | at most 5 by default, a project setting | CF-03 |
| Visual regression | none | exact rules, and a recorded baseline with margins derived from measured spread; see [VISUAL_REGRESSION.md](../VISUAL_REGRESSION.md) | Milestone I; tests only |

### Error handling
- A refused export raises an error that says which frames, and whether recovery would help; the queue offers it.
- A failed final naming keeps the video and names it.
- A queue write failure is a visible state, retried, not only a log line.
- A scene score that cannot be right raises instead of being stored.
- A job report that cannot be assembled never fails the job; the report then says that it could not be made, and why.

### User-facing restrictions
Three things that went through silently before now stop or ask. Each exists because of a finding, and each has a way on:

| What | When | The way on |
|---|---|---|
| An export is refused | the video has frames that cannot be decoded | *Leave out frames that cannot be read* for that export |
| A reconstruction stops | an unreadable stretch is longer than the limit, or strict input is on and any frame is unreadable | raise *Bridge unreadable frames*, or switch strict input off |
| A question on closing | jobs are waiting and the queue could not be written | *Close without saving*, *Try again*, or *Go back* |

Nothing else restricts what can be opened, painted, reconstructed or exported. No confirmation dialog was added anywhere
else.

### Test isolation
- **Changed (CF-06):** the guard follows links and junctions, resolves calls from an open folder, watches more
  operations, and refuses to start a program without the protection.
- **New:** a snapshot of the real data folders before and after each tool or test run, independent of the guard; exit code
  3 if anything differs.
- **New:** `CLEANFRAME_SOURCE` runs today's tests and tools against another version's source.
- These are active only in tests and tools. The application never enables them by itself.

### Packaging
Unchanged in method, contents and installer behaviour. The version is `0.4.0-preview.3`. The new modules are plain Python
and QML inside the existing package; no dependency was added or updated (`pyproject.toml` and `uv.lock` are untouched
apart from the version).

### What is new on screen
- Queue: a report button on each finished job; a warning line while the queue cannot be saved.
- A report sheet (summary, "Worth knowing", technical details, Copy, Save as text, Save as JSON).
- Export dialogs: one box, *Leave out frames that cannot be read*.
- Project settings: *Only from frames that can be read*, *Bridge unreadable frames*.
- Results panel and messages: how many frames another frame stood in for, and which.
- The classic window has the export box and the messages. The report sheet, the queue warning and the two project
  settings are in the new window only, which is where the queue lives.

## Previously supported behaviour that is no longer available

| | Why |
|---|---|
| Exporting a video with undecodable frames without being asked | CF-02: it produced a shorter file that was presented as finished. Still possible, by choice, per export |
| Bridging an unreadable stretch of any length with one neighbouring frame, silently | CF-03. Still possible by raising the limit; always recorded |
| Scene scores cached by earlier versions | CF-01: they cannot be told apart from wrong ones. Recomputed once per video |
| Closing with unsaved waiting jobs without a question, when the queue cannot be written | CF-05 |

Nothing else was removed. Both windows, all keyboard shortcuts, all export options, batch processing, hardware
acceleration and AMD GPU support are as they were; see the verification document for how that was checked.

## Files

Made with `git diff --stat --summary e62e76e32bb1a51dbcb6f962b4bfae6a407c31b1 phase-1.4d`. No file was moved or deleted.

| File | | Lines added | Lines removed |
|---|---|---:|---:|
| `.github/workflows/linux.yml` | new | 89 | 0 |
| `ARCHITECTURE.md` | changed | 4 | 4 |
| `BUILDING.md` | changed | 1 | 1 |
| `CHANGELOG.md` | changed | 25 | 0 |
| `DEVELOPMENT.md` | changed | 47 | 2 |
| `KNOWN_ISSUES.md` | changed | 21 | 0 |
| `PROJECT_STATE.md` | changed | 22 | 2 |
| `docs/VISUAL_REGRESSION.md` | new | 328 | 0 |
| `docs/audits/PHASE_1_4D_BEHAVIOR_CHANGES.md` | new | 202 | 0 |
| `docs/audits/PHASE_1_4D_INTEGRITY_AUDIT.md` | new | 499 | 0 |
| `docs/audits/PHASE_1_4D_VERIFICATION.md` | new | 343 | 0 |
| `docs/audits/images/hair_strands-lama-2160p.png` | new | picture |  |
| `docs/audits/images/hard_cut-propainter-1080p.png` | new | picture |  |
| `docs/audits/images/hard_cut-propainter-2160p.png` | new | picture |  |
| `docs/audits/images/lines_through_text-lama-1080p.png` | new | picture |  |
| `docs/audits/images/protected-propainter-1080p.png` | new | picture |  |
| `docs/audits/images/protected-sttn-1080p.png` | new | picture |  |
| `docs/audits/images/saturated_cuts-propainter-1080p.png` | new | picture |  |
| `docs/audits/images/several_areas-propainter-1080p.png` | new | picture |  |
| `docs/audits/images/small_letters-propainter-1080p.png` | new | picture |  |
| `docs/audits/images/translucent-propainter-1080p.png` | new | picture |  |
| `docs/ui/QUEUE.md` | changed | 12 | 2 |
| `docs/ui/USING.md` | changed | 28 | 0 |
| `packaging/test_app.py` | changed | 4 | 2 |
| `src/cleanframe/__init__.py` | changed | 1 | 1 |
| `src/cleanframe/__main__.py` | changed | 5 | 1 |
| `src/cleanframe/desk/engine.py` | changed | 3 | 1 |
| `src/cleanframe/desk/forecast.py` | changed | 2 | 1 |
| `src/cleanframe/desk/keep.py` | changed | 164 | 45 |
| `src/cleanframe/desk/lock.py` | new | 87 | 0 |
| `src/cleanframe/desk/opening.py` | changed | 5 | 2 |
| `src/cleanframe/desk/previews.py` | changed | 10 | 0 |
| `src/cleanframe/desk/queue.py` | changed | 139 | 19 |
| `src/cleanframe/desk/report.py` | new | 451 | 0 |
| `src/cleanframe/desk/results.py` | changed | 4 | 1 |
| `src/cleanframe/errors.py` | changed | 2 | 0 |
| `src/cleanframe/evaluation/regression.py` | new | 407 | 0 |
| `src/cleanframe/evaluation/scenarios.py` | new | 320 | 0 |
| `src/cleanframe/guard.py` | changed | 136 | 15 |
| `src/cleanframe/media/reader.py` | changed | 21 | 4 |
| `src/cleanframe/paths.py` | changed | 5 | 0 |
| `src/cleanframe/pipeline/diagnostics.py` | new | 154 | 0 |
| `src/cleanframe/pipeline/export.py` | changed | 291 | 87 |
| `src/cleanframe/pipeline/integrity.py` | new | 198 | 0 |
| `src/cleanframe/pipeline/reconstruct.py` | changed | 114 | 23 |
| `src/cleanframe/pipeline/resolve.py` | changed | 29 | 6 |
| `src/cleanframe/pipeline/scenes.py` | changed | 27 | 4 |
| `src/cleanframe/pipeline/store.py` | changed | 17 | 7 |
| `src/cleanframe/project.py` | changed | 3 | 0 |
| `src/cleanframe/quick/batch.py` | changed | 2 | 1 |
| `src/cleanframe/quick/commands.py` | changed | 19 | 3 |
| `src/cleanframe/quick/dialogs.py` | changed | 17 | 1 |
| `src/cleanframe/quick/studio.py` | changed | 17 | 8 |
| `src/cleanframe/quick/ui/BatchSheet.qml` | changed | 8 | 0 |
| `src/cleanframe/quick/ui/Inspector.qml` | changed | 4 | 0 |
| `src/cleanframe/quick/ui/Main.qml` | changed | 2 | 0 |
| `src/cleanframe/quick/ui/QueuePanel.qml` | changed | 24 | 4 |
| `src/cleanframe/quick/ui/ReportSheet.qml` | new | 95 | 0 |
| `src/cleanframe/quick/ui/StatusBar.qml` | changed | 1 | 0 |
| `src/cleanframe/quick/work.py` | changed | 209 | 18 |
| `src/cleanframe/ui/dialogs.py` | changed | 8 | 0 |
| `src/cleanframe/ui/window.py` | changed | 4 | 3 |
| `src/cleanframe/worker.py` | changed | 23 | 7 |
| `tests/baselines/visual-extended-rx9070xt.json` | new | 4304 | 0 |
| `tests/baselines/visual-tests-opencv.json` | new | 991 | 0 |
| `tests/publish_actors.py` | new | 37 | 0 |
| `tests/queue_actors.py` | new | 74 | 0 |
| `tests/test_audit_findings.py` | new | 34 | 0 |
| `tests/test_export_integrity.py` | new | 500 | 0 |
| `tests/test_export_publish.py` | new | 357 | 0 |
| `tests/test_input_integrity.py` | new | 428 | 0 |
| `tests/test_isolation.py` | changed | 9 | 6 |
| `tests/test_isolation_links.py` | new | 366 | 0 |
| `tests/test_queue.py` | changed | 1 | 0 |
| `tests/test_queue_persistence.py` | new | 383 | 0 |
| `tests/test_queue_recovery.py` | new | 282 | 0 |
| `tests/test_report.py` | new | 349 | 0 |
| `tests/test_scene_math.py` | new | 234 | 0 |
| `tests/test_visual_regression.py` | new | 236 | 0 |
| `tools/audit_repro.py` | new | 285 | 0 |
| `tools/cut_control.py` | new | 66 | 0 |
| `tools/isolated.py` | changed | 100 | 3 |
| `tools/measure.py` | changed | 2 | 0 |
| `tools/measure_integrity.py` | new | 200 | 0 |
| `tools/test.py` | changed | 5 | 1 |
| `tools/visual_regression.py` | new | 224 | 0 |
| `tools/walkthrough.py` | new | 663 | 0 |

87 files: 41 new, 46 changed, none moved, none deleted. `pyproject.toml`, `uv.lock`, the build scripts and the
installer's definition are not among them: no dependency and nothing about packaging changed.

## Review of the whole diff

The diff against the audited commit was read file by file at the end of the phase. Changes that do not serve a finding or
a milestone:

- **Nothing was found that had to be taken out.** The diff has no leftover debugging output, no commented-out code and no
  change to a file that no finding or milestone needed. The one new `print` in the source is the terminal's message
  "Nothing was saved. To do that, run it again with --recover."
- **Small changes in files that are not about a finding, each with its reason:** `desk/engine.py`, `errors.py` (a failed
  job carries its details to the window: CF-02, CF-03), `desk/forecast.py`, `desk/results.py`, `quick/batch.py` (they pass
  on "only from frames that can be read": CF-03), `desk/opening.py`, `paths.py` (the queue in a folder the user chose:
  CF-05), `desk/previews.py` (the note about stand-ins and incomplete exports), `ui/dialogs.py`, `ui/window.py` (the
  classic window's check box for recovery: CF-02).
- **Existing tests that were changed:** `tests/test_queue.py` (one line, CF-04), `tests/test_isolation.py` (the fixture
  works on Linux and with another source), `packaging/test_app.py` (the sound test's clip repeats). None was weakened; the
  reasons are in the verification document.
- **Tools that were changed without being part of a finding:** `tools/test.py` (every test marked `gpu` gets the graphics
  card) and `tools/measure.py` (lets go of the queue's lock before reading it back, as CF-04 requires). Both were faults
  that this phase's own measurements uncovered.
- **Changes that go beyond the seven findings, all asked for by the phase:** reports (Milestone H), the visual regression
  framework (Milestone I), the Linux workflow, the tools `audit_repro.py`, `cut_control.py`, `measure_integrity.py`,
  `walkthrough.py`, and the documents.
- **Not changed, and checked that they are not:** `backends/` (the engines), `models/` (pinned downloads and checksums),
  `masks/`, `pipeline/plan.py` (sizing and memory planning), `pipeline/composite.py` (blending), `media/color.py`,
  `components/`, the installer. `git diff --stat e62e76e phase-1.4d -- src/cleanframe/backends src/cleanframe/models
  src/cleanframe/masks src/cleanframe/pipeline/plan.py src/cleanframe/pipeline/composite.py src/cleanframe/components
  src/cleanframe/media/color.py packaging/windows packaging/build.py scripts pyproject.toml uv.lock` prints nothing.
