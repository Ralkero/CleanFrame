"""CF-05: when the queue cannot be written to disk, CleanFrame says so, goes on working, and asks before it closes
with jobs that would be lost."""

import errno
import json
import shutil
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication

from cleanframe import paths
from cleanframe.desk import keep as keeping
from cleanframe.desk.keep import Keep
from cleanframe.desk.queue import DONE, RUNNING, WAITING, Queue

from .test_queue import Bench, ask, project  # noqa: F401


def full(*_a, **_k):
    raise OSError(errno.ENOSPC, "No space left on device")


@pytest.fixture
def start(tmp_path, desk):
    desk()
    folder = tmp_path / "queue"

    def go(where=folder):
        return Queue(Bench(), tmp_path, Keep(where))

    go.folder = folder
    return go


def on_disk(folder):
    return {f.name: [t["title"] for t in json.loads(f.read_text("utf-8"))["tasks"]] for f in folder.glob("*.json")}


@pytest.fixture
def broken():
    """``broken(what)``: from now on writing fails in this way. ``broken.mend()`` ends it."""
    monkeypatch = pytest.MonkeyPatch()  # Its own, so that mending does not undo what other fixtures set up.

    def go(what):
        if what == "full":  # No room for the new list.
            real = Path.open
            monkeypatch.setattr(Path, "open", lambda self, mode="r", *a, **k: full() if self.suffix == ".part"
                                and "w" in mode and self.parent.name == "queue" else real(self, mode, *a, **k))
        elif what == "replace":  # The new list is written, and cannot be put in the place of the old one.
            monkeypatch.setattr(keeping, "replace_file", lambda a, b: (_ for _ in ()).throw(
                PermissionError(errno.EACCES, "Access is denied")))
        elif what == "gone":  # The drive is not there any more.
            make, real = Path.mkdir, Path.open
            monkeypatch.setattr(Path, "mkdir", lambda self, *a, **k: (_ for _ in ()).throw(
                FileNotFoundError(errno.ENOENT, "The device is not ready")) if self.name == "queue"
                else make(self, *a, **k))
            monkeypatch.setattr(Path, "open", lambda self, mode="r", *a, **k: (_ for _ in ()).throw(
                FileNotFoundError(errno.ENOENT, "The device is not ready"))
                if self.suffix in (".part", ".lock") and self.parent.name == "queue" else real(self, mode, *a, **k))
        elif what == "backup":  # No room for the copy of the list before.
            copy = shutil.copyfile
            monkeypatch.setattr(shutil, "copyfile", lambda a, b, **k: full() if Path(b).parent.name == "queue"
                                else copy(a, b, **k))
        else:
            raise ValueError(what)

    go.mend = monkeypatch.undo
    yield go
    monkeypatch.undo()


def test_a_folder_that_cannot_be_made(tmp_path, desk, project):  # noqa: F811
    desk()
    (tmp_path / "blocked").write_text("a file where the folder should be", "utf-8")
    q = Queue(Bench(), tmp_path, Keep(tmp_path / "blocked" / "queue"))
    assert q.persistence()["state"] == "saved" and not q.persistence()["at_risk"], "nothing to keep, nothing to tell"
    told = []
    q.unsaved.connect(told.append)
    task = q.add(ask(project), project)
    assert not q.save()
    p = q.persistence()
    assert p["state"] == "never" and p["at_risk"] and str(tmp_path / "blocked" / "queue") in p["why"]
    assert len(told) == 1 and told[0] and p["why"].startswith(told[0])
    assert task.state == RUNNING and task.file.is_file(), "the work goes on"
    assert not q.close()


def test_a_folder_that_is_missing_is_made(start, project):  # noqa: F811
    q = start()
    assert not start.folder.exists()
    q.add(ask(project), project)
    assert q.save() and q.persistence()["state"] == "saved" and len(on_disk(start.folder)) == 1


