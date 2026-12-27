"""The queue: kept on disk, put right after a crash, and careful about videos and targets that changed."""

import json
import os
import shutil
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication

from cleanframe.desk import queue as queues
from cleanframe.desk.keep import Keep
from cleanframe.desk.queue import (
    DONE,
    FAILED,
    HELD,
    INTERRUPTED,
    RESTORED,
    RUNNING,
    STOPPED,
    TROUBLE,
    WAITING,
    Queue,
    Task,
    from_data,
    to_data,
)
from cleanframe.media import probe
from cleanframe.project import ExportSettings, Project


class Bench:
    """Stands in for the engine: does nothing until told what came of it."""

    def __init__(self):
        self.hardware, self.jobs, self.said = {"gpu": "None"}, [], []
        self.process = object()

    def busy(self):
        return bool(self.jobs)

    def request(self, op, **more):
        self.jobs.append({"op": op, **more})

    def control(self, what):
        self.said.append(what)

    def end(self, how="done", *what):
        self.jobs.pop()[how](*(what or ({"path": "", "size": 1, "frames": 1, "notes": [], "seconds": 1},)))
        QCoreApplication.processEvents()


@pytest.fixture
def project(clip, tmp_path, make_project):
    """A project of a copy of the clip, which may be moved and changed."""
    source = tmp_path / "in" / "Holiday.mp4"
    source.parent.mkdir()
    shutil.copy2(clip, source)
    made, _, _ = make_project(source)
    return made


@pytest.fixture
def start(tmp_path, desk):
    """Queues that share a folder, like windows one after the other."""
    desk()  # For Qt.
    folder = tmp_path / "queue"

    def go(engine=True):
        q = Queue(Bench() if engine else None, tmp_path, Keep(folder))
        return q

    go.folder = folder
    return go


def ask(project, kind="preview", ranges=((0, 10),), **more):
    return Task(kind, f"{kind} {ranges}", project.id, "Holiday.mp4", ranges=list(ranges), **more)


def end_without_a_word(q):
    """As if its process were gone."""
    q._soon.stop()
    q.save()
    data = json.loads(q.keep.file.read_text("utf-8"))
    data["owner"] = {"pid": 999999, "started": 1.0}
    q.keep.file.write_text(json.dumps(data), "utf-8")
    q.held = "gone"
    q.keep.release()  # What the system does when a process ends.
    q.keep = None


def test_everything_about_a_job_comes_back(start, project, tmp_path):
    q = start()
    project.export = ExportSettings("libx265", "very_high", False)
    q.held = "Not now."
    first = q.add(ask(project, ranges=[(3, 9), (20, 30)]), project)
    second = q.add(ask(project, "export", [(5, 45)], target=str(tmp_path / "out.mkv"), need=1234, clean=False,
                       replace=True, batch="b1", project_file="C:/x.cleanframe"), project)
    q.move(second.id, -1)
    q.close()
    r = start()
    assert [t.id for t in r.tasks] == [second.id, first.id] and not r.running()
    back = r.tasks[0]
    for name in ("kind", "title", "project_id", "video", "looks", "areas", "names", "engines", "ranges", "force",
                 "target", "clean", "replace", "source", "settings", "need", "created", "batch", "project_file"):
        assert getattr(back, name) == getattr(second, name), name
    assert back.settings["encoder"] == "libx265" and back.source == project.source
    assert all(t.state == WAITING and t.hold == RESTORED for t in r.tasks)
    # The copy of the project is as it was, whatever happened to the original since.
    kept = Project.load(back.file)
    assert (kept.document.layer.bitmap == project.document.layer.bitmap).all() and kept.export.quality == "very_high"
    assert len(json.dumps(to_data(back))) < 3000  # No pictures in the list.


def test_nothing_starts_by_itself_but_new_work_does(start, project):
    q = start(engine=False)
    q.add(ask(project), project)
    q.close()
    r = start()
    r.next()
    assert not r.running() and len(r.restored()) == 1
    new = r.add(ask(project, ranges=[(20, 25)]), project)
    assert r.running() is new
    r.engine.end()
    assert not r.running() and new.state == DONE
    r.resume_all()
    assert r.running() is not None and not r.restored()


def test_asking_for_the_same_again_starts_what_was_left(start, project):
    q = start(engine=False)
    old = q.add(ask(project), project)
    q.close()
    r = start()
    again = r.add(ask(project), project)
    assert again.id == old.id and r.running() is again and len(r.tasks) == 1


