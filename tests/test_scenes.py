"""The timeline's overview, scene cuts, the menus of the right mouse button, and following the render."""

from types import SimpleNamespace

import numpy as np
import pytest
from PySide6.QtCore import QPointF, Qt

from cleanframe.evaluation import synth
from cleanframe.media import FrameReader
from cleanframe.pipeline.scenes import Scenes, walk
from cleanframe.pipeline.store import Library
from cleanframe.quick import cuts as cuts_module
from cleanframe.quick.work import RUNNING, STOPPED, Task

RIGHT = Qt.MouseButton.RightButton
SHOTS = (0, 30, 55, 80, 120)


@pytest.fixture(scope="session")
def shots(tmp_path_factory):
    """Four shots, with cuts at 30, 55 and 80."""
    parts = [synth.moving_camera(b - a, 240, 426, seed=n) for n, (a, b) in
             enumerate(zip(SHOTS, SHOTS[1:], strict=False), 11)]
    light = [np.clip(p.astype(np.int16) + add, 0, 255).astype(np.uint8)
             for p, add in zip(parts, (-70, 60, -40, 80), strict=True)]
    return synth.write_video(tmp_path_factory.mktemp("shots") / "shots.mp4", np.concatenate(light))


def searched(d):
    d.s.cmd.run("scenes.find")
    d.until(lambda: d.s.cuts.idle and d.s.cuts.done, 60, "scene cuts")
    d.spin(0.05)
    return d.s.cuts


def heard(d):
    return [n["text"] for n in d.s._notices]


# -- cuts
def test_the_cuts_are_found_once_and_kept(desk, shots, monkeypatch):
    d = desk(shots)
    c = d.s.cuts
    d.until(lambda: c.idle, 20, "reading")
    assert not c.cuts and c.share < 0.01 and not c.searching  # Opening a video does not examine it.
    assert searched(d).cuts == list(SHOTS[1:-1])
    assert "Found 3 scene cuts." in heard(d)
    assert "searched already" in d.s.cmd.why("scenes.find", 0)
    info, index = d.s.info, d.s.index
    assert Scenes(Library().video(info.fingerprint), len(index)).cuts() == c.cuts  # Where the engine looks, too.
    d.close()

    monkeypatch.setattr(cuts_module, "walk", lambda *_a: pytest.fail("examined again"))
    e = desk(shots)
    e.until(lambda: e.s.cuts.idle and e.s.cuts.done, 20, "reading")
    assert e.s.cuts.cuts == list(SHOTS[1:-1])


def test_what_a_job_examined_shows_up(desk, shots):
    d = desk(shots)
    s = d.s
    d.until(lambda: s.cuts.idle, 20, "reading")
    with FrameReader(s.info, s.index) as reader:  # What the engine does before it repairs these frames.
        Scenes(Library().video(s.info.fingerprint), len(s.index)).record(
            20, np.array([score for _, score in walk(reader, 20, 60)], np.float32))
    s.work._finished(Task("preview", "Preview", s.project_id, "shots.mp4", state=STOPPED))
    d.until(lambda: s.cuts.idle, 20, "reading")
    assert s.cuts.cuts == [30, 55] and 0 < s.cuts.share < 0.5
    assert s.cuts.scene(40) == (30, 55, True) and not s.cuts.scene(70)[2]


def test_a_search_can_be_stopped_goes_on_later_and_waits_for_playback(desk, shots, monkeypatch):
    d = desk(shots)
    c, real = d.s.cuts, cuts_module.walk
    seen = []

    def slow(reader, a, b):
        for i, score in real(reader, a, b):
            seen.append(i)
            if i >= 60 and len(seen) < 100:
                d_stop.set()
            yield i, score

    import threading

    d_stop = threading.Event()
    monkeypatch.setattr(cuts_module, "walk", slow)
    c.rest(True)
    c.find()
    d.spin(0.4)
    assert c.searching and len(seen) <= 1  # Playing comes first.
    monkeypatch.setattr(c, "_wait", lambda what, wait=c._wait: (c.stop() if d_stop.is_set() and len(seen) < 100
                                                                else None, wait(what)))
    c.rest(False)
    d.until(lambda: not c.searching and c.idle, 30, "stopping")
    d.spin(0.05)
    assert c.cuts == [30, 55] and 0.4 < c.share < 0.6 and not heard(d)
    monkeypatch.undo()
    first = len(seen)
    assert searched(d).cuts == list(SHOTS[1:-1]) and first < 70


