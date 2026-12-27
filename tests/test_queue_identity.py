"""CF-11: two requests are one job only if they would do the same and may do the same.

Each case adds a request to a queue that already has one, through ``Queue.add``, which is what every way of asking
goes through, and looks whether the queue answered with the job it had or took a new one. The window's own path is
at the end. Numbers as in the list of the audit (D01 … D23)."""

import copy
import json
import subprocess
import sys
import textwrap
from dataclasses import replace
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication

from cleanframe.desk import keep, targets
from cleanframe.desk import queue as queues
from cleanframe.desk.queue import RESTORED, RUNNING, WAITING, Task
from cleanframe.masks.refine import AreaSettings
from cleanframe.project import ExportSettings, Marker

from .test_queue import ask, end_without_a_word, project, start  # noqa: F401

NEW = hasattr(queues, "identity")  # The audited version said nothing of what a job is; its answers are still asked.


def identity(task, **how) -> str:
    return queues.identity(task, **how) if NEW else ""


@pytest.fixture
def held(start):  # noqa: F811
    q = start()
    q.held = "Not now."
    return q


def changed(project, **what):  # noqa: F811
    """The same project with something different. The paint is a copy, so the first one stays as it was."""
    return replace(project, document=copy.deepcopy(project.document), **what)


def export(project, tmp_path, name="out.mp4", ranges=((0, 40),), **more):  # noqa: F811
    return ask(project, "export", list(ranges), target=str(tmp_path / name), **more)


def one_job(q, first, again, project_again) -> bool:
    """Whether the queue takes the second request for the first job."""
    n = len(q.tasks)
    answer = q.add(again, project_again)
    if answer is first:
        # (A job that was given a number answers to the name that was asked for and to the one it has.)
        assert len(q.tasks) == n and identity(again) in (identity(first), identity(first, as_named=True))
        assert identity(first) or not NEW
        return True
    assert answer is again and len(q.tasks) == n + 1 and (identity(again) != identity(first) or not NEW)
    return False


# -- what is the same
def test_d01_the_same_preview_twice(held, project):  # noqa: F811
    first = held.add(ask(project), project)
    assert one_job(held, first, ask(project), project)
    assert one_job(held, first, ask(changed(project)), changed(project)), "an equal project, not the very same object"


def test_d02_the_same_export_twice(held, project, tmp_path):  # noqa: F811
    first = held.add(export(project, tmp_path, recover=True, replace=True), project)
    assert one_job(held, first, export(project, tmp_path, recover=True, replace=True), project)
    assert [t.target for t in held.tasks] == [str(tmp_path / "out.mp4")] and first.replace and first.recover


def test_d18_what_only_describes_makes_no_difference(held, project, tmp_path):  # noqa: F811
    first = held.add(ask(project), project)
    sale = held.add(export(project, tmp_path), project)
    other = changed(project, markers=[Marker(3, "look here")], loop=(2, 9), previews=[(0, 5)])
    layer = other.document.layers[0]
    layer.name, layer.color = "Logo, top left", "#123456"
    again = ask(other)
    again.title, again.video, again.project_file, again.batch, again.need = "Another title", "x.mp4", "C:/p", "b", 5
    assert one_job(held, first, again, other)
    assert one_job(held, sale, replace(export(other, tmp_path), title="Export, differently put"), other)


def test_d22_a_value_left_alone_and_the_same_value_chosen(held, project):  # noqa: F811
    first = held.add(ask(project, ranges=[(0, 10), (10, 30)]), project)
    assert first.areas is None and project.document.layers[0].settings is None
    other = changed(project)
    layer = other.document.layers[0]
    layer.settings = replace(other.defaults())  # The usual settings, written out for this area.
    same = ask(other, ranges=[(0, 30)], areas=[layer.id], only=None)  # Every area, named; the frames in one piece.
    assert one_job(held, first, same, other)
    layer.settings = replace(other.defaults(), expand=other.defaults().expand + 3)
    assert not one_job(held, first, ask(other, ranges=[(0, 30)]), other)


# -- what is not
def test_d03_leave_to_drop_unreadable_frames(held, project, tmp_path):  # noqa: F811
    """The audit's own case, in both directions."""
    lenient = held.add(export(project, tmp_path, recover=True, replace=True), project)
    strict = export(project, tmp_path)
    assert not one_job(held, lenient, strict, project)
    assert strict.recover is False and strict.replace is False, "it did not get the other job's leave"
    assert strict.target == str(tmp_path / "out (2).mp4"), "and its own name, by the usual way of numbering"
    assert lenient.recover and lenient.replace and lenient.target == str(tmp_path / "out.mp4"), "which is untouched"
    assert not one_job(held, strict, export(project, tmp_path, "out (2).mp4", recover=True), project)


