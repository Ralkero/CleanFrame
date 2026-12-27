"""The report of a job says what happened, and never calls a check passed that did not run or was not written down."""

# ruff: noqa: F811  (fixtures of other test files are used by their names)
import json
from dataclasses import asdict

import pytest

from cleanframe.desk import report as reporting
from cleanframe.desk.queue import DONE, FAILED, STOPPED, Task, from_data, to_data
from cleanframe.errors import OutOfMemory
from cleanframe.media import probe
from cleanframe.pipeline import diagnostics, integrity
from cleanframe.pipeline.export import export
from cleanframe.pipeline.integrity import (
    INCONCLUSIVE,
    NOT_APPLICABLE,
    NOT_PERFORMED,
    PASSED,
    WARNINGS,
    IntegrityError,
)
from cleanframe.pipeline.reconstruct import Job
from cleanframe.project import ExportSettings

from .test_export_integrity import damage, healthy, hevc, numbered, quiet, really_there, wait  # noqa: F401
from .test_input_integrity import CUT, N, Seeing, film, go, lose, make  # noqa: F401

EVERY = [(0, N)]


def task_of(job, kind="preview", ranges=EVERY, **more) -> Task:
    """The job as the queue would hold it once it is done."""
    piece = job.found.pieces[0]
    summary = job.summary
    reply = {"summary": asdict(summary), "diagnostics": diagnostics.collect(
        "reconstruct", job.info, job.index, ranges, job=job, summary=summary, quick=more.pop("quick", False))}
    return Task(kind, "Preview of frames 1 to 72", "p", "film.mp4", names=[piece.area.name],
                engines=[piece.settings.backend], ranges=ranges, state=DONE, reply=reply, **more)


def states(report) -> dict:
    return {c["key"]: c["state"] for c in report["checks"]}


def detail(report, key) -> str:
    return next(c["detail"] for c in report["checks"] if c["key"] == key)


# -- reconstruction
def test_a_healthy_job(make_project, film):
    project, info, index = make(make_project, film)
    job = go(project, info, index, Seeing(window=16, overlap=4))
    report = reporting.make(task_of(job))
    assert report["state"] == PASSED and report["recorded"] and not report["warnings"] and not report["errors"]
    assert states(report) == {"job": PASSED, "input": PASSED, "engine": PASSED, "model": PASSED, "device": PASSED,
                              "scale": PASSED, "memory": PASSED, "scenes": PASSED, "complete": PASSED,
                              "stored": NOT_APPLICABLE}
    (area,) = report["reconstruction"]["areas"]
    piece = job.found.pieces[0]
    assert area["runs"] == area["runs_made_now"] == len(piece.runs) > 4 and area["runs_used_again"] == 0
    assert area["engines_recorded"] == ["propainter"] and area["devices"] == ["cpu"] and area["scales"] == [1.0]
    assert area["windows_recorded"] == [16] and area["planned"] == {"scale": 1.0, "window": 16, "overlap": 4}
    assert area["models_recorded"] and "ProPainter" in area["models_recorded"][0]
    assert area["frames_wanted"] == area["frames_ready"] == N and area["crop"] == [piece.region.rect.w,
                                                                                  piece.region.rect.h]
    assert report["reconstruction"]["scenes"] == {"needed": True, "frames_not_examined": 0,
                                                  "cuts": {"count": 1, "listed": [CUT]}}
    assert report["reconstruction"]["counted"]["frames_rendered"] == N
    src = report["source"]
    assert (src["width"], src["height"], src["frames"], src["frame_rate"], src["steady"]) == (240, 160, N, 24.0, True)
    assert src["frame_seconds"]["usual"] == pytest.approx(1 / 24, abs=1e-4)
    words = reporting.text(report)
    for said in ("Result: Passed", "240 × 160", "24.0 frames per second", "Engine of the results: ProPainter",
                 "Made on: cpu (asked for: cpu)", "Size: 100 %", "Frames in one run: 16",
                 f"Scene cuts before frame: {CUT + 1}", "out of memory: 0", "frames another frame stood in for: none",
                 f"{N} of {N} finished", "It stays on this computer."):
        assert said in words, said
    assert json.loads(reporting.as_json(report))["state"] == PASSED