@pytest.mark.parametrize("phase,word", [("ai", "everything that was finished"), ("file", "from its start")])
def test_a_crash_leaves_interrupted_jobs_not_finished_ones(start, project, tmp_path, phase, word):
    q = start()
    running = q.add(ask(project, "export", [(0, 50)], target=str(tmp_path / "out.mp4")), project)
    q.add(ask(project), project)
    left = tmp_path / "out.exporting-abcd1234.mp4"
    left.write_bytes(b"half")
    q.engine.jobs[-1]["event"]({"partial": str(left)})
    q.engine.jobs[-1]["status"]({"id": 1, "event": "progress", "overall": 0.6,
                                 "stage": "Exporting" if phase == "file" else "Rebuilding “Area 1”"})
    assert running.phase == phase and running.state == RUNNING
    end_without_a_word(q)
    r = start()
    was, waits = r.tasks
    assert was.id == running.id and was.state == INTERRUPTED and "ended while" in was.error and word in was.hint
    assert not left.exists() and waits.hold == RESTORED
    r.resume_all()
    assert r.running().id == running.id and r.running().state == RUNNING and not was.error


def test_a_file_of_somebody_else_is_not_taken_for_a_leftover(start, project, tmp_path):
    q = start()
    task = q.add(ask(project, "export", [(0, 50)], target=str(tmp_path / "out.mp4")), project)
    mine = tmp_path / "precious.mp4"
    mine.write_bytes(b"x")
    task.partial = str(mine)
    end_without_a_word(q)
    start()
    assert mine.exists()


def test_a_real_process_that_is_killed(start, project, tmp_path):
    path = tmp_path / "p.cleanframe"
    project._write(path)
    code = textwrap.dedent(f"""
        import os, sys
        from pathlib import Path
        from PySide6.QtCore import QCoreApplication
        app = QCoreApplication([])
        from cleanframe.desk.keep import Keep
        from cleanframe.desk.queue import Queue, Task
        from cleanframe.project import Project
        sys.path.insert(0, {str(Path(__file__).parents[1])!r})
        class Engine:
            hardware, jobs = {{"gpu": ""}}, []
            def busy(self): return False
            def request(self, op, **more): pass
        project = Project.load(Path({str(path)!r}))
        q = Queue(Engine(), Path({str(tmp_path)!r}), Keep(Path({str(start.folder)!r})))
        for n in range(3):
            q.add(Task("preview", str(n), project.id, "v", ranges=[(n, n + 5)]), project)
        q.save()
        q.tasks[1].title = "never written"
        os._exit(3)
    """)
    assert subprocess.run([sys.executable, "-c", code], timeout=60).returncode == 3
    r = start()
    assert [(t.title, t.state) for t in r.tasks] == [("0", INTERRUPTED), ("1", WAITING), ("2", WAITING)]
    assert all(t.file.is_file() for t in r.tasks)


def test_states_after_closing_in_the_middle(start, project):
    for how, state, hold in (("run", INTERRUPTED, ""), ("pause", WAITING, HELD), ("cancel", STOPPED, "")):
        q = start()
        q.clear_history()
        task = q.add(ask(project), project)
        if how != "run":
            getattr(q, how)()
        q.close()
        r = start()
        [back] = [t for t in r.tasks if t.id == task.id]
        assert (back.state, back.hold) == (state, hold), how
        r.remove(task.id)
        r.close()


def test_failed_and_finished_ones_are_remembered(start, project):
    q = start()
    q.add(ask(project), project)
    q.engine.end("failed", "It broke.", "Try less.")
    q.add(ask(project, ranges=[(1, 5)]), project)
    q.engine.end("done", {"summary": {"frames_rendered": 4, "frames_reused": 0, "log": [1, 2]}, "recipes": ["abc"]})
    q.close()
    r = start()
    by = {t.state: t for t in r.tasks}
    assert by[FAILED].error == "It broke." and by[FAILED].file.is_file()
    assert by[DONE].reply == {"summary": {"frames_rendered": 4, "frames_reused": 0}, "recipes": ["abc"]}
    assert not by[DONE].file.exists() and not r.restored()
    r.retry(by[FAILED].id)
    assert r.running() is by[FAILED]


