# Phase 1.4D.1: every way to each guarantee

The second audit found seven places where the way that was looked at kept a promise and a way beside it did not. This
document lists, for each promise, every way in the program that reaches it: the function that decides, the rule it uses,
the test that goes that way, and whether it was also gone in the running program.

How to read the tables:

- **Decides** is the production function. Where several ways share one function, that is said, because it is the point of
  the correction: one rule, asked from everywhere.
- **Test** names the test by its number in the audit's list (A01 … H16). The files are
  `tests/test_queue_durability.py` (A), `test_cache_policy.py` (B), `test_export_publication.py` and
  `test_export_publish.py` (C), `test_queue_identity.py` (D), `test_diagnostics_truth.py` (E), `test_timing_audit.py` (F),
  `test_baseline_enforcement.py` (G) and `test_review_paths.py` (H: the ways found by reviewing the corrections).
- **Run for real** names the step of the acceptance walkthrough (`tools/walkthrough_d1.py`, 64 steps) in which the real
  window, the real engine or a real second process went that way. "Tests only" means that it was not gone outside the
  test suite, and why.
- A way that is **not covered** is listed as such. There are few, and none is hidden.

## CF-08: a queue that is called saved can go on after a restart

The promise: when the window says that the queue is saved and no job is at risk, the list of jobs **and** each unfinished
job's copy of the project are in the folder of the queue, with the bytes the job was queued with.

One definition decides it everywhere: `Queue.persistence()` in `src/cleanframe/desk/queue.py`. It is true only if the list
was written and `Keep.wrong()` (`desk/keep.py`) finds every unfinished job's copy under the name the list gives, with the
size and SHA-256 the list gives.

| Way | Decides | Rule | Test | Run for real |
|---|---|---|---|---|
| A job is added | `Queue.add` → `Queue._copy` → `Keep.store` | The copy is written beside the list, flushed, read back and compared; only then is it "kept". If it cannot be, the job stays, visibly not saved | A01, A03 | Steps 9–10 |
| The list is saved (every change, and a timer while something is not kept) | `Queue.save` | Tries every copy that is not kept again, from the bytes the job was queued with, then writes the list | A02, A04, A10 | Steps 13–15 |
| What the window shows | `Queue.persistence`, `Work.persist` and the queue panel | "Saved" needs list and copies; otherwise it names the jobs and says which of the two is missing | A01 (second test), "the window says whose copy is not kept" | Step 11 (picture `11 queue not saved.png`) |
| Closing the window | `Work.may_close` → `Queue.save_for_closing` → `dialogs.queue_unsaved` | Every copy is compared with its checksum once more; the question names the jobs and offers another folder | A05, A06, "closing names the job …", "the question before closing says what is not saved" | Steps 12, 16 |
| The last save after "it is on disk" was said | `Studio.close` (`quick/studio.py`) | If that save fails, the window says so before it goes | A06 (second test), H-list item CF-08 | Tests only: needs storage that fails between two calls |
| Keeping the queue in another folder | `Work.keep_queue_elsewhere` → `Queue.keep_in` | Copies and list are written to the new folder and checked there before the old place is let go; a half-done move leaves the old queue whole | A13, A14 | Tests only |
| A job gets the project anew ("refresh") | `Queue.refresh` | The new copy has a name of its own; the old one stays until no list names it | A11, A12 | Tests only |
| Restart: a list and its copies are found | `Keep.load` → `Queue.restored` → `Task.from_data` | A copy that is missing, shorter, changed or not the named one is **not run**: the job is restored as failed with the reason | A07, A08, A09, A18, A19 | Steps 18–20 (a new process runs exactly what was queued) |
| Restart after the process ended between copy and list, or between list and tidying | `Keep._take_over`, `Keep._tidy` | A copy that no list names is not a job; a copy a list or its backup names is not removed | A16, A17, A15 | Tests only: real processes that end at each of these moments (`tests/durability_actors.py`) |
| The backup of the list is used | `Keep._read` falls back to `.bak` | The copies the backup names are still there, because tidying keeps what either names | A15 (three tests) | Tests only: needs a damaged list |
| A list of the format before (0.4.0-preview.3 and earlier) | `Keep._read`, `Task.from_data` | Read as it is; its copies get size and checksum on first use | "a list of the version before is read and described" | Measured as "taking over lists in the format before" (see the verification document); not a walkthrough step |
| A list names a file outside the folder | `keep.name_of` | Only a bare name inside the folder of the queue is taken | "a list does not get to name files elsewhere" | Tests only |
| Finished jobs | `Queue.persistence`, `Queue._tidy` | Need no copy and do not hold up closing; their copy is removed when nothing names it | A20 (two tests), "closing is not held up by finished jobs" | Tests only |
| The classic window | — | Has no queue. Nothing of this applies | — | — |