def test_results_that_are_used_again_keep_what_they_said(make_project, film):
    project, info, index = make(make_project, film)
    first = go(project, info, index, Seeing(window=16, overlap=4))
    made = reporting.make(task_of(first))["reconstruction"]["areas"][0]
    again = go(project, info, index, Seeing(window=16, overlap=4))
    report = reporting.make(task_of(again))
    (area,) = report["reconstruction"]["areas"]
    assert area["runs_made_now"] == 0 and area["runs_used_again"] == area["runs"] == made["runs"]
    for key in ("engines_recorded", "models_recorded", "devices", "scales", "windows_recorded", "made", "versions",
                "planned", "planned_first"):
        assert area[key] == made[key], key
    assert states(report)["stored"] == PASSED and "compared with its checksum" in detail(report, "stored")
    assert report["reconstruction"]["counted"]["frames_reused"] == N and report["state"] == PASSED
    assert f"0 frames made now, {N} used again" in " ".join(reporting.brief(report))


def test_frames_that_could_not_be_read_are_a_warning(make_project, film, lose):
    project, info, index = make(make_project, film)
    go(project, info, index, Seeing(window=16, overlap=4))
    lose(index, [20, 21, 50])
    job = go(project, info, index, Seeing(window=16, overlap=4), force=True)
    report = reporting.make(task_of(job))
    assert report["state"] == WARNINGS and states(report)["input"] == WARNINGS
    assert "frames 21 to 22, 51" in detail(report, "input") and "3 frames could not be read" in detail(report, "input")
    (area,) = report["reconstruction"]["areas"]
    assert area["frames_stood_in"] == 3 and area["stood_in_frames"] == [[20, 22], [50, 51]]
    assert area["stood_in"]["count"] == 6, "each of the two runs that hold such a frame says so"
    words = reporting.text(report)
    assert "Stand-in: " in words and "frame 51 was given frame" in words and "Result: Completed with warnings" in words
    assert any("could not be read" in w for w in report["warnings"])


def test_running_out_of_memory_is_told_now_and_later(make_project, film):
    class Tight(Seeing):
        def inpaint(self, frames, masks, tick):
            if len(frames) > 30:
                raise OutOfMemory("full")
            return super().inpaint(frames, masks, tick)

    project, info, index = make(make_project, film)
    job = go(project, info, index, Tight(window=36, overlap=4))
    report = reporting.make(task_of(job))
    rec = report["reconstruction"]
    assert rec["counted"]["failed_calls"] > 0 and rec["events"], "it did run out of memory"
    assert states(report)["memory"] == WARNINGS and report["state"] == WARNINGS
    assert "ran out of memory" in detail(report, "memory")
    assert [e["what"] for e in rec["events"]] == ["memory", "window"]
    assert rec["events"][0]["frames"] == 36 and rec["events"][0]["then"] == "shorter runs"
    assert (rec["events"][1]["was"], rec["events"][1]["now"]) == (36, 28)
    assert "runs shortened from 36 to 28 frames" in detail(report, "memory")
    assert rec["areas"][0]["windows_recorded"] == [28] and rec["areas"][0]["planned"]["window"] == 28
    assert rec["areas"][0]["planned_first"]["window"] == 36, "what was planned before it was lowered"
    later = reporting.make(task_of(go(project, info, index, Seeing(window=36, overlap=4))))
    assert later["reconstruction"]["events"] == [] and later["reconstruction"]["areas"][0]["runs_made_now"] == 0
    assert states(later)["memory"] == WARNINGS, "the results in use were made that way, whenever that was"
    assert "runs shortened from 36 to 28 frames" in detail(later, "memory")