def test_d04_leave_to_replace(held, project, tmp_path):  # noqa: F811
    may = held.add(export(project, tmp_path, replace=True), project)
    may_not = export(project, tmp_path)
    assert not one_job(held, may, may_not, project) and may_not.replace is False
    assert may_not.target == str(tmp_path / "out (2).mp4") and may.replace is True
    asks_more = export(project, tmp_path, "out (2).mp4", replace=True)
    assert not one_job(held, may_not, asks_more, project)
    assert asks_more.replace is False and asks_more.target == str(tmp_path / "out (2) (2).mp4"), \
        "a name that a job in the queue will use is not replaced, whoever asks"


def test_d05_cleaned_and_as_it_is(held, project, tmp_path):  # noqa: F811
    cleaned = held.add(export(project, tmp_path), project)
    assert not one_job(held, cleaned, export(project, tmp_path, clean=False), project)


@pytest.mark.parametrize("settings", [
    pytest.param(ExportSettings("libx265"), id="d06 codec"),
    pytest.param(ExportSettings("", "very_high"), id="d07 quality"),
    pytest.param(ExportSettings("", "high", False), id="d08 subtitles")])
def test_d06_d07_d08_how_it_is_encoded(held, project, tmp_path, settings):  # noqa: F811
    first = held.add(export(project, tmp_path), project)
    other = changed(project, export=settings)
    assert not one_job(held, first, export(other, tmp_path), other)
    assert first.settings == {"encoder": "", "quality": "high", "keep_subtitles": True}
    assert one_job(held, held.tasks[-1], export(other, tmp_path, "out (2).mp4"), other), "itself it is, twice"


def test_d10_other_frames(held, project, tmp_path):  # noqa: F811
    first = held.add(export(project, tmp_path), project)
    assert not one_job(held, first, export(project, tmp_path, ranges=[(0, 41)]), project)
    look = held.add(ask(project, ranges=[(0, 10)]), project)
    assert not one_job(held, look, ask(project, ranges=[(0, 10), (20, 30)]), project)


@pytest.mark.parametrize("kind", ["preview", "export"])
@pytest.mark.parametrize("what", [
    pytest.param({"strict_input": True}, id="d11 strict"),
    pytest.param({"stand_in_limit": 2}, id="d12 limit"),
    pytest.param({"device": "auto"}, id="device"),
    pytest.param({"vram_limit_gb": 4.0}, id="memory")])
def test_d11_d12_how_it_is_reconstructed(held, project, tmp_path, kind, what):  # noqa: F811
    make = (lambda p: export(p, tmp_path)) if kind == "export" else ask
    first = held.add(make(project), project)
    other = changed(project, process=replace(project.process, **what))
    assert not one_job(held, first, make(other), other)


def test_as_it_is_does_not_depend_on_the_areas(held, project, tmp_path):  # noqa: F811
    """An export that removes nothing is the same whatever is painted. That is what "effective" means."""
    first = held.add(export(project, tmp_path, clean=False), project)
    other = changed(project, process=replace(project.process, strict_input=True))
    other.document.rectangle(10, 10, 60, 60)
    assert one_job(held, first, export(other, tmp_path, clean=False), other)


def test_d13_which_runs_are_made_again(held, project):  # noqa: F811
    first = held.add(ask(project, "again", [(0, 40)], force=True, only=[[0, 8]]), project)
    assert one_job(held, first, ask(project, "again", [(0, 40)], force=True, only=[[0, 8]]), project)
    assert not one_job(held, first, ask(project, "again", [(0, 40)], force=True, only=[[8, 16]]), project)
    assert not one_job(held, first, ask(project, "again", [(0, 40)], force=True), project)
    assert not one_job(held, first, ask(project, "preview", [(0, 40)]), project), "from what is there, or anew"


def test_d14_other_paint_under_the_same_name(held, project):  # noqa: F811
    first = held.add(ask(project), project)
    other = changed(project)
    other.document.rectangle(10, 10, 60, 60)
    assert other.document.layers[0].name == project.document.layers[0].name
    assert not one_job(held, first, ask(other), other)


def test_d15_protection(held, project):  # noqa: F811
    first = held.add(ask(project), project)
    other = changed(project)
    other.document.rectangle(120, 190, 140, 200, protect=True)
    assert not one_job(held, first, ask(other), other)
    another = changed(other)
    another.document.rectangle(120, 190, 150, 200, protect=True)
    assert not one_job(held, held.tasks[-1], ask(another), another)


