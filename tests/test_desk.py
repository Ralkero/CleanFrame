"""Rules that both windows share: what a brush covers, the masks on screen, protection, the project file, timing."""

import json
import time
import zipfile
from dataclasses import replace

import av
import numpy as np
import pytest
from PySide6.QtCore import QCoreApplication

from cleanframe.desk import borrow, changes, opening, previews, words
from cleanframe.desk.marks import ALPHA, CORE, FLAG, OTHER, PAINT, PROTECTED, Marks
from cleanframe.desk.playback import Player
from cleanframe.errors import CleanFrameError
from cleanframe.masks import AreaSettings, MaskDocument, RefineSettings, blend_alpha, draw, reach_text, refined
from cleanframe.media import FrameReader, probe
from cleanframe.media.color import planes, to_planar
from cleanframe.pipeline.composite import Compositor
from cleanframe.pipeline.shape import ShapeCache, make_shape
from cleanframe.project import Marker, Project


# -- the brush
@pytest.mark.parametrize("size", [1, 2, 3, 4, 5, 8, 9, 20, 41, 101])
def test_a_brush_covers_exactly_its_size_where_the_cursor_shows_it(size):
    rng = np.random.default_rng(size)
    ys, xs = np.mgrid[0:220, 0:240] + 0.5
    for _ in range(20):
        p = tuple(rng.uniform(70, 150, 2))
        doc = MaskDocument(240, 220, 1)
        doc.stroke([p], size)
        rows, columns = np.flatnonzero(doc.layer.bitmap.any(1)), np.flatnonzero(doc.layer.bitmap.any(0))
        assert len(rows) == len(columns) == size
        x, y = draw.spot(p, size)  # The cursor is drawn here.
        assert (columns[0] + columns[-1] + 1) / 2 == x and (rows[0] + rows[-1] + 1) / 2 == y
        assert abs(x - p[0]) <= 0.5 and abs(y - p[1]) <= 0.5
        assert np.array_equal(doc.layer.bitmap > 0, (xs - x) ** 2 + (ys - y) ** 2 <= (size / 2) ** 2 + 1e-9)


def test_one_pixel_is_the_one_under_the_pointer():
    doc = MaskDocument(30, 20, 1)
    for x, y in ((3.01, 4.99), (7.99, 0.0), (29.9, 19.9), (0.0, 19.0)):
        doc.layer.bitmap[:] = 0
        doc.stroke([(x, y)], 1)
        assert np.argwhere(doc.layer.bitmap).tolist() == [[int(y), int(x)]]


@pytest.mark.parametrize("size", [1, 2, 7, 30])
def test_a_stroke_is_everything_within_reach_of_its_line(size):
    rng = np.random.default_rng(size)
    ys, xs = np.mgrid[0:90, 0:120] + 0.5
    for _ in range(30):
        a, b = (draw.spot(tuple(p), size) for p in rng.uniform(-20, 120, (2, 2)))
        got = np.zeros((90, 120), np.uint8)
        draw.segment(got, a, b, size, 255)
        d = np.subtract(b, a)
        t = np.clip(((xs - a[0]) * d[0] + (ys - a[1]) * d[1]) / max(d @ d, 1e-12), 0, 1)
        away = np.hypot(xs - a[0] - t * d[0], ys - a[1] - t * d[1]) - size / 2
        assert not (got[away > 1e-6].any() or (got[away < -1e-6] == 0).any())


def test_a_fast_stroke_equals_a_slow_one_and_erasing_takes_the_same_pixels():
    fast, slow = MaskDocument(200, 100, 1), MaskDocument(200, 100, 1)
    fast.stroke([(20.5, 30.5), (150.5, 30.5)], 9)
    for x in range(20, 151):
        slow.stroke([(x + 0.5, 30.5)], 9)
    assert np.array_equal(fast.layer.bitmap, slow.layer.bitmap)
    fast.stroke([(20.5, 30.5), (150.5, 30.5)], 9, erase=True)
    assert fast.layer.is_empty()