def test_smaller_pictures_are_told_with_their_size(make_project, film):
    class Small(Seeing):
        def inpaint(self, frames, masks, tick):
            if frames.shape[2] > 80:  # Only narrower pictures fit.
                raise OutOfMemory("full")
            return super().inpaint(frames, masks, tick)

    project, info, index = make(make_project, film)
    job = go(project, info, index, Small(window=16, overlap=4))
    report = reporting.make(task_of(job))
    (area,) = report["reconstruction"]["areas"]
    assert area["lowest_scale"] < 1 and area["inference_size"][0] <= 80 < area["crop"][0]
    assert states(report)["scale"] == WARNINGS and f"{area['lowest_scale'] * 100:.0f} %" in detail(report, "scale")
    assert f"{area['inference_size'][0]} × {area['inference_size'][1]} instead of" in detail(report, "scale")


def test_results_of_an_older_version_are_not_called_checked(make_project, film, monkeypatch):
    """They do not say how they were made. The report says that, and not that all was well."""
    project, info, index = make(make_project, film)
    with monkeypatch.context() as m:
        m.setattr(Job, "_provenance", lambda self, piece, window: {})
        go(project, info, index, Seeing(window=16, overlap=4))
    job = go(project, info, index, Seeing(window=16, overlap=4))
    report = reporting.make(task_of(job))
    got = states(report)
    assert got["input"] == got["model"] == got["memory"] == INCONCLUSIVE and report["state"] == INCONCLUSIVE
    assert got["engine"] == PASSED, "the folder of the results is named after the engine and its settings"
    assert "earlier version" in detail(report, "input") and "did not write this down" in detail(report, "input")
    (area,) = report["reconstruction"]["areas"]
    assert area["runs_without_record"] == area["runs"] > 0 and area["engines_recorded"] == []
    assert "Engine of the results: not recorded" in reporting.text(report)
    # A mix: some made now, with a record, and some old.
    mixed = go(project, info, index, Seeing(window=16, overlap=4), (0, 20), force=True)
    report = reporting.make(task_of(mixed))
    (area,) = report["reconstruction"]["areas"]
    assert 0 < area["runs_without_record"] < area["runs"] and states(report)["input"] == INCONCLUSIVE


def test_a_frame_check_is_called_what_it_is(make_project, film):
    project, info, index = make(make_project, film)
    job = go(project, info, index, Seeing(window=16, overlap=4), (40, 41), quick=True)
    report = reporting.make(task_of(job, "frame", [(40, 41)], quick=True))
    assert states(report) == {"job": PASSED, "reconstruction": PASSED}
    assert "never exported" in detail(report, "reconstruction")
    assert report["reconstruction"]["areas"][0]["engine_asked"] == "propainter"
    assert "Frame check" in reporting.text(report)


def test_an_engine_without_a_model_and_without_scenes(make_project, film):
    project, info, index = make(make_project, film, backend="opencv")
    job = go(project, info, index, Seeing(temporal=False))
    report = reporting.make(task_of(job))
    assert states(report)["scenes"] == NOT_APPLICABLE and states(report)["model"] == NOT_APPLICABLE
    assert "Each frame is repaired by itself." in reporting.text(report)


def test_long_lists_are_cut_off_and_counted(make_project, film, lose, monkeypatch):
    monkeypatch.setattr(diagnostics, "MOST", 10)
    project, info, index = make(make_project, film)
    go(project, info, index, Seeing(window=16, overlap=4))
    lost = [i for i in range(2, N - 2) if i % 2 and abs(i - CUT) > 1]
    lose(index, lost)
    job = go(project, info, index, Seeing(window=16, overlap=4), force=True)
    task = task_of(job)
    d = task.reply["diagnostics"]
    assert d["reconstruction"]["stand_ins"]["count"] >= len(lost) > diagnostics.MOST
    assert len(d["reconstruction"]["stand_ins"]["listed"]) == diagnostics.MOST
    assert len(json.dumps(d)) < 40_000, "small enough to keep with every job"
    assert f"{len(lost)} frames could not be read" in detail(reporting.make(task), "input")
    assert "more stand-ins." in reporting.text(reporting.make(task))


def test_the_report_survives_closing_the_window(make_project, film, tmp_path):
    project, info, index = make(make_project, film)
    task = task_of(go(project, info, index, Seeing(window=16, overlap=4)))
    task.took = 12.5
    kept = json.loads(json.dumps(to_data(task)))
    (tmp_path / f"{task.id}.cleanframe").write_text("{}")
    back = from_data(kept, tmp_path)
    one, two = reporting.make(task), reporting.make(back)
    for r in (one, two):
        r.pop("written_at")
        r["job"].pop("ended"), r["job"].pop("seconds_worked")
    assert one == json.loads(json.dumps(two)) or one == two


