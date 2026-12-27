# Phase 1.4D.1: the second audit's findings, and what was done about each

A second independent audit looked at 0.4.0-preview.3 (commit `427ebd2c53d9737747827ce0150f0bde24ebf505`, the end of branch
`phase-1.4d`) and reported seven findings, CF-08 to CF-14. Several had one thing in common: the way that 1.4D had corrected
kept its promise, and a way beside it did not. This document goes through each finding the same way: what was reported,
whether it could be shown here, why it happened, what was changed, and what is still not so. The companion documents:

- [PHASE_1_4D_1_PATH_COVERAGE.md](PHASE_1_4D_1_PATH_COVERAGE.md): every way to each promise, who decides, which test goes it.
- [PHASE_1_4D_1_BEHAVIOR_CHANGES.md](PHASE_1_4D_1_BEHAVIOR_CHANGES.md): everything the program does differently, by category.
- [PHASE_1_4D_1_VERIFICATION.md](PHASE_1_4D_1_VERIFICATION.md): what was run, on what, with which numbers, and what was not.

Each finding was treated as a claim to be checked, not as a fact. All seven were confirmed. For each one the order of work
was: show it with the audited source; write a test that fails there for the reason the finding gives; correct it; see the
test pass; then look for the ways beside it. That last step was done twice more at the end, by two independent reviews of
the corrections, which found further ways (section [The ways beside](#the-ways-beside-found-by-reviewing-the-corrections)).

## How to see each finding yourself

```powershell
git worktree add --detach ..\cleanframe-audited 427ebd2c53d9737747827ce0150f0bde24ebf505
$env:CLEANFRAME_SOURCE = (Resolve-Path ..\cleanframe-audited\src)
.venv\Scripts\python tools\audit_repro.py cf08 cf09 cf10 cf11 cf12 cf13 cf14    # the audited source: seven times DEFECT, ends with 1
Remove-Item Env:CLEANFRAME_SOURCE
.venv\Scripts\python tools\audit_repro.py                                       # this source: fourteen times ok, ends with 0
```

`tools/audit_repro.py` uses only what both versions have, so a finding is shown by what the program does and never by a
name that is missing. It ends with 2 if a reproduction could not run, which proves nothing either way; the Linux workflow
requires exactly 1 with the audited source and exactly 0 with this one. Everything happens in new, empty folders.

The tests of each finding, run against the audited source, fail there. Some fail on the behaviour and some because what
they ask about did not exist (a record that was not written, a function that was not there). Which is which is listed in
the verification document; the reproductions above are the evidence that does not depend on new names.

```powershell
$env:CLEANFRAME_SOURCE = (Resolve-Path ..\cleanframe-audited\src)
.venv\Scripts\python -m pytest tests\test_queue_durability.py tests\test_cache_policy.py tests\test_export_publication.py tests\test_queue_identity.py tests\test_diagnostics_truth.py tests\test_timing_audit.py tests\test_baseline_enforcement.py -q -p no:cacheprovider
```

---

## CF-08: a queue was called saved while a job's copy of the project was only in a temporary folder

| | |
|---|---|
| **Severity** | High |
| **Original requirement** | 1.4D, CF-05: a window whose queue cannot be written to disk has to say so, also when it closes |
| **Confirmed here** | Yes, as reported |
| **Commits** | `7dba8a5` (correction), `d587753` (the last save on closing), `6ea03a2` (reproduction) |

**Reported.** When a job's copy of the project could not be written into the folder of the queue, the queue fell back to a
copy in the window's temporary folder and went on. The list of jobs was written, the queue said "saved", closing asked
nothing, and after a restart the job could not go on.

**Cause.** "Saved" was decided by one fact: was the list written. A job needs two things on disk, the list and its copy of
the project, and nothing related the second to the first. `Queue._copy` caught the `OSError`, put the copy in
`self.folder` (temporary, removed with the window) and told nobody.

**Where.** `src/cleanframe/desk/queue.py` (`Queue._copy`, `Queue.save`, `Queue.persistence`, `Queue.save_for_closing`,
`Queue.close`, `Queue.keep_in`, `Queue.refresh`, `Queue._tidy`, `Task.from_data`), `src/cleanframe/desk/keep.py`
(`Keep.store`, `Keep.save`, `Keep._prune`, `wrong`, `name_of`, `digest`), `src/cleanframe/quick/work.py`
(`Work.may_close`, `Work.keep_queue_elsewhere`, `Work.persist`), `quick/dialogs.py` (`queue_unsaved`), `quick/studio.py`
(`close`), `quick/ui/QueuePanel.qml`.

**Ways beside it.** Adding, saving, the timer that tries again, closing, the last save after the question, moving the queue
to another folder, refreshing a job, restoring, the backup of the list, lists of the format before, finished jobs. All in
the coverage table.

**Reproduction and what it showed** (`tools/audit_repro.py cf08`; the folder of the queue takes the list and refuses
`*.cleanframe`):

```text
audited:  saving the list: True; the queue says: state 'saved', jobs at risk: False
          before closing: saved True, at risk False; closing: saved True
          in a new window: failed, “Its copy of the project is gone, so it cannot go on.”
this:     saving the list: True; the queue says: state 'copies', jobs at risk: True
          before closing: saved False, at risk True; closing: saved False
```

**Correction.** One definition, `Queue.persistence`: the list was written **and** each unfinished job's copy is in the
folder of the queue with the bytes it was queued with. The list (format 2) names each copy with its size and SHA-256.
`Keep.store` writes a copy once, flushes it, reads it back and compares. A copy that could only be made in the temporary
folder keeps its job in the list, visibly not saved, and every save tries again with the same bytes (never with the
project as it is by then). Copies are never replaced; one that the list or its backup names is not removed. Closing
compares every copy with its checksum, names the jobs, says whether the list or the copies are missing, and offers another
folder. After a restart a copy that is missing, cut short, changed or foreign is not run.

**Now.** As in the block above; in the window, steps 9 to 20 of the walkthrough.

**Tests.** `tests/test_queue_durability.py`, 36 tests as pytest counts them (A01 to A20 and the window), with real processes that end at chosen
moments (`tests/durability_actors.py`).

**Speed.** Adding a job writes and reads back its copy; saving the list with 60 jobs compares 60 checksums that are
remembered, not re-read. Numbers in the verification document.

**Compatibility.** List format 2. Format 1 is read and described on first use. An earlier version shows a format-2 list
as left by a newer one and does not run it.

**Still not so.** A disk that reports a write as done and loses it is only found at the next start, by the checksum. Moving
the queue to another folder does not move the files of uncut records (`*.records`); reports of jobs done before the move
then say that the uncut lists are not to be had.

---

## CF-09: a quick check made with a stand-in frame was used under "Only from frames that can be read"

| | |
|---|---|
| **Severity** | High |
| **Original requirement** | 1.4D, CF-03: a frame that stands in for one that cannot be read is written down, and strict input refuses it |
| **Confirmed here** | Yes, and a second form of it: results made within an earlier, larger stand-in limit |
| **Commits** | `ac3f557` (correction), `d587753` (limit 0 and results without a record; quick checks in the list), `b330bbd` (test B21) |

**Reported.** The ordinary lookup of finished runs refused results with stand-ins under strict input. Quick checks of single
frames are kept in a store of their own and were looked up by another piece of code that did not ask. A quick check made
with a stand-in was shown and used as finished after strict input was switched on.

**Cause.** Two lookups, one rule in only one of them. And the rule itself knew only "strict or not": the stand-in limit
decided what a new job may do and not which finished results still count, so lowering it changed nothing that was there.

**Where.** `src/cleanframe/pipeline/resolve.py` (`policy`, `Piece.admits`, `Piece.has_draft`, `Resolution.kept_out`,
`Resolution.stood_in`, `Resolution.__init__`), `pipeline/reconstruct.py` (`Job`), `pipeline/composite.py`
(`Compositor.covers`), `pipeline/store.py` (`RunStore._head` and its cache), `pipeline/diagnostics.py`, `desk/results.py`,
`desk/forecast.py`, `desk/playback.py`, `quick/batch.py`, `quick/ui/Inspector.qml`, `worker.py`.

**Ways beside it.** The eleven of the specification and four more, in the coverage table: fresh inference, ordinary lookup,
quick checks, pictures prepared in memory, what the window shows, forecast and batch, restored projects, restored jobs,
selective reconstruction, export, results without a record, unreadable records, cuts found later, locked areas, the report.

**Reproduction and what it showed** (`cf09`; a video with frames that cannot be read):

```text
audited:  quick check kept with a stand-in; strict input on; same frame again: made 0, used again 1, 'This frame was already finished.'
          a result with a stand-in 3 away; the limit lowered to 0; asked again: made 0, used again 60
this:     … same frame again: made 1, used again 0
          … asked again: refused, “Frames 22 to 24 of the video cannot be read, and no readable frame of the same scene is within 0 frames.”
```

**Correction.** One rule, `Piece.admits`, asked for whole runs and for quick checks alike, by the window, the forecast, the
batch sheet and the engine, with `resolve.policy(process)`. It goes by what a result wrote down about itself: under strict
input, results with stand-ins and results that wrote nothing down are kept out; otherwise a result is kept out when a frame
stood in from farther away than is allowed now, or across a scene cut found since, or when its record cannot be read; with
a limit of 0 also when it cannot say. Changing either setting looks everything up again at once, and a picture that was
prepared with a result that is withdrawn is not shown. The reasons are in the report and beside the results in the window.

**Now.** As above; steps 21 to 30. The engine's own results made by 0.4.0-preview.2: step 58.

**Tests.** `tests/test_cache_policy.py`, 30 tests (B01 to B21), one of them in another process.

**Speed.** Looking up results reads what each says about itself; that is remembered for the process (`store._HEADS`) by
name, date and size. Numbers in the verification document.

**Compatibility.** Nothing is converted. Results of versions before 0.4.0-preview.3 count as ever under the default
settings and are kept out under strict input or a limit of 0.

**Still not so.** "Nothing is deleted" has one exact meaning, said in the behaviour document and held by B21: a result that
is kept out is replaced when a job has made the same stretch again. Until then it is not touched. A result that is kept out
cannot be looked at in the window; it comes back when the setting is changed back.

---

## CF-10: a file that appeared at the last moment could be written over, and a finished video could be thrown away

| | |
|---|---|
| **Severity** | High |
| **Original requirement** | 1.4D, CF-07: a finished export takes its name in one step that cannot replace a file |
| **Confirmed here** | Yes on Linux, by the reproduction and by GitHub's run. It cannot happen on Windows in any version, which the reproduction says. A second defect was found in the same place and is shown on Windows: the finished video was deleted when no name could be given |
| **Commits** | `70cb6b2` (correction), `d587753` (who may give leave; the three ways a finished video was forgotten), `963ed55`, `798b86f` (Linux tests and reproduction) |

**Reported.** Where neither `renameat2(RENAME_NOREPLACE)` nor hard links are to be had, 1.4D reserved the name with an empty
file, looked whether the name was still its own, and renamed the video onto it. Between the look and the rename another
program's file could take the name and was replaced.

**Cause.** Look, then act on the name. No ordering of looks closes that. And beside it: every failure to name the finished
file went through the same `finally` that removes an unfinished one, so a checked, complete video was deleted for want of a
name.

**Where.** `src/cleanframe/pipeline/export.py` (`export`, `_publish`, `_place`, `_atomic`, `_link`, `_rename_new`,
`_copy_new`, `_finished`, `_discard`, `_unpublished`, `publish_kept`, `sample`, `PublishError`, `NoFreeName`; removed:
`_reserve_and_move`), `desk/queue.py` (`_became`, `_left_over`, `Queue._failed`, `Queue._stopped`, `Queue.redirect`,
`Queue.remove`, `Queue.clear_history`, `Queue.refresh`, `Task.from_data`), `worker.py` (`do_export`, `do_publish`),
`quick/work.py`, `quick/ui/QueuePanel.qml`, `ui/window.py` (`start_export`), `ui/dialogs.py`, `__main__.py` (`--replace`),
`pipeline/integrity.py` (`published`, `unpublished`).

**Ways beside it.** Sixteen, in the coverage table: the four ways of taking a name; numbered names; leave to replace and
who may give it (default, engine, classic window, command line, "Save elsewhere"); naming that fails; saving later; a
process that ends before or after naming; an engine that stops and a job that is stopped at that moment; a job whose copy
of the project is gone; taking the job off the list.

**Reproduction and what it showed** (`cf10`):

```text
audited (Windows and Linux):  no free name: “No free name was found for the exported file.”   what is left of the finished video: nothing
audited (Linux):              another program's file took the name after it was looked at, and was replaced by the export
this:                         what is left of the finished video: ['video.finished-….mp4']
this (Linux):                 the other program's file is as it was; the export went to “video (2).mp4”
```

**Correction.** Without leave to replace, no step acts on a name after looking at it. Where the system cannot take a name
only if it is free, a new file is created with `O_EXCL` and the video is copied into it through the handle that creating
it gave, then read back and compared. Whatever another program does to the name meanwhile, the bytes go into the file made
here; if the name leads elsewhere at the end, the next numbered name is taken. A file that is complete and checked is
marked (`.finished-` in its name) and recorded by the queue at once; from then on no code path removes it. Not being able
to name it is a failure of its own kind (`PublishError`), and the queue can save the kept video later, under the same or
another name, through an operation of the engine that decodes, reconstructs and encodes nothing. `export()` does not
replace unless told.

**Now.** Steps 41 to 46 with real second processes; steps 60 and 62 for the classic window and the packaged command line.

**Tests.** `tests/test_export_publication.py` (43, C02 to C23), `tests/test_export_publish.py` (1.4D's, two of them restated
because they asserted the mechanism that was removed), `tests/test_review_paths.py` H01 to H10.

**Speed.** None where the system has a one-step rename (Windows, Linux on usual file systems). The copy way writes the
video a second time and reads it back.

**Compatibility.** Exported files are the same. A list of jobs can now hold a finished export that waits for a name.

**Still not so.** In the copy way, while the copy runs, an unfinished file has the final name; a crash then leaves it
beside the complete `.finished-` file; a copy that fails leaves an empty file under the name (it is emptied through the
handle; removing "the file with this name" could remove somebody else's); the disk needs room for the video twice. The
classic window has no "Save elsewhere": it says where the kept file is.

---

## CF-11: an export that may do less answered for one that may do more, and the other way round

| | |
|---|---|
| **Severity** | Medium |
| **Original requirement** | The queue of 1.4B: asking twice for the same thing gives one job |
| **Confirmed here** | Yes |
| **Commits** | `7617a22` (correction), `d587753` (neighbouring areas, locks, numbered names, repeating a part) |

**Reported.** `Queue.twin` compared kind, project, the look of the areas, frames, "again" and target. A waiting export with
leave to leave out unreadable frames and to replace a file was taken for the same job as a request with neither.

**Cause.** "The same job" was a list of fields that somebody thought of, and every field added to a job since was missing
from it.

**Where.** `src/cleanframe/desk/queue.py` (`basis_of`, `identity`, `Queue.twin`, `Queue.add`, `Queue.redirect`,
`Queue.renew`, `Task.asked`, `Task.to_data`, `Task.from_data`, `IDENTITY`), `quick/work.py` (`Work.start`, `Work.export`).

**Ways beside it.** A new request, a restored job, a list from before, "Save elsewhere", "Try again", repeating a part, two
jobs for one file name. In the coverage table.

**Reproduction and what it showed** (`cf11`):

```text
audited:  an export that may leave frames out and replace a file is queued; one that may do neither is asked for: taken for the same job
          the same again with another quality setting: taken for the same job
this:     … a job of its own        … a job of its own        exactly the same again: the same job
```

**Correction.** A job has an identity: a checksum over everything that decides what it makes and what it may do. From its
own copy of the project (`basis_of`): paint and protection of each area it is given, in order, the repair settings with
the values that apply where none was chosen, the locks, the settings for reconstructing and, for an export, for encoding.
From the request (`identity`): kind, project, the video (content, place, size, date), the frames, which runs are made
again, and for an export the target, cleaned or not, leave to replace, leave to drop frames. Names, colours, markers,
titles and progress are not in it. A request that differs is a job of its own; if it wants a file name another job will
use, it gets a numbered one and no leave to replace.

**Tests.** `tests/test_queue_identity.py`, 34 tests (D01 to D25).

**Speed.** One checksum over a job's copy of the project when it is queued or restored.

**Compatibility.** Lists of earlier versions get the identity from their copies when they are restored. A job of which it
cannot be worked out is the same as no other, so at worst something is queued twice; nothing is merged wrongly.

**Still not so.** The identity is on the careful side: a change to an area that the job is not about, if that area
overlaps one it is about, makes a new job although the result might be the same.

---

## CF-12: the report said more than the export had found

| | |
|---|---|
| **Severity** | Medium |
| **Original requirement** | 1.4D, milestone H: a report of what a job really did, with honest states for each check |
| **Confirmed here** | Yes, both examples |
| **Commits** | `15d03cf` (correction), `d587753` (jobs without their full report, wording of failed checks, old records, copies, the tray) |

**Reported.** A recovery export in which the decoder refused a piece and every frame still came was "completed with
warnings" for the export and "passed … not needed" in the report. One with two of three frames showed "Every frame is in
the file: Passed, 2 of 3 frames".

**Cause.** The export and the report each decided some states for themselves, from different facts. And one check had two
meanings (every frame *asked for* is there; every frame *given to the encoder* is there), of which the second passed.

**Where.** `src/cleanframe/pipeline/integrity.py` (`Frames`, `Frames.report`, `findings`, `headline`, `summary`,
`published`, `unpublished`, `overall`, `measures`), `pipeline/export.py` (`_validate`), `pipeline/diagnostics.py`
(`collect`, `keep_whole`, `read_whole`), `desk/report.py` (`make`, `text`, `as_json`, `whole`, `cut_lists`,
`_export_checks`, `_export_itself`), `desk/previews.py` (`qualified`), `quick/attention.py`, `quick/work.py`,
`ui/window.py`.

**Ways beside it.** The record itself, the report sheet, text, JSON, the queue row, the notice, the tray, the classic
window, a job without its full report, a file that could not be named, records of the format before, exports that ended
before the check, copies, silent sound, frame checks, long lists. In the coverage table.

**Reproduction and what it showed** (`cf12`):

```text
audited:  a refused piece, all 12 frames there: the export says 'completed with warnings'; the report says 'passed', recovery: “Chosen, and not needed: every frame could be read.”
          11 of 12 frames in the file; checks called passed that speak of every frame: ['“Every frame is in the file”: 11 of 12 frames.']
this:     … the report says 'completed with warnings', recovery: “Chosen, and used: damaged pieces of the file were passed over.”
          … checks called passed that speak of every frame of the video: none; checks that say a frame is missing and do not pass:
            ['Every frame asked for is in the file', 'Leaving out what cannot be read']
```

**Correction.** `integrity.Frames.report` is the one record (format 2). It separates what was one check: every frame asked
for is in the file (`source`); what reading brought (`decoding`: refused pieces, frames twice or late, pictures without a
time); every frame given to the encoder is in the file (`frames`). It counts asked for / decoded / given to the encoder /
in the file, says which recovery measures were used, says what each check rests on (counted, every frame, a sample of n of
m pictures, measured at n places, nothing), and carries whether the file got its name. `integrity.findings` is the only
place that puts the record into words; everything a person or a program reads takes them from there, and the report's
state is never better than the record's.

**Tests.** `tests/test_diagnostics_truth.py`, 37 tests (E01 to E24); `tests/test_review_paths.py` H11 to H13, H15.

**Speed.** Making a report is unchanged in kind; writing the uncut lists is one small file per job that has any.

**Compatibility.** Records of the format before are read for the facts they hold, in the words of what that version
checked; what they cannot say is "inconclusive", never "passed".

**Still not so.** A picture comparison looks at a sample (8 pictures by default) and says so; it was not made complete.
Subtitles are counted, not read, and the report says that.

---

## CF-13: pictures at the same time, or out of order, left no trace

| | |
|---|---|
| **Severity** | Medium |
| **Original requirement** | 1.4D, CF-02: a video of which frames are missing must not become a file that counts as finished |
| **Confirmed here** | Yes. And worse than reported in one place: with a real file, a recovery export that copied the pictures wrote 12, recorded 11 and passed every check |
| **Commits** | `510c73d` (correction), `d587753` (order of an exported file by decoding; parts; copies) |

**Reported.** Where the list of frames is made by decoding, it was made with `sorted(set(...))` of the times, after
dropping pictures without one. A picture stored twice, without a time or out of order was gone before any check, and the
check of an exported file read only that list.

**Cause.** The list of frames is right to hold each time once and in order: everything else works on it. What was missing
is a second thing beside it that says what the file gave before it was tidied.

**Where.** `src/cleanframe/media/probe.py` (`probe`, `_index_frames`, `_decoded_times`, `timing_audit`, `timing_words`,
`FrameIndex.audit`), `media/reader.py` (`FrameReader.untimed`, `.strangers`), `pipeline/export.py` (`_validate`,
`_check_times`, `_copy_all`, `_encode`, `_encode_part`), `pipeline/integrity.py`.

**Ways beside it.** Opening the quick way; opening when the file's list cannot answer; files read only by decoding; the
check of a whole export, of a part, of a copy; recovery; what the person is told. In the coverage table.

**Reproduction and what it showed** (`cf13`; small files written for it):

```text
audited:  two pictures with the same time: a plain decoder gives [0, 42, 42, 83]; CleanFrame's list of frames: [0, 42, 83]; what it keeps about that: nothing
          pictures out of order: a plain decoder gives [0, 83, 42, 125]; the list: [0, 42, 83, 125]; what it keeps about that: nothing
this:     … what it keeps: {'method': 'decoded', 'raw': 4, 'duplicate': 1, 'normalized': 3, 'examples': [{'picture': 2, 'pts': 42, 'what': 'a time that an earlier picture has'}], …}
          … {'raw': 4, 'out_of_order': 1, …}
          copying the pictures of a video with one time twice: refused
```

**Correction.** `FrameIndex.audit` counts what the file gave before the list is made: how it was read, how many pictures,
how many without a time, at a time another has, or earlier than the one before, whether reading broke off, with a handful
of examples. Healthy files are read the quick way as before; every picture is decoded only when the file's own list cannot
answer. The check of an export reads the audit of the new file, which is always established (`probe(partial,
verify=True)`: with a codec that reorders pictures the file is decoded once more, because its list cannot show a swap
within the reorder window): the number of pictures decoded and stored must be the number written, none may share a time,
lack one or be out of order. The record says by which way the file was read.

**Tests.** `tests/test_timing_audit.py`, 49 tests (F01 to F21); `tests/test_review_paths.py` H14.

**Speed.** Opening a healthy video: unchanged. Checking an exported file costs one more decode of it for the usual codecs.
Measured in the verification document.

**Compatibility.** None for healthy videos (B-frames, uneven frame rates, late or early starts and fractional rates are
none of the findings; F04 to F08 and F21 hold that). A video with such times opens with a warning; copying its pictures
unchanged is refused.

**Still not so.** What no file shows cannot be found: a picture without a time that a muxer gave a made-up one; a file cut
off exactly between two pictures. The comparison of a copy with the source's stored pictures has no test with a file in
which a muxer dropped a packet, because none could be made.

---

## CF-14: a comparison with a baseline that compared nothing ended as a success

| | |
|---|---|
| **Severity** | Low |
| **Original requirement** | 1.4D, milestone I: visual regression against recorded measurements |
| **Confirmed here** | Yes |
| **Commits** | `16cd9d9` (correction), `38f97cb` (`--resume`, `--cross-hardware`, baselines that would let anything pass, frame counts) |

**Reported.** `tools/visual_regression.py` compared a case with the baseline only if the baseline had it. Against a
baseline of other cases, or a file that was not there, it measured, compared nothing, and ended with 0.

**Cause.** A missing match was not a result of its own. There were three outcomes (fine, worse, could not run) for a
question with five answers.

**Where.** `src/cleanframe/evaluation/regression.py` (`read_baseline`, `Baseline`, `BaselineError`, `History`, `comparable`,
`exit_code`, `may_be_a_baseline`, `environment`), `tools/visual_regression.py` (`main`, `gpu_name`, `usable`).

**Ways beside it.** Reading the baseline; accounting for every case; other hardware under the same device word; the end of
the run; the two flags that allow less; `--resume`; `--write-baseline`; no baseline. In the coverage table.

**Reproduction and what it showed** (`cf14`):

```text
audited:  one case against a baseline that has no such case: exit code 0
this:     … exit code 4;  historical comparison: UNAVAILABLE, no case of this run could be judged against the baseline;  judged: 0 of 1 planned cases
```

**Correction.** The baseline is read and checked before anything is measured. After the run every planned case is accounted
for: judged, worse, not in the baseline, not measured, made on other hardware. A case is judged only against a measurement
from the same device and, for "cuda", the same graphics card by name. Exit codes 0, 1, 2 as before; 3: the comparison is
incomplete; 4: no comparison was possible. Two flags say that less than everything is meant; the result is then PARTIAL,
never passed, and zero judged cases is still 4. `--write-baseline` saves only a whole run with nothing wrong. The allowed
differences are unchanged.

**Tests.** `tests/test_baseline_enforcement.py`, 80 tests (G01 to G21).

**Speed.** None.

**Compatibility.** The two baselines in `tests/baselines/` are read as they are. Whether they pass the stricter reading is
reported in the verification document.

**Still not so.** Hardware is told apart by the name the driver gives the graphics card, not by driver version; a changed
driver is listed in the summary ("settings that changed") and the case is still judged.

---

## The ways beside, found by reviewing the corrections

After the seven corrections, two independent reviews read the whole diff with one question: where does another way reach
the same promise without keeping it? Each of the following was shown with a test that fails before commit `d587753` (or
`38f97cb` for CF-14) and passes after. The record of those failures is in the verification document.

| Finding | What a review found | Test |
|---|---|---|
| CF-08 | Closing saved the queue once more after the user had been told it is on disk, and ignored the result | A06 (second), "closing with the queue on disk says nothing more" |
| CF-09 | With a stand-in limit of 0, results that cannot say whether a frame stood in were used as if none had | B10 (third) |
| CF-09 | Quick checks in use that were made with a stand-in were missing from the report's list | B19 (second) |
| CF-10 | `export()` replaced an existing file by default; the classic window and the command line never said otherwise | H08 |
| CF-10 | "Save elsewhere" took leave to replace for a name the dialog never asked about | H10 |
| CF-10 | A finished, checked video was forgotten when the engine stopped, when the job was stopped at that moment, or when the job's copy of the project was gone at the next start | H01, H02, H05 |
| CF-10 | Saving a kept video asked for the source video and for room for a whole export | H03 |
| CF-10 | Refreshing a job or clearing the list could separate a kept video from its job | H04, H07 |
| CF-10 | Stopping a copy to another folder left the partial copy there | H06 |
| CF-10 | The classic window raised `KeyError` on the new messages of an export | H09 |
| CF-11 | A job for one area stayed "the same" when a neighbouring area or a lock changed | D14 |
| CF-11 | An export that was given a number was not found again as the request for the first name | D24 |
| CF-11 | Repeating a part again repeated everything | D25 |
| CF-12 | Without the job's full report the report said "inconclusive" while the list said "Saved with frames missing" | H11 |
| CF-12 | A failed check showed the words of a passed one before its reason; a copy claimed decoding; the tray had words of its own | H12, H13, H15 |
| CF-13 | An exported file's picture order was taken from its list, which cannot show a swap within a codec's reorder window | F12, F16 |
| CF-13 | Exports of a part did not count pictures without a time or with a foreign one | H14 |
| CF-14 | `--resume` kept cases without the exact checks, and cases of another plan, frame count or version | G19 |
| CF-14 | `--cross-hardware` ended with 0 when not one case was judged | G11, G18 |
| CF-14 | A baseline was accepted that says of itself that it failed, or whose limits would let anything pass | G20 |
| CF-14 | The same scene over another number of frames was compared as the same measurement | G21 |

Found by running, not by reading: the first Linux run on GitHub showed that four tests of the copy way were wrong there
(never run before, since Windows skips them) and that the Linux half of the CF-10 reproduction called itself without end.
Both were test-side and are corrected (`963ed55`, `798b86f`). The acceptance walkthrough showed that "nothing is deleted"
needed its exact meaning said (B21, `b330bbd`). And the last run on GitHub before the end showed that one test of this phase
(E23) could fail when a second ended between two reports it compares; that is corrected in the test as well. The run after that failed in the packaged test
`sound` of 1.4D, which depended on the speed of the machine because a setting it relied on was written in a form the app
does not read; the failure was reproduced here and the test corrected (details in the verification document).

## Each finding once more, against the grain

For each correction, one way it could still fail that the audit did not describe was thought of and tried. The table says
what was tried and what came of it. All of them are tests in `tests/test_adversarial.py` (commit `35be975`), which is part
of the required checks on Linux, so they stay tried.

| Finding | The question | What was tried | What came of it |
|---|---|---|---|
| CF-08 | Can a correction delete unrelated work? The folder of the queue is tidied of copies that no list names. Two windows share it. | K01: a second window with its own list tidies the folder while the first has jobs whose copies its list names. | Holds. A copy goes only when neither any list nor any backup in the folder names it. The first window's jobs start again from their copies. |
| CF-09 | Can changing a setting leave a result in use that it now forbids? B17 tests strict input. The stand-in distance is the other setting, and an export with the usual input is another way. | K02: a result made 5 frames from a readable one, the limit then lowered to 3, exported with the usual (not strict) input. | Holds. The result is kept out by the distance and the export does not blend it; the frames are written as the source has them and the report says which. |
| CF-10 | Can the last step fail after leave to replace was given, and cost the video? And is "the same name" decided by the file system or by the spelling? | K03: `replace=True` onto a name that is a folder; and a name that differs from an existing file in capitals only. | Holds. Replacing fails, the checked video stays as `.finished-…` and the error names it. On Windows the differently spelled name is the same file and is not replaced without leave: the export gets a number. |
| CF-11 | Can two different jobs get one name because the same file is written two ways? | K04: two different exports to one file, once with `..` in the path and other capitals. | Holds. They are told apart as jobs (different identity), recognised as the same destination, and the second is given a number; no leave to replace is taken from one for the other. |
| CF-12 | Can the summary of an export of a part count against the whole video and so look better or worse than what was found? | K05: a part of 30 frames, 2 of which the source cannot give; and the same part of a healthy file. | Holds. "28 of 30", `asked_for 30, decoded 28, given 28, in_file 28`; the healthy part says 30 of 30 and passes. Nothing refers to the length of the whole video. |
| CF-13 | Can the stricter check reject a healthy file? It decodes every exported file and compares order and times, for every codec. | K06: every encoder CleanFrame offers, in every container it offers it for (15 pairs: H.264, H.265, AV1, VP9, FFV1 and the two encoders of the AMD graphics card), from a healthy source. | Holds for all 15 on this computer: every check passes, nothing is called duplicate or out of order, and the file read again has as many frames and no warning. The encoders of the graphics card are given a 1280 × 720 source, because they refuse the small one; where one is not available the test says so and skips. |
| CF-14 | Can "every planned case was judged" be true because nothing was planned? | K07: a comparison whose only scenario does not exist. | Holds. It does not start: exit code 1, "Not known: …" on the error stream, no results file, and the word "passed" nowhere. |

Two things were found while doing this that are not defects of the product and were corrected where they were:
an older test (`test_incremental` 18) changed bytes in the middle of a file to make "another video" and could hit the
sound instead of a picture, and another (`test_tidy`) waited exactly as long as the timer it waited for. Both failed now
and then on GitHub's Linux machine only, the second already before this phase.

### Comments that promise something

Every comment and docstring that this phase added to `src/` and that says *never*, *always* or *cannot* was read against
the code (18 places). One said more than the code does and was reworded: the note on `Task.finished` said that a kept,
checked video "is never removed by CleanFrame". It is removed in two cases, both after the same video has its name: when
it is a second name of the file that was published (`_became`), and after it was copied to another folder and the copy
was compared with it byte for byte (`publish_kept`). The comment now says that. The behaviour is unchanged.

Broad `except` clauses added by this phase: three. `queue.py` (reading an old list): working out what an old job is from its
copy of the project; a failure is logged and the job stays "the same as no other", which is the safe side. `export.py`
(`publish_kept`, `BaseException`): removes this call's own unfinished copy and raises again. `export.py` (the copy way of
publishing, `BaseException`): empties the unfinished copy under the new name and raises again. None of them turns a
failure into a success.
