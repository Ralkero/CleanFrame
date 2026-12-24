import os
import time

import numpy as np
import pytest

from cleanframe.backends import create
from cleanframe.backends.base import Backend, Sizing
from cleanframe.backends.temporal import frame_groups
from cleanframe.errors import Cancelled, CleanFrameError, OutOfMemory
from cleanframe.evaluation import synth
from cleanframe.masks import MaskDocument, RefineSettings, blend_alpha, removal_mask
from cleanframe.media import FrameReader, probe
from cleanframe.pipeline.plan import MaskTimeline, build_plan, crop_rects, split_windows
from cleanframe.pipeline.reconstruct import detect_cuts, reconstruct
from cleanframe.pipeline.store import prune
from cleanframe.project import Project


def quiet(stage, fraction):
    pass


class Recorder(Backend):
    """Stands in for a video model: paints masked pixels grey and remembers what it was given."""

    id, name, temporal = "opencv", "Recorder", True

    def __init__(self, window=16, overlap=4, lead=5, fail_above=10**9):
        super().__init__()
        self.settings = Sizing(window, overlap, lead)
        self.fail_above = fail_above
        self.calls = []

    def sizing(self, height, width, budget):
        return self.settings

    def inpaint(self, frames, masks, tick):
        self.validate(frames, masks)
        if len(frames) > self.fail_above:
            raise OutOfMemory("full")
        self.calls.append((len(frames), masks.any(axis=(1, 2)).tolist()))
        tick(0.5)
        out = frames.copy()
        out[masks] = 128
        tick(1.0)
        return out


def test_strokes_undo_and_redo():
    doc = MaskDocument(200, 100, 10)
    doc.checkpoint()
    doc.stroke([(20, 50), (100, 50)], 10)
    painted = doc.layer.bitmap.copy()
    assert painted[50, 60] == 255 and painted[44:57, 60].astype(bool).sum() in (10, 11) and not painted[70, 60]
    doc.checkpoint()
    doc.stroke([(60, 50)], 10, erase=True)
    assert doc.layer.bitmap[50, 60] == 0
    doc.duplicate_layer()
    assert len(doc.layers) == 2
    assert doc.undo() and len(doc.layers) == 1
    assert doc.undo() and np.array_equal(doc.layer.bitmap, painted)
    assert doc.undo() and doc.layer.is_empty()
    assert not doc.undo()
    assert doc.redo() and np.array_equal(doc.layer.bitmap, painted)
    doc.polygon([(10, 10), (30, 10), (30, 30), (10, 30)])
    assert doc.layer.bitmap[20, 20] == 255


def test_blend_never_reaches_pixels_the_model_did_not_fill():
    painted = np.zeros((80, 80), bool)
    painted[30:50, 20:60] = True
    for settings in (RefineSettings(4, 3), RefineSettings(0, 0), RefineSettings(-3, 2), RefineSettings(2, 6)):
        alpha, hole = blend_alpha(painted, settings), removal_mask(painted, settings)
        assert not (alpha[~hole] > 0).any()
        assert alpha.max() == 1
        if settings.expand >= 0:
            assert (alpha[painted] == 1).all()


def test_crops_cover_the_mask_and_separate_distant_areas():
    mask = np.zeros((1080, 1920), bool)
    mask[980:1030, 500:1400] = True
    mask[20:60, 30:200] = True
    rects = crop_rects(mask)
    assert len(rects) == 2 and not rects[0].overlaps(rects[1])
    covered = np.zeros_like(mask)
    for r in rects:
        assert r.x % 8 == 0 and r.y % 8 == 0 and r.w >= 128 and r.h >= 128
        assert r.x + r.w <= 1920 and r.y + r.h <= 1080
        covered[r.slices] = True
    assert covered[mask].all() and sum(r.w * r.h for r in rects) < mask.size * 0.25


@pytest.mark.parametrize("total,length,overlap", [(5, 16, 4), (16, 16, 4), (17, 16, 4), (100, 16, 4), (81, 24, 8)])
def test_windows_cover_everything_with_overlap(total, length, overlap):
    windows = split_windows(10, 10 + total, length, overlap)
    assert windows[0].start == 10 and windows[-1].stop == 10 + total
    for a, b in zip(windows, windows[1:], strict=False):
        assert a.start < b.start and a.stop - b.start >= overlap
    assert all(w.stop - w.start <= length for w in windows)


def test_plan_stops_at_cuts_and_adds_clean_frames_around_the_text():
    doc = MaskDocument(320, 240, 100)
    doc.rectangle(50, 180, 250, 210)
    doc.set_range(20, 60)
    timeline = MaskTimeline(doc, RefineSettings(2, 1))
    (region,) = build_plan(timeline, 0, 100, [40], window=50, overlap=8, lead=10, limit=100)
    (a, b) = region.segments
    assert (a.start, a.stop, b.start, b.stop) == (20, 40, 40, 60)
    assert (a.windows[0].start, a.windows[-1].stop) == (10, 40)  # Clean lead-in, nothing past the cut.
    assert (b.windows[0].start, b.windows[-1].stop) == (40, 70)