def test_strokes_across_the_border_are_cut_off():
    doc = MaskDocument(50, 40, 1)
    x, y, w, h = doc.stroke([(-30, -10), (80, 45)], 12)
    assert (x, y, x + w, y + h) == (0, 0, 50, 40) and doc.layer.bitmap.any()
    doc.stroke([(500, 500)], 12)


def test_an_outline_fills_pixels_by_their_centres():
    doc = MaskDocument(60, 60, 1)
    doc.polygon([(10, 10), (30, 10), (30, 25), (10, 25)])
    assert np.count_nonzero(doc.layer.bitmap) == 20 * 15 and doc.layer.bitmap[10, 10] and not doc.layer.bitmap[25, 30]
    doc.polygon([(10, 10), (30, 10), (30, 25), (10, 25)], erase=True)
    assert doc.layer.is_empty()
    doc.polygon([(5, 5), (45, 45), (45, 5), (5, 45)])  # Crosses itself.
    assert doc.layer.bitmap[25, 8] and doc.layer.bitmap[25, 42] and not doc.layer.bitmap[8, 25]
    doc.clear()
    turn = [(30 + 20 * np.cos(a), 30 + 20 * np.sin(a)) for a in np.linspace(0, 4 * np.pi, 90)]  # Round twice.
    doc.polygon(turn)
    assert doc.layer.bitmap[30, 30]


# -- masks and protection
SETTINGS = [RefineSettings(*s) for s in ((4, 3), (1, 1), (0, 0), (-2, 5), (8, 0))]


def some_paint(width=320, height=200) -> MaskDocument:
    doc = MaskDocument(width, height, 10)
    doc.stroke([(60, 60), (200, 90)], 11)
    doc.stroke([(250, 150)], 3)
    return doc


@pytest.mark.parametrize("settings", SETTINGS)
def test_the_mask_on_screen_is_the_mask_that_is_used(settings):
    doc = some_paint()
    doc.stroke([(120, 50), (120, 110)], 7, protect=True)
    doc.defaults = AreaSettings(expand=settings.expand, feather=settings.feather)
    marks = Marks()
    marks.update(doc)
    shape = make_shape(doc.layer.bitmap, doc.defaults, 1.0, doc.layer.protect)
    hole, alpha = np.zeros((200, 320), bool), np.zeros((200, 320), np.float32)
    for r in shape.regions:
        hole[r.tight.slices] |= r.used
        alpha[r.tight.slices] = np.maximum(alpha[r.tight.slices], r.alpha)
    assert np.array_equal(marks.data[..., ALPHA] > 0, alpha > 0)
    assert np.array_equal(marks.data[..., ALPHA], np.ceil(alpha * 255))
    assert not (marks.data[..., ALPHA] > 0)[~hole].any()
    assert np.array_equal(marks.data[..., FLAG] == PROTECTED, doc.layer.protect > 0)
    assert not marks.data[..., CORE][doc.layer.protect > 0].any()


def test_a_mask_drawn_in_pieces_equals_one_drawn_at_once():
    doc, marks, rng = some_paint(), Marks(), np.random.default_rng(1)
    doc.add_layer()
    doc.rectangle(100, 40, 160, 120)
    marks.update(doc)
    for n in range(40):
        pts = [tuple(p) for p in rng.uniform(0, 300, (2, 2))]
        marks.update(doc, doc.stroke(pts, int(rng.integers(1, 25)), erase=n % 3 == 0, protect=n % 5 == 0))
    whole = Marks()
    whole.update(doc)
    assert np.array_equal(marks.data, whole.data) and (whole.data[..., FLAG] == OTHER).any()
    doc.clear()
    doc.clear_protection()
    marks.update(doc)
    whole.update(doc)
    assert np.array_equal(marks.data, whole.data) and not marks.data[..., PAINT].any()


