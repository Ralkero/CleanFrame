"""Paths beside the corrected ones, found when the corrections of CF-08 to CF-14 were reviewed once more.

Each test is a way in which a guarantee of this phase held on the path that was corrected and not on another one that
does the same thing: another window, another way a job ends, another way a file is read. They fail on the commit
before the correction for the reason their names give.
"""

import json
import os
from dataclasses import asdict
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication

import cleanframe.pipeline.export as exporter
from cleanframe.desk import report as reporting
from cleanframe.desk.queue import DONE, FAILED, RUNNING, STOPPED, Queue, Task
from cleanframe.errors import Cancelled
from cleanframe.media import FrameReader, probe
from cleanframe.pipeline import integrity
from cleanframe.pipeline.integrity import IntegrityError
from cleanframe.project import ExportSettings

from .test_diagnostics_truth import made
from .test_export_integrity import healthy, quiet, run  # noqa: F401
from .test_queue import Bench, ask, end_without_a_word, project, start  # noqa: F401
from .test_report import detail, states

PASSED, BAD, WARNINGS = "passed", "failed", "completed with warnings"
STOPPED_WORDS = ("The processing engine stopped unexpectedly.", "Start it again.")


@pytest.fixture(scope="module")
def checked(healthy, tmp_path_factory):  # noqa: F811
    """A real export and what it said of itself: the bytes of a video that is finished and checked."""
    folder = tmp_path_factory.mktemp("checked")
    done = run(healthy, folder / "made.mp4")
    return (folder / "made.mp4").read_bytes(), {**asdict(done), "path": ""}


def exporting(q, project, target: Path, checked) -> tuple[Task, Path]:  # noqa: F811
    """An export that has just told the queue that its video is complete and checked, and nothing after that."""
    task = q.add(ask(project, "export", [(0, 100)], target=str(target), replace=False), project)
    assert task.state == RUNNING
    kept = target.with_name(f"{target.stem}.finished-abcd1234{target.suffix}")
    kept.write_bytes(checked[0])
    q.engine.jobs[-1]["event"]({"validated": {"file": str(kept), **checked[1], "expect": exporter.sample(kept)}})
    assert task.finished["file"] == str(kept)
    return task, kept


@pytest.fixture
def out(tmp_path) -> Path:
    (tmp_path / "out").mkdir()
    return tmp_path / "out" / "film.mp4"


# -- CF-10: a finished video is never lost or called something else, however the job ends
def test_h01_the_engine_stops_before_the_finished_video_has_its_name(start, project, out, checked):  # noqa: F811
    q = start()
    task, kept = exporting(q, project, out, checked)
    q.engine.end("failed", *STOPPED_WORDS)
    assert task.state == FAILED and task.finished["file"] == str(kept) and kept.read_bytes() == checked[0]
    assert task.error == STOPPED_WORDS[0] and kept.name in task.hint and "nothing has to be made again" in task.hint
    assert task.details["publication"] and task.details["kept"] == str(kept)
    record = task.finished["result"]["integrity"]
    assert record["publication"] == {"state": "kept", "kept_name": kept.name, "reason": "the engine stopped"}
    report = reporting.make(task)
    assert states(report)["publication"] == BAD and kept.name in detail(report, "publication")
    assert states(report)["frames"] == PASSED, "what was checked of the file stands"
    assert not [c for c in report["checks"] if "before the file was checked" in c["detail"]], "it was checked"
    q.retry(task.id)
    job = q.engine.jobs[-1]
    assert job["op"] == "publish" and job["finished"]["file"] == str(kept), "only its name is still to be given"


def test_h01_the_engine_stops_right_after_the_video_got_its_name(start, project, out, checked):  # noqa: F811
    q = start()
    task, kept = exporting(q, project, out, checked)
    kept.rename(out)
    q.engine.end("failed", *STOPPED_WORDS)
    assert task.state == DONE and task.reply["path"] == str(out) and task.finished == {} and task.error == ""
    assert task.reply["integrity"]["publication"] == {"state": "published", "name": "film.mp4", "asked": "film.mp4",
                                                      "later": False}
    assert any("the engine stopped right after this video was saved" in n for n in task.reply["notes"])
    report = reporting.make(task)
    assert states(report)["publication"] == PASSED and report["state"] == task.reply["integrity"]["state"]
    assert out.read_bytes() == checked[0]


def test_h02_stopped_by_hand_at_that_moment(start, project, out, checked):  # noqa: F811
    q = start()
    task, kept = exporting(q, project, out, checked)
    q.cancel()
    q.engine.jobs.pop()["cancelled"]()
    assert task.state == FAILED and task.finished["file"] == str(kept) and kept.is_file(), "not forgotten"
    assert "the export was stopped before it was saved as “film.mp4”" in task.error and kept.name in task.hint
    q.retry(task.id)
    assert q.engine.jobs[-1]["op"] == "publish"