@pytest.mark.parametrize("total", [1, 2, 7, 11, 12, 24, 60, 80])
def test_frame_groups_cover_all_frames_with_constant_size(total):
    groups = frame_groups(total)
    assert {i for _, near, _ in groups for i in near} == set(range(total))
    assert len({(len(n), len(f)) for _, n, f in groups}) == 1
    for centre, near, far in groups:
        assert centre in near and not set(near) & set(far) and len(set(far)) == len(far)
        assert near == list(range(near[0], near[-1] + 1))


def test_hard_cut_is_found_but_motion_and_fades_are_not(tmp_path):
    a = synth.moving_camera(30, 240, 426, speed=14, shake=3, seed=1)
    b = synth.moving_camera(30, 240, 426, speed=6, seed=9)
    fade = np.stack([np.rint(b[-1] * (1 - k / 20)).astype(np.uint8) for k in range(20)])
    path = synth.write_video(tmp_path / "cut.mp4", np.concatenate([a, b, fade]))
    info, index = probe(path)
    with FrameReader(info, index) as reader:
        assert detect_cuts(reader, 0, len(index), quiet) == [30]


def test_results_do_not_depend_on_being_interrupted(clip, make_project):
    project, info, index = make_project(clip, start=5, stop=45)
    calm = reconstruct(project, info, index, Recorder(), "cpu", 0, len(index), quiet)
    expected = {i: calm.read(0, i).copy() for i in range(5, 45)}
    import shutil

    shutil.rmtree(calm.folder)
    count = 0

    def interrupt(stage, fraction):
        nonlocal count
        count += stage == "Reconstructing"
        if count > 5:
            raise Cancelled

    first = Recorder()
    with pytest.raises(Cancelled):
        reconstruct(project, info, index, first, "cpu", 0, len(index), interrupt)
    second = Recorder()
    store = reconstruct(project, info, index, second, "cpu", 0, len(index), quiet)
    assert 0 < len(second.calls) < 5  # Finished windows were not run again.
    assert all(np.array_equal(store.read(0, i), expected[i]) for i in range(5, 45))
    third = Recorder()
    reconstruct(project, info, index, third, "cpu", 0, len(index), quiet)
    assert not third.calls


def test_running_out_of_memory_falls_back_to_shorter_runs(clip, make_project):
    project, info, index = make_project(clip)
    backend = Recorder(window=40, overlap=6, fail_above=26)
    store = reconstruct(project, info, index, backend, "cpu", 0, len(index), quiet)
    assert all(store.has(0, i) for i in range(len(index))) and max(n for n, _ in backend.calls) <= 26
    with pytest.raises(OutOfMemory):
        project.refine = RefineSettings(5, 2)  # A different job, so nothing is cached.
        reconstruct(project, info, index, Recorder(fail_above=0), "cpu", 0, len(index), quiet)


def test_nothing_marked_is_explained(clip, make_project):
    project, info, index = make_project(clip)
    project.document.clear()
    with pytest.raises(CleanFrameError, match="Nothing is marked"):
        reconstruct(project, info, index, create("opencv"), "cpu", 0, 10, quiet)


def test_two_areas_with_their_own_times(clip, make_project):
    project, info, index = make_project(clip, start=0, stop=20, rect=(20, 200, 60, 20))
    doc = project.document
    doc.add_layer()
    doc.rectangle(330, 10, 400, 30)
    doc.set_range(30, 50)
    store = reconstruct(project, info, index, create("opencv"), "cpu", 0, len(index), quiet)
    assert len(store.rects()) == 2
    have = [{i for i in range(50) if store.has(r, i)} for r in range(2)]
    assert sorted(map(sorted, have)) == [list(range(20)), list(range(30, 50))]


def test_project_round_trip(clip, make_project, tmp_path):
    project, info, index = make_project(clip, start=3, stop=30)
    project.document.duplicate_layer()
    project.save(tmp_path / "p.cleanframe")
    again = Project.load(tmp_path / "p.cleanframe")
    assert again.source == project.source and again.process == project.process and again.refine == project.refine
    for a, b in zip(project.document.layers, again.document.layers, strict=True):
        assert (a.name, a.start, a.stop, a.id) == (b.name, b.start, b.stop, b.id)
        assert np.array_equal(a.bitmap, b.bitmap)
    (tmp_path / "bad.cleanframe").write_bytes(b"zip?")
    with pytest.raises(CleanFrameError, match="not a readable"):
        Project.load(tmp_path / "bad.cleanframe")


def test_old_results_are_cleaned_up_and_other_folders_left_alone(tmp_path):
    def make(name, age_days, size):
        (tmp_path / name).mkdir()
        file = tmp_path / name / "x"
        file.write_bytes(bytes(size))
        os.utime(file, (time.time() - age_days * 86400,) * 2)

    make("a" * 20, 1, 600)
    make("b" * 20, 2, 600)  # Over the size limit once the newer one is counted.
    make("c" * 20, 30, 1)
    make("holiday photos", 400, 5000)
    prune(tmp_path, days=14, limit=1000)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a" * 20, "holiday photos"]