@pytest.mark.parametrize("settings", [*SETTINGS, RefineSettings(40, 30)])
def test_large_masks_are_made_in_tiles_without_a_seam(settings):
    doc = MaskDocument(1300, 900, 10)
    doc.stroke([(30, 40), (700, 520), (1290, 890)], 21)
    doc.stroke([(200, 0), (256, 600)], 9, protect=True)
    doc.polygon([(500, 250), (780, 256), (768, 700)])
    doc.defaults = AreaSettings(expand=settings.expand, feather=settings.feather)
    marks, kept = Marks(), doc.layer.protect > 127
    marks.update(doc)
    paint = doc.layer.bitmap > 127
    made = refined(paint, settings, kept)  # In one piece.
    assert np.array_equal(marks.data[..., PAINT] > 0, paint)
    assert np.array_equal(marks.data[..., CORE] > 0, made.core)
    assert np.array_equal(marks.data[..., ALPHA], np.ceil(made.alpha * 255))
    assert np.array_equal(marks.data[..., FLAG] == PROTECTED, kept)
    assert marks.counts(doc) == {
        "paint": paint.sum(), "expansion": (made.core & ~paint).sum(), "feather": (made.hole & ~made.core).sum(),
        "protected": kept.sum(), "kept": (kept & paint).sum()}


def test_protection_wins_over_paint_growth_and_blending():
    doc = some_paint()
    before = make_shape(doc.layer.bitmap, AreaSettings(), 1.0)
    doc.stroke([(120, 40), (120, 110)], 6, protect=True)
    kept = doc.layer.protected()
    made = refined(doc.layer.bitmap > 0, RefineSettings(4, 3), kept)
    assert not made.hole[kept].any() and not made.alpha[kept].any() and made.hole.any()
    after = make_shape(doc.layer.bitmap, AreaSettings(), 1.0, doc.layer.protect)
    assert [r.digest for r in after.regions] != [r.digest for r in before.regions]
    far = np.zeros_like(doc.layer.bitmap)
    far[180:190, 10:20] = 255  # Away from everything that changes, so finished results stay valid.
    same = make_shape(doc.layer.bitmap, AreaSettings(), 1.0, far)
    assert [r.digest for r in same.regions] == [r.digest for r in before.regions]
    assert words.protected_paint(doc.layer) == np.count_nonzero(kept & (doc.layer.bitmap > 0)) > 0


class Finished:
    """A result that is one flat colour."""

    def __init__(self, layer, region):
        self.area, self.region, self.ready = layer, region, np.ones(layer.stop, bool)

    def active(self, i):
        return True

    def has_draft(self, i):
        return False

    def pixels(self, i):
        out = np.zeros((np.count_nonzero(self.region.used), 3), np.uint8)
        out[:] = 250, 20, 230
        return out


@pytest.mark.parametrize("form", ["yuv420p", "yuv422p", "yuv444p", "yuv420p10le"])
def test_protected_samples_are_untouched_in_the_exported_frame(form, rng):
    doc = MaskDocument(160, 120, 1)
    doc.rectangle(30, 30, 121, 91)
    doc.stroke([(41, 20), (107, 101)], 5, protect=True)  # Odd places, so that colour samples are shared.
    shape = make_shape(doc.layer.bitmap, AreaSettings(expand=2, feather=3), 1.0, doc.layer.protect)
    frame = av.VideoFrame.from_ndarray(rng.integers(0, 255, (120, 160, 3), np.uint8), "rgb24").reformat(format=form)
    before = [p.copy() for p in planes(to_planar(frame))]
    result = Compositor([Finished(doc.layer, r) for r in shape.regions]).apply(frame, 0)
    after = planes(result.frame)
    kept = doc.layer.protected()
    assert np.array_equal(after[0][kept], before[0][kept])
    assert (after[0][60:70, 100:110] != before[0][60:70, 100:110]).any() or (after[0] != before[0]).any()
    sx, sy = 160 // before[1].shape[1], 120 // before[1].shape[0]
    shared = kept.reshape(before[1].shape[0], sy, before[1].shape[1], sx).any((1, 3))
    for a, b in zip(after[1:], before[1:], strict=True):
        assert np.array_equal(a[shared], b[shared]) and (a != b).any()


def test_undo_brings_protection_back():
    doc = some_paint()
    doc.checkpoint()
    doc.stroke([(100, 70)], 20, protect=True)
    kept = doc.layer.protect.copy()
    doc.clear_protection()
    assert doc.layer.protected() is None
    assert doc.undo() and np.array_equal(doc.layer.protect, kept)
    assert doc.undo() and doc.layer.protected() is None
    assert doc.redo() and np.array_equal(doc.layer.protect, kept)
    twin = doc.duplicate_layer()
    assert np.array_equal(twin.protect, kept) and twin.protect is not doc.layers[0].protect