@pytest.mark.parametrize("what", ["full", "replace", "gone", "backup"])
def test_what_was_saved_before_stays_and_writing_comes_back(start, project, broken, what):  # noqa: F811
    q = start()
    q.add(ask(project), project)
    q.add(ask(project, ranges=[(1, 5)]), project)
    assert q.save() and q.save()  # Twice, so that there is a backup as well.
    file = q.keep.file
    before = {name: file.with_suffix(name).read_bytes() for name in (".json", ".bak")}
    changes = []
    q.kept.connect(lambda: changes.append(q.persistence()["state"]))

    broken(what)
    q.add(ask(project, ranges=[(2, 6)]), project)
    assert not q.save()
    p = q.persistence()
    assert p["state"] == "unsaved" and p["at_risk"] and p["why"] and changes == ["unsaved"]
    assert {name: file.with_suffix(name).read_bytes() for name in (".json", ".bak")} == before
    assert not list(start.folder.glob("*.part")) and not list(start.folder.glob("*.bak-part"))
    assert q._again.isActive(), "it tries again by itself"
    assert not q.save() and changes == ["unsaved"], "said once, not every time"

    broken.mend()
    q._again.timeout.emit()  # What the timer does after a while.
    p = q.persistence()
    assert p["state"] == "saved" and not p["at_risk"] and changes == ["unsaved", "saved"] and not q._again.isActive()
    assert len(json.loads(file.read_text("utf-8"))["tasks"]) == 3
    assert json.loads(file.with_suffix(".bak").read_text("utf-8"))["tasks"] == json.loads(before[".json"])["tasks"]


def test_no_room_for_the_very_first_save(start, project, broken):  # noqa: F811
    q = start()
    broken("full")
    q.add(ask(project), project)
    assert not q.save() and q.persistence()["state"] == "never" and not on_disk(start.folder)
    broken.mend()
    assert q.save() and q.persistence()["state"] == "saved" and len(on_disk(start.folder)) == 1


def test_a_folder_that_cannot_be_written(start, project, monkeypatch):  # noqa: F811
    """Read-only, as far as that can be had on every system: nothing can be made in it."""
    q = start()
    start.folder.mkdir()
    real = Path.open

    def denied(self, mode="r", *a, **k):
        if self.parent == start.folder and any(c in mode for c in "wa+x"):
            raise PermissionError(errno.EACCES, "Access is denied")
        return real(self, mode, *a, **k)

    monkeypatch.setattr(Path, "open", denied)
    q.add(ask(project), project)
    assert not q.save()
    assert q.persistence()["state"] == "never" and "Access is denied" in q.persistence()["why"]
    assert not [f for f in start.folder.iterdir() if f.suffix != ".cleanframe"]
    r = start()  # A window that starts meanwhile finds nothing, and does not fall over.
    assert r.tasks == [] and r.notes == []


def test_nothing_is_said_about_an_empty_queue(start, project, broken):  # noqa: F811
    q = start()
    broken("full")
    told = []
    q.kept.connect(lambda: told.append(q.persistence()))
    assert not q.save()
    assert not q.persistence()["at_risk"] and q.save_for_closing(), "with nothing in it, there is nothing to write"
    task = q.add(ask(project), project)
    q.engine.end()
    assert task.state == DONE and not q.persistence()["at_risk"], "what is finished cannot be lost"


def test_going_on_without_it_is_a_choice_that_ends_when_writing_works(start, project, broken):  # noqa: F811
    q = start()
    broken("full")
    q.add(ask(project), project)
    q.save()
    assert not q.persistence()["accepted"]
    q.accept_unsaved()
    assert q.persistence()["accepted"] and q.persistence()["at_risk"]
    broken.mend()
    assert q.save() and not q.persistence()["accepted"]
    broken("full")
    q.add(ask(project, ranges=[(3, 4)]), project)
    q.save()
    assert not q.persistence()["accepted"], "a new failure is told again"


def test_the_queue_moves_to_another_folder(start, project, broken, tmp_path):  # noqa: F811
    q = start()
    first = q.add(ask(project), project)
    q.save()
    broken("gone")
    second = q.add(ask(project, ranges=[(1, 5)]), project)
    assert not q.save()
    broken.mend()
    (tmp_path / "file").write_text("x", "utf-8")
    assert "file" in q.keep_in(tmp_path / "file" / "queue") and q.keep.folder == start.folder, "a bad choice is told"
    other = tmp_path / "elsewhere"
    assert q.keep_in(other) == ""
    assert q.persistence() == {"state": "saved", "why": "", "folder": str(other), "at_risk": False, "accepted": False}
    assert list(on_disk(other).values()) == [[first.title, second.title]]
    assert all(t.file.parent == other and t.file.is_file() for t in q.tasks)
    assert not on_disk(start.folder), "nothing stays behind that would come back as a second copy"
    q.close()
    r = start(other)
    assert [t.id for t in r.tasks] == [first.id, second.id] and all(t.file.is_file() for t in r.tasks)
    assert start().tasks == []


