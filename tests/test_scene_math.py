"""CF-01: how different two pictures are is right for every colour, and what that means for caches and results."""

from fractions import Fraction

import cv2
import numpy as np
import pytest

from cleanframe.evaluation import synth
from cleanframe.media import FrameReader, probe
from cleanframe.pipeline import scenes as S
from cleanframe.pipeline.reconstruct import scene_scores
from cleanframe.pipeline.scenes import Scenes, difference, find_cuts

from .test_pipeline import Recorder


def flat(h, s, v, kind=np.int16):
    out = np.zeros((36, 64, 3), kind)
    out[...] = (h, s, v)
    return out


def exact(a, b) -> Fraction:
    """The definition, pixel by pixel, in whole numbers and fractions of any size. Shares no code with numpy."""
    hue = sat = val = Fraction(0)
    pixels = [(tuple(map(int, p)), tuple(map(int, q))) for p, q in zip(a.reshape(-1, 3), b.reshape(-1, 3), strict=True)]
    for (h1, s1, v1), (h2, s2, v2) in pixels:
        d = abs(h1 - h2)
        hue += Fraction(min(d, 180 - d) * 2 * min(s1, s2), 255)
        sat += abs(s1 - s2)
        val += abs(v1 - v2)
    return (hue + sat + val) / (3 * len(pixels))


def test_the_example_of_the_audit_is_60():
    assert difference(flat(0, 255, 255), flat(90, 255, 255)) == pytest.approx(60.0, abs=1e-9)
    assert difference(flat(90, 255, 255), flat(0, 255, 255)) == pytest.approx(60.0, abs=1e-9)


def test_the_same_picture_differs_by_nothing(rng):
    picture = rng.integers(0, (180, 256, 256), (36, 64, 3)).astype(np.int16)
    assert difference(picture, picture) == 0.0
    assert difference(flat(179, 255, 255), flat(179, 255, 255)) == 0.0


@pytest.mark.parametrize(("a", "b", "wanted"), [
    ((0, 0, 0), (0, 0, 255), 85.0),  # Black to white: only brightness.
    ((0, 0, 100), (90, 0, 100), 0.0),  # Grey has no hue, whatever number stands there.
    ((0, 0, 100), (90, 255, 100), 85.0),  # Grey to a colour: only saturation counts.
    ((30, 40, 10), (30, 40, 200), 190 / 3),
])
def test_grey(a, b, wanted):
    assert difference(flat(*a), flat(*b)) == pytest.approx(wanted, abs=1e-9)
    assert difference(flat(*b), flat(*a)) == pytest.approx(wanted, abs=1e-9)


@pytest.mark.parametrize(("h1", "h2", "apart"), [(2, 178, 4), (0, 179, 1), (179, 0, 1), (0, 90, 90), (45, 135, 90),
                                                 (10, 100, 90), (170, 80, 90), (0, 91, 89)])
def test_hue_goes_around(h1, h2, apart):
    """OpenCV's hue is 0 to 179 and a circle: 178 is as close to 2 as 6 is."""
    assert difference(flat(h1, 255, 200), flat(h2, 255, 200)) == pytest.approx(apart * 2 / 3, abs=1e-9)


def test_full_saturation_never_overflows():
    for apart in range(91):
        for saturation in (128, 181, 182, 200, 254, 255):  # 90 * 2 * 182 = 32,760 is the last that fits in 16 bits.
            got = difference(flat(0, saturation, 255), flat(apart, saturation, 255))
            assert got == pytest.approx(apart * 2 * saturation / 255 / 3, abs=1e-9), (apart, saturation)


@pytest.mark.parametrize("kind", [np.int16, np.uint8, np.int32, np.float32])
def test_random_pictures_against_exact_arithmetic(kind):
    rng = np.random.default_rng(14)
    for n in range(60):
        size = (36, 64, 3) if n < 6 else (5, 7, 3)
        high = (180, 256, 256) if n % 3 else (180, 256, 2)  # Also dark ones.
        a, b = (rng.integers(0, high, size).astype(kind) for _ in "ab")
        if n % 5 == 0:
            a[..., 1] = b[..., 1] = 255
        got, wanted = difference(a, b), exact(a, b)
        assert abs(got - float(wanted)) < 1e-9, (n, got, float(wanted))
        assert np.isfinite(got) and 0 <= got <= 255


