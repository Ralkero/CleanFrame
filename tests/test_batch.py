"""The same areas for several videos."""

import shutil
from pathlib import Path

import numpy as np
import pytest

from cleanframe.desk import batch
from cleanframe.desk.batch import ALL_TIME, INFO, NO, SAME_TIME, WARN, Entry, Pattern
from cleanframe.desk.borrow import moved, scaled
from cleanframe.evaluation import synth
from cleanframe.masks import AreaSettings
from cleanframe.media import probe
from cleanframe.project import ExportSettings


def film(path, seed=2, width=426, height=240, fps=30, frames=50):
    pictures = synth.moving_camera(frames, height, width, seed=seed)
    return synth.write_video(path, synth.overlay(pictures, *synth.caption(height, width)), fps=fps)


@pytest.fixture
def pattern(clip, make_project):
    project, info, index = make_project(clip)
    return Pattern(project, info, index)


def entry(path, **more):
    return Entry(Path(path), info=(got := probe(path))[0], index=got[1], **more)


@pytest.fixture
def other(tmp_path):
    def make(name="b.mp4", **how):
        return entry(film(tmp_path / name, **how))
    return make


def levels(notes):
    return [level for level, _ in notes]


def test_paint_can_be_moved():
    bits = np.zeros((6, 8), np.uint8)
    bits[2, 3] = 255
    assert np.argwhere(moved(bits, (2, -1))).tolist() == [[1, 5]]
    assert not moved(bits, (0, -3)).any() and not moved(bits, (50, 0)).any()
    assert moved(bits, (0, 0)).any()


def test_expansion_follows_the_size():
    assert scaled(AreaSettings("sttn", 8, 6), 0.5) == AreaSettings("sttn", 4, 3)
    assert scaled(AreaSettings("sttn", 1, 0), 0.25) == AreaSettings("sttn", 1, 0)
    assert scaled(AreaSettings("sttn", -1, 1), 0.25) == AreaSettings("sttn", -1, 1)


def test_the_sheet_from_start_to_queue(desk, tmp_path, clip, answers):
    from cleanframe.media.writer import ENCODERS

    names = [tmp_path / f"episode {n}.mp4" for n in (1, 2, 3)]
    film(names[0], seed=5)
    film(names[1], seed=6, width=852, height=480)
    film(names[2], seed=7, width=240, height=426)  # Another shape.
    (tmp_path / "broken.mp4").write_bytes(b"no")
    shutil.copy2(names[0], tmp_path / "same.mp4")
    d = desk(clip)
    s, b = d.s, d.s.batch_
    s.cmd.run("batch")  # Nothing is painted yet.
    assert b.pattern is None and any("Paint what" in n["text"] for n in s.notices)
    s.edit.document.rectangle(100, 180, 320, 220)
    s.edit.edited()
    s.encoders = [e.id for e in ENCODERS if not e.hardware]
    s.cmd.run("batch")
    assert b.sheet["why"] == "Add videos first"
    out = tmp_path / "out"
    out.mkdir()
    b.choose("folder", str(out))
    b.add([str(p) for p in [*names, tmp_path / "broken.mp4", tmp_path / "same.mp4", clip]])
    d.until(lambda: all(e.info or e.error for e in b.entries), 60, "reading")
    d.until(lambda: b.picture is not None, 20, "a sample")
    d.spin(0.2)
    assert [v["state"] for v in b.videos] == ["good", "warn", "bad", "bad", "bad", "bad"]
    assert [v["on"] for v in b.videos] == [True, True, False, False, False, False]
    assert b.sheet["count"] == 2 and b.sheet["unseen"] == 1 and not b.sheet["why"]
    b.tick(2, True)  # Cannot be chosen.
    assert b.sheet["count"] == 2
    # The areas are moved for one video only.
    b.drag(0.1, 0)
    dx = b.entries[0].shift[0]
    assert dx == round(0.1 * b.entries[0].info.width) and b.offset()[0] > 0.09
    b.settle()
    d.until(lambda: b.offset() == (0, 0), 20, "the mask")
    b.nudge(0, 0)
    assert b.entries[0].shift == (0, 0)
    b.nudge(4, 0)
    b.select(1)
    d.until(lambda: b.picture is not None, 20, "the second sample")
    assert b.sheet["unseen"] == 0 and any("scaled" in n["text"] for n in b.sheet["notes"])
    b.choose("names", "{name} x{height}")
    b.choose("suffix", ".mkv")
    (out / "episode 1 x240p.mkv").write_bytes(b"mine")
    ids = [e.project_id for e in b.entries[:2]]
    s.work.queue.held = "Not now."
    assert b.submit()
    tasks = s.work.queue.waiting()
    assert [Path(t.target).name for t in tasks] == ["episode 1 x240p (2).mkv", "episode 2 x480p.mkv"]
    assert [t.project_id for t in tasks] == ids and len({t.batch for t in tasks}) == 1 and tasks[0].batch
    from cleanframe.project import Project

    one, two = (Project.load(t.file) for t in tasks)
    own = s.edit.document.layer.bitmap
    assert np.array_equal(one.document.layer.bitmap, moved(own, (4, 0))) and two.size == (852, 480)
    assert len({one.id, two.id, s.project_id}) == 3
    assert one.source["fingerprint"] != two.source["fingerprint"] != s.info.fingerprint
    assert len(b.entries) == 4 and (out / "episode 1 x240p.mkv").read_bytes() == b"mine"