# -- in the window
@pytest.fixture
def window(desk, clip, answers, monkeypatch):
    from cleanframe.quick import dialogs

    asked = []
    answers["queue_unsaved"] = "back"

    def unsaved(_self, jobs, why):
        asked.append((jobs, why))
        said = answers["queue_unsaved"]
        return said.pop(0) if isinstance(said, list) else said

    monkeypatch.setattr(dialogs.Dialogs, "queue_unsaved", unsaved)
    d = desk(clip)
    d.asked = asked
    d.key("R")
    d.drag([d.at(100, 180), d.at(320, 220)])
    return d


def hold(d):
    """A job that waits, so that there is something to lose."""
    d.s.work.queue.held = "Not now."
    d.s.work.start("clip")
    QCoreApplication.processEvents()
    assert [t.state for t in d.s.work.queue.tasks] == [WAITING]


def test_the_window_says_so_and_goes_on(window, broken):
    d, work = window, window.s.work
    assert work.persist["text"] == "" and work.persist["short"] == ""
    assert d.s.commands.blocked(d.s.commands.all["queue.save"]) == "The queue is saved"
    broken("full")
    hold(d)
    work.queue.save()
    p = work.persist
    assert p["state"] == "never" and "cannot be saved at all" in p["text"] and "1 job would be lost" in p["text"]
    assert "No space left on device" in p["text"] and p["short"] == "Queue not saved"
    assert any("cannot be saved at all" in n["text"] and n["stay"] for n in d.s.notices)
    d.settle()
    assert d.find("queue unsaved note").property("visible")
    d.s.commands.run("queue")
    d.settle()
    assert d.find("queue unsaved").property("visible")
    d.s.commands.run("queue.save")
    assert "still cannot be saved" in d.s.notices[-1]["text"]
    broken.mend()
    d.s.commands.run("queue.save")
    d.settle()
    assert work.persist["text"] == "" and not d.there("queue unsaved note")
    assert d.s.notices[-1]["text"] in ("The queue is saved.", "The queue is saved again.")


def test_later_changes_that_are_not_saved_are_told_apart(window, broken):
    d, work = window, window.s.work
    hold(d)
    assert work.queue.save()
    broken("replace")
    work.queue.tasks[0].title = "Another name"
    work.queue.save()
    assert work.persist["state"] == "unsaved" and "latest changes" in work.persist["text"]
    assert "What was saved before is still there" in work.persist["text"]


def test_closing_asks_only_when_jobs_would_be_lost(window, broken, answers):
    d = window
    broken("full")
    assert d.s.mayClose() and d.asked == [], "an empty queue is no reason to ask"


def test_closing_with_unsaved_jobs(window, broken, answers):
    d, work = window, window.s.work
    hold(d)
    broken("full")
    work.queue.save()
    answers["queue_unsaved"] = ["retry", "back"]
    assert not d.s.mayClose() and len(d.asked) == 2 and d.asked[0][0] == 1 and "No space" in d.asked[0][1]
    assert not d.s._closed and work.queue.keep is not None and work.queue.tasks[0].state == WAITING
    answers["queue_unsaved"] = ["retry"]
    broken.mend()
    d.asked.clear()
    broken("full")
    answers["queue_unsaved"] = ["close"]
    assert d.s.mayClose() and len(d.asked) == 1 and d.s._closed