def test_going_from_scene_to_scene(desk, shots):
    d = desk(shots)
    s = d.s
    d.key("Ctrl+Down")
    assert s.play.position == 0 and any("not searched" in t for t in heard(d))
    assert "not searched completely" in s.cmd.why("scene.loop", 0)
    searched(d)
    for want in SHOTS[1:-1]:
        d.key("Ctrl+Down")
        assert s.play.position == want
    d.key("Ctrl+Down")
    assert s.play.position == 80 and "There is no later scene." in heard(d)
    s.play.seek(60)
    d.key("Ctrl+Up")
    assert s.play.position == 55
    d.key("Ctrl+Up")
    d.key("Ctrl+Up")
    assert s.play.position == 0


def test_what_can_be_done_with_a_scene(desk, shots):
    d = desk(shots)
    s, run = d.s, d.s.cmd.run
    searched(d)
    s.go("f61")
    run("scene.loop")
    assert s.loop == (55, 80) and s.prefs.get("loop") == "custom"
    run("scene.part")
    assert s.part == (55, 80)
    run("scene.area")
    layer = s.edit.document.layer
    assert (layer.start, layer.stop) == (55, 80)
    run("undo")
    assert (layer.start, layer.stop) == (0, 120) or s.edit.document.layer.stop == 120
    layer = s.edit.document.layer
    layer.locked = True
    run("scene.area")
    assert s.edit.document.layer.stop == 120
    layer.locked = False
    asked = []
    s.work.ready_for = lambda _l: True
    s.work._add = asked.append
    s.edit.document.rectangle(100, 180, 320, 220)
    s.edit.edited()
    d.settle()
    run("scene.preview")
    assert [t.ranges for t in asked] == [[(55, 80)]]


def test_a_video_of_one_scene(desk, clip):
    d = desk(clip)
    searched(d)
    assert any(t.startswith("No scene cuts") for t in heard(d))
    assert "single scene" in d.s.cmd.why("scene.part", 0) and d.s.cmd.why("scene.next", 0)


def test_ends_snap_to_cuts_that_are_shown(desk, shots):
    d = desk(shots, size=(800, 620))
    s, line = d.s, d.s.line
    searched(d)
    s.play.seek(3)
    assert line.snap(56) == 55 and line.caught == 55
    s.prefs.set("scenes", False)
    assert line.snap(56) == 56


def test_markers_stay_apart_from_cuts(desk, shots):
    d = desk(shots)
    searched(d)
    assert not d.s.line.markers and not d.s._dirty  # They are no part of the project.
    line = d.s.line
    d.move(d.place("timeline", line.x(55) + 1, line.lanes().film + 8))
    assert "new scene" in line.hover_about()


# -- the overview
def test_the_overview_shows_up_when_zoomed_in(desk, shots):
    d = desk(shots)
    s, line = d.s, d.s.line
    assert not d.there("overview")
    line.show((40, 60))
    d.spin(0.1)
    window, strip = d.find("overview window"), d.find("overview")
    share = line.view.width / line.view.density / line.view.duration
    assert window.width() == pytest.approx(share * strip.width(), abs=1.5)
    assert window.x() == pytest.approx(line.view.begin / line.view.duration * strip.width(), abs=1.5)
    # Drag it to the end.
    a = d.place(window)
    d.drag([a, a + QPointF(strip.width(), 0)])
    assert line.view.end() == pytest.approx(line.view.duration, abs=0.01)
    assert line._part_text() == ""
    # Its left edge shows more, and the right end stays.
    d.spin(0.05)
    grip = d.place(window, 1)
    d.drag([grip, grip - QPointF(strip.width() / 4, 0)])
    assert line.view.end() == pytest.approx(line.view.duration, abs=0.01)
    assert line.share == pytest.approx(share + 0.25, abs=0.02)
    # A click beside it goes there.
    d.click(strip, 5)
    assert line.view.begin == 0
    s.prefs.set("overview", False)
    d.spin(0.05)
    assert not d.there("overview")
    s.prefs.set("overview", True)
    line.fit()
    d.spin(0.05)
    assert not d.there("overview")


def test_the_playhead_moves_with_the_timeline(desk, shots):
    d = desk(shots)
    line = d.s.line
    d.s.play.seek(60)
    line.show((50, 80))
    d.spin(0.05)
    assert d.find("playhead").x() == pytest.approx(line.x(60), abs=2)
    line.scroll(40)
    d.spin(0.05)
    assert d.find("playhead").x() == pytest.approx(line.x(60), abs=2)


