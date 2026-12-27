"""The new window, used the way a person would: real clicks, drags, keys and wheel turns, and the real worker."""

import os
import shutil
from pathlib import Path

import av
import numpy as np
import pytest

from cleanframe.desk import session
from cleanframe.evaluation import synth
from cleanframe.masks import MaskDocument
from cleanframe.masks.refine import blend_alpha
from cleanframe.media import FrameReader, probe
from cleanframe.pipeline import store
from cleanframe.project import ExportSettings, ProcessSettings, Project
from cleanframe.quick import playback, view
from cleanframe.quick.prefs import Prefs
from cleanframe.quick.timeline import TimeView


def words(d) -> list[str]:
    return [n["text"] for n in d.s._notices]


def bitmap(d) -> np.ndarray:
    return d.s.edit.document.layer.bitmap


def finish(d, seconds: float = 60.0) -> None:
    """Until nothing waits or runs. Tells a failed job apart from a finished one."""
    q = d.s.work.queue
    d.until(lambda: q.running() is None and not q.waiting(), seconds, "the queue")
    d.settle()
    failed = [t.error for t in q.tasks if t.state == "failed"]
    assert not failed, failed


# -- drawing
def test_paint_lands_where_the_pointer_is_at_every_zoom(desk, clip):
    d = desk(clip)
    for zoom, x, y in ((None, 100, 60), (4.0, 300, 200), (0.7, 40, 30)):
        d.key("Delete")
        bitmap(d)[:] = 0
        if zoom:
            d.s.view.show_rect(x - 30, y - 20, 60, 40)
            d.s.view.zoom_to(zoom)
        else:
            d.s.view.fit()
        d.s.tools.setProperty("size", 9)
        d.key("B")
        d.click(d.at(x + 0.5, y + 0.5))
        rows, columns = np.nonzero(bitmap(d))
        assert abs(rows.mean() - y) <= 0.5 and abs(columns.mean() - x) <= 0.5, (zoom, rows.mean(), columns.mean())
        assert 8 <= np.ptp(rows) + 1 <= 10


def test_every_drawing_tool(desk, clip):
    d = desk(clip)

    def filled(x0, y0, x1, y1):
        return (bitmap(d)[y0:y1, x0:x1] > 0).mean()

    d.key("R")
    d.drag([d.at(50, 50), d.at(150, 100)])
    assert filled(52, 52, 148, 98) == 1 and filled(200, 0, 426, 240) == 0
    d.key("E")
    d.s.tools.setProperty("size", 30)
    d.drag([d.at(60, 75), d.at(140, 75)])
    assert filled(70, 70, 130, 80) == 0 and filled(70, 51, 130, 55) == 1
    d.key("G")
    for x, y in ((200, 40), (260, 40), (260, 100)):
        d.click(d.at(x, y))
    d.click(d.at(200, 40))
    assert filled(245, 45, 258, 55) == 1 and filled(202, 85, 215, 98) == 0
    d.key("S")
    d.drag([d.at(300, 40), d.at(380, 40), d.at(380, 90), d.at(300, 90), d.at(300, 41)])
    assert filled(310, 50, 370, 80) == 1
    d.key("B")
    d.s.tools.setProperty("size", 12)
    d.drag([d.at(50, 200), d.at(350, 200)])
    assert filled(60, 197, 340, 203) == 1
    before = bitmap(d).copy()
    for _ in range(5):
        d.key("Ctrl+Z")
    assert not bitmap(d).any()
    for _ in range(5):
        d.key("Ctrl+Shift+Z")
    assert (bitmap(d) == before).all()


def test_ctrl_takes_away_while_drawing(desk, clip):
    from PySide6.QtCore import Qt

    d = desk(clip)
    d.key("R")
    d.drag([d.at(50, 50), d.at(150, 100)])
    d.drag([d.at(80, 60), d.at(120, 90)], modifiers=Qt.KeyboardModifier.ControlModifier)
    assert not bitmap(d)[62:88, 82:118].any() and bitmap(d)[52, 60]


def test_protected_paint_stays_out_of_the_mask(desk, clip):
    d = desk(clip)
    d.key("R")
    d.drag([d.at(100, 100), d.at(300, 160)])
    d.s.tools.setProperty("size", 20)
    d.key("K")
    d.drag([d.at(150, 130), d.at(250, 130)])
    layer = d.s.edit.document.layer
    assert layer.protect is not None and layer.protect[130, 200]
    assert d.s.edit.selected["kept"] > 1000
    d.until(lambda: d.s.edit.counts.get("protected", 0) > 0, 5, "counts")


def test_a_locked_area_cannot_be_painted_or_changed(desk, clip):
    d = desk(clip)
    d.key("R")
    d.drag([d.at(50, 50), d.at(150, 100)])
    before = bitmap(d).copy()
    d.key("L")
    d.drag([d.at(200, 50), d.at(300, 100)])
    d.s.edit.setValue("expand", 20)
    d.s.edit.setRange(5, 10)
    assert (bitmap(d) == before).all() and d.s.edit.document.layer.start == 0
    assert d.s.edit.values["expand"] != 20
    d.key("L")
    d.drag([d.at(200, 50), d.at(300, 100)])
    assert (bitmap(d) != before).any()


def test_precision_is_one_pixel_of_each_and_only_for_this_area(desk, clip):
    d = desk(clip)
    d.key("R")
    d.drag([d.at(50, 50), d.at(150, 100)])
    usual = d.s.edit.values["expand"]
    assert usual != 1
    d.key("Ctrl+N")
    assert d.s.edit.number == 2
    d.s.edit.setOwn(True)
    d.click("Preset precision")
    v = d.s.edit.values
    assert (v["expand"], v["feather"], v["context"], v["window"], v["preset"]) == (1, 1, 1.0, 0, "precision")
    d.click("area 0")
    assert (d.s.edit.values["expand"], d.s.edit.values["own"]) == (usual, False)