def test_h02_stopped_by_hand_when_it_was_saved_already(start, project, out, checked):  # noqa: F811
    q = start()
    task, kept = exporting(q, project, out, checked)
    kept.rename(out)
    q.cancel()
    q.engine.jobs.pop()["cancelled"]()
    assert task.state == DONE and task.reply["path"] == str(out), "it is not called stopped: the video is there"


def test_h02_a_stopped_export_without_a_finished_video_is_stopped(start, project, out):  # noqa: F811
    q = start()
    task = q.add(ask(project, "export", [(0, 100)], target=str(out), replace=False), project)
    q.cancel()
    q.engine.jobs.pop()["cancelled"]()
    assert task.state == STOPPED and task.finished == {}


def test_h03_saving_a_finished_video_does_not_ask_for_the_source(start, project, out, checked):  # noqa: F811
    """The source may be gone or changed by now, and the drive nearly full. Giving a name needs neither."""
    q = start()
    task, kept = exporting(q, project, out, checked)
    q.engine.end("failed", *STOPPED_WORDS)
    Path(project.source["path"]).unlink()
    task.need = 10 ** 15
    assert Queue.obstacle(task)[0], "as a new export it could not start"
    assert Queue.obstacle(task, saving=True) == ("", "")
    q.retry(task.id)
    assert task.state == RUNNING and q.engine.jobs[-1]["op"] == "publish", task.trouble


def test_h03_saving_still_does_not_replace_the_source(start, project, out, checked):  # noqa: F811
    q = start()
    task, kept = exporting(q, project, out, checked)
    q.engine.end("failed", *STOPPED_WORDS)
    task.target = project.source["path"]
    assert Queue.obstacle(task, saving=True) == ("target", "This export would replace the original video.")


def test_h04_a_finished_video_keeps_the_areas_it_was_made_from(start, project, out, checked):  # noqa: F811
    q = start()
    task, kept = exporting(q, project, out, checked)
    q.engine.end("failed", *STOPPED_WORDS)
    basis, copy = task.basis, Path(task.file).read_bytes()
    project.document.rectangle(10, 10, 60, 40)
    q.refresh(task, project)
    assert task.basis == basis and Path(task.file).read_bytes() == copy and task.finished["file"] == str(kept)


def test_h05_the_window_ends_and_the_jobs_copy_of_the_project_is_gone(start, project, out, checked):  # noqa: F811
    """The video is finished. That the job could not be run again does not make the video lost."""
    q = start()
    task, kept = exporting(q, project, out, checked)
    Path(task.file).unlink()
    end_without_a_word(q)
    back = start().find(task.id)
    assert back.state == FAILED and back.finished["file"] == str(kept) and kept.read_bytes() == checked[0]
    assert "CleanFrame ended before it was saved as “film.mp4”" in back.error


def test_h05_the_same_when_it_had_its_name_already(start, project, out, checked):  # noqa: F811
    q = start()
    task, kept = exporting(q, project, out, checked)
    Path(task.file).unlink()
    kept.rename(out)
    end_without_a_word(q)
    back = start().find(task.id)
    assert back.state == DONE and back.reply["path"] == str(out), (back.state, back.error)
    assert back.reply["integrity"]["publication"]["state"] == "published"
    assert states(reporting.make(back))["publication"] == PASSED


def test_h06_stopping_a_copy_to_another_folder_leaves_nothing_there(out, checked, tmp_path):
    kept = out.with_name("film.finished-abcd1234.mp4")
    kept.write_bytes(checked[0])
    (tmp_path / "usb").mkdir()

    def stop(stage, fraction):
        if fraction > 0:  # In the middle of the copy, when a part of it is in the other folder.
            raise Cancelled()

    with pytest.raises(Cancelled):
        exporter.publish_kept(kept, tmp_path / "usb" / "film.mp4", False, stop, expect=exporter.sample(kept))
    assert os.listdir(tmp_path / "usb") == [] and kept.read_bytes() == checked[0]


def test_h07_clearing_the_list_does_not_drop_a_video_that_waits(start, project, out, checked, tmp_path):  # noqa: F811
    q = start()
    task, kept = exporting(q, project, out, checked)
    q.engine.end("failed", *STOPPED_WORDS)
    other = q.add(ask(project, "export", [(0, 50)], target=str(tmp_path / "other.mp4")), project)
    q.engine.end("failed", "It did not work.", "")
    assert other.state == FAILED
    q.clear_history()
    assert q.tasks == [task] and kept.is_file()