# -- the menus
def test_the_menu_is_about_the_place_and_not_the_playhead(desk, shots):
    d = desk(shots)
    s, line, spot = d.s, d.s.line, d.s.spot_
    searched(d)
    s.work._remember([(50, 70)])
    lanes = line.lanes()
    s.play.seek(5)
    d.click("timeline", line.x(60) + 2, lanes.film + 6, button=RIGHT)
    d.until(lambda: d.there("Add a marker here"), 5, "the menu")
    assert s.play.position == 5 and spot.frame == 60
    assert spot.about["title"].endswith("frame 61")
    assert [x["id"] for x in spot.sections] == ["preview", "scene"]
    d.click("Add a marker here")
    assert [m.frame for m in s.edit.document.markers] == [60] and s.play.position == 5
    spot.act("part start")
    spot.span("scene", "part")
    assert s.part == (55, 80)
    spot.act("loop start")
    spot.act("loop stop")
    assert s.loop == (60, 61)
    spot.span("preview", "zoom")
    assert line.view.time(line.view.width / 2) == pytest.approx(float(line.times[60]), abs=0.05)
    spot.act("go")
    assert s.play.position == 60


def test_sections_only_show_up_where_they_are(desk, shots):
    d = desk(shots)
    s, line = d.s, d.s.line
    y = line.lanes().film + 6
    assert s.spot_.look(line.x(60) + 1, y) == "film" and not s.spot_.sections
    line.set_part((50, 90))
    s.spot_.look(line.x(60) + 1, y)
    assert [x["title"] for x in s.spot_.sections] == ["Export range"]
    s.spot_.look(line.x(95) + 1, y)
    assert not s.spot_.sections


def test_an_area_is_split_under_the_mouse(desk, shots):
    d = desk(shots)
    s, line = d.s, d.s.line
    s.edit.document.rectangle(100, 180, 320, 220)
    s.edit.edited()
    s.edit.set_range(20, 100)
    lanes = line.lanes()
    y = lanes.tracks + lanes.row / 2
    d.click("timeline", line.x(60) + 1, y, button=RIGHT)
    d.until(lambda: d.there("Split here"), 5, "the menu")
    d.click("Split here")
    assert sorted((x.start, x.stop) for x in s.edit.document.layers) == [(20, 60), (60, 100)]
    assert s.play.position == 0
    s.edit.document.layer.locked = True
    s.spot_.look(line.x(s.edit.document.layer.start + 5), y + s.edit.document.current * lanes.row)
    assert not s.spot_.about["split"]


def test_an_export_of_a_section_does_not_need_a_range_first(desk, shots, monkeypatch):
    d = desk(shots)
    asked = []
    monkeypatch.setattr(type(d.s.dialogs), "_export", lambda _s, painted, span: asked.append(span))
    d.s.encoders = ["libx264"]
    d.s.edit.document.rectangle(1, 1, 9, 9)
    searched(d)
    d.s.spot_.look(d.s.line.x(60) + 1, d.s.line.lanes().film + 6)
    d.s.spot_.span("scene", "export")
    assert asked == [(55, 80)] and d.s.part is None


# -- following the render
def test_following_the_render_ends_where_the_user_goes_elsewhere(desk, shots, monkeypatch):
    d = desk(shots)
    s, work = d.s, d.s.work
    task = Task("preview", "Preview", s.project_id, "shots.mp4", state=RUNNING, about={"layer": "x", "at": 10,
                                                                                       "area": "Area 1"})
    work.queue.tasks.append(task)
    work._moved()
    assert s.play.position == 0  # Nobody is taken along without asking.
    s.prefs.set("follow_render", True)
    work._moved()
    assert s.play.position == 10
    task.about["at"], work._led = 30, 0.0
    work._moved()
    assert s.play.position == 30 and s.prefs.get("follow_render")
    s.play.seek(70)
    assert s.play.position == 70 and not s.prefs.get("follow_render")
    assert any("does not follow" in t for t in heard(d))
    task.about["at"], work._led = 31, 0.0
    work._moved()
    assert s.play.position == 70
    work.queue.tasks.remove(task)


def test_it_says_why_the_render_goes_back(desk, shots):
    d = desk(shots)
    s, work = d.s, d.s.work
    task = Task("preview", "Preview", s.project_id, "shots.mp4", state=RUNNING, about={
        "layer": "x", "at": 90, "area": "Area 1", "step": [1, 2], "frames": [10, 20]})
    work.queue.tasks.append(task)
    work.engine = SimpleNamespace(hardware={}, close=lambda: None)
    p = work.progress
    assert {"name": "Area", "value": "Area 1   ·   1 of 2 to make"} in p["rows"] and "once more" in p["order"]
    work._moved()
    task.about.update(area="Area 2", at=20, step=[2, 2])
    work._step = (*work._step[:2], work._step[2] - 60, work._step[3])
    work._moved()
    assert any(t.startswith("Area 1 is complete. Starting Area 2. It begins at 0:00") for t in heard(d))
    assert "last one" in work.progress["order"]
    work.queue.tasks.remove(task)