def test_own_presets_are_kept(desk, clip):
    d = desk(clip)
    d.s.edit.setValue("expand", 7)
    d.s.edit.setValue("feather", 2)
    d.s.edit.savePreset("Thin lines")
    d.s.edit.preset("standard")
    assert d.s.edit.values["expand"] == d.s.edit.values["usual"]["expand"] != 7
    d.s.edit.preset("Thin lines")
    assert (d.s.edit.values["expand"], d.s.edit.values["preset"]) == (7, "Thin lines")
    d.close()
    again = desk(clip)
    assert [p["name"] for p in again.s.prefs.get("presets")] == ["Thin lines"]


def test_what_the_mask_views_show_is_what_gets_replaced(desk, clip):
    """The numbers in the legend against the weights that the export uses."""
    d = desk(clip)
    d.key("R")
    d.drag([d.at(100, 100), d.at(200, 140)])
    d.until(lambda: d.s.edit.counts.get("paint"), 5, "counts")
    counts, layer = dict(d.s.edit.counts), d.s.edit.document.layer
    e = blend_alpha(layer.bitmap > 127, d.s.edit.settings().refine)
    assert counts["paint"] == int((layer.bitmap > 0).sum())
    assert counts["feather"] > 0 and counts["paint"] + counts["expansion"] + counts["feather"] == int((e > 0).sum())


def painted(d) -> int:
    from cleanframe.desk.marks import PAINT

    return int((d.s.edit.marks.data[..., PAINT] > 0).sum())


def test_masks_hide_behind_their_result_and_come_back_when_they_matter(desk, clip):
    d = desk(clip, ai=True)
    d.key("R")
    d.drag([d.at(100, 100), d.at(200, 140)])
    assert painted(d)
    d.s.prefs.set("clip", 1)
    d.s.prefs.set("autoplay", False)
    d.click("preview")
    finish(d)
    d.until(lambda: d.s.shown.done and not painted(d), 20, "the mask gives way to the result")
    d.s.view.setProperty("compare", "original")  # At once, not with the next frame.
    assert painted(d)
    d.s.view.setProperty("compare", "cleaned")
    assert not painted(d)
    d.key("B")
    d.down(d.at(150, 60))  # Painting on: seen while the button is still down.
    d.move(d.at(170, 60))
    assert painted(d)
    d.up(d.at(170, 60))


def test_masks_of_areas_that_are_not_active_are_not_drawn(desk, clip):
    from cleanframe.desk.marks import FLAG

    d = desk(clip)
    d.key("R")
    d.drag([d.at(100, 100), d.at(200, 140)])
    first = d.s.edit.document.layer
    d.click("area.add")
    d.drag([d.at(300, 50), d.at(380, 90)])
    others = lambda: bool((d.s.edit.marks.data[..., FLAG] == 128).any())  # noqa: E731
    assert others()
    first.stop = 10
    d.s.edit.edited()
    d.s.play.seek(9)
    d.until(lambda: d.s.shown.index == 9, 5, "the frame")
    assert others()
    d.s.play.seek(10)
    d.until(lambda: d.s.shown.index == 10, 5, "the frame")
    assert not others() and painted(d)
    d.s.edit.select(0)  # The selected one can be painted at any time.
    assert painted(d) and others()


# -- looking
def test_zooming_keeps_the_point_under_the_pointer(desk, clip):
    from PySide6.QtCore import Qt

    d = desk(clip)
    p = d.at(320, 60)
    for steps in (3, 4, -2):
        d.wheel(p, steps, Qt.KeyboardModifier.ControlModifier)
        d.spin(0.02)
        q = d.at(320, 60)
        assert abs(q.x() - p.x()) < 1.5 and abs(q.y() - p.y()) < 1.5
    zoom = d.s.view.zoom
    d.key("H")
    d.drag([d.at(320, 60), d.at(320, 60) + (d.at(330, 70) - d.at(320, 60))])
    assert d.s.view.zoom == zoom
    d.key("0")
    assert d.s.view.isFitted


def test_the_original_is_shown_while_the_key_is_held(desk, clip):
    d = desk(clip)
    assert not d.s.view.held
    d.key("Q", release=False)
    assert d.s.view.held
    d.let_go("Q")
    assert not d.s.view.held


def test_the_view_maths_is_exact():
    from cleanframe.media import MediaInfo

    v = view.View()
    info = MediaInfo.__new__(MediaInfo)
    object.__setattr__(info, "__dict__", {"width": 1920, "height": 1080, "rotation": 90, "sar": (1, 1)})
    v.open(info)
    v.resize(900, 700, 1.5)
    for mode in ("cleaned", "side"):
        v.setProperty("compare", mode)
        for zoom, places in ((0.2, ((0, 0), (1919, 1079), (400.25, 800.75))), (7.0, ((960, 540), (965.5, 533.25)))):
            v.zoom_to(zoom)
            for x, y in places:
                p = v.item_at(x, y)
                back = v.video_at(p.x(), p.y())
                assert abs(back[0] - x) < 1e-3 and abs(back[1] - y) < 1e-3, (mode, zoom, x, y, back)


# -- time
def test_times_and_frames_can_be_typed():
    assert playback.read_time("1:23.5") == 83.5
    assert playback.read_time("2") == 2
    assert playback.read_time("1:02:03") == 3723
    assert playback.read_time("nonsense") is None


def test_going_to_a_shown_time_finds_the_same_frame_again(desk, clip):
    d = desk(clip)
    for frame in range(len(d.s.index)):
        d.s.play.position = frame
        assert d.s.play.read(d.s.play.timeText) == frame
    assert d.s.play.read("f1") == 0 and d.s.play.read("F20") == 19 and d.s.play.read("x") is None


def test_keys_move_by_frames_seconds_and_marks(desk, clip):
    d = desk(clip)
    play = d.s.play
    for key, frame in (("Right", 1), ("Right", 2), ("Left", 1), ("Shift+Right", 31), ("Home", 0), ("End", 49)):
        d.key(key)
        assert play.position == frame, key
    d.key("Home")
    d.s.go("f11")
    d.key("Ctrl+M")
    d.key("Escape")
    d.s.go("f31")
    d.key("Ctrl+M")
    d.key("Escape")
    d.key("Home")
    d.key("Shift+PgDown")
    assert play.position == 10
    d.key("Shift+PgDown")
    assert play.position == 30
    d.key("Shift+PgUp")
    assert play.position == 10
    d.until(lambda: d.s.shown.index == 10, 5, "the picture")