# -- jobs that say little
def test_a_job_from_before_reports_existed(tmp_path):
    task = Task("export", "Export of old.mp4", "p", "old.mp4", state=DONE, target=str(tmp_path / "old out.mp4"),
                reply={"path": str(tmp_path / "old out.mp4"), "frames": 100, "size": 5_000_000, "encoder": "h264",
                       "checked": ["100 frames", "their timing"]})
    report = reporting.make(task)
    assert not report["recorded"] and "kept no report" in report["why_not_recorded"]
    assert report["state"] == INCONCLUSIVE
    got = states(report)
    assert got["job"] == PASSED and PASSED not in {v for k, v in got.items() if k != "job"}
    assert all(got[k] == INCONCLUSIVE for k in integrity.CHECKS)
    assert "kept no report" in " ".join(reporting.brief(report)) and "not recorded" in reporting.text(report)


@pytest.mark.parametrize(("state", "said"), [(STOPPED, "It was stopped."), ("interrupted", "It was interrupted."),
                                             ("waiting", "It has not started yet.")])
def test_a_job_that_did_not_finish(state, said):
    task = Task("export", "Export", "p", "v.mp4", state=state, target="out.mp4")
    report = reporting.make(task)
    assert report["state"] == NOT_PERFORMED and detail(report, "job") == said
    assert set(states(report).values()) == {NOT_PERFORMED}, "nothing ran, so nothing passed"


def test_a_report_that_could_not_be_made_says_so():
    task = Task("preview", "Preview", "p", "v.mp4", state=DONE,
                reply={"diagnostics": {"format": 1, "error": "KeyError: 'x'"}})
    report = reporting.make(task)
    assert not report["recorded"] and report["why_not_recorded"] == "KeyError: 'x'" and report["state"] == INCONCLUSIVE


# -- exports
def exported(source, target, state=DONE, **more) -> Task:
    info, index = probe(source)
    task = Task("export", f"Export of {source.name}", "p", source.name, state=state, target=str(target),
                clean=False, recover=more.get("recover", False), settings={"encoder": "", "quality": "very_high"})
    try:
        done = export(info, index, None, target, ExportSettings(quality="very_high"), quiet, **more)
    except IntegrityError as exc:
        task.state, task.error, task.hint, task.details = FAILED, str(exc), exc.hint, exc.details
        return task
    result = asdict(done)
    task.reply = {**result, "diagnostics": diagnostics.collect("export", info, index, [(0, len(index))],
                                                               export=result)}
    return task


def test_a_healthy_export(healthy, tmp_path):
    report = reporting.make(exported(healthy, tmp_path / "out.mp4"))
    assert report["state"] == PASSED
    # Since 0.4.0-preview.4 (CF-12) "frames" says what was counted in the file, and three checks are of their own:
    # whether every frame asked for is there, what reading the video brought, and whether the file got its name.
    assert states(report) == {"job": PASSED, "reconstruction": NOT_APPLICABLE, "source": PASSED, "decoding": PASSED,
                              "frames": PASSED, "order": PASSED,
                              "timing": PASSED, "pictures": PASSED, "size": PASSED, "sound": PASSED,
                              "subtitles": NOT_APPLICABLE, "chapters": NOT_APPLICABLE, "publication": PASSED,
                              "recovery": NOT_APPLICABLE}
    assert detail(report, "source") == "All 100 frames asked for, counted as the video was read."
    assert detail(report, "frames") == "100 frames given to the encoder, 100 counted in the file."
    assert "ms" in detail(report, "timing")
    assert "8 of 100 pictures were compared" in detail(report, "pictures")
    assert "The other 92 were not looked at" in detail(report, "pictures")
    words = reporting.text(report)
    for said in ("Frames: 100 written, 100 expected, beginning with frame 1", "Missing: none",
                 "Leave out frames that cannot be read: no", "quality: very_high", "out.mp4"):
        assert said in words, said