def test_a_damaged_list_is_replaced_by_the_one_before(start, project):
    q = start(engine=False)
    q.add(ask(project), project)
    q.save()
    q.add(ask(project, ranges=[(1, 2)]), project)
    end_without_a_word(q)
    [file] = start.folder.glob("*.json")
    backup = json.loads(file.with_suffix(".bak").read_text("utf-8"))
    assert len(backup["tasks"]) in (1, 2)
    backup["owner"] = {"pid": 999999, "started": 1.0}
    file.with_suffix(".bak").write_text(json.dumps(backup), "utf-8")
    file.write_text(file.read_text("utf-8")[:-40], "utf-8")
    r = start()
    assert len(r.tasks) == len(backup["tasks"]) and "damaged" in r.notes[0]


@pytest.mark.parametrize("content", ["", "{", "[]", '{"format": 1, "tasks": [{}], "sum": "x"}', "\x00" * 50])
def test_an_unreadable_list_is_set_aside(start, project, content):
    start.folder.mkdir()
    (start.folder / "abc.json").write_text(content, "utf-8")
    (start.folder / "feed.cleanframe").write_bytes(b"paint")
    os.utime(start.folder / "feed.cleanframe", (1, 1))
    q = start()
    assert not q.tasks and "damaged" in q.notes[0]
    [kept] = start.folder.glob("*.damaged-*")
    assert kept.read_text("utf-8") == content and (start.folder / "feed.cleanframe").exists()
    q.add(ask(project), project)  # And the queue works.
    assert q.running()


def test_a_newer_list_is_left_alone(start):
    start.folder.mkdir()
    (start.folder / "abc.json").write_text('{"format": 99}', "utf-8")
    q = start()
    assert not q.tasks and "newer" in q.notes[0] and (start.folder / "abc.json").read_text("utf-8") == '{"format": 99}'


def test_two_windows_do_not_take_each_others_jobs(start, project):
    a = start(engine=False)
    a.add(ask(project), project)
    a.save()
    b = start(engine=False)
    assert not b.tasks
    b.add(ask(project, ranges=[(1, 2)]), project)
    b.save()
    a.save()
    end_without_a_word(a)
    end_without_a_word(b)
    assert len(start().tasks) == 2


def test_one_bad_job_does_not_take_the_others_with_it(start, project):
    q = start(engine=False)
    good = q.add(ask(project), project)
    data = to_data(good)
    for bad in ({**data, "id": "../../x"}, {**data, "state": "odd"}, {**data, "ranges": 5}, {**data, "kind": "x"}):
        with pytest.raises((ValueError, TypeError)):
            from_data(bad, start.folder)
    lost = q.add(ask(project, ranges=[(1, 2)]), project)
    lost.file.unlink()
    q.close()
    r = start()
    assert [t.state for t in r.tasks] == [WAITING, FAILED] and "gone" in r.tasks[1].error


def test_old_copies_of_projects_are_tidied_up(start, project):
    q = start(engine=False)
    kept = q.add(ask(project), project)
    for name, age in (("0123456789ab", 5 * 86400), ("ba9876543210", 60)):
        file = start.folder / f"{name}.cleanframe"
        file.write_bytes(b"x")
        os.utime(file, (time.time() - age,) * 2)
    os.utime(kept.file, (1, 1))
    q.close()
    start()
    assert sorted(p.stem for p in start.folder.glob("*.cleanframe")) == sorted([kept.id, "ba9876543210"])


def test_the_list_still_works_when_it_cannot_be_written(start, project, monkeypatch):
    q = start()
    told = []
    q.unsaved.connect(told.append)
    monkeypatch.setattr("cleanframe.desk.keep.os.fsync", lambda _f: (_ for _ in ()).throw(OSError(28, "No space")))
    q.add(ask(project), project)
    q.save()
    q.save()
    assert told == ["No space"] and q.running()


# -- videos and targets that changed
def test_a_video_that_was_moved_is_found_again(start, project, tmp_path):
    q = start()
    q.held = "Not now."
    a = q.add(ask(project), project)
    b = q.add(ask(project, ranges=[(1, 5)]), project)
    old = Path(project.source["path"])
    new = tmp_path / "Holiday moved.mp4"
    old.rename(new)
    q.held = ""
    stuck = []
    q.stuck.connect(stuck.append)
    q.next()
    assert not q.running() and stuck == [a, b] and a.fault == "missing" and str(old) in a.trouble
    info, _ = probe(new)
    assert q.relink(info.identity()) == 2
    assert q.running() is a and Project.load(b.file).source["path"] == str(new) and not b.hold