def test_closing_after_trying_again_works(window, broken, answers, monkeypatch):
    d, work = window, window.s.work
    hold(d)
    folder = work.queue.keep.folder
    broken("full")
    work.queue.save()
    real = d.s.dialogs.queue_unsaved

    def mended(jobs, why):
        broken.mend()  # While the question is open, room is made.
        monkeypatch.setattr(type(d.s.dialogs), "queue_unsaved", lambda _s, *_a: pytest.fail("asked twice"))
        return "retry"

    monkeypatch.setattr(type(d.s.dialogs), "queue_unsaved", lambda _s, jobs, why: mended(jobs, why))
    assert real and d.s.mayClose() and d.s._closed
    (saved,) = [json.loads(f.read_text("utf-8")) for f in folder.glob("*.json")]
    assert saved["closed"] and len(saved["tasks"]) == 1


def test_closing_after_saying_go_on_without_it_still_tells_once(window, broken, answers):
    """Whoever chose to go on without it is not asked again while working. Closing is another matter: it is the
    moment at which the jobs are lost."""
    d, work = window, window.s.work
    hold(d)
    broken("full")
    work.queue.save()
    work.act("unkept")
    assert work.persist["accepted"] and "as you chose" in work.persist["text"]
    answers["queue_unsaved"] = ["close"]
    assert d.s.mayClose() and len(d.asked) == 1


def test_keeping_the_queue_elsewhere_from_the_window(window, broken, answers, tmp_path, monkeypatch):
    from cleanframe.quick import dialogs

    d, work = window, window.s.work
    hold(d)
    broken("gone")
    work.queue.save()
    broken.mend()
    monkeypatch.setattr(dialogs.Dialogs, "pick_folder", lambda _s, *_a: str(tmp_path / "usb"))
    (tmp_path / "usb").mkdir()
    work.act("elsewhere")
    other = tmp_path / "usb" / "CleanFrame queue"
    assert work.queue.keep.folder == other and work.persist["text"] == "" and len(on_disk(other)) == 1
    assert d.s.store.value("queue_folder") == str(other) and not work.persist["usual"]
    assert f"kept in {other}" in d.s.notices[-1]["text"]
    d.s.commands.run("queue.usual")
    assert work.queue.keep.folder == paths.home() / "queue" and d.s.store.value("queue_folder") == ""
    assert not on_disk(other) and len(on_disk(paths.home() / "queue")) == 1


def test_a_window_starts_where_no_queue_folder_can_be_made(desk, clip, monkeypatch, home):
    """What used to end in a queue that was only in memory, without a word."""
    monkeypatch.setattr(paths, "queue_dir", lambda: (_ for _ in ()).throw(PermissionError(13, "Access is denied")))
    blocked = paths.home() / "queue"
    blocked.write_text("in the way", "utf-8")
    d = desk(clip)
    QCoreApplication.processEvents()
    assert any("folder for the queue cannot be made" in n["text"] for n in d.s.notices), "also with a video open"
    assert d.s.work.queue.keep is not None and d.s.work.persist["text"] == "", "nothing waits, so nothing more"
    d.key("R")
    d.drag([d.at(100, 180), d.at(320, 220)])
    hold(d)
    d.s.work.queue.save()
    assert d.s.work.persist["state"] == "never" and d.s.work.persist["at_risk"]
    blocked.unlink()


def test_jobs_from_the_last_time_that_cannot_be_taken_into_this_windows_list(desk, clip, broken, tmp_path):
    """A restored session on a disk that is full: the jobs are shown, and it is told that they are not safe here."""
    from .test_queue_recovery import write

    folder = paths.home() / "queue"
    file = write(folder, "old", [])
    data = json.loads(file.read_text("utf-8"))
    first = desk(clip)
    first.key("R")
    first.drag([first.at(100, 180), first.at(320, 220)])
    hold(first)
    first.s.work.queue.save()
    first.s.work.queue.keep.release()  # As if its process were gone.
    first.s.work.queue.keep = None
    assert data["tasks"] == []
    broken("full")
    second = desk(clip)
    QCoreApplication.processEvents()
    work = second.s.work
    assert len(work.queue.tasks) == 1 and work.persist["state"] == "never" and work.persist["at_risk"]
    second.settle()
    assert "cannot be saved at all" in work.persist["text"] and second.find("queue unsaved note").property("visible")
    assert len([f for f in folder.glob("*.json") if json.loads(f.read_text("utf-8"))["tasks"]]) == 1, \
        "the list it came from is still there"