def test_d14_which_areas_and_when(held, project):  # noqa: F811
    first = held.add(ask(project), project)
    other = changed(project)
    other.document.add_layer()
    other.document.rectangle(200, 20, 260, 60)
    assert not one_job(held, first, ask(other), other), "one more area"
    # Asked for the old area alone, it is still other work: what is removed beside an area is part of what the
    # engine is given for it (found by the review of this phase; the first form of this test said the opposite).
    only_one = ask(other, areas=[other.document.layers[0].id])
    assert not one_job(held, first, only_one, other), "the old area alone, beside a new one"
    assert one_job(held, held.tasks[-1], ask(other, areas=[other.document.layers[0].id]), other)
    assert not one_job(held, held.tasks[-1], ask(other, areas=[other.document.layers[1].id]), other), "the other one"
    shorter = changed(project)
    shorter.document.set_range(0, 20)
    assert not one_job(held, first, ask(shorter), shorter)
    off = changed(other)
    off.document.layers[1].enabled = False
    assert one_job(held, first, ask(off), off), "an area that is switched off is not worked on"


def test_d16_another_video_of_the_same_name(held, project, tmp_path):  # noqa: F811
    first = held.add(ask(project), project)
    elsewhere = changed(project, source={**project.source, "path": str(tmp_path / "other" / "Holiday.mp4")})
    assert Path(elsewhere.source["path"]).name == Path(project.source["path"]).name
    assert not one_job(held, first, ask(elsewhere), elsewhere)
    different = changed(project, source={**project.source, "fingerprint": "0" * 32})
    assert not one_job(held, first, ask(different), different)


def test_d17_another_state_of_the_project(held, project):  # noqa: F811
    first = held.add(ask(project), project)
    other = changed(project)
    other.document.layers[0].settings = AreaSettings(backend="opencv", expand=9, feather=1)
    assert not one_job(held, first, ask(other), other)
    stranger = changed(project, id="f" * 32)
    assert not one_job(held, first, ask(stranger), stranger), "another project with the same content"


def test_d14_a_lock_decides_which_results_are_used(held, project):  # noqa: F811
    """A locked area takes finished results as they are, an open one only those that fit its paint now."""
    first = held.add(ask(project), project)
    locked = changed(project)
    locked.document.layers[0].locked = True
    assert not one_job(held, first, ask(locked), locked)


def test_d24_a_numbered_export_is_the_request_for_both_names(held, project, tmp_path):  # noqa: F811
    """Asked for again under the name that was asked for, or under the name it got: no third job."""
    first = held.add(export(project, tmp_path), project)
    other = changed(project, export=ExportSettings("libx265"))
    second = held.add(export(other, tmp_path), other)
    assert second is not first and second.target == str(tmp_path / "out (2).mp4") and not second.replace
    assert second.asked == {"target": targets.key(str(tmp_path / "out.mp4")), "replace": False}
    assert one_job(held, second, export(other, tmp_path), other), "the name that was asked for"
    assert one_job(held, second, export(other, tmp_path, "out (2).mp4"), other), "the name it got"
    assert [Path(t.target).name for t in held.tasks] == ["out.mp4", "out (2).mp4"]
    held.redirect(second, str(tmp_path / "elsewhere.mp4"), False)
    assert second.asked == {} and not one_job(held, second, export(other, tmp_path), other), "sent elsewhere"


def test_d25_repeating_a_part_again_repeats_that_part(held, project):  # noqa: F811
    task = held.add(replace(ask(project), force=True, only=[[2, 6]]), project)
    held._end(task, "stopped")
    again = held.renew(task, project)
    assert again.force and again.only == [[2, 6]] and again is not task


# -- while it runs, and one name for two
def test_d20_asked_again_while_it_runs(start, project, tmp_path):  # noqa: F811
    q = start()
    first = q.add(export(project, tmp_path, recover=True), project)
    assert first.state == RUNNING
    assert one_job(q, first, export(project, tmp_path, recover=True), project)
    strict = export(project, tmp_path)
    assert not one_job(q, first, strict, project)
    assert strict.state == WAITING and strict.target == str(tmp_path / "out (2).mp4") and not strict.recover
    assert first.state == RUNNING and first.recover and len(q.engine.jobs) == 1, "the running one is left alone"
    assert one_job(q, strict, export(project, tmp_path, "out (2).mp4"), project)


def test_d21_different_jobs_for_one_name(held, project, tmp_path):  # noqa: F811
    first = held.add(export(project, tmp_path), project)
    other = changed(project, export=ExportSettings("libx265"))
    second = export(other, tmp_path)
    third = export(project, tmp_path, clean=False, replace=True)
    assert not one_job(held, first, second, other) and not one_job(held, first, third, project)
    assert [Path(t.target).name for t in held.tasks] == ["out.mp4", "out (2).mp4", "out (3).mp4"]
    assert [t.replace for t in held.tasks] == [False, False, False]
    assert [t.title for t in held.tasks][1].startswith("Export “out (2).mp4”")