def test_a_video_with_other_content_is_not_used(start, project, tmp_path):
    q = start()
    q.held = "Not now."
    task = q.add(ask(project), project)
    path = Path(project.source["path"])
    path.write_bytes(path.read_bytes() + b"more")
    q.held = ""
    q.next()
    assert not q.running() and (task.hold, task.fault) == (TROUBLE, "changed")
    assert q.relink({**project.source, "fingerprint": "other"}) == 0
    # The others in the queue go on.
    q.hold(task.id, False)
    assert not q.running() and task.fault == "changed"


def test_targets(start, project, tmp_path):
    q = start()
    q.held = "Not now."
    target = tmp_path / "gone" / "a.mp4"
    a = q.add(ask(project, "export", [(0, 50)], target=str(target)), project)
    b = q.add(ask(project, "export", [(0, 40)], target=str(target)), project)  # The same name twice.
    assert Path(b.target).name == "a (2).mp4" and not b.replace
    c = q.add(ask(project, "export", [(0, 30)], target=project.source["path"], replace=True), project)
    d = q.add(ask(project, "export", [(0, 20)], target=str(tmp_path / "big.mp4"), need=1 << 60), project)
    ok = q.add(ask(project), project)
    q.held = ""
    q.next()
    assert q.running() is ok  # One that can start does.
    assert [t.fault for t in (a, b, c, d)] == ["target"] * 4
    assert "does not exist" in a.trouble and "original" in c.trouble and "too little space" in d.trouble
    q.engine.end()
    q.redirect(a, str(tmp_path / "b.mp4"), False)
    assert q.running() is a and "b.mp4" in a.title


# -- a project that changed after a job was added
def test_what_to_do_when_the_project_changed(start, project, tmp_path):
    q = start()
    q.held = "Not now."
    task = q.add(ask(project, "export", [(0, 50)], target=str(tmp_path / "a.mp4")), project)
    before = task.looks.copy()
    project.document.rectangle(10, 10, 60, 60)
    q.compare(project.id, project.document)
    assert "changed after" in task.outdated and task.looks == before
    new = q.renew(task, project)  # A second one, with the present areas and a name of its own.
    assert new is not task and new.looks != before and not new.outdated and Path(new.target).name == "a (2).mp4"
    assert task.looks == before and (Project.load(task.file).document.layer.bitmap[12, 12] == 0)
    q.refresh(task, project)  # Or the first one takes them over.
    assert task.looks == new.looks and not task.outdated and Project.load(task.file).document.layer.bitmap[12, 12]


def test_jobs_can_wait_one_by_one(start, project):
    q = start()
    q.held = "Not now."
    a, b = q.add(ask(project), project), q.add(ask(project, ranges=[(1, 5)]), project)
    q.hold(a.id, True)
    q.held = ""
    q.next()
    assert q.running() is b and a.hold == HELD
    q.engine.end()
    assert not q.running()
    q.hold(a.id, False)
    assert q.running() is a


def test_a_long_history_is_shortened(start, project, monkeypatch):
    monkeypatch.setattr(queues, "HISTORY", 3)
    q = start()
    for n in range(6):
        q.add(ask(project, ranges=[(n, n + 2)]), project)
        q.engine.end()
    q.save()
    assert sum(t.state == DONE for t in q.tasks) == 3


# -- in the window
def test_the_queue_is_there_after_closing(desk, clip, tmp_path):
    d = desk(clip)
    s = d.s
    s.edit.document.rectangle(100, 180, 320, 220)
    s.edit.edited()
    s.work.export(str(tmp_path / "a.mp4"), ExportSettings(), True, (5, 25))
    s.work.start("clip")
    assert len(s.work.queue.waiting()) == 2
    d.close()
    e = desk(size=(1440, 900))
    e.spin(0.2)
    n = e.s.work.counts
    assert (n["waiting"], n["restored"], n["ready"]) == (2, 2, 0)
    assert any("2 jobs wait" in m["text"] and m["action"] == "queue.continue" for m in e.s.notices)
    [first, second] = e.s.work.tasks
    assert first["hold"] == "restored" and first["openable"] and "high quality" in first["how"]
    e.s.cmd.run("queue")
    e.spin(0.2)
    e.s.work.act("open", second["id"])  # From the copy that belongs to the job.
    e.until(lambda: e.s.info is not None, 20, "opening")
    assert e.s.project_path is None and e.s.dirty and len(e.s.edit.document.used_layers()) == 1
    assert e.s.work.tasks[0]["mine"]
    e.s.cmd.run("queue.continue")
    assert e.s.work.counts["ready"] == 2