# -- CF-10: leave to replace a file is what the user said, on every way in
def test_h08_an_export_does_not_replace_unless_that_is_said(healthy, tmp_path):  # noqa: F811
    """The function itself, as the classic window and the command line reach it: no leave unless it is given."""
    theirs = tmp_path / "out.mp4"
    theirs.write_bytes(b"somebody's file")
    info, index = probe(healthy)
    done = exporter.export(info, index, None, theirs, ExportSettings(quality="very_high"), quiet)
    assert theirs.read_bytes() == b"somebody's file" and Path(done.path).name == "out (2).mp4"
    done = exporter.export(info, index, None, theirs, ExportSettings(quality="very_high"), quiet, replace=True)
    assert Path(done.path) == theirs and theirs.stat().st_size > 1000


def test_h08_the_engine_takes_no_leave_that_was_not_sent():
    import inspect

    from cleanframe import worker

    assert 'replace=bool(message.get("replace", False))' in inspect.getsource(worker)


def test_h08_the_command_line(healthy, tmp_path, capsys, monkeypatch):  # noqa: F811
    from cleanframe.__main__ import main

    theirs = tmp_path / "out.mp4"
    theirs.write_bytes(b"somebody's file")
    (tmp_path / "out.cleanframe").write_text("somebody's project", "utf-8")
    line = ["cleanframe", "clean", str(healthy), str(theirs), "--rect", "10,10,30,20", "--engine", "opencv"]
    monkeypatch.setattr("sys.argv", line)
    assert main() == 0
    assert theirs.read_bytes() == b"somebody's file" and (tmp_path / "out (2).mp4").stat().st_size > 1000
    assert (tmp_path / "out.cleanframe").read_text("utf-8") == "somebody's project"
    assert "out (2).mp4" in capsys.readouterr().out
    monkeypatch.setattr("sys.argv", [*line, "--replace"])
    assert main() == 0
    assert theirs.stat().st_size > 1000


def test_h09_the_classic_window_takes_what_an_export_tells_on_its_way():
    """A message about the file that is being written has no area in it. That used to be an error."""
    from types import SimpleNamespace

    from cleanframe.ui import window

    me = SimpleNamespace(job="export", active_job={})
    for message in ({"partial": "C:/x/film.exporting-1.mp4"}, {"validated": {"file": "C:/x/film.finished-1.mp4"}}):
        window.Window._job_event(me, message)
    assert me.active_job == {}


def test_h10_saving_elsewhere_replaces_only_what_the_dialog_asked_about(desk, clip, tmp_path, monkeypatch):
    """The system's dialog asks about the name that was typed. The ending of the video is put on afterwards; a file
    under that name was never asked about."""
    from cleanframe.quick import dialogs

    d = desk(clip)
    d.key("R")
    d.drag([d.at(100, 180), d.at(320, 220)])
    work, q = d.s.work, d.s.work.queue
    q.engine = work.engine = Bench()
    q.held = "Not now."
    work.export(str(tmp_path / "film.mp4"), ExportSettings(), True)
    QCoreApplication.processEvents()
    task = q.tasks[0]
    kept = tmp_path / "film.finished-abcd1234.mp4"
    kept.write_bytes(b"the finished video")
    task.state, task.hold, task.error = RUNNING, "", ""
    q._failed(task, "The video is finished, but it could not be saved.", "", {
        "kept": str(kept), "target": task.target, "publication": True, "reason": "Permission denied", "left": "",
        "expect": exporter.sample(kept), "result": {"frames": 3}})
    (tmp_path / "usb").mkdir()
    (tmp_path / "usb" / "wanted.mp4").write_bytes(b"theirs")
    monkeypatch.setattr(dialogs.Dialogs, "pick", lambda _s, *_a, **_k: str(tmp_path / "usb" / "wanted.mov"))
    work.act("redirect", task.id)
    assert task.target == str(tmp_path / "usb" / "wanted.mp4") and task.replace is False
    monkeypatch.setattr(dialogs.Dialogs, "pick", lambda _s, *_a, **_k: str(tmp_path / "usb" / "wanted.mp4"))
    work.act("redirect", task.id)
    assert task.target == str(tmp_path / "usb" / "wanted.mp4") and task.replace is True, "that one was asked about"
    q.remove(task.id)
    d.s.mayClose()


# -- CF-12: every way of telling reads the one record
def test_h11_a_job_without_its_full_report_is_told_from_the_exports_own_record(healthy, tmp_path, monkeypatch):  # noqa: F811
    from .test_export_integrity import lose

    lose(monkeypatch, probe(healthy)[1], lost=[40])
    task = made(healthy, tmp_path / "out.mp4", recover=True)
    whole = reporting.make(task)
    for missing in (None, {"error": "The report could not be put together."}):
        task.reply = {**task.reply, "diagnostics": missing}
        report = reporting.make(task)
        assert report["state"] == whole["state"] == WARNINGS, "what the row in the queue says, the sheet says too"
        assert states(report) == states(whole) and detail(report, "source") == detail(whole, "source")
        assert not report["recorded"] and report["export"]["integrity"] == task.reply["integrity"]
        assert not [c for c in report["checks"] if "did not record its checks" in c["detail"]]
    del task.reply["integrity"]
    bare = reporting.make(task)
    assert bare["state"] == "inconclusive" and "No record of its checks was kept" in detail(bare, "frames")