def test_the_largest_possible_difference_is_in_range():
    pairs = [((0, 255, 255), (90, 255, 0)), ((0, 0, 0), (90, 255, 255)), ((0, 255, 0), (90, 255, 255)),
             ((179, 255, 255), (89, 0, 0))]
    for a, b in pairs:
        got = difference(flat(*a), flat(*b))
        assert np.isfinite(got) and 0 <= got <= 255 and got == pytest.approx(float(exact(flat(*a), flat(*b))))
    assert max(difference(flat(*a), flat(*b)) for a, b in pairs) == pytest.approx(170.0)  # (0 + 255 + 255) / 3.


def coloured(hue: int, n: int, seed: int) -> np.ndarray:
    """A shot in one strong colour, with a little movement in it."""
    rng = np.random.default_rng(seed)
    hsv = np.zeros((n, 144, 256, 3), np.uint8)
    hsv[..., 0], hsv[..., 1], hsv[..., 2] = hue, 255, 230
    for k in range(n):
        x = 20 + 3 * k
        hsv[k, 40:90, x : x + 40, 2] = 255 - rng.integers(0, 8)
    return np.stack([cv2.cvtColor(f, cv2.COLOR_HSV2RGB) for f in hsv])


@pytest.fixture(scope="module")
def strong(tmp_path_factory):
    """Red, then cyan from frame 24, then yellow from 48, each fully saturated and equally bright."""
    frames = np.concatenate([coloured(0, 24, 1), coloured(90, 24, 2), coloured(30, 24, 3)])
    return synth.write_video(tmp_path_factory.mktemp("strong") / "strong.mp4", frames, fps=24,
                             options={"crf": "10", "g": "24"})


def scores_of(path, a=0, b=None):
    info, index = probe(path)
    with FrameReader(info, index) as reader:
        return scene_scores(reader, a, b or len(index), lambda f: None), info, index


def test_a_cut_between_strong_colours_is_found(strong):
    scores, _, _ = scores_of(strong)
    assert S.valid(scores)
    assert scores[24] > 40 and scores[48] > 20, scores[[24, 48]]  # About 60, and about 40 for a third of the circle.
    assert find_cuts(scores) == [24, 48]


def test_a_fade_and_steady_motion_between_strong_colours_are_no_cut(tmp_path):
    a, b = coloured(0, 1, 1)[0].astype(np.float32), coloured(90, 1, 2)[0].astype(np.float32)
    fade = np.stack([np.rint(a * (1 - k / 23) + b * (k / 23)).astype(np.uint8) for k in range(24)])
    moving = synth.moving_camera(30, 144, 256, speed=14, shake=3, seed=5)
    hsv = np.stack([cv2.cvtColor(f, cv2.COLOR_RGB2HSV) for f in moving])
    hsv[..., 1] = 255  # The same motion, in the strongest colours there are.
    moving = np.stack([cv2.cvtColor(f, cv2.COLOR_HSV2RGB) for f in hsv])
    path = synth.write_video(tmp_path / "soft.mp4", np.concatenate([coloured(0, 12, 1), fade, coloured(90, 12, 2),
                                                                    moving]), fps=24)
    scores, _, _ = scores_of(path)
    assert S.valid(scores)
    assert find_cuts(scores) == [48], "only the hard cut to the moving shot"


def test_frames_that_do_not_differ_still_count_as_examined(tmp_path):
    scenes = Scenes(tmp_path, 40)
    scenes.record(5, np.zeros(20, np.float32))
    assert scenes.unknown(8, 20) == [] and scenes.unknown(0, 40) == [(1, 5), (25, 40)]
    scenes.record(5, np.zeros(20, np.float32))  # Again.
    again = Scenes(tmp_path, 40)
    assert again.unknown(8, 20) == [] and again.unknown(0, 40) == [(1, 5), (25, 40)] and again.cuts() == []


@pytest.mark.parametrize("bad", [-25.667973, float("nan"), float("inf"), -0.001, 255.5])
def test_a_number_that_cannot_be_right_is_refused_and_not_hidden(tmp_path, bad):
    scenes = Scenes(tmp_path, 40)
    scores = np.full(10, 3.0, np.float32)
    scores[4] = bad
    with pytest.raises(ValueError, match="negative, not a number, or above 255"):
        scenes.record(5, scores)
    assert not (tmp_path / S.FILE).exists() and scenes.unknown(5, 15) == [(2, 18)], "nothing of it was kept"


