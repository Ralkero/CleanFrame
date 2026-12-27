"""CF-08: "the queue is saved and no job is at risk" means that every job can go on after a restart. For that the list
*and* each job's copy of the project have to be in the folder of the queue: the copy it was queued with, whole.

The faults are put where the system would put them: opening a file for writing fails, or a file is changed or gone.
What the queue then says is its own doing. Numbers as in the list of the audit (A01 … A20)."""

import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtCore import QCoreApplication

from cleanframe.desk.keep import Keep
from cleanframe.desk.queue import DONE, FAILED, INTERRUPTED, RESTORED, RUNNING, WAITING, Queue
from cleanframe.pipeline.resolve import Resolution
from cleanframe.pipeline.shape import ShapeCache
from cleanframe.pipeline.store import Library
from cleanframe.project import Project

from .test_queue import Bench, ask, project  # noqa: F401

HERE = Path(__file__).parent


def is_copy(path: Path) -> bool:
    """A job's copy of a project, under its name or while it is being written. The list has one dot in its name."""
    return ".cleanframe" in path.name or (path.suffix == ".part" and path.name.count(".") >= 2)


@pytest.fixture
def storage(tmp_path):
    """``storage(copies=False, lists=False)``: from now on the folder of the queue takes no such file. ``mend()``."""
    patch, folder = pytest.MonkeyPatch(), tmp_path / "queue"
    real = io.open

    def go(copies=False, lists=False, after=0):
        left = [after]  # So many may still be written.

        def opening(file, mode="r", *more, **options):
            if not isinstance(file, int) and "b" in mode + "b" * ("w" in mode) and ("w" in mode or "a" in mode or
                                                                                    "x" in mode or "+" in mode):
                path = Path(file)
                if path.parent == folder and path.suffix != ".lock" and (copies if is_copy(path) else lists):
                    if left[0] <= 0:
                        raise OSError(28, "No space left on device")
                    left[0] -= 1
            return real(file, mode, *more, **options)

        patch.undo()
        patch.setattr(io, "open", opening)

    go.mend, go.folder = patch.undo, folder
    yield go
    patch.undo()


@pytest.fixture
def start(tmp_path, desk):
    """Queues that share a folder, like windows one after the other. Each has a temporary folder of its own, and the
    one before is removed with everything in it, as the system does with temporary files."""
    desk()
    folder, n = tmp_path / "queue", [0]

    def go(engine=True, where=folder, held=True):
        for old in tmp_path.glob("window *"):
            shutil.rmtree(old)
        n[0] += 1
        q = Queue(Bench() if engine else None, tmp_path / f"window {n[0]}", Keep(where))
        q.held = "Not now." if held else ""
        return q

    go.folder = folder
    return go


def more(project) -> None:  # noqa: F811
    """The project is worked on: one more area."""
    project.document.add_layer()
    project.document.rectangle(200, 20, 260, 60)


def safe(q) -> bool:
    """What the queue promises: saved, and nothing would be lost."""
    p = q.persistence()
    return p["state"] == "saved" and not p["at_risk"]