def test_h12_a_check_that_failed_says_only_what_it_found():
    frames = integrity.Frames(0, 12)
    for i in range(12):
        frames.take(i)
    frames.end()
    why = "12 frames were written and the file has 13 pictures, 1 at a time that another one has."
    record = frames.report({"frames": BAD})
    said = {f["key"]: f for f in integrity.findings(record, failure=why)}
    assert said["frames"]["state"] == BAD and said["frames"]["detail"] == why
    assert "given to the encoder" not in said["frames"]["detail"], "not the words of a check that held, and then these"


def test_h13_a_copy_says_that_nothing_was_decoded(healthy, tmp_path):  # noqa: F811
    done = run(healthy, tmp_path / "copy.mp4", settings={"encoder": "copy"})
    record = done.integrity
    assert record["copied"] and record["checks"]["decoding"] == "not applicable" and record["state"] == PASSED
    said = {f["key"]: f["detail"] for f in integrity.findings(record, done=True)}
    assert said["decoding"].startswith("The pictures were copied as they are stored, without decoding them")
    assert "no piece of the file was refused" not in said["decoding"]


def test_h14_a_part_of_a_video_counts_what_its_reader_passed_over(healthy, tmp_path, monkeypatch):  # noqa: F811
    """An export of the whole video counts pictures without a time. One of a part read them another way, and they
    were dropped there without a word."""
    index = probe(healthy)[1]
    real = FrameReader._pictures

    def odd(self, container, stream):
        for frame in real(self, container, stream):
            if frame.pts is not None and index.lookup(frame.pts) == 40:
                frame.pts = None
            elif frame.pts is not None and index.lookup(frame.pts) == 50:
                frame.pts = int(index.pts[-1]) * 1000 + 7
            yield frame

    monkeypatch.setattr(FrameReader, "_pictures", odd)
    with pytest.raises(IntegrityError):
        run(healthy, tmp_path / "strict.mp4", (20, 90))
    done = run(healthy, tmp_path / "part.mp4", (20, 90), recover=True)
    record = done.integrity
    assert (record["untimed"], record["strangers"], record["missing_count"]) == (1, 1, 2)
    assert record["checks"]["decoding"] == WARNINGS and "strangers" in record["recovery"]["used"]
    said = {f["key"]: f["detail"] for f in integrity.findings(record, done=True)}
    assert "1 picture came without a time" in said["decoding"]


def test_h15_what_the_tray_says_of_a_finished_export_is_what_the_queue_says(healthy, tmp_path, monkeypatch):  # noqa: F811
    from types import SimpleNamespace

    from cleanframe.quick.attention import Attention

    from .test_export_integrity import lose

    good = made(healthy, tmp_path / "good.mp4")
    lose(monkeypatch, probe(healthy)[1], lost=[40])
    short = made(healthy, tmp_path / "short.mp4", recover=True)
    told = []
    me = SimpleNamespace(window=None, quiet=False, s=SimpleNamespace(prefs={"notify": "all"}),
                         tell=lambda title, text, opens, bad=False, sound=False: told.append((title, text, bad)),
                         _reveal=lambda task: "reveal", _queue="queue")
    Attention._emptied(me, [short])
    assert told[-1] == ("Finished, with warnings", f"{short.title}. Saved with frames missing.", True)
    Attention._emptied(me, [good])
    assert told[-1] == ("Finished", good.title, False)
    Attention._emptied(me, [good, short])
    assert told[-1][0] == "Everything is finished" and "1 of them has warnings" in told[-1][1] and told[-1][2]


# -- CF-11: what makes two jobs the same
def test_h16_the_record_of_a_job_survives_a_restart_with_what_was_asked(start, project, tmp_path):  # noqa: F811
    q = start()
    q.held = "Not now."
    q.add(ask(project, "export", [(0, 40)], target=str(tmp_path / "out.mp4")), project)
    other = __import__("dataclasses").replace(project, export=ExportSettings("libx265"))
    second = q.add(ask(other, "export", [(0, 40)], target=str(tmp_path / "out.mp4")), other)
    assert second.asked["target"] and Path(second.target).name == "out (2).mp4"
    assert q.save() and json.loads(q.keep.file.read_text("utf-8"))["tasks"][1]["asked"] == second.asked
    end_without_a_word(q)
    r = start()
    r.held = "Not now."
    back = r.find(second.id)
    assert back.asked == second.asked
    assert r.add(ask(other, "export", [(0, 40)], target=str(tmp_path / "out.mp4")), other) is back, "no third job"