def test_what_an_older_version_examined_is_not_trusted_and_not_deleted(tmp_path, strong):
    """Its numbers were too low for strong colours. This is what 0.4.0-preview.2 would have written for this video."""
    def old_difference(a, b):
        hue = np.abs(a[..., 0] - b[..., 0])
        hue = np.minimum(hue, 180 - hue) * 2 * np.minimum(a[..., 1], b[..., 1]) / 255
        return float((hue.mean() + np.abs(a[..., 1] - b[..., 1]).mean() + np.abs(a[..., 2] - b[..., 2]).mean()) / 3)

    info, index = probe(strong)
    with FrameReader(info, index) as reader:
        small = [f.reformat(width=64, height=36, format="rgb24", interpolation="AREA").to_ndarray()
                 for _, f in reader.frames(0, len(index))]
    thumbs = [cv2.cvtColor(s, cv2.COLOR_RGB2HSV).astype(np.int16) for s in small]
    old = np.array([0.0, *(old_difference(a, b) for a, b in zip(thumbs, thumbs[1:], strict=False))], np.float32)
    assert old[24] < 0, "the old arithmetic: a cut that looks like less than nothing"
    assert find_cuts(old) == [48] or 24 not in find_cuts(old)
    np.save(tmp_path / "scenes.npy", old)
    before = (tmp_path / "scenes.npy").read_bytes()

    scenes = Scenes(tmp_path, len(index))
    assert scenes.unknown(0, len(index)) == [(1, len(index))], "everything is examined again"
    scores, _, _ = scores_of(strong)
    scenes.record(0, scores)
    assert Scenes(tmp_path, len(index)).cuts() == [24, 48]
    assert (tmp_path / "scenes.npy").read_bytes() == before, "the old file is left alone"


@pytest.mark.parametrize("damage", ["negative", "nan", "huge", "shape", "kind", "text"])
def test_a_damaged_file_means_examining_again(tmp_path, damage):
    good = np.full(30, S.UNKNOWN, np.float32)
    good[:12] = 2.0
    bad = {"negative": np.where(np.arange(30) == 3, -7.5, good), "nan": np.where(np.arange(30) == 3, np.nan, good),
           "huge": np.where(np.arange(30) == 3, 1e9, good), "shape": good[:20], "kind": good.astype(np.float64),
           "text": None}[damage]
    if bad is None:
        (tmp_path / S.FILE).write_bytes(b"not numbers")
    else:
        np.save(tmp_path / S.FILE, bad.astype(np.float32) if damage != "kind" else bad)
    scenes = Scenes(tmp_path, 30)
    assert scenes.unknown(0, 30) == [(1, 30)]
    scenes.record(1, np.full(29, 1.0, np.float32))
    assert Scenes(tmp_path, 30).unknown(0, 30) == []
    np.save(tmp_path / S.FILE, good)  # And one that is fine is used.
    assert Scenes(tmp_path, 30).unknown(0, 30) == [(12, 30)]


def test_reconstruction_stops_at_a_cut_between_strong_colours(strong, make_project, run):
    project, info, index = make_project(strong, backend="propainter", rect=(60, 50, 100, 40))
    engine = Recorder(window=16, overlap=4)
    job = run(project, info, index, engine)
    runs = sorted((a, b) for _, a, b in job.summary.log)
    assert job.found.cuts == [24, 48]
    assert all(not a < cut < b for a, b in runs for cut in (24, 48)), runs
    assert {a for a, _ in runs} >= {0, 24, 48} and {b for _, b in runs} >= {24, 48, 72}


def test_results_made_across_a_cut_that_was_missed_are_kept_but_not_used(strong, make_project, run, monkeypatch):
    """What 0.4.0-preview.2 made of this video: it did not see the cut at 24, so one run reached across it."""
    project, info, index = make_project(strong, backend="propainter", rect=(60, 50, 100, 40))
    with monkeypatch.context() as blind:
        blind.setattr(Scenes, "cuts", lambda self: [48])
        old = run(project, info, index, Recorder(window=16, overlap=4))
    across = [(a, b) for _, a, b in old.summary.log if a < 24 < b]
    assert across, "the old grid has a run over the cut"
    folder = old.found.pieces[0].store.folder
    files = {p.name: p.read_bytes() for p in folder.glob("*.run")}

    engine = Recorder(window=16, overlap=4)
    new = run(project, info, index, engine)
    made = sorted((a, b) for _, a, b in new.summary.log)
    assert new.found.cuts == [24, 48] and made and all(not a < 24 < b for a, b in made)
    assert all(b <= 48 for _, b in made), "what lies behind the second cut was right before, and is used again"
    assert new.summary.runs_reused > 0
    assert all((folder / name).read_bytes() == data for name, data in files.items()), "no old file was deleted"
    piece = new.found.pieces[0]
    assert piece.ready.all() and all(not w.start < 24 < w.stop for w in piece.runs)