def total(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def can_go_on(q, task_id, content: str = "") -> bool:
    task = q.find(task_id)
    return bool(task and task.state in (WAITING, INTERRUPTED) and not task.error.startswith("Its copy") and
                task.file.is_file() and (not content or total(task.file) == content))


def rect_of(file: Path) -> tuple:
    return tuple(int(v) for v in Project.load(file).document.layers[0].box())


def never_a_promise_that_is_not_kept(start, q, ids, closing: bool = True):
    """The sentence of the audit: whatever the queue called safe has to be there in the next window."""
    promised = safe(q)
    if closing:
        promised = q.save_for_closing() and safe(q) and promised
        promised = q.close() and promised
    else:
        q.keep.release()
    r = start()
    there = all(can_go_on(r, i) for i in ids)
    assert there or not promised, "called saved with nothing at risk, and the job cannot go on"
    return promised, r


# -- A01 to A03: what fails
def test_a01_the_copy_fails_while_the_list_can_be_written(start, project, storage):  # noqa: F811
    q = start()
    storage(copies=True)
    task = q.add(ask(project), project)
    q.save()
    assert task.file.parent != start.folder and task.file.is_file(), "it can run, from a temporary copy"
    promised, r = never_a_promise_that_is_not_kept(start, q, [task.id])
    assert not promised
    back = r.find(task.id)
    assert back is not None and back.state == FAILED and "could not be kept with the queue" in back.error
    assert "No space left on device" in back.error and back.hint


def test_a01_what_the_queue_says_about_it(start, project, storage):  # noqa: F811
    q = start()
    storage(copies=True)
    told = []
    q.kept.connect(lambda: told.append(q.persistence()["state"]))
    task = q.add(ask(project), project)
    assert q.save(), "the list itself was written"
    p, u = q.persistence(), q.unkept()
    assert p["state"] == "copies" and p["at_risk"] and "No space left on device" in p["why"]
    assert u == {"list": "saved", "copies": [{"id": task.id, "title": task.title, "why": "No space left on device"}],
                 "jobs": [task.id]}
    assert told and told[-1] == "copies" and q._again.isActive(), "it says so, and tries again by itself"
    assert not q.save_for_closing() and not q.close()
    data = json.loads(next(start.folder.glob("*.json")).read_text("utf-8"))
    assert data["tasks"][0]["loose"] and not data["tasks"][0]["snapshot"]["name"], "the list does not claim a copy"


def test_a02_the_list_fails_while_the_copy_is_written(start, project, storage):  # noqa: F811
    q = start()
    storage(lists=True)
    task = q.add(ask(project), project)
    assert not q.save()
    assert task.file.parent == start.folder and task.file.is_file()
    p, u = q.persistence(), q.unkept()
    assert p["state"] == "never" and p["at_risk"] and u["list"] == "never" and u["copies"] == []
    assert u["jobs"] == [task.id]
    promised, r = never_a_promise_that_is_not_kept(start, q, [task.id])
    assert not promised and r.tasks == []


def test_a03_both_fail(start, project, storage):  # noqa: F811
    q = start()
    storage(copies=True, lists=True)
    task = q.add(ask(project), project)
    assert not q.save()
    p, u = q.persistence(), q.unkept()
    assert p["state"] == "never" and p["at_risk"]
    assert u["list"] == "never" and [c["id"] for c in u["copies"]] == [task.id] and u["jobs"] == [task.id]
    promised, r = never_a_promise_that_is_not_kept(start, q, [task.id])
    assert not promised and r.tasks == []
    assert not list(start.folder.glob("*.cleanframe")) and not list(start.folder.glob("*.part"))


# -- A04 to A06: storage that comes and goes
def test_a04_the_copy_is_kept_as_soon_as_there_is_room(start, project, storage, tmp_path):  # noqa: F811
    q = start()
    storage(copies=True)
    task = q.add(ask(project), project)
    queued, temporary = total(task.file), task.file
    project.document.layers[0].name = "Changed after it was queued"
    assert q.save() and not safe(q)
    storage.mend()
    q._again.timeout.emit()  # What the timer does after a while.
    assert safe(q) and q.unkept() == {"list": "saved", "copies": [], "jobs": []} and not q._again.isActive()
    assert task.file.parent == start.folder
    assert total(task.file) == queued, "the bytes that were queued, not the project as it is now"
    assert not temporary.exists()
    promised, r = never_a_promise_that_is_not_kept(start, q, [task.id])
    assert promised and can_go_on(r, task.id, queued) and r.find(task.id).hold == RESTORED


def test_a05_room_comes_back_just_before_closing(start, project, storage):  # noqa: F811
    q = start()
    storage(copies=True)
    task = q.add(ask(project), project)
    queued = total(task.file)
    q.save()
    storage.mend()  # And nothing else happens before the window closes.
    assert q.save_for_closing() and safe(q)
    assert q.close()
    r = start()
    assert can_go_on(r, task.id, queued)


@pytest.mark.parametrize("what", ["copy gone", "copy cut", "folder full"])
def test_a06_storage_goes_away_just_before_closing(start, project, storage, what):  # noqa: F811
    q = start()
    task = q.add(ask(project), project)
    assert q.save() and safe(q)
    if what == "copy gone":
        task.file.unlink()
    elif what == "copy cut":
        task.file.write_bytes(task.file.read_bytes()[:-40])
    else:
        storage(copies=True, lists=True)
        task.title = "A change that cannot be written any more"
    assert not q.save_for_closing()
    p = q.persistence()
    assert p["state"] != "saved" and p["at_risk"] and q.unkept()["jobs"] == [task.id]
    if what != "folder full":
        assert q.unkept()["list"] == "saved" and [c["id"] for c in q.unkept()["copies"]] == [task.id]
    assert not q.close()
    storage.mend()
    r = start()
    assert can_go_on(r, task.id) == (what == "folder full"), "what was saved before is still there"


# -- A07 to A09: a file is there, and it is not the copy
def other_revision(project, task, tmp_path):  # noqa: F811
    """The same project in the state before: another area, written where the copy is."""
    earlier = Project.load(task.file)
    more(earlier)
    made = tmp_path / "earlier.cleanframe"
    earlier._write(made)
    return made.read_bytes()


@pytest.mark.parametrize("what", ["a07 earlier revision", "a08 cut short", "a09 of another job"])
def test_a07_a08_a09_a_file_with_the_right_name_is_not_enough(start, project, tmp_path, what):  # noqa: F811
    q = start()
    task = q.add(ask(project), project)
    more(project)
    other = q.add(ask(project, ranges=[(20, 30)]), project)
    assert q.save() and safe(q) and total(task.file) != total(other.file)
    queued = task.file.read_bytes()
    q.keep.release()
    q._soon.stop(), q._again.stop()
    spoiled = {"a07": lambda: other_revision(project, task, tmp_path), "a08": lambda: queued[: len(queued) // 2],
               "a09": other.file.read_bytes}[what[:3]]()
    assert len(spoiled) != len(queued) or what[:3] != "a08"
    task.file.write_bytes(spoiled)
    r = start()
    back = r.find(task.id)
    assert back.state == FAILED and "not the one it was queued with" in back.error, back.error
    assert not safe(r) or r.unkept()["jobs"] == [], "a job that cannot go on is not counted as kept"
    assert can_go_on(r, other.id), "the other job is not touched by it"
    r.retry(back.id)
    assert back.state == FAILED, "trying again would run something that nobody queued"


def test_a07_the_same_size_and_another_content(start, project):  # noqa: F811
    """What only a checksum finds: one bit is different."""
    q = start()
    task = q.add(ask(project), project)
    assert q.save()
    data = bytearray(task.file.read_bytes())
    data[len(data) // 2] ^= 1
    task.file.write_bytes(bytes(data))
    assert q.save() and safe(q), "between savings only the size is looked at, to keep saving quick"
    assert not q.save_for_closing() and not safe(q), "before closing every copy is compared with its checksum"
    assert [c["id"] for c in q.unkept()["copies"]] == [task.id]
    q.close()
    assert start().find(task.id).state == FAILED


def test_a08_a_copy_that_was_changed_is_not_run(start, project):  # noqa: F811
    q = start(held=False)
    first = q.add(ask(project), project)
    second = q.add(ask(project, ranges=[(20, 30)]), project)
    assert first.state == RUNNING and second.state == WAITING
    second.file.write_bytes(second.file.read_bytes()[:100])
    q.engine.end()
    assert second.state == FAILED and "was not started" in second.error and len(q.engine.jobs) == 0
    assert q.unkept()["jobs"] == [], "it has said so; there is nothing left that could still be lost"


# -- A10 to A12
def test_a10_some_jobs_are_kept_and_some_are_not(start, project, storage):  # noqa: F811
    q = start()
    kept = q.add(ask(project), project)
    storage(copies=True)
    loose = q.add(ask(project, ranges=[(20, 30)]), project)
    assert q.save()
    u = q.unkept()
    assert [c["id"] for c in u["copies"]] == [loose.id] and u["jobs"] == [loose.id] and u["list"] == "saved"
    assert q.persistence()["state"] == "copies"
    promised, r = never_a_promise_that_is_not_kept(start, q, [kept.id, loose.id])
    assert not promised and can_go_on(r, kept.id) and r.find(loose.id).state == FAILED


def test_a11_a_job_gets_the_project_anew_while_nothing_can_be_written(start, project, storage, tmp_path):  # noqa: F811
    q = start()
    task = q.add(ask(project), project)
    assert q.save() and q.save() and safe(q)
    first, first_sum = task.file, total(task.file)
    storage(copies=True)
    more(project)
    q.refresh(task, project)
    assert task.file != first and first.is_file() and total(first) == first_sum, "the copy on disk is not changed"
    q.save()
    assert not safe(q) and [c["id"] for c in q.unkept()["copies"]] == [task.id]
    now = total(task.file)
    more(project)
    twin = q.renew(task, project)
    assert twin is not None and twin.loose and q.unkept()["jobs"] == [task.id, twin.id]
    storage.mend()
    assert q.save() and safe(q)
    assert total(task.file) == now and task.file.parent == start.folder and task.file.name != first.name
    promised, r = never_a_promise_that_is_not_kept(start, q, [task.id, twin.id])
    assert promised and can_go_on(r, task.id, now) and len(Project.load(r.find(task.id).file).document.layers) == 2


def test_a12_the_open_project_changes_after_queueing(start, project):  # noqa: F811
    q = start()
    task = q.add(ask(project), project)
    queued, layers = total(task.file), len(project.document.layers)
    more(project)
    project.process.stand_in_limit = 0
    assert q.save() and q.save_for_closing() and q.close()
    r = start()
    back = Project.load(r.find(task.id).file)
    assert total(r.find(task.id).file) == queued and len(back.document.layers) == layers
    assert back.process.stand_in_limit != 0


# -- A13 to A15: another folder, and what was there before
def test_a13_another_folder_takes_loose_copies_as_well(start, project, storage, tmp_path):  # noqa: F811
    q = start()
    kept = q.add(ask(project), project)
    storage(copies=True)
    loose = q.add(ask(project, ranges=[(20, 30)]), project)
    q.save()
    sums = {t.id: total(t.file) for t in (kept, loose)}
    other = tmp_path / "elsewhere" / "queue"
    assert q.keep_in(other) == "" and safe(q) and q.unkept()["copies"] == []
    assert all(t.file.parent == other and total(t.file) == sums[t.id] for t in (kept, loose))
    assert not list(start.folder.glob("*.json")) and not list(start.folder.glob("*.cleanframe"))
    assert q.close()
    r = start(where=other)
    assert all(can_go_on(r, i, sums[i]) for i in sums)


def test_a14_moving_to_another_folder_fails_half_way(start, project, tmp_path, monkeypatch):  # noqa: F811
    q = start()
    tasks = [q.add(ask(project, ranges=[(n, n + 5)]), project) for n in range(3)]
    assert q.save() and q.save()
    before = {f.name: f.read_bytes() for f in start.folder.iterdir() if f.suffix != ".lock"}
    files = [t.file for t in tasks]
    other, real, count = tmp_path / "elsewhere" / "queue", io.open, [0]

    def opening(file, mode="r", *more, **options):
        if not isinstance(file, int) and Path(file).parent == other and "w" in mode and Path(file).suffix != ".lock":
            count[0] += 1
            if count[0] == 2:
                raise OSError(28, "No space left on device")
        return real(file, mode, *more, **options)

    monkeypatch.setattr(io, "open", opening)
    why = q.keep_in(other)
    monkeypatch.undo()
    assert "No space left on device" in why and str(other) in why
    assert q.keep.folder == start.folder and [t.file for t in tasks] == files and safe(q)
    assert {f.name: f.read_bytes() for f in start.folder.iterdir() if f.suffix != ".lock"} == before
    assert not [f for f in other.iterdir() if f.suffix != ".lock"], "nothing half-made stays in the new place"
    assert q.close()
    assert all(can_go_on(start(), t.id) for t in tasks)


def test_a15_the_list_before_and_its_backup_can_still_be_used(start, project, storage):  # noqa: F811
    q = start()
    task = q.add(ask(project), project)
    assert q.save() and q.save()
    first, first_sum = task.file, total(task.file)
    more(project)
    q.refresh(task, project)  # A new copy, under a new name.
    second = task.file
    assert second != first and second.parent == start.folder
    storage(lists=True)
    assert not q.save() and first.is_file() and second.is_file()
    storage.mend()
    # The window ends without a word. The list on disk is the earlier one, and it names the earlier copy.
    q._soon.stop(), q._again.stop()
    data = json.loads(q.keep.file.read_text("utf-8"))
    data["owner"] = {"pid": 999999, "started": 1.0}
    q.keep.file.write_text(json.dumps(data), "utf-8")
    q.keep.release()
    q.keep = None
    r = start()
    assert can_go_on(r, task.id, first_sum)


def test_a15_a_backup_keeps_the_copies_it_names(start, project):  # noqa: F811
    q = start()
    task = q.add(ask(project), project)
    assert q.save()
    first, first_sum = task.file, total(task.file)
    more(project)
    q.refresh(task, project)
    assert q.save(), "the list names the new copy, the backup the one before"
    assert first.is_file(), "so the one before is still there"
    file = q.keep.file
    backup = json.loads(file.with_suffix(".bak").read_text("utf-8"))
    assert backup["tasks"][0]["snapshot"]["name"] == first.name
    q._soon.stop(), q._again.stop()
    q.keep.release()
    q.keep = None
    file.write_text("{ this is not a list", "utf-8")  # The list is damaged; the backup is what is left.
    backup["owner"] = {"pid": 999999, "started": 1.0}
    backup.pop("sum")
    from cleanframe.desk import keep as keeping

    backup["sum"] = keeping._sum(backup["tasks"])
    file.with_suffix(".bak").write_text(json.dumps(backup), "utf-8")
    r = start()
    assert can_go_on(r, task.id, first_sum), [(t.state, t.error) for t in r.tasks]


def test_a15_a_copy_goes_when_nothing_names_it_any_more(start, project):  # noqa: F811
    q = start()
    task = q.add(ask(project), project)
    q.save()
    first = task.file
    more(project)
    q.refresh(task, project)
    q.save()
    assert first.is_file()
    q.save()
    assert not first.exists() and task.file.is_file(), "neither the list nor its backup names it now"
    q.remove(task.id)
    q.save(), q.save()
    assert not list(start.folder.glob("*.cleanframe"))


# -- A16, A17: a process that ends in the middle
def killed(start, project, tmp_path, where: str) -> list[str]:  # noqa: F811
    path = tmp_path / "p.cleanframe"
    project._write(path)
    code = textwrap.dedent(f"""
        import os, sys
        from pathlib import Path
        from PySide6.QtCore import QCoreApplication
        app = QCoreApplication([])
        import cleanframe.desk.keep as keeping
        from cleanframe.desk.queue import Queue, Task
        from cleanframe.project import Project
        class Engine:
            hardware, jobs = {{"gpu": ""}}, []
            def busy(self): return False
            def request(self, op, **more): pass
        project = Project.load(Path({str(path)!r}))
        keep = keeping.Keep(Path({str(start.folder)!r}))
        q = Queue(Engine(), Path({str(tmp_path / "killed")!r}), keep)
        q.held = "Not now."
        first = q.add(Task("preview", "first", project.id, "v", ranges=[(0, 5)]), project)
        assert q.save()
        if {where!r} == "before the list":
            save = keeping.Keep.save
            keeping.Keep.save = lambda *a, **k: os._exit(3)
        else:
            keep._at = lambda point: os._exit(3) if point == "saved" else None
        project.document.add_layer()
        project.document.rectangle(200, 20, 260, 60)
        q.refresh(first, project)  # A second copy for the first job ...
        q.add(Task("preview", "second", project.id, "v", ranges=[(9, 14)]), project)  # ... and a new job.
        q.save()
        os._exit(0)
    """)
    assert subprocess.run([sys.executable, "-c", code], timeout=90).returncode == 3
    return sorted(f.name for f in start.folder.glob("*.cleanframe"))


def test_a16_the_process_ends_after_the_copy_and_before_the_list(start, project, tmp_path):  # noqa: F811
    copies = killed(start, project, tmp_path, "before the list")
    assert len(copies) == 3, "both copies of the first job, and that of the job no list names"
    r = start()
    assert [(t.title, t.state) for t in r.tasks] == [("first", WAITING)], "the list that was written last counts"
    assert len(Project.load(r.tasks[0].file).document.layers) == 1, "and with it the copy that this list names"
    assert sorted(f.name for f in start.folder.glob("*.cleanframe")) == copies, "nothing young is tidied away"
    assert r.save() and safe(r) and r.close()


def test_a17_the_process_ends_after_the_list_and_before_tidying(start, project, tmp_path):  # noqa: F811
    copies = killed(start, project, tmp_path, "after the list")
    assert len(copies) == 3
    r = start()
    assert [(t.title, t.state) for t in r.tasks] == [("first", WAITING), ("second", WAITING)]
    assert len(Project.load(r.tasks[0].file).document.layers) == 2, "the list is the new one, with the new copy"
    assert all(can_go_on(r, t.id) for t in r.tasks) and r.save() and safe(r)


# -- A18, A19: everything temporary is gone, and another process goes on
def done_in(project, tmp_path, n: int) -> int:  # noqa: F811
    """How many pictures of the first ``n`` have a result for this project as it is."""
    match = Resolution(project.document, project.defaults(), project.document.n_frames, project.source["fingerprint"],
                       Library(), ShapeCache(), project_id=project.id)
    return min((int(np.count_nonzero(a.ready[:n])) for a in match.areas()), default=0)


@pytest.mark.parametrize("how", ["kept at once", "kept later"])
def test_a18_a19_a_new_process_works_on_exactly_what_was_queued(start, project, storage, tmp_path, how):  # noqa: F811
    q = start()
    if how == "kept later":
        storage(copies=True)
    task = q.add(ask(project, ranges=[(0, 6)]), project)
    queued = total(task.file)
    asked = Project.load(task.file)
    project.document.layers[0].enabled = False  # The open project goes on changing: another area, the first one off.
    more(project)
    q.save()
    storage.mend()
    assert q.save_for_closing() and safe(q) and q.close()
    del q
    for folder in [*tmp_path.glob("window *"), Path(os.environ["CLEANFRAME_TEMP"])]:  # Everything temporary.
        shutil.rmtree(folder, ignore_errors=True)
        assert not folder.exists()
    assert done_in(asked, tmp_path, 6) == 0
    answer = tmp_path / "answer.json"
    ran = subprocess.run([sys.executable, str(HERE / "durability_actors.py"), str(start.folder),
                          str(tmp_path / "another window"), str(answer)], timeout=300, env=dict(os.environ),
                         capture_output=True, text=True)
    assert ran.returncode == 0, ran.stderr[-2000:]
    said = json.loads(answer.read_text("utf-8"))
    assert [(t["id"], t["state"], t["hold"], t["sum"]) for t in said["found"]] == [(task.id, WAITING, RESTORED, queued)]
    assert [(t["id"], t["state"], t["error"]) for t in said["after"]] == [(task.id, DONE, "")], said["after"]
    assert done_in(asked, tmp_path, 6) == 6, "the pictures of the project as it was queued are made"
    project.document.layers[0].enabled = True
    assert done_in(project, tmp_path, 6) == 0, "and none for what the project became afterwards"


# -- A20
def test_a20_finished_jobs_need_no_copy(start, project):  # noqa: F811
    q = start(held=False)
    task = q.add(ask(project), project)
    q.engine.end()
    assert task.state == DONE and q.save()
    for file in start.folder.glob("*.cleanframe"):  # Whatever is still there, for the list before: it is not needed.
        file.unlink()
    assert q.save() and safe(q) and q.unkept() == {"list": "saved", "copies": [], "jobs": []}
    assert q.save_for_closing() and q.close()
    r = start()
    back = r.find(task.id)
    assert back.state == DONE and not back.error and safe(r) and r.save_for_closing()
    QCoreApplication.processEvents()


def test_a20_the_copy_of_a_finished_job_is_removed(start, project):  # noqa: F811
    q = start(held=False)
    task = q.add(ask(project), project)
    assert q.save() and task.file.is_file()
    q.engine.end()
    assert q.save(), "the list says that it is done; its backup still has it running, and names the copy"
    assert task.file.is_file()
    q.add(ask(project, ranges=[(20, 30)]), project)
    assert q.save() and not task.file.exists(), "now no list needs it"


def test_a_list_of_the_version_before_is_read_and_described(start, project):  # noqa: F811
    """Format 1 said nothing about the copy. It is looked at once, and from then on the list says what it is."""
    q = start()
    task = q.add(ask(project), project)
    waits = q.add(ask(project, ranges=[(20, 30)]), project)
    assert q.save() and task.file.name == f"{task.id}.cleanframe", "a job's first copy has the name it always had"
    q._soon.stop(), q._again.stop()
    file = q.keep.file
    q.keep.release()
    q.keep = None
    data = json.loads(file.read_text("utf-8"))
    for t in data["tasks"]:
        del t["snapshot"], t["loose"], t["lost"]
    from cleanframe.desk import keep as keeping

    data.update(format=1, sum=keeping._sum(data["tasks"]), owner={"pid": 999999, "started": 1.0}, closed=True)
    file.write_text(json.dumps(data), "utf-8")
    file.with_suffix(".bak").unlink(missing_ok=True)
    (start.folder / f"{waits.id}.cleanframe").write_bytes(b"not a project at all")
    r = start()
    back = r.find(task.id)
    assert can_go_on(r, task.id) and back.snapshot == {"name": back.file.name, "sum": total(back.file),
                                                        "size": back.file.stat().st_size}
    assert r.find(waits.id).state == FAILED and "cannot be read" in r.find(waits.id).error
    assert r.save() and json.loads(r.keep.file.read_text("utf-8"))["format"] == 2


def test_a_list_does_not_get_to_name_files_elsewhere(start, project, tmp_path):  # noqa: F811
    from cleanframe.desk.queue import from_data, to_data

    q = start()
    task = q.add(ask(project), project)
    data = to_data(task)
    for name in ("../x.cleanframe", "C:/x.cleanframe", "other.cleanframe", f"{task.id}.txt", 5):
        with pytest.raises((ValueError, TypeError)):
            from_data({**data, "snapshot": {**data["snapshot"], "name": name}}, start.folder)


# -- in the window
@pytest.fixture
def window(desk, clip, answers, monkeypatch):
    from cleanframe.quick import dialogs

    asked = []
    answers["queue_unsaved"] = "back"

    def unsaved(_self, jobs, why, copies=""):
        asked.append((jobs, why, copies))
        said = answers["queue_unsaved"]
        return said.pop(0) if isinstance(said, list) else said

    monkeypatch.setattr(dialogs.Dialogs, "queue_unsaved", unsaved)
    d = desk(clip)
    d.asked = asked
    d.key("R")
    d.drag([d.at(100, 180), d.at(320, 220)])
    return d


def no_copies(monkeypatch, folder):
    real = io.open

    def opening(file, mode="r", *more, **options):
        if not isinstance(file, int) and "w" in mode and Path(file).parent == folder and is_copy(Path(file)):
            raise OSError(28, "No space left on device")
        return real(file, mode, *more, **options)

    monkeypatch.setattr(io, "open", opening)


def hold(d):
    d.s.work.queue.held = "Not now."
    d.s.work.start("clip")
    QCoreApplication.processEvents()
    assert [t.state for t in d.s.work.queue.tasks] == [WAITING]
    return d.s.work.queue.tasks[0]


def test_the_window_says_whose_copy_is_not_kept(window):
    d, work = window, window.s.work
    patch = pytest.MonkeyPatch()
    no_copies(patch, work.queue.keep.folder)
    try:
        task = hold(d)
        work.queue.save()
        p = work.persist
        assert p["state"] == "copies" and p["short"] == "Queue not saved" and p["jobs"] == 1
        assert "The list of jobs is saved, but the copy of the project of" in p["text"] and task.title in p["text"]
        assert "1 job would be lost" in p["text"] and "No space left on device" in p["text"]
        assert any(task.title in n["text"] and n["stay"] for n in d.s.notices), "said without being asked"
        assert work.tasks[0]["unsaved"] == "No space left on device"
        d.s.commands.run("queue.save")
        assert "still cannot be saved" in d.s.notices[-1]["text"], "saving the list alone is not called saved"
        d.s.commands.run("queue")
        d.settle()
        assert d.find("queue unsaved").property("visible")
    finally:
        patch.undo()
    d.s.commands.run("queue.save")
    assert work.persist["text"] == "" and work.tasks[0]["unsaved"] == ""
    assert d.s.notices[-1]["text"] in ("The queue is saved.", "The queue is saved again.")


def test_closing_names_the_job_and_can_keep_the_queue_elsewhere(window, answers, tmp_path, monkeypatch):
    from cleanframe.quick import dialogs

    d, work = window, window.s.work
    no_copies(monkeypatch, work.queue.keep.folder)
    task = hold(d)
    queued = total(task.file)
    answers["queue_unsaved"] = ["retry", "back"]
    assert not d.s.mayClose() and len(d.asked) == 2 and not d.s._closed
    jobs, why, copies = d.asked[0]
    assert jobs == 1 and "No space left on device" in why and task.title in copies and "copy of the project" in copies
    (tmp_path / "usb").mkdir()
    monkeypatch.setattr(dialogs.Dialogs, "pick_folder", lambda _s, *_a: str(tmp_path / "usb"))
    d.asked.clear()
    answers["queue_unsaved"] = ["elsewhere"]
    assert d.s.mayClose() and len(d.asked) == 1 and d.s._closed, "kept there, so there is nothing more to ask"
    other = tmp_path / "usb" / "CleanFrame queue"
    r = Queue(Bench(), tmp_path / "next window", Keep(other))
    assert can_go_on(r, task.id, queued)
    r.close()


def test_closing_is_not_held_up_by_finished_jobs(window, answers):
    d, work = window, window.s.work
    task = hold(d)
    work.queue.save()
    task.state = DONE
    for file in work.queue.keep.folder.glob("*.cleanframe"):
        file.unlink()
    assert d.s.mayClose() and d.asked == []


def test_the_question_before_closing_says_what_is_not_saved(window, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from cleanframe.quick import dialogs

    monkeypatch.undo()  # The real question, not the answers of the fixture.
    seen = []

    def run(_self, box):
        seen.append((box.text(), box.informativeText(), [b.text() for b in box.buttons()]))
        box.done(0)
        return 0

    monkeypatch.setattr(dialogs.Dialogs, "run", run)
    d = window
    assert isinstance(QMessageBox(), QMessageBox)
    assert d.s.dialogs.queue_unsaved(2, "No space left on device (Q:/queue)",
                                     "the copy of the project of “Preview” could not be kept with it.") == "back"
    assert d.s.dialogs.queue_unsaved(1, "Access is denied (Q:/queue)") == "back"
    (one, about, buttons), (_, plain, _) = seen
    assert one == "2 jobs in the queue would be lost."
    assert "The list of jobs is saved, but the copy of the project of “Preview” could not be kept with it." in about
    assert "The list of jobs could not be written to disk." in plain and "copy of the project" not in plain
    assert sorted(buttons) == ["Close without saving", "Go back", "Keep it elsewhere…", "Try again"]


def test_a06_storage_goes_away_between_the_question_and_the_last_save(window, monkeypatch):
    """Found by the review of this phase: the window asked, was told that the queue is on disk, and then saved once
    more while closing without looking at what came of it. The moment in between is this one."""
    from cleanframe.quick import dialogs

    d, work = window, window.s.work
    task = hold(d)
    told = []
    monkeypatch.setattr(dialogs.Dialogs, "tell", lambda _s, title, text, detail="", **_k: told.append((title, text)))
    assert work.may_close() and work.closing_saved and d.asked == [], "on disk, so nothing is asked"
    task.file.unlink()  # The drive goes, after the answer and before the window is put away.
    d.s.close()
    assert told == [("The queue was not saved", "1 job in the queue may be missing the next time.")]


def test_closing_with_the_queue_on_disk_says_nothing_more(window, monkeypatch):
    from cleanframe.quick import dialogs

    d = window
    hold(d)
    told = []
    monkeypatch.setattr(dialogs.Dialogs, "tell", lambda _s, *a, **_k: told.append(a))
    assert d.s.mayClose() and told == [] and d.asked == []