def test_variable_frame_rates_keep_their_times(desk, tmp_path):
    frames = synth.moving_camera(24, 120, 160)
    pts = [int(t) for t in np.cumsum([0] + [1, 3, 2] * 7 + [1, 1])]
    d = desk(synth.write_video(tmp_path / "vfr.mp4", frames, pts=pts))
    index = d.s.index
    d.s.go("f2")
    d.key("Right")
    assert d.s.play.position == 2 and d.s.play.seconds == pytest.approx(index.time(2))
    assert index.time(2) - index.time(1) == pytest.approx(3 * (index.time(1) - index.time(0)))
    line = d.s.line
    for frame in range(24):  # The middle of each frame's cell is that frame.
        assert line.frame_at((line.x(frame) + line.x(frame + 1)) / 2) == frame


def test_playback_keeps_time_at_every_speed(desk, clip):
    import time

    d = desk(clip)
    play = d.s.play
    play.setLoop("video")
    for speed in (0.5, 1.0, 2.0):
        play.setSpeed(speed)
        play.seek(0)
        d.until(lambda: d.s.shown.index == 0, 5, "the start")
        d.key("Space")
        d.until(lambda: play.position > 0, 5, "playing")
        began, first = time.perf_counter(), play.position
        d.spin(0.5)
        moved, passed = (play.position - first) % 50, time.perf_counter() - began
        play.halt()
        assert moved == pytest.approx(30 * speed * passed, abs=4), speed


def test_playback_goes_on_after_pictures_that_were_never_drawn(desk, clip):
    import time

    d = desk(clip)
    d.s.play.setLoop("video")
    for _ in range(3):
        for i in (10, 11, 12):  # The window is busy meanwhile, so it finds them all waiting and draws only the last.
            d.s.player.show_frame(i)
            time.sleep(0.1)
        d.until(lambda: d.s.shown.index == 12 and not d.s.player._pending, 5, "every picture is accounted for")
    d.window.hide()  # Results that come in while nothing can be drawn.
    for i in range(5):
        d.s.player.show_frame(20 + i)
        d.spin(0.08)
    d.window.show()
    d.spin(0.2)
    d.s.play.seek(0)
    d.until(lambda: d.s.shown.index == 0, 5, "the start")
    d.key("Space")
    d.until(lambda: d.s.shown.index > 5, 5, "pictures that move")


def test_pausing_stops_at_the_frame_that_is_shown(desk, clip):
    d = desk(clip)
    s = d.s
    s.play.setLoop("video")
    ways = {"space": lambda: d.key("Space"), "the button": lambda: d.click("play"), "a dialog that opens": s.play.halt,
            "another frame": lambda: s.play.step(1)}
    for way, pause in ways.items():
        d.key("Space")
        before = s.shown.index
        d.until(lambda b=before: s.shown.index not in (b, b + 1), 5, "playing")
        pause()
        assert not s.play.playing, way
        d.until(lambda: s.shown.index == s.play.position, 5, f"the frame of the playhead after {way}")
        d.spin(0.1)
        at = s.play.position
        seen = set()
        for _ in range(20):
            d.spin(0.015)
            seen.add(s.shown.index)
        assert seen == {at} and s.play.position == at, f"it went on after {way}: {sorted(seen)}"


def test_space_plays_while_a_number_is_being_typed(desk, clip):
    d = desk(clip)
    s = d.s
    d.key("R")
    d.drag([d.at(60, 60), d.at(120, 100)])
    before = s.edit.settings().expand
    d.click("Expansion number")
    d.key("Up")
    d.key("Space")
    d.until(lambda: s.play.position > 0, 5, "playing after a number")
    assert s.edit.settings().expand == before + 1
    s.play.seek(0)
    d.click("time")
    d.key("Space")
    d.until(lambda: s.play.position > 0, 5, "playing after a time")
    s.play.seek(0)
    d.click("Expansion number")
    d.click("timeline", 200, 40)
    assert not d.window.activeFocusItem().inherits("QQuickTextInput"), "a click on the timeline ends typing"


# -- the timeline
def test_the_time_view_zooms_around_a_point_and_never_leaves_the_video():
    v = TimeView()
    v.duration, v.frame, v.width = 100.0, 1 / 24, 1000.0
    v.fit()
    assert v.at(0) == pytest.approx(0) and v.at(100) == pytest.approx(1000)
    t = v.time(300)
    v.zoom(8, 300)
    assert v.time(300) == pytest.approx(t)
    v.scroll(1e9)
    assert v.at(100) == pytest.approx(1000)
    v.scroll(-1e9)
    assert v.begin == 0
    v.zoom(1e9, 0)
    assert v.frame * v.density <= 400  # Never closer than makes sense.


def test_edges_can_be_dragged_and_snap(desk, clip):
    d = desk(clip)
    d.key("R")
    d.drag([d.at(50, 50), d.at(150, 100)])
    d.s.go("f21")
    d.film()
    line, canvas = d.s.line, d.find("timeline")
    lanes = line.lanes()
    y = lanes.tracks + lanes.row / 2
    start = d.place(canvas, line.x(0) + 2, y)
    target = d.place(canvas, line.x(20) + 4, y)  # Near the playhead, which catches it.
    d.drag([start, target])
    layer = d.s.edit.document.layer
    assert (layer.start, layer.stop) == (20, 50)
    d.key("Ctrl+Z")
    assert d.s.edit.document.layer.start == 0
    d.drag([d.place(canvas, line.x(50) - 2, y), d.place(canvas, line.x(35), y)])
    assert d.s.edit.document.layer.stop == 35


def test_areas_split_and_can_be_put_in_another_order(desk, clip):
    d = desk(clip)
    d.key("R")
    d.drag([d.at(50, 50), d.at(150, 100)])
    d.s.go("f21")
    d.key("Ctrl+B")
    spans = [(x.start, x.stop) for x in d.s.edit.document.layers]
    assert spans == [(0, 20), (20, 50)]
    assert (d.s.edit.document.layers[0].bitmap == d.s.edit.document.layers[1].bitmap).all()
    ids = [x.id for x in d.s.edit.document.layers]
    d.s.edit.reorder(1, 0)
    assert [x.id for x in d.s.edit.document.layers] == ids[::-1]
    d.key("Ctrl+Z")
    assert [x.id for x in d.s.edit.document.layers] == ids