# -- what fits and what does not
def test_the_open_video_and_one_twice_are_refused(pattern, other):
    a = other(seed=4)
    assert batch.check(pattern, entry(pattern.info.path), SAME_TIME)[0][0] == NO
    twin = Entry(a.path, info=a.info, index=a.index)
    assert batch.check(pattern, a, SAME_TIME, []) == [] and batch.check(pattern, twin, SAME_TIME, [a])[0][0] == NO


def test_other_shapes_are_refused_and_other_sizes_scaled(pattern, other):
    assert levels(batch.check(pattern, other("a.mp4", width=320, height=240), SAME_TIME)) == [NO]
    small = other("b.mp4", width=212, height=120)
    assert levels(batch.check(pattern, small, SAME_TIME)) == [INFO]
    doc = batch.document(pattern, small, SAME_TIME)
    big_at, at = (np.argwhere(x.document.layer.bitmap if hasattr(x, "document") else x.layer.bitmap)
                  for x in (pattern.project, doc))
    assert np.abs(at.min(0) - big_at.min(0) / 2).max() <= 1 and np.abs(at.max(0) - big_at.max(0) / 2).max() <= 1
    big = other("c.mp4", width=852, height=480)
    assert levels(batch.check(pattern, big, SAME_TIME)) == [WARN]


def test_times_go_by_the_clock_and_not_by_frames(pattern, other):
    layer = pattern.project.document.layer
    rate = pattern.info.frame_rate
    layer.start, layer.stop = round(rate * 0.5), round(rate * 1.0)
    fast = other(fps=50, frames=100)
    assert batch.span_in(layer, pattern, fast.index, SAME_TIME) == (25, 50)
    assert batch.span_in(layer, pattern, fast.index, ALL_TIME) == (0, 100)
    said = " ".join(t for _, t in batch.check(pattern, fast, SAME_TIME))
    assert "frames per second" in said and "is only active from 0:00.50 to 0:01.00" in said
    assert not batch.check(pattern, fast, ALL_TIME)
    short = other("s.mp4", fps=25, frames=10)
    assert batch.check(pattern, short, SAME_TIME)[0][0] == NO
    assert not batch.document(pattern, short, SAME_TIME).used_layers()
    cut = other("t.mp4", fps=25, frames=18)
    assert batch.document(pattern, cut, SAME_TIME).layer.stop == 18
    assert any("shorter" in t for _, t in batch.check(pattern, cut, SAME_TIME))


def test_everything_the_user_chose_comes_along(pattern, other):
    layer = pattern.project.document.layer
    layer.settings = AreaSettings("sttn", 7, 5, 1.5, 30)
    layer.protect = np.zeros_like(layer.bitmap)
    layer.protect[185:190, 110:120] = 255
    pattern.project.process.vram_limit_gb = 9
    e = other()
    made = batch.project(pattern, e, SAME_TIME, ExportSettings("libx265", "very_high", False))
    got = made.document.layer
    assert made.settings_of(got) == layer.settings and np.array_equal(got.protected(), layer.protected())
    assert made.process.vram_limit_gb == 9 and made.export.encoder == "libx265"
    assert made.source == e.info.identity() and made.id == e.project_id != pattern.project.id
    again = batch.project(pattern, e, SAME_TIME)
    assert again.document.layer.id == got.id != layer.id  # A sample and the export are the same project.
    e.shift = (5000, 0)
    assert batch.check(pattern, e, SAME_TIME)[0][0] == NO


def test_names(pattern, other, tmp_path):
    e, s = other("Trip.mov"), ExportSettings("libx265", "high")
    assert batch.target(e, tmp_path, "{name}-{codec}-{quality}{range}", "", s, []).name == "Trip-hevc-high.mov"
    assert batch.target(e, tmp_path, "same", ".mkv", s, [tmp_path / "same.mkv"]).name == "same (2).mkv"


# -- with the real worker
def test_a_batch_is_made_one_after_the_other(desk, tmp_path, clip):
    files = [film(tmp_path / f"part {n}.mp4", seed=n, frames=30) for n in (11, 12)]
    d = desk(clip, ai=True)
    s, b = d.s, d.s.batch_
    s.edit.document.rectangle(100, 180, 320, 220)
    s.edit.edited()
    s.cmd.run("batch")
    d.until(lambda: b.pattern is not None, 60, "the formats")
    b.choose("folder", str(tmp_path))
    b.add(list(map(str, files)))
    d.until(lambda: all(e.info for e in b.entries) and b.picture is not None, 60, "reading")
    b.preview()  # A look at the first one.
    d.until(lambda: b.shows == "cleaned", 90, "the sample")
    d.spin(0.2)
    assert b.submit()
    q = s.work.queue
    seen = set()

    def over():
        assert sum(t.state in ("running", "paused", "stopping") for t in q.tasks) <= 1
        seen.update(t.video for t in q.tasks if t.state == "running")
        return not q.running() and not q.waiting()

    d.until(over, 120, "the batch")
    done = [t for t in q.tasks if t.kind == "export"]
    assert [t.state for t in done] == ["done", "done"], [t.error for t in done]
    assert seen == {f.name for f in files}
    assert all(Path(t.reply["path"]).is_file() and t.reply["frames"] == 30 for t in done)
    first = next(t for t in done if t.video == files[0].name)
    assert first.reply["summary"]["frames_reused"] > 0  # From the sample.