def test_an_export_that_left_frames_out(hevc, tmp_path):
    source = hevc["between"]
    gone = [i for i in range(60) if i not in really_there(source)]
    report = reporting.make(exported(source, tmp_path / "out.mp4", recover=True))
    assert report["state"] == WARNINGS and states(report)["recovery"] == WARNINGS
    assert states(report)["frames"] == PASSED, "the frames that are there are all in the file"
    assert f"{len(gone)} frames of the source could not be read" in detail(report, "recovery")
    # Up to 0.4.0-preview.3 this check was titled "Every frame is in the file", passed, and said "52 of 60 frames."
    # (CF-12). What passed is that the frames given to the encoder are in the file; that frames asked for are
    # missing is said by the check about exactly that, which does not pass.
    n = 60 - len(gone)
    assert detail(report, "frames") == f"{n} frames given to the encoder, {n} counted in the file."
    assert states(report)["source"] == WARNINGS and detail(report, "source").startswith(f"{n} of 60 frames asked for.")
    assert not [c for c in report["checks"] if c["state"] == PASSED and "of 60" in c["detail"]]
    assert "Leave out frames that cannot be read: yes" in reporting.text(report)
    assert report["export"]["integrity"]["missing"] == integrity.spans(gone)


def test_an_export_that_was_refused(hevc, tmp_path):
    task = exported(hevc["between"], tmp_path / "out.mp4")
    assert task.state == FAILED and not (tmp_path / "out.mp4").exists()
    report = reporting.make(task)
    got = states(report)
    assert report["state"] == "failed" and got["job"] == "failed"
    assert PASSED not in {got[k] for k in ("timing", "pictures", "sound", "size")}, "they did not run"
    assert got["frames"] in ("failed", NOT_PERFORMED) and got["pictures"] == NOT_PERFORMED
    assert any("could not be read" in e or "missing" in e for e in report["errors"])


def test_recovery_that_was_not_needed(healthy, tmp_path):
    report = reporting.make(exported(healthy, tmp_path / "out.mp4", recover=True))
    assert report["state"] == PASSED and states(report)["recovery"] == PASSED
    assert "not needed" in detail(report, "recovery")


# -- in the window
def test_the_report_of_a_job_in_the_window(desk, healthy, tmp_path, answers):
    from PySide6.QtGui import QGuiApplication

    d = desk(healthy, ai=True)
    d.s.prefs.set("autoplay", False)
    target = tmp_path / "done.mp4"
    d.s.work.export(str(target), ExportSettings(), False)
    wait(d)
    (task,) = d.s.work.queue.tasks
    assert task.state == DONE and task.reply["diagnostics"]["export"]["frames"] == 100
    assert task.reply["diagnostics"]["source"]["frames"] == 100, "the engine sent it with the result"
    d.s.commands.run("queue")
    d.settle()
    assert d.there("job report 0")
    d.s.commands.run(f"queue.report {task.id}")
    d.settle()
    shown = d.s.work.jobReport
    assert d.find("report state").property("text") == shown["label"] == "Passed"
    assert shown["problems"] == [] and len(shown["checks"]) >= 10 and "100 frames" in " ".join(shown["lines"])
    assert not d.there("report text"), "details are not in the way"
    d.click("report details")
    d.settle()
    assert "CHECKS" in d.find("report text").property("text")
    d.click("report copy")
    assert QGuiApplication.clipboard().text() == shown["text"]
    for kind in ("txt", "json"):
        answers["pick"] = str(tmp_path / f"report.{kind}")
        d.s.work.saveReport(kind)
    assert (tmp_path / "report.txt").read_text("utf-8").startswith("CleanFrame report: Export")
    saved = json.loads((tmp_path / "report.json").read_text("utf-8"))
    assert saved["state"] == PASSED and saved["export"]["integrity"]["checks"]["frames"] == PASSED
    assert saved["job"]["target"] == str(target)
    d.s.commands.run("queue.report")  # Of the last job, from the list of commands.
    assert d.s.work.jobReport["title"].startswith("Export")