def test_reach_in_words():
    assert "up to 14 pixels beyond" in reach_text(RefineSettings(8, 6))
    fine = reach_text(RefineSettings(1, 1))
    assert "up to 2 pixels beyond" in fine and "1 pixel fully" in fine
    assert reach_text(RefineSettings(0, 0)).startswith("Exactly")
    small = reach_text(RefineSettings(-4, 2))
    assert "4 pixels smaller" in small and "Nothing outside" in small
    assert "up to 2 pixels" in reach_text(RefineSettings(-1, 3))
    for s in SETTINGS:  # The words are true: this is how far a change reaches from a straight edge.
        paint = np.zeros((80, 80), bool)
        paint[:, 20:50] = True
        far = int(np.flatnonzero(blend_alpha(paint, s)[40] > 0)[-1]) - 49
        assert far == s.expand + s.feather


# -- areas
def test_splitting_an_area_keeps_what_it_looks_like():
    doc = some_paint()
    doc.stroke([(100, 70)], 9, protect=True)
    shapes = ShapeCache()
    before = [r.digest for r in shapes.get(doc.layer, AreaSettings(), 1.0).regions]
    first = doc.layer
    later = doc.split_layer(4)
    assert (first.start, first.stop, later.start, later.stop) == (0, 4, 4, 10) and later.name == "Area 1 part 2"
    assert [r.digest for r in shapes.get(later, AreaSettings(), 1.0).regions] == before
    assert doc.split_layer(4) is None  # Nothing on one side.
    assert doc.split_layer(6).name == "Area 1 part 3"
    assert doc.undo() and doc.undo() and len(doc.layers) == 1 and doc.layer.stop == 10


def test_changed_defaults_leave_finished_areas_alone():
    doc = some_paint()
    old = doc.defaults
    doc.add_layer()
    new = replace(old, **changes.PRECISION)
    assert changes.change_settings(doc, new, lambda area: area == doc.layers[0].id) == ["Area 1"]
    assert doc.layers[0].settings == old and doc.defaults == new and doc.layers[1].settings is None
    assert (new.expand, new.feather, new.context, new.window) == (1, 1, 1.0, 0)


def test_preview_ranges(clip):
    _, index = probe(clip)
    doc = MaskDocument(426, 240, len(index))
    a, b = previews.around(index, 0, 1.0, doc.layers)
    assert a == 0 and abs(index.time(b) - 1.0) < 0.1
    assert previews.clip(index, 10, 1.0, doc.layers, [(a, b)]) == (a, b)
    assert previews.added([(0, 10), (20, 30)], [(5, 40)]) == [(0, 10), (5, 40)]
    assert previews.neighbour([(5, 9), (20, 30)], 7, 1) == 20 and previews.neighbour([(5, 9)], 5, -1) is None


# -- project files
def test_only_projects_that_need_it_use_the_new_format(make_project, clip, tmp_path):
    project, info, index = make_project(clip)
    path = tmp_path / "p.cleanframe"
    project.save(path)
    kind = lambda: json.loads(zipfile.ZipFile(path).read("project.json"))  # noqa: E731
    assert kind()["format"] == 2 and "markers" not in kind() and "protect" not in kind()["layers"][0]
    project.markers.append(Marker(7, "Look", "flickers", "artifact"))
    project.loop = (3, 20)
    project.document.stroke([(150, 200)], 9, protect=True)
    project.extra["studio"] = {"kept": True}
    project.save(path)
    assert kind()["format"] == 3
    assert (tmp_path / "p (for CleanFrame 0.3).cleanframe").exists()  # The last version that 0.3 can open.
    again = Project.load(path)
    assert again.markers == project.markers and again.loop == (3, 20) and again.extra == {"studio": {"kept": True}}
    assert np.array_equal(again.document.layer.protect, project.document.layer.protect)
    assert again.document.layer.fingerprint() == project.document.layer.fingerprint()
    again.save(path)
    assert Project.load(path).extra == {"studio": {"kept": True}}