def test_markers_can_be_made_named_moved_and_undone(desk, clip):
    d = desk(clip)
    d.s.go("f11")
    d.key("Ctrl+M")
    d.type("eye")
    d.click("Artifact")
    d.click("Save")
    [m] = d.s.line.markers
    assert (m["name"], m["kind"], m["frame"]) == ("eye", "artifact", 10)
    d.s.line.moveMarker(m["id"], 20)
    assert d.s.line.markers[0]["frame"] == 20
    d.key("Ctrl+Z")
    assert d.s.line.markers[0]["frame"] == 10
    d.s.line.deleteMarker(m["id"])
    assert d.s.line.markers == []


def test_a_loop_range_repeats(desk, clip):
    d = desk(clip)
    d.s.go("f11")
    d.s.cmd.run("range.start")
    d.s.go("f20")
    d.s.cmd.run("range.stop")
    assert tuple(d.s.loop) == (10, 20)
    d.s.play.setLoop("custom")
    d.s.go("f15")
    d.key("Space")
    seen = set()
    for _ in range(60):
        d.spin(0.015)
        seen.add(d.s.play.position)
    d.s.play.halt()
    assert seen <= set(range(10, 20)) and len(seen) >= 8


def test_pictures_on_the_timeline_are_the_right_ones(desk, clip):
    d = desk(clip)
    d.film()
    info, index = probe(clip)
    from cleanframe.quick.film import HEIGHT, small

    tiles = d.s.line.tiles()
    assert tiles[0][0] == 0 and tiles[-1][1] == 50 and all(a[1] == b[0] for a, b in zip(tiles, tiles[1:], strict=False))
    with FrameReader(info, index) as reader:
        for _a, _b, frame in tiles[:6]:
            assert d.s.film.picture(frame) == small(reader.frame(frame), info, HEIGHT)


def test_the_timeline_is_drawn_quickly_whatever_it_shows(desk, clip):
    d = desk(clip, size=(1920, 1080))
    for _ in range(5):
        d.key("Ctrl+N")
    d.film()
    canvas, took = d.find("timeline"), []
    for _ in range(30):
        d.s.line.zoomBy(1.15)
        d.spin(0.01)
        took.append(canvas.took)
    assert np.percentile(took, 95) < 33


# -- the queue and results, with the real worker
def test_previews_of_two_places_wait_for_each_other_and_stay(desk, clip):
    d = desk(clip, ai=True)
    d.key("R")
    d.drag([d.at(100, 180), d.at(320, 220)])
    d.s.prefs.set("clip", 1)
    d.s.prefs.set("autoplay", False)
    d.click("preview")
    d.s.go("f41")
    d.click("preview")
    assert len(d.s.work.queue.tasks) == 2
    finish(d)
    assert [t.state for t in d.s.work.queue.tasks] == ["done", "done"]
    assert len(d.s.work.previews) == 2
    d.key("Ctrl+Left")
    assert d.s.play.position == 20  # One second that ends with the video.
    d.key("Ctrl+Left")
    assert d.s.play.position == 0
    made = d.s.work.found.compositor
    info, index = probe(clip)
    with FrameReader(info, index) as reader:
        frame = reader.frame(0)
    from cleanframe.media.color import to_display_rgb

    before = to_display_rgb(frame).copy()  # ``apply`` works in the frame itself.
    changed = (to_display_rgb(made.apply(frame, 0).frame) != before).any(axis=2)
    rows, columns = np.nonzero(changed)
    assert rows.min() >= 170 and rows.max() < 230 and columns.min() >= 90 and columns.max() < 330


def test_a_second_area_reuses_the_first_and_a_lock_keeps_it(desk, clip):
    d = desk(clip, ai=True)
    d.s.prefs.set("autoplay", False)
    d.key("R")
    d.drag([d.at(100, 180), d.at(320, 220)])
    d.click("clean")
    finish(d)
    assert d.s.work.coverage["share"] == 1
    first = d.s.edit.document.layer.id
    results = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in Path(store.Library().root).rglob("*.run")}
    assert results
    d.key("L")
    d.key("Ctrl+N")
    d.drag([d.at(40, 20), d.at(120, 60)])
    d.s.edit.setOwn(True)
    d.click("Preset precision")
    assert d.s.work.why_not() == ""
    d.settle()
    assert d.s.work.coverage["share"] < 1
    d.click("clean")
    finish(d)
    assert d.s.work.coverage["share"] == 1
    task = d.s.work.queue.tasks[-1]
    assert task.reply["summary"]["frames_rendered"] == 50  # Of 100 for both areas.
    assert d.s.work.has_results(first)
    for path, content in results.items():
        assert (path.read_bytes(), path.stat().st_mtime_ns) == content, "a finished result was written again"