Not covered: a disk that reports a write as done and loses it afterwards (no program can see that at the time; the next
start finds it through the checksum, which A07 to A09 show).

## CF-09: the settings for unreadable frames decide which finished results are used

The promise: with "Only from frames that can be read" (strict input), no result is used in which another frame stood in or
that cannot say whether one did; with a stand-in limit, none in which a frame stood in from farther away. By every way a
finished result can reach the screen, the engine or a file.

One rule decides it everywhere: `Piece.admits(store, entry, cuts)` in `src/cleanframe/pipeline/resolve.py`, with the
project's settings as `resolve.policy(process)` gives them. It reads what the result wrote down about itself.

| Way | Decides | Rule | Test | Run for real |
|---|---|---|---|---|
| Fresh inference | `Job.run` → the reader's stand-in rule (`pipeline/reconstruct.py`, unchanged from 1.4D) | Strict: an unreadable frame is refused. Otherwise the nearest readable frame of the same scene within the limit | B03, B04, B06 (1.4D: `test_input_integrity.py`) | Steps 24, 26, 29 |
| Ordinary lookup of finished runs | `Resolution.__init__` → `Piece.admits` | The rule above | B03, B04, B05, B09, B15 | Steps 26–30 |
| Quick checks of single frames (drafts) | `Piece.admits` for the draft store as well; `Piece.has_draft` | The same rule. This is the way the audit found open | B01, B02 (another process), B06 (second test), B19 | Steps 21–24 |
| A picture prepared ahead in memory | `Compositor.covers` (`pipeline/composite.py`), asked by the player before it shows a prepared picture | A picture blended with a result that is withdrawn now is not shown; it is made again | B13 (two tests) | Step 23–24 (the same frame is asked for again and the old picture is gone) |
| What the window shows as finished, at once after a setting changes | `Results` (`desk/results.py`) looks everything up again when either setting changes | No stale "finished" mark, no stale picture | B12 | Steps 22–24, 27–29 |
| Forecast and the batch sheet | `forecast.workload`, `quick/batch.py` | Ask the same `Resolution` with the same policy, so they count the work that will really be done | B14, B18 | Tests only |
| A restored project | `Project.load` → the same `Resolution` | The settings are in the project; nothing else is remembered | B08 | Steps 56–58 |
| A restored or queued job | `Worker` builds the `Resolution` from the job's own copy of the project | A job goes by the settings it was queued with, not by what the window shows now | B16 | Tests only |
| Selective reconstruction (a part, or "render again" for single runs) | `Job.run(ranges, only=…)` → the same lookup | Only what is kept out or asked for is made; the rest is used | B14, B21 | Step 30 |
| Export | `Worker.do_export` → `Compositor(pieces, strict=True)` | A strict export has nothing to blend that is kept out; it refuses rather than blend it | B17 | Steps 35–36 |
| Results of versions before 0.4.0-preview.3 (no record of how they were made) | `Piece.admits` → reason "unverified" | Used as ever when neither strictness nor a limit of 0 is set. Kept out under strict input and under a limit of 0, because nobody can say that no frame stood in | B10 (three tests) | Step 58 (made by the real 0.4.0-preview.2 source) |
| A result whose record cannot be read | `Piece.admits` → reason "unreadable" | Kept out; a damaged file is set aside as before | B11 (two tests) | Tests only |
| A scene cut found since the result was made | `Piece.admits` with the cuts of today | A stand-in that reached across the cut is kept out | B20 | Tests only |
| Locked areas | the same `Piece.admits` | A lock keeps an area's results when the areas around it change. It does not make a result count as made from readable frames | "B10 a locked area is no exception" | Tests only |
| The report | `diagnostics.collect` → `Resolution.kept_out`, `Resolution.stood_in` | Says what was kept out and why, and lists quick checks in use that were made with a stand-in | B19 (two tests) | Steps 24, 29 |