def test_a_newer_project_is_refused(make_project, clip, tmp_path):
    project, *_ = make_project(clip)
    path = tmp_path / "p.cleanframe"
    project.save(path)
    with zipfile.ZipFile(path) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    data = json.loads(parts["project.json"])
    with zipfile.ZipFile(path, "w") as z:
        for name, body in parts.items():
            z.writestr(name, json.dumps({**data, "format": 4}) if name == "project.json" else body)
    with pytest.raises(CleanFrameError, match="newer version"):
        Project.load(path)


def test_opening_and_a_missing_video(make_project, clip, tmp_path):
    project, info, index = make_project(clip)
    path = tmp_path / "p.cleanframe"
    project.save(path)
    got = opening.open_file(str(path))
    assert got.project.id == project.id and got.saved_as == path and not got.recovered
    project.source["path"] = str(tmp_path / "gone.mp4")
    project.save(path)
    with pytest.raises(opening.VideoMissing, match="gone.mp4"):
        opening.open_file(str(path))
    assert opening.open_file(str(path), str(clip)).info.fingerprint == info.fingerprint


# -- playing
class Noted(Player):
    def __init__(self):
        self.times = []
        super().__init__()
        self.shown.connect(self._note, type=__import__("PySide6.QtCore").QtCore.Qt.ConnectionType.DirectConnection)

    def _note(self, i):
        self.times.append((i, time.perf_counter()))
        self.drawn()

    def prepare(self, i, frame, compositor, moving):
        return i


@pytest.fixture
def player(clip):
    app = QCoreApplication.instance() or __import__("PySide6.QtWidgets").QtWidgets.QApplication([])
    p = Noted()
    info, index = probe(clip)
    p.open(info, index)
    while not p.times:
        time.sleep(0.005)
    p.times.clear()
    yield p, index, app
    p.close()


def wait_for(done, seconds=15):
    end = time.time() + seconds
    while not done() and time.time() < end:
        time.sleep(0.01)
    assert done()


def test_frames_appear_at_their_own_times(player):
    p, index, _ = player
    p.play(0, len(index), 1.0)
    wait_for(lambda: len(p.times) >= len(index))
    played = p.times[: len(index)]
    assert [i for i, _ in played] == list(range(len(index)))
    off = np.array([t - index.time(i) for i, t in played])
    off -= np.median(off)
    # Even, and without drift: half of all frames within 3 ms, and none so late that it would touch the next one.
    assert np.median(np.abs(off)) < 0.003 and np.percentile(np.abs(off), 90) < 0.020


def test_a_loop_begins_again_without_losing_frames(player):
    p, index, _ = player
    p.play(8, 14, 2.0, loop=True)
    wait_for(lambda: len(p.times) >= 20)
    p.show_frame(3)
    wait_for(lambda: p.times[-1][0] == 3)
    assert [i for i, _ in p.times[:18]] == [8, 9, 10, 11, 12, 13] * 3
    p.times.clear()
    p.play(5, 9, 2.0, loop=(20, 23))  # Runs into the loop, then stays in it.
    wait_for(lambda: len(p.times) >= 10)
    p.show_frame(0)
    assert [i for i, _ in p.times[:10]] == [5, 6, 7, 8, 20, 21, 22, 20, 21, 22]


def test_one_second_is_one_second_with_uneven_frames(tmp_path):
    pts = np.cumsum([0] + [40, 40, 200, 10, 10, 300] * 10)
    from fractions import Fraction

    from cleanframe.media import FrameIndex

    index = FrameIndex(pts, Fraction(1, 1000))
    for i in (0, 7, 20):
        j = index.at_time(index.time(i) + 1)
        assert 0 <= index.time(i) + 1 - index.time(j) < 0.301


def test_fewer_decoding_threads_give_the_same_pictures(clip):
    info, index = probe(clip)
    with FrameReader(info, index) as many, FrameReader(info, index, 2) as few:
        for i in (0, 30, 31, 12):
            assert np.array_equal(planes(many.frame(i))[0], planes(few.frame(i))[0])