def test_damaged_and_missing_results_are_noticed_and_made_again(desk, clip):
    d = desk(clip, ai=True)
    d.s.prefs.set("autoplay", False)
    d.key("R")
    d.drag([d.at(100, 180), d.at(320, 220)])
    d.click("clean")
    finish(d)
    files = sorted(Path(store.Library().root).rglob("*.run"))
    good = [f.read_bytes() for f in files]
    assert files and d.s.work.coverage["share"] == 1
    for f, data in zip(files, good, strict=True):
        # As a full or failing disk leaves it.
        f.write_bytes(data[: len(data) // 2] + bytes(len(data) - len(data) // 2))
    for i in range(0, 50, 7):
        d.s.play.seek(i)
        d.until(lambda i=i: d.s.shown.index == i, 10, "a frame")
    d.until(lambda: any("damaged" in w for w in words(d)), 10, "the notice")
    d.settle()
    assert d.s.work.coverage["share"] < 1
    d.click("clean")
    finish(d)
    assert d.s.work.coverage["share"] == 1
    assert [f.read_bytes() for f in sorted(Path(store.Library().root).rglob("*.run"))] == good

    for f in files:
        f.unlink()
    d.s.work.check()
    d.settle()
    assert d.s.work.coverage["share"] == 0
    d.until(lambda: not d.s.shown.done, 10, "the original")
    d.click("clean")
    finish(d)
    assert d.s.work.coverage["share"] == 1


def test_a_waiting_job_says_when_an_edit_overtakes_it(desk, clip):
    d = desk(clip, ai=True)
    d.s.prefs.set("autoplay", False)
    q = d.s.work.queue
    d.key("R")
    d.drag([d.at(100, 180), d.at(320, 220)])
    d.click("clean")
    d.click("preview.frame")
    d.until(lambda: len(q.tasks) == 2, 10, "two jobs")
    painted = bitmap(d).copy()
    d.drag([d.at(20, 20), d.at(80, 60)])  # While the first one is starting or running.
    d.until(lambda: all(t.outdated for t in q.tasks if t.state not in ("done",)), 10, "the remark")
    finish(d)
    assert (bitmap(d) != painted).any(), "the edit is lost"
    assert d.s.work.coverage["share"] < 1, "results of the old paint count for the new"
    d.key("Ctrl+Z")
    d.settle()
    assert (bitmap(d) == painted).all()
    assert d.s.work.coverage["share"] == 1, "the results of the old paint are gone"


def follow(d) -> list[tuple]:
    """What the timeline says about the render from now on: the area, its bar's words and the frame, once each."""
    seen = []

    def look():
        now = (*(d.s.work.render() or ("", "")), d.s.line.renderAt)
        if not seen or seen[-1] != now:
            seen.append(now)

    d.s.line.renderChanged.connect(look)
    return seen


def test_the_timeline_follows_the_render_through_every_place(desk, clip):
    from cleanframe.desk.results import FULL, PART

    d = desk(clip, ai=True)
    d.s.prefs.set("autoplay", False)
    d.key("R")
    d.drag([d.at(20, 15), d.at(60, 40)])
    d.drag([d.at(350, 190), d.at(410, 225)])  # Far away, but in the same area.
    seen = follow(d)
    d.click("clean")
    finish(d)
    texts = list(dict.fromkeys(text for _, text, _ in seen if text))
    assert texts == ["Area 1 of 2  ·  rendering", "Area 2 of 2  ·  rendering"]
    for text in texts:
        frames = [at for _, t, at in seen if t == text]
        assert frames[0] == 0 and frames == sorted(frames), frames
    assert d.s.work.render() is None and d.s.line.renderAt == -1, "it stays after the render"
    key = d.s.edit.document.layer.id
    assert d.s.work.found.by_area[key] == [(0, 50, FULL)]
    # With one place finished and the other not, every frame is half done. It must not look as if nothing was.
    second = d.s.work.found.compositor.pieces[1].store.folder
    for path in second.glob("*.run"):
        path.unlink()
    d.s.work.check()
    d.settle()
    assert d.s.work.found.by_area[key] == [(0, 50, PART)] and d.s.work.found.coverage == [(0, 50, PART)]
    assert d.s.work.coverage["text"] == "0 of 50 frames finished, 50 partly"
    assert d.s.work.coverage["short"] == "100% partly done"
    seen.clear()
    d.click("clean")
    finish(d)
    assert {text for _, text, _ in seen if text} == {"Area 2 of 2  ·  rendering"}, "a place changed its number"


def test_areas_keep_their_names_while_they_are_rendered(desk, clip):
    d = desk(clip, ai=True)
    d.s.prefs.set("autoplay", False)
    d.key("R")
    d.drag([d.at(20, 15), d.at(60, 40)])
    first = d.s.edit.document.layer.id
    d.key("Ctrl+N")
    d.drag([d.at(350, 190), d.at(410, 225)])
    d.drag([d.at(20, 190), d.at(60, 225)])
    second = d.s.edit.document.layer.id
    seen = follow(d)
    d.click("clean")
    finish(d)
    said = list(dict.fromkeys((key, text.split("  ")[0]) for key, text, _ in seen if text))
    assert said[0] == (first, "Area 1") and len(said) == 3
    assert said[1:] == [(second, "Area 2, spot 1 of 2"), (second, "Area 2, spot 2 of 2")]


def test_an_edit_that_no_longer_fits_the_render_is_told_at_once(desk, clip):
    d = desk(clip, ai=True)
    d.s.prefs.set("autoplay", False)
    work = d.s.work
    d.key("R")
    d.drag([d.at(100, 180), d.at(320, 220)])
    d.click("clean")
    d.until(lambda: work.queue.running() is not None, 30, "start")
    work.act("pause", "")
    d.until(lambda: work.queue.running() is None or work.queue.running().state == "paused", 10, "a pause")
    assert work.queue.running() is not None and not work.misfit()
    d.key("B")
    d.click(d.at(60, 60))  # One dab, as if by accident.
    d.until(lambda: any("does not include your last change to “Area 1”" in t for t in words(d)), 5, "the warning")
    assert d.s.tip["button"] == "Undo" and d.s.tip["action"] == "undo", "it has to stay in view"
    d.s.cmd.run(d.s.tip["action"])
    d.settle()
    assert not work.misfit() and not any("does not include" in t for t in words(d)) and "render" not in d.s.tip["text"]
    d.key("Ctrl+N")  # More work is no mistake.
    d.click(d.at(60, 60))
    d.settle()
    assert not work.misfit()
    work.act("resume", "")
    finish(d)
    assert work.has_results(d.s.edit.document.layers[0].id)


def test_stopping_keeps_what_is_finished_and_the_next_job_runs(desk, clip):
    d = desk(clip, ai=True)
    d.s.prefs.set("autoplay", False)
    d.key("R")
    d.drag([d.at(100, 180), d.at(320, 220)])
    q = d.s.work.queue
    d.click("clean")
    d.until(lambda: q.running() is not None, 30, "start")
    d.click("preview.frame")
    d.s.cmd.run("queue.cancel")
    d.until(lambda: q.tasks[0].state in ("stopped", "done"), 30, "stop")
    d.until(lambda: q.running() is None and not q.waiting() or q.held, 30, "the second")
    if q.held:
        d.s.work.act("release", "")
    finish(d)
    assert q.tasks[-1].state == "done"


def test_a_worker_that_dies_is_started_again(desk, clip):
    d = desk(clip, ai=True)
    d.s.prefs.set("autoplay", False)
    d.until(lambda: d.s.engine.hardware, 40, "hardware")
    d.key("R")
    d.drag([d.at(100, 180), d.at(320, 220)])
    d.click("clean")
    d.until(lambda: d.s.work.queue.running() is not None, 30, "start")
    d.s.engine.process.kill()
    d.until(lambda: d.s.work.queue.running() is None, 30, "end")
    [task] = d.s.work.queue.tasks
    if task.state != "done":
        assert task.state == "failed" and task.error
        d.s.work.act("retry", task.id)
        d.until(lambda: d.s.work.queue.running() is not None, 40, "retry")
        d.until(lambda: d.s.work.queue.running() is None, 60, "the retry")
    assert d.s.work.queue.tasks[-1].state == "done", d.s.work.queue.tasks[-1].error


def test_export_keeps_frames_times_and_sound(desk, clip, tmp_path):
    d = desk(clip, ai=True)
    d.s.prefs.set("autoplay", False)
    d.key("R")
    d.drag([d.at(100, 180), d.at(320, 220)])
    target = tmp_path / "done.mp4"
    d.s.work.export(str(target), ExportSettings(), True)
    finish(d, 90)
    assert d.s.work.last_export == str(target)
    (_a, was), (_b, now) = probe(clip), probe(target)
    assert len(was) == len(now) == 50
    assert np.allclose([was.time(i) for i in range(50)], [now.time(i) for i in range(50)], atol=0.002)

    def sound(path):
        with av.open(str(path)) as c:
            return b"".join(bytes(p) for p in c.demux(audio=0)) if c.streams.audio else None

    assert sound(target) == sound(clip)


# -- files
def test_a_project_comes_back_as_it_was(desk, clip, tmp_path, answers):
    d = desk(clip)
    d.key("R")
    d.drag([d.at(50, 50), d.at(150, 100)])
    d.s.edit.rename(0, "Caption")
    d.s.tools.setProperty("size", 14)
    d.key("K")
    d.drag([d.at(80, 75), d.at(120, 75)])
    d.key("Ctrl+N")
    d.key("R")
    d.drag([d.at(200, 50), d.at(300, 100)])
    d.s.edit.setOwn(True)
    d.s.edit.preset("precision")
    d.s.edit.setRange(5, 30)
    d.s.go("f13")
    d.key("Ctrl+M")
    d.key("Escape")
    d.s.cmd.run("range.start")
    d.s.go("f20")
    d.s.cmd.run("range.stop")
    d.s.view.zoom_to(3.0, 100, 100)
    d.s.line.zoomBy(4.0)
    answers["project_name"] = str(tmp_path / "work.cleanframe")
    d.key("Ctrl+S")
    assert not d.s.dirty and Path(answers["project_name"]).exists()
    before = d.s.edit.document
    zoom, pan, density = d.s.view.zoom, d.s.view.origin(), d.s.line.view.density
    d.close()

    e = desk()
    e.open(tmp_path / "work.cleanframe")
    e.spin(0.2)
    after = e.s.edit.document
    assert [(x.id, x.name, x.start, x.stop) for x in after.layers] == [(x.id, x.name, x.start, x.stop)
                                                                       for x in before.layers]
    for x, y in zip(before.layers, after.layers, strict=True):
        assert (x.bitmap == y.bitmap).all() and x.settings == y.settings
        assert (x.protect is None) == (y.protect is None)
        assert x.protect is None or (x.protect == y.protect).all()
    assert [m.frame for m in after.markers] == [12] and tuple(e.s.loop) == (12, 20)
    assert e.s.play.position == 19
    assert e.s.view.zoom == pytest.approx(zoom) and e.s.line.view.density == pytest.approx(density)
    assert e.s.view.origin().x() == pytest.approx(pan.x(), abs=1)


def test_the_classic_window_opens_and_saves_projects_of_the_new_one(desk, clip, tmp_path, answers, monkeypatch):
    from cleanframe.ui import window

    d = desk(clip)
    d.key("R")
    d.drag([d.at(50, 50), d.at(150, 100)])
    d.s.go("f13")
    d.key("Ctrl+M")
    d.key("Escape")
    answers["project_name"] = str(tmp_path / "work.cleanframe")
    d.key("Ctrl+S")
    paint = bitmap(d).copy()
    d.close()
    monkeypatch.setattr(window, "tell", lambda *a, **k: None)
    monkeypatch.setattr(window, "ask", lambda *a, **k: True)
    w = window.Window()
    try:
        w.show()
        w.open(str(tmp_path / "work.cleanframe"))
        d.until(lambda: w.viewport.shown, 30, "classic")
        assert (w.document.layers[0].bitmap == paint).all()
        w._dirty = True
        assert w.save_project()
    finally:
        w._dirty = False
        w.close()
    project = Project.load(tmp_path / "work.cleanframe")
    assert [m.frame for m in project.markers] == [12]


def test_unsaved_work_can_be_recovered(desk, clip, home):
    d = desk(clip)
    d.key("R")
    d.drag([d.at(50, 50), d.at(150, 100)])
    paint = bitmap(d).copy()
    d.settle()
    d.until(lambda: list((home / "sessions").glob("*.cleanframe")), 10, "a copy")
    d.settle()
    assert session.recoverable() == []  # This window still has it open.
    note = d.s.session.note
    note.write_text(note.read_text("utf-8").replace(f'"pid": {os.getpid()}', '"pid": 1'), "utf-8")
    [found] = session.recoverable()
    copy = found.file
    assert (Project.load(copy).document.layers[0].bitmap == paint).all()


def test_recent_files_can_be_kept_forgotten_and_switched_off(desk, clip, tmp_path):
    other = tmp_path / "other.mp4"
    shutil.copy(clip, other)
    d = desk(clip)
    d.open(other)
    files = d.s.recent
    assert [f["name"] for f in files.files] == ["other.mp4", clip.name]
    files.pin(str(clip))
    assert files.files[0]["name"] == clip.name and files.files[0]["pinned"]
    other_path = next(f["path"] for f in files.files if f["name"] == "other.mp4")
    d.s.close_file()
    other.unlink()
    files.changed.emit()
    assert not next(f for f in files.files if f["name"] == "other.mp4")["there"]
    d.s.open(other_path)
    assert any("not there any more" in t for t in words(d))
    files.forget(other_path)
    assert len(files.files) == 1
    d.s.prefs.set("history", False)
    assert files.files == []


def test_many_files_after_each_other_leave_nothing_behind(desk, clip, tmp_path):
    import threading

    other = tmp_path / "other.mp4"
    shutil.copy(clip, other)
    d = desk(clip)
    d.film()
    d.key("Space")
    d.spin(0.05)
    threads = threading.active_count()  # With the decoder's own.
    for n in range(8):
        d.open(other if n % 2 == 0 else clip)
        d.s.line.zoomBy(3)
        d.key("Space")
        d.spin(0.03)
    d.s.play.halt()
    d.film()
    assert threading.active_count() <= threads + 1
    assert d.s.film._bytes < 48 << 20


def test_layout_and_choices_survive_a_restart(desk, clip):
    d = desk(clip)
    d.s.cmd.run("workspace.review")
    d.s.prefs.set("timeline_height", 260.0)
    d.s.prefs.set("color_paint", "#00FF00")
    d.s.play.setLoop("off")
    assert not d.there("area 0")
    d.close()
    e = desk(clip)
    assert not e.there("area 0") and e.s.prefs.get("timeline_height") == 260.0
    assert e.s.prefs.get("color_paint") == "#00FF00" and e.s.prefs.get("loop") == "off"
    e.s.cmd.run("workspace.reset")
    e.spin(0.1)
    assert e.there("area 0") and e.s.prefs.get("timeline_height") == 208.0


# -- commands
def test_every_command_can_be_found_and_says_why_it_cannot_run(desk):
    d = desk()
    found = d.s.cmd.find("")
    assert len(found) > 100
    blocked = {c["id"]: c["why"] for c in found if c["why"]}
    assert "export" in blocked and all(len(w) > 5 for w in blocked.values())
    d.s.cmd.run("export")
    d.s.cmd.run("preview")
    assert d.s.work.queue.tasks == []
    keys = [k for c in d.s.cmd.shortcuts for k in c["keys"]]
    assert len(keys) == len(set(keys)), sorted(k for k in keys if keys.count(k) > 1)


def test_letters_typed_right_after_the_search_opens_are_not_lost(desk, clip):
    d = desk(clip)
    d.key("Ctrl+K")
    d.type("add a marker")
    assert d.find("command search").property("text") == "add a marker"
    d.key("Return")
    assert len(d.s.line.markers) == 1
    assert d.s.tools.tool == "brush"  # None of the letters reached the window behind.


def test_tab_hides_the_panels_and_escape_brings_them_back(desk, clip):
    d = desk(clip)
    d.click(d.at(5, 5))
    d.key("Ctrl+Z")
    assert d.there("area 0")
    d.key("Tab")
    assert not d.there("area 0")
    d.key("Escape")
    assert d.there("area 0")


def test_nothing_overlaps_or_leaves_the_window_at_any_size(desk, clip):
    d = desk(clip)
    for size in ((900, 560), (1280, 720), (1366, 768), (1920, 1080), (2560, 1440), (3840, 2160)):
        d.window.resize(*size)
        d.spin(0.15)
        for name in ("export", "play", "preview", "queue", "guide", "timeline", "picture", "time"):
            item = d.find(name)
            a, b = d.place(item, 0, 0), d.place(item, item.width(), item.height())
            assert a.x() >= -1 and a.y() >= -1 and b.x() <= size[0] + 1 and b.y() <= size[1] + 1, (size, name, a, b)
        assert d.find("picture").height() > size[1] * 0.3


# -- the end
@pytest.mark.parametrize("busy", ["playing", "starting", "cleaning", "exporting", "pictures", "seeking"])
def test_closing_in_the_middle_of_work(desk, clip, busy, answers, tmp_path):
    d = desk(clip, ai=busy in ("starting", "cleaning", "exporting"))
    d.key("R")
    d.drag([d.at(100, 180), d.at(320, 220)])
    if busy == "playing":
        d.key("Space")
        d.until(lambda: d.s.play.position > 2, 10, "playing")
    elif busy == "cleaning":
        d.click("clean")
        d.until(lambda: d.s.work.queue.running() is not None, 30, "start")
    elif busy == "exporting":
        d.click("clean")
        finish(d)
        d.s.work.export(str(tmp_path / "out.mp4"), ExportSettings(), True)
        d.until(lambda: d.s.work.queue.running() is not None, 30, "export")
        d.spin(0.1)
    elif busy == "pictures":
        d.s.line.zoomBy(20)
        d.spin(0.03)
    else:
        for n in range(20):
            d.s.play.seek(n * 2)
    process = d.s.engine.process if d.s.engine else None
    assert d.s.mayClose()
    d.close()
    if process is not None:
        assert process.state().value == 0
    if (out := tmp_path / "out.mp4").exists():  # Finished before the window closed. Half a video must not be there.
        assert len(probe(out)[1]) == 50


def test_areas_of_another_project_are_painted_previewed_and_undone(desk, clip, tmp_path, answers):
    """For a second video with the same logo in the same place: the look on screen and the result count."""
    d = desk(clip, ai=True)
    doc = MaskDocument(d.s.info.width, d.s.info.height, 5)  # The other video was shorter.
    doc.rectangle(100, 100, 200, 140)
    file = tmp_path / "part 2.cleanframe"
    Project({"path": "gone.mp4", "size": 1}, (doc.width, doc.height), doc,
            process=ProcessSettings(backend="opencv")).save(file)
    answers["pick"] = str(file)
    d.s.commands.run("areas.load")
    d.settle()
    assert np.array_equal(bitmap(d), doc.layer.bitmap) and painted(d) and any("part 2" in w for w in words(d))
    area = d.s.edit.document.layer
    assert len(d.s.edit.document.layers) == 1 and (area.start, area.stop) == (0, len(d.s.index))
    d.s.prefs.set("clip", 1)
    d.s.prefs.set("autoplay", False)
    d.click("preview")
    finish(d)
    d.until(lambda: d.s.shown.done, 20, "the result")
    d.key("Ctrl+Z")
    assert not bitmap(d).any() and not painted(d)


def test_a_tooltip_does_not_cover_the_menu_that_its_button_opened(desk):
    d = desk()

    def tip() -> bool:
        return any(str(i.property("text") or "").startswith("Everything else: files") for i in d.items())

    button = d.place("main menu")
    d.move(button)
    d.until(tip, 5, "the tooltip")
    d.click("main menu")
    d.spin(1.0)  # Longer than a tooltip waits.
    assert not tip()


def test_folded_sections_are_remembered(desk, clip, caplog):
    """What QML hands over is a script object. It was refused by the settings file, so nothing was kept."""
    d = desk(clip)
    before = d.s.prefs.get("sections")["method"]
    d.click("section method")
    d.spin(0.1)
    now = d.s.prefs.get("sections")
    assert type(now) is dict and now["method"] is not before
    assert not [r for r in caplog.records if r.levelname == "ERROR"]
    d.s.store.sync()
    assert Prefs(d.s.store).get("sections") == now, "after the next start"


# -- keys that the user chooses
def test_a_command_gets_other_keys_and_keeps_them(desk, clip):
    d = desk(clip)
    s, cmd = d.s, d.s.commands
    assert cmd.pressed("fit", ord("J"), 0) == {"keys": "J", "shown": "J", "clash": "", "problem": ""}
    cmd.setKeys("mute", "J")
    d.spin(0.05)
    assert cmd.info("mute")["keys"] == "J"
    d.key("J")
    assert s.prefs.get("muted")
    d.key("Shift+M")  # Its old ones do nothing any more.
    assert s.prefs.get("muted") and cmd.changed == 1
    d.close()
    e = desk(clip)
    e.key("J")
    assert not e.s.prefs.get("muted")
    e.s.commands.resetKeys("mute")
    e.key("Shift+M")
    assert e.s.prefs.get("muted") and e.s.commands.changed == 0


def test_keys_belong_to_one_command(desk, clip):
    d = desk(clip)
    cmd = d.s.commands
    assert cmd.pressed("fit", ord("B"), 0)["clash"] == "Brush"
    cmd.setKeys("fit", "B")
    d.spin(0.05)
    d.s.cmd.run("tool.eraser")
    d.key("B")
    assert d.s.tools.tool == "eraser"
    keys = [k for c in cmd.shortcuts for k in c["keys"]]
    assert len(keys) == len(set(keys))
    cmd.resetKeys("tool.brush")  # Taken, so it stays without.
    assert cmd.info("tool.brush")["keys"] == ""
    cmd.resetKeys("fit")
    cmd.resetKeys("tool.brush")
    assert cmd.info("tool.brush")["keys"] == "B" and cmd.info("fit")["keys"] == "F" and cmd.changed == 0


def test_signs_with_shift_are_the_key_itself_and_some_keys_are_taken(desk):
    from PySide6.QtCore import Qt

    cmd, shift = desk().s.commands, Qt.KeyboardModifier.ShiftModifier.value
    assert cmd.pressed("fit", ord("{"), shift)["clash"].startswith("Loop range starts")
    assert cmd.pressed("fit", Qt.Key.Key_Shift, shift) == {"keys": "", "shown": "", "clash": "", "problem": ""}
    assert "original" in cmd.pressed("fit", ord("Q"), 0)["problem"]
    assert cmd.pressed("fit", ord("Q"), Qt.KeyboardModifier.ControlModifier.value)["keys"] == "Ctrl+Q"


def test_choosing_keys_in_the_window(desk, clip):
    d = desk(clip)
    d.key("F1")
    d.spin(0.3)
    d.click("Change keys…")
    d.spin(0.1)
    d.type("mute")
    d.spin(0.1)
    d.click("keys mute")
    d.key("Ctrl+K")  # The search has it.
    d.spin(0.1)
    assert d.there("Use it here")
    assert d.s.commands.info("mute")["keys"] != "Ctrl+K"
    d.click("Cancel")
    d.click("keys mute")
    d.key("Ctrl+Alt+Z")
    assert d.s.commands.info("mute")["keys"] == "Ctrl+Alt+Z"
    d.key("Esc")
    d.spin(0.3)
    d.key("Ctrl+Alt+Z")
    assert d.s.prefs.get("muted")


# -- knowing what is going on
def test_what_is_known_about_the_video(desk, clip):
    d = desk(clip)
    s = d.s
    s.edit.document.rectangle(10, 10, 60, 60)
    s.edit.edited()
    d.settle()
    parts = {p["title"]: {r["name"]: r["value"] for r in p["rows"]} for p in s.facts()}
    assert parts["Video"]["File"] == clip.name and parts["Video"]["Picture"] == "426 × 240"
    assert parts["Project"]["File"] == "Not saved yet" and parts["Project"]["Area 1"].startswith("0 of 50")
    d.key("Alt+Return")
    d.spin(0.3)
    assert d.there("Close information")


def test_a_locked_area_says_why_its_settings_are_grey(desk, clip):
    d = desk(clip)
    assert not d.there("locked notice")
    d.key("L")
    d.spin(0.05)
    assert d.there("locked notice")
    d.click("Unlock")
    assert not d.s.edit.document.layer.locked


def test_a_project_for_a_card_that_is_not_there_says_so(desk, clip):
    from types import SimpleNamespace

    d = desk(clip)
    s = d.s
    s.edit.document.rectangle(10, 10, 60, 60)
    s.engine = SimpleNamespace(hardware={"devices": ["cpu"]}, close=lambda: None)
    s.limits["device"] = "cuda"
    assert s.guide()["action"] == "device.auto"
    s.commands.run("device.auto")
    assert s.limits["device"] == "auto" and s.guide()["action"] != "device.auto"
    s.engine = None