What happens to a result that is kept out: it is not touched by looking it up, by a changed setting or by a job that
fails (B03, B04, B10, step 58). It is replaced in one case only: a job has made the same stretch again and the new result
is on disk (`RunStore.write`, as "render again" has always done). The new result was made under the rule that kept the
old one out, so it counts under every setting the old one counted under (B21).

## CF-10: an export never writes over a file without leave, and never loses a finished video

Two promises. Without leave to replace, no step acts on a name after looking at it. And a video that is complete and
checked is never deleted because something went wrong afterwards.

| Way | Decides | Rule | Test | Run for real |
|---|---|---|---|---|
| Windows | `export._atomic` → `os.rename` | The system refuses an existing name in the one step | C03, C04–C06 | Steps 41–42 (a real second process takes the name while the export is written) |
| Linux with `renameat2` | `export._rename_new` (`RENAME_NOREPLACE`) | The same in one step | C03, `test_export_publish.py` | GitHub, Linux |
| No `renameat2`, links work | `export._link` | A second name fails if the name is taken, as one step | C08 "renameat2" | GitHub, Linux |
| Neither (FAT, some network and phone storage). The way the audit found open | `export._copy_new` | A new file is created with `O_EXCL`; the video is copied into it through the handle that creating it gave, read back and compared. Nothing acts on the name afterwards; if the name leads elsewhere at the end, the next numbered name is taken | C04–C07, C08 "both", C09, C10, C23 | Step 43 (the copy way, made the only way, on Windows); GitHub, Linux (and `tools/audit_repro.py cf10`, which shows the overwrite with the audited source) |
| A numbered name is taken as well, or none is free | `export._publish`, `NoFreeName` | The next one; after 9999 the video is kept and the job says so | C13, C14 | Tests only |
| Replacing was agreed to | `export._publish(replace=True)` → `os.replace` | Only then, and only that name | C02 | Step 33 (the leave belongs to one job and is not handed to the others) |
| Who may give that leave | `export(replace=False)` is the default; `Worker.do_export` passes only what was sent; the classic window passes its dialog's answer; the command line has `--replace` | No caller gets leave by saying nothing | H08 (three tests) | Steps 60 (classic window), 62 (packaged command line: "… (2).mp4") |
| Naming fails: permission, full disk | `export._unpublished` → `PublishError` | The checked video stays under its `.finished-` name; the job says where | C11, C12, E17 | Step 44 (a real second process holds the destination) |
| Saving the kept video later | `Queue` "Save elsewhere" / "Try again" → `Worker.do_publish` → `export.publish_kept` | Nothing is decoded, reconstructed or encoded; the file is compared with what was recorded; it does not replace either | C20 (five tests), H03, H06, H10 | Steps 45–46 |
| The process ends after checking and before naming | `Queue._left_over` → `Queue._became` | Next start: the finished file is kept and offered; an unfinished one is removed as before | C17, C19 | Step 45 (after a restart) |
| The process ends after naming | `Queue._became` | The job is done; a left-over second name is removed only if it is the same file | C18 (two tests) | Tests, and GitHub Linux |
| The engine stops, or the job is stopped by hand, at that moment | `Queue._failed`, `Queue._stopped` → `Queue._became` | The same one decision on all three ways | H01, H02 | Tests only: the moment is a few milliseconds wide |
| The job's copy of the project is gone at the next start | `Task.from_data` looks at what is left over first | The video is not forgotten with the job | H05 | Tests only |
| Taking the job off the list, clearing the list, refreshing the job | `Queue.remove`, `Queue.clear_history`, `Queue.refresh` | A kept video stays with its job, or the user is told where the file stays | H04, H07 | Tests only |
| The classic window | `ui/window.py::start_export` | Same engine, same `export()`. It shows the message with the place of a kept video; it has no "Save elsewhere" | H09, E23 (classic) | Step 60 |

Not covered, and said in the known issues: while `_copy_new` copies, an unfinished file has the final name, and a crash
leaves it there beside the complete `.finished-` file; a failed copy may leave an empty file under the name, because
removing "the file with this name" is exactly what could remove somebody else's.

## CF-11: two requests are one job only if they would do the same and may do the same