# -- kept on disk
def test_d23_what_a_job_is_comes_back(start, project, tmp_path):  # noqa: F811
    q = start()
    q.held = "Not now."
    look = q.add(ask(project), project)
    sale = q.add(export(project, tmp_path, recover=True, replace=True), project)
    was = {t.id: identity(t) for t in q.tasks}
    file = q.keep.file
    q.close()
    saved = json.loads(file.read_text("utf-8"))
    assert [len(t["basis"]) for t in saved["tasks"]] == [32, 32]
    # Another process works it out the same: nothing in it depends on this run.
    code = textwrap.dedent("""
        import json, sys
        from pathlib import Path
        from cleanframe.desk import queue
        file = Path(sys.argv[1])
        data = json.loads(file.read_text("utf-8"))
        print(json.dumps({t["id"]: queue.identity(queue.from_data(t, file.parent)) for t in data["tasks"]}))
    """)
    told = subprocess.run([sys.executable, "-c", code, str(file)], capture_output=True, text=True, timeout=120)
    assert json.loads(told.stdout.strip().splitlines()[-1]) == was, told.stderr[-800:]
    r = start()
    r.held = "Not now."
    assert {t.id: identity(t) for t in r.tasks} == was
    back_look, back_sale = r.find(look.id), r.find(sale.id)
    assert one_job(r, back_look, ask(project), project) and back_look.hold != RESTORED, "asked again: it goes on"
    assert one_job(r, back_sale, export(project, tmp_path, recover=True, replace=True), project)
    assert not one_job(r, back_sale, export(project, tmp_path), project)


def test_d19_a_list_from_before(start, project, tmp_path):  # noqa: F811
    """A list written by 0.4.0-preview.3 says nothing of what its jobs are. Their copies of the project do."""
    q = start()
    q.held = "Not now."
    look = q.add(ask(project), project)
    sale = q.add(export(project, tmp_path, recover=True, replace=True), project)
    unreadable = q.add(ask(project, ranges=[(50, 60)]), project)
    was = {t.id: identity(t) for t in q.tasks}
    file = q.keep.file
    end_without_a_word(q)
    data = json.loads(file.read_text("utf-8"))
    for task in data["tasks"]:
        del task["basis"]
    data["sum"] = keep._sum(data["tasks"])
    file.write_text(json.dumps(data), "utf-8")
    r = start()
    r.held = "Not now."
    assert {t.id: identity(t) for t in r.tasks} == was, "worked out again from the copies"
    assert one_job(r, r.find(look.id), ask(project), project)
    assert one_job(r, r.find(sale.id), export(project, tmp_path, recover=True, replace=True), project)
    strict = export(project, tmp_path)
    assert not one_job(r, r.find(sale.id), strict, project) and not strict.recover and not strict.replace
    # A job of which it cannot be said what it is, is the same as no other: not even as its own request again.
    old = r.find(unreadable.id)
    old.basis = ""
    assert queues.identity(old) == "" and r.twin(old) is None
    again = ask(project, ranges=[(50, 60)])
    assert r.add(again, project) is again
    nobody = Task("preview", "x", project.id, "Holiday.mp4", ranges=[(50, 60)])
    assert queues.identity(nobody) == "" and r.twin(nobody) is None, "and two of them are not each other's twin"


# -- the window
def test_the_window_takes_what_differs_as_a_new_job(desk, clip, tmp_path):
    d = desk(clip)
    d.key("R")
    d.drag([d.at(100, 180), d.at(320, 220)])
    work, q = d.s.work, d.s.work.queue
    q.held = "Not now."
    target = str(tmp_path / "film.mp4")
    work.export(target, ExportSettings(), True, recover=True, replace=True)
    QCoreApplication.processEvents()
    work.export(target, ExportSettings(), True, recover=True, replace=True)
    QCoreApplication.processEvents()
    assert len(q.tasks) == 1 and d.s.notices[-1]["text"] == "This is already in the queue."
    work.export(target, ExportSettings(), True)
    QCoreApplication.processEvents()
    assert [(Path(t.target).name, t.recover, t.replace) for t in q.tasks] == [
        ("film.mp4", True, True), ("film (2).mp4", False, False)]
    work.export(target, ExportSettings("libx265"), True, recover=True, replace=True)
    work.export(target, ExportSettings("libx265"), False, recover=True, replace=True)
    QCoreApplication.processEvents()
    assert [(Path(t.target).name, t.settings["encoder"], t.clean) for t in q.tasks[2:]] == [
        ("film (3).mp4", "libx265", True), ("film (4).mp4", "libx265", False)]
    rows = [t["title"] for t in work.tasks]
    assert len(rows) == 4 and len(set(rows)) == 4, "and each says its own name"