# -- areas from another project
def lender(path, size=(1920, 1080), frames=100, **area):
    doc = MaskDocument(*size, frames)
    doc.rectangle(size[0] - 200, 20, size[0] - 20, 80)
    for name, value in area.items():
        setattr(doc.layer, name, value)
    project = Project({"path": "gone.mp4", "size": 1}, size, doc, RefineSettings(1, 1))
    project.save(path)
    return doc


def test_areas_of_another_project_fit_a_longer_video(tmp_path):
    file = tmp_path / "part 2.cleanframe"
    old, before = lender(file), file.read_bytes()
    doc = MaskDocument(1920, 1080, 250)
    doc.defaults = AreaSettings("opencv", 6, 4)
    told = borrow.take_areas(doc, file)
    assert len(doc.layers) == 1, "the empty first area gives way"
    area = doc.layer
    assert np.array_equal(area.bitmap, old.layer.bitmap) and area.id != old.layer.id
    assert (area.start, area.stop) == (0, 250), "the whole video stays the whole video"
    assert (area.settings.backend, area.settings.expand, area.settings.feather) == ("propainter", 1, 1)
    assert "part 2" in told and "scaled" not in told and "times" not in told
    assert file.read_bytes() == before
    assert doc.undo() and doc.layer.is_empty()
    assert doc.redo() and np.array_equal(doc.layer.bitmap, old.layer.bitmap)


def test_borrowed_areas_join_painted_ones_with_times_and_protection(tmp_path):
    shield = np.zeros((1080, 1920), np.uint8)
    shield[30:40, 1750:1760] = 255
    lender(tmp_path / "a.cleanframe", start=40, stop=90, protect=shield, locked=True)
    doc = MaskDocument(1920, 1080, 60)
    doc.rectangle(10, 10, 50, 50)
    told = borrow.take_areas(doc, tmp_path / "a.cleanframe")
    assert [x.name for x in doc.layers] == ["Area 1", "Area 1 (2)"] and doc.current == 1
    assert (doc.layer.start, doc.layer.stop) == (40, 60) and "times" in told
    assert np.array_equal(doc.layer.protected(), shield > 0) and not doc.layer.locked


def test_borrowed_paint_is_scaled_without_losing_an_edge(tmp_path):
    big = lender(tmp_path / "4k.cleanframe", (3840, 2160))
    big.layer.bitmap[:] = 0
    big.layer.bitmap[101, 301] = 255  # One pixel, a quarter of one in 1080p.
    big.layer.touch()
    Project({"path": "x", "size": 1}, (3840, 2160), big).save(tmp_path / "4k.cleanframe")
    doc = MaskDocument(1920, 1080, 100)
    assert "3840 × 2160" in borrow.take_areas(doc, tmp_path / "4k.cleanframe")
    assert np.argwhere(doc.layer.bitmap).tolist() == [[50, 150]]
    back = MaskDocument(3840, 2160, 100)
    Project({"path": "x", "size": 1}, (1920, 1080), doc).save(tmp_path / "hd.cleanframe")
    borrow.take_areas(back, tmp_path / "hd.cleanframe")
    assert np.argwhere(back.layer.bitmap).tolist() == [[100, 300], [100, 301], [101, 300], [101, 301]]


def test_borrowing_refuses_what_cannot_work(tmp_path):
    lender(tmp_path / "tall.cleanframe", (1080, 1920))
    empty = MaskDocument(1920, 1080, 100)
    Project({"path": "x", "size": 1}, (1920, 1080), empty).save(tmp_path / "empty.cleanframe")
    (tmp_path / "broken.cleanframe").write_bytes(b"no")
    doc = MaskDocument(1920, 1080, 100)
    for name, reason in (("tall", "different shapes"), ("empty", "Nothing is painted"), ("broken", "not a readable")):
        with pytest.raises(CleanFrameError, match=reason):
            borrow.take_areas(doc, tmp_path / f"{name}.cleanframe")
    assert not doc.can_undo() and len(doc.layers) == 1 and doc.layer.is_empty()
