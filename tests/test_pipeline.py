import numpy as np
import pytest

from cleanframe.backends import create
from cleanframe.backends.base import Backend, Sizing
from cleanframe.backends.temporal import frame_groups
from cleanframe.errors import Cancelled, CleanFrameError, OutOfMemory
from cleanframe.evaluation import synth
from cleanframe.masks import MaskDocument, RefineSettings, blend_alpha, removal_mask
from cleanframe.media import FrameReader, probe
from cleanframe.pipeline.plan import crop_rects, reach, weight, windows_for
from cleanframe.pipeline.reconstruct import scene_scores
from cleanframe.pipeline.scenes import Scenes
from cleanframe.project import Project


class Recorder(Backend):
    """Stands in for a video model: paints masked pixels grey and remembers what it was given."""

    id, name, temporal = "propainter", "Recorder", True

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


@pytest.mark.parametrize("total,length,overlap,cuts", [
    (5, 16, 4, []), (16, 16, 4, []), (17, 16, 4, []), (300, 16, 4, []), (300, 24, 8, [100, 103, 260]),
    (300, 31, 10, [1, 299]), (300, 80, 10, [47, 140, 141]), (64, 8, 0, []), (300, 32, 10, list(range(20, 300, 20)))])
def test_windows_are_the_same_whatever_is_asked_for(total, length, overlap, cuts):
    whole = windows_for(0, total, length, overlap, cuts, total)
    covered = {i for w in whole for i in range(w.start, w.stop)}
    assert covered == set(range(total))
    for w in whole:
        assert 0 < w.stop - w.start <= length
        assert not any(w.start < c < w.stop for c in cuts)  # Never across a cut.
    edges = [0, *cuts, total]
    for a, b in zip(whole, whole[1:], strict=False):
        assert a.start < b.start and a.stop < b.stop
        if a.stop < b.start or (a.stop - b.start < overlap and a.stop not in edges):
            raise AssertionError((a, b))
    for first in range(0, total, 7):
        for last in (first + 1, min(total, first + 40)):
            near = [c for c in cuts if first - reach(length) <= c <= last + reach(length)]
            part = windows_for(first, last, length, overlap, near, total)
            assert part == [w for w in whole if w.stop > first and w.start < last]


def test_windows_fade_into_each_other_evenly():
    a, b = windows_for(0, 50, 30, 10, [], 1000)[:2]
    shares = [weight(b, 10, i) / (weight(a, 10, i) + weight(b, 10, i)) for i in range(b.start, a.stop)]
    assert np.allclose(np.diff(shares), 1 / 11) and np.isclose(shares[0], 1 / 11)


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
        scenes = Scenes(tmp_path, len(index))
        scenes.record(20, scene_scores(reader, 20, 50, lambda f: None))
        assert scenes.cuts() == [30] and scenes.unknown(23, 47) == [] and scenes.unknown(0, 10) == [(1, 13)]
        again = Scenes(tmp_path, len(index))  # Remembered.
        assert again.unknown(0, 80) == [(1, 20), (50, 80)]
        for a, b in again.unknown(0, 80):
            again.record(a, scene_scores(reader, a, b, lambda f: None))
        assert again.cuts() == [30]


def test_results_do_not_depend_on_being_interrupted(clip, make_project, run, monkeypatch, tmp_path):
    project, info, index = make_project(clip, start=5, stop=45, backend="propainter")
    calm = run(project, info, index, Recorder()).found.pieces[0]
    expected = {i: calm.pixels(i).copy() for i in range(5, 45)}
    monkeypatch.setenv("CLEANFRAME_RESULTS", str(tmp_path / "second"))
    count = 0

    def interrupt(stage, fraction):
        nonlocal count
        count += stage.startswith("Rendering")
        if count > 5:
            raise Cancelled

    first, second, third = Recorder(), Recorder(), Recorder()
    with pytest.raises(Cancelled):
        run(project, info, index, first, report=interrupt)
    piece = run(project, info, index, second).found.pieces[0]
    assert 0 < len(second.calls) < 5  # Finished runs were not made again.
    assert all(np.array_equal(piece.pixels(i), expected[i]) for i in range(5, 45))
    run(project, info, index, third)
    assert not third.calls


def test_running_out_of_memory_settles_on_a_length_that_fits(clip, make_project, run):
    project, info, index = make_project(clip, backend="propainter")
    backend = Recorder(window=40, overlap=6, fail_above=26)
    job = run(project, info, index, backend)
    piece = job.found.pieces[0]
    assert piece.ready.all() and piece.sizing["window"] <= 26 and max(n for n, _ in backend.calls) <= 26
    assert job.summary.failed_calls < 4 and job.summary.calls == len(backend.calls) + job.summary.failed_calls
    project.refine = RefineSettings(5, 2)  # A different job, so nothing is reused.
    with pytest.raises(OutOfMemory):
        run(project, info, index, Recorder(fail_above=0))


def test_a_length_that_only_just_fits_is_given_up_early(clip, make_project, run):
    project, info, index = make_project(clip, backend="propainter")

    class Tight(Recorder):
        """The first run fits, the second does not."""

        attempts = 0

        def inpaint(self, frames, masks, tick):
            self.attempts += 1
            if self.attempts == 2:
                raise OutOfMemory("full")
            return super().inpaint(frames, masks, tick)

    backend = Tight(window=32, overlap=4)
    job = run(project, info, index, backend)
    piece = job.found.pieces[0]
    assert piece.ready.all() and piece.sizing["window"] == 25 and piece.sizing["scale"] == 1
    assert job.summary.failed_calls == 1 and [n for n, _ in backend.calls] == [
        32, *(w.stop - w.start for w in piece.runs)]
    stored = [e.window for e in piece.store.entries()[0]]
    assert len(stored) == len(job.summary.log) == len(piece.runs), "nothing of the first try is left"
    assert job.summary.runs_rendered == len(piece.runs)


def test_running_out_of_memory_later_splits_runs_without_repeating_the_failure(clip, make_project, run):
    project, info, index = make_project(clip, backend="propainter")
    run(project, info, index, Recorder(window=24, overlap=4), (0, 1))
    backend = Recorder(window=24, overlap=4, fail_above=20)  # Less memory than when the length was chosen.
    job = run(project, info, index, backend)
    assert job.found.pieces[0].ready.all() and job.summary.failed_calls == 1
    assert job.found.pieces[0].sizing["window"] == 24, "finished runs must stay valid"


def test_nothing_marked_is_explained(clip, make_project, run):
    project, info, index = make_project(clip)
    project.document.clear()
    with pytest.raises(CleanFrameError, match="Nothing is marked"):
        run(project, info, index, create("opencv"), (0, 10))


def test_an_area_that_shrinks_to_nothing_is_an_error_not_an_unrepaired_export(clip, make_project, run):
    project, info, index = make_project(clip, rect=(20, 200, 60, 6))
    project.refine = RefineSettings(-5, 0)
    with pytest.raises(CleanFrameError, match="so thin"):
        run(project, info, index, create("opencv"), (0, 10))


def test_two_areas_with_their_own_times(clip, make_project, run):
    project, info, index = make_project(clip, start=0, stop=20, rect=(20, 200, 60, 20))
    doc = project.document
    doc.add_layer()
    doc.rectangle(330, 10, 400, 30)
    doc.set_range(30, 50)
    pieces = run(project, info, index, create("opencv")).found.pieces
    assert [np.flatnonzero(p.ready).tolist() for p in pieces] == [list(range(20)), list(range(30, 50))]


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