| Way | Decides | Rule | Test | Run for real |
|---|---|---|---|---|
| A request that looks like one in the list | `Queue.twin` compares `queue.identity(task)` | A checksum over everything that decides what the job makes and what it may do (`basis_of` from the job's copy of the project; `identity` from the request) | D01–D17, D22 | Step 31 |
| Leave to drop frames, leave to replace, cleaned or as it is, encoder and quality | part of `identity` | Each makes a job of its own | D03–D08 | Steps 31–34 (leave to drop frames, leave to replace, quality and codec: four jobs of their own) |
| Frames, areas, paint, protection, repair settings, engine, device, memory limits, rule for unreadable frames | part of `basis_of` / `identity` | Each makes a job of its own | D10–D15 | Tests only |
| A neighbouring area or a lock changed | part of `basis_of` | The hole of a neighbour is part of what the engine is given, and a lock decides which results are used | D14 (three tests) | Tests only |
| Another video of the same name; another state of the project | `identity` holds content, place, size and date | A job of its own | D16, D17 | Tests only |
| What only describes (names, colours, markers, titles, progress) | not in the identity | The same job | D18 | Tests only |
| Two different jobs want one file name | `Queue.add` | The later one gets a numbered name and no leave to replace | D21, D24 | Tests only |
| "Save elsewhere", "Try again", repeating a part | `Queue.redirect`, `Queue.renew` | Keep what was asked (`Task.asked`, `only`) | D25, H16 | Step 46 |
| A restored job | `Task.from_data` → `identity` from the restored copy | The same identity as when it was queued | D23 | Steps 18–20 |
| A list from before identities existed, or with identity version 1 | `Task.from_data` | Worked out from the copy of the project; if that cannot be done, the job is the same as no other | D19 | Tests only |
| The window | `Work.start`, `Work.export` | Takes what differs as a new job and says so | "the window takes what differs as a new job" | Steps 31–34 |

## CF-12: a report says what the export itself found

One record: `integrity.Frames.report()` (format 2). One place that puts it into words: `integrity.findings()`.

| Way | Decides | Rule | Test | Run for real |
|---|---|---|---|---|
| The export's own result | `export._validate` → `Frames.report` | Each check has a state and what it rests on | E01–E15 | Steps 7, 35–40 |
| The report sheet in the window | `report.make` → `integrity.findings` | Reads only the record; its state is never better than the record's | E23 | Steps 6, 36, 38, 40, 47–49 |
| The report as text and as JSON | `report.text`, `report.as_json` | The same findings; JSON has the uncut lists | E21, E22, E23 | Steps 50–52 |
| The row in the queue and the notice | `Queue` summary, `previews.qualified` | The record's headline (`integrity.headline`) | E23 | Step 52 |
| The tray | `quick/attention.py` → `previews.qualified` | The same words | H15 | Tests only: a hidden desktop has no tray |
| The classic window | `ui/window.py` | The same `integrity.headline` | E23 (classic) | Step 60 |
| A job whose full report is not there (older list, or the engine ended) | `report._export_itself` | Falls back to the export's own record in the job's reply | H11 | Tests only |
| A checked file that could not be named | `integrity.unpublished` | "publication" is failed and nothing else is changed | E17 | Step 44 |
| A numbered name | `integrity.published` | Part of the record | "a numbered name is part of the record" | Steps 42, 60 |
| A record of the format before | `integrity.findings` (format 1) | Read for the facts it holds, in the words of what that version checked; what it cannot say is inconclusive | E20 (five tests) | Step 58 |
| An export that ended before its file was checked | `report._export_checks` | Nothing passes that did not run | E16, E24 | Step 49 |
| A copy (no decoding) | `Frames.copied` | "Decoding" is not applicable, and says that nothing was decoded | E15, H13 | Tests only |
| Sound that is silent where it is listened to | `export._validate` | Inconclusive, not passed | E12, E13 | Tests only |
| Frame checks (quick) | `diagnostics.collect` | Say when another frame stood in, also when the picture was made earlier | E18, E19 | Steps 21, 24 |
| Lists longer than 60 entries | `diagnostics.keep_whole` / `read_whole`, `report.whole` | Written whole beside the queue; a saved report has them or says plainly that they are not to be had | E21 | Steps 50–51 |

## CF-13: what a file says about the times of its pictures is kept

| Way | Decides | Rule | Test | Run for real |
|---|---|---|---|---|
| Opening a video the quick way (the file's own list of pictures) | `probe._index_frames` → `FrameIndex.audit` via `timing_audit` | Counts, before the list is made: pictures, without a time, at a time another has, earlier than the one before, and whether reading broke off | F01, F02, F04–F08, F21 | Steps 2, 7 |
| The list cannot answer (a time twice or missing, a picture stored further from its place than its codec allows, a time before it can be decoded) | `probe._decoded_times` | Every picture is decoded and counted the same way | F12 (third test), F14 | Tests only |
| A file that can only be read by decoding (the fallback the audit quoted) | `probe._decoded_times` | The same audit, before `sorted(set(...))` | F03, F14 | Tests only |
| The check of an exported file | `export._validate` → `probe(partial, verify=True)` → `export._check_times` | The number of pictures in the file (decoded and stored) must be the number written; none may share a time, lack one or come out of order. With a codec that reorders, the file is decoded for that | F09–F13, F16, F19 | Steps 7–8 (the file is counted again with a plain decoder) |
| Export of a part | the same, plus the reader's count of pictures it passed over (`FrameReader.untimed`, `.strangers`) | The same | F17, H14 | Step 30 (a part of a damaged video) |
| A copy (no encoding) | `export._copy_all` → `_validate(kept=True)` | Compared with the source's own list of stored pictures; a video that cannot be copied right is refused with the way on | F15 (two tests) | Tests only |
| Recovery from a video with odd times | `Frames.report` | Says what is in the file | F18 | Steps 37–39 |
| What a person is told on opening | `probe.timing_words` → the video's warnings | A video with such times says so; one whose pictures have no times at all is refused with that reason | F01, F03 | Tests only |
| Healthy videos (B-frames, uneven frame rate, late or early start, fractional rate) | `timing_audit` | None of these is a finding; they open without a word and are read the quick way | F04–F08, F21 | Steps 1–8, 47 |

Not covered by a fixture, and said in the verification document: a picture without a time that a muxer then gives a made-up
time (the file itself no longer shows it); a file cut off exactly between two pictures (it is a shorter valid file); the
comparison of a copy's stored pictures against the source when the muxer drops a packet (no file that does this could be
made here).

## CF-14: a comparison with a baseline that was asked for happened, or the run says it did not

| Way | Decides | Rule | Test | Run for real |
|---|---|---|---|---|
| The baseline is read | `regression.read_baseline` | Before anything is measured: missing, not JSON, cut off, no cases, a case without a name or twice, no number, another format, limits for other numbers, the record of a run that was cut short, that failed its exact checks or ended with another code than 0, limits larger than its spread gives, NaN | G02–G04, G08–G10, G15, G20 | Step 54 |
| Every planned case is accounted for | `regression.History.take` / `.close` | Judged, worse, not in the baseline, not measured, or made on other hardware | G01, G05–G07, G12 | Steps 53–55 |
| Same device word, other hardware | `regression.comparable` | "cuda" only against the same graphics card by name; another frame count is another measurement | G11 (three tests), G21 | Step 55 |
| How the run ends | `regression.exit_code` | 0, 1, 2 as before; 3 incomplete; 4 nothing compared | G18 (two tests) | Steps 53–55 (exit codes 0, 4, 3, 4) |
| `--allow-partial-baseline`, `--cross-hardware` | `tools/visual_regression.py::main` | The result is PARTIAL, never passed; zero cases judged is still 4 | G06, G07, G11 | Step 55 |
| `--resume` | `main` | Kept cases are held to the exact checks like new ones; only cases this run would measure itself are kept | G19 (three tests) | Tests only |
| `--write-baseline` | `regression.may_be_a_baseline`, `Baseline.save` | Only a whole run with nothing wrong; written beside its place and then put there | G13, G14, G16, G17 | Tests only |
| Without `--baseline` | `main` | "not requested"; only the exact checks are claimed | G13 (second test) | Step 53 |
| The pytest suite (`tests/test_visual_regression.py`) | unchanged | Exact rules; it never compared with a baseline | 1.4D tests | The whole suite |

## The promises of the first audit (CF-01 to CF-07)

Their tests (`tests/test_audit_findings.py` and the files of each) are unchanged except where this document's sections say
so (CF-07's fallback is the subject of CF-10). `tools/audit_repro.py` shows all seven "ok" with this source, and they are
part of the required checks on Windows and Linux.
