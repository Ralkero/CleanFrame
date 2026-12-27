"""The visual regression suite, as far as it runs everywhere: all sixteen scenes with the basic fill, small.

Two kinds of statement are made. Exact ones hold whatever an engine paints: every frame is there at its time,
nothing outside the effective mask differs by a single level, protected pixels are untouched. And the quality
inside the removed part is compared with a recorded measurement, ``baselines/visual-tests-opencv.json``; how far
it may move is stored in that file and explained in docs/VISUAL_REGRESSION.md.

A check that cannot fail proves nothing, so the second half damages results on purpose and expects to be told.
The AI engines at full size are run with ``tools/visual_regression.py``; here they get a short turn if they are
installed.
"""

from pathlib import Path

import cv2
import numpy as np
import pytest

from cleanframe.backends.opencv import OpenCVBackend
from cleanframe.evaluation import regression as R
from cleanframe.evaluation import synth
from cleanframe.evaluation.scenarios import SCENARIOS
from cleanframe.pipeline import composite
from cleanframe.pipeline.reconstruct import Engines

BASELINE = Path(__file__).parent / "baselines" / "visual-tests-opencv.json"
SIZE, (HEIGHT, WIDTH), FRAMES = "180p", R.SIZES["180p"], R.ROUTINE_FRAMES
EARLIER = R.load(BASELINE)
ALLOWED = R.allowed()


def scene(name: str):
    return SCENARIOS[name](FRAMES, HEIGHT, WIDTH)


def earlier(name: str) -> dict:
    return EARLIER[f"{name}/opencv/{HEIGHT}p"]


def test_the_suites_cover_what_was_asked_for():
    assert len(SCENARIOS) == 16
    assert set(R.AT_4K) <= set(SCENARIOS)
    for parts in R.SUITES.values():
        for size, _frames, scenes, engines in parts:
            assert size in R.SIZES and set(engines) <= set(R.ENGINES) and set(scenes or ()) <= set(SCENARIOS)
    extended = R.SUITES["extended"]
    assert {size for size, *_ in extended} == {"1080p", "2160p"}
    for size in ("1080p", "2160p"):  # Every engine at every size, though not every scene with every engine.
        assert {e for s, *_, engines in extended if s == size for e in engines} == set(R.ENGINES)
    assert {scene for size, _, scenes, _ in extended if size == "1080p" for scene in (scenes or SCENARIOS)} == \
        set(SCENARIOS)


def test_the_baseline_has_exactly_the_scenes_of_the_suite():
    assert sorted(EARLIER) == sorted(f"{name}/opencv/{HEIGHT}p" for name in SCENARIOS)
    assert all(R.invariants(case) == [] for case in EARLIER.values())


@pytest.mark.parametrize("name", list(SCENARIOS))
def test_scene(name, tmp_path):
    s = scene(name)
    assert s.id == name and s.truth.shape == s.source.shape == (FRAMES, HEIGHT, WIDTH, 3)
    assert s.covered.any(), "the overlay changed nothing, so there is nothing to remove"
    for layer in s.layers:  # What the person painted covers what was put there, while it is there.
        assert not (s.covered[layer.start : layer.stop].any(0) & ~np.any([x.paint for x in s.layers], 0)).any()
    numbers, pictures = R.run_case(s, "opencv", tmp_path)
    assert R.invariants(numbers) == []
    assert numbers["device"] == "cpu" and numbers["scale"] == 1.0 and numbers["stand_ins"] == 0
    assert numbers["pieces"] >= len(s.layers) and numbers["changed_percent"] > 0
    assert numbers["psnr"] > numbers["untouched_psnr"] or name == "translucent", \
        "removing made the picture less like the true one than leaving the overlay in"
    assert R.compare(numbers, earlier(name), ALLOWED) == []
    if name == "protected":
        assert numbers["protected_pixels"] > 100 and numbers["protected_luma"] == 0
    if s.cuts:
        assert numbers["cut_pixels_asked"] > 0
    made = R.sheet(tmp_path / "sheet.png", pictures, R.frames_to_show(s), s.title)
    assert cv2.imread(str(made)).shape[1] == 5 * 420


def test_the_same_scene_is_the_same_every_time():
    a, b = scene("hair_strands"), scene("hair_strands")
    assert np.array_equal(a.source, b.source) and np.array_equal(a.truth, b.truth)
    assert not np.array_equal(a.source, SCENARIOS["hair_strands"](FRAMES, HEIGHT, WIDTH, seed=1).source)


def test_overlapping_areas_really_overlap_once_widened(tmp_path):
    s = scene("overlapping")
    assert not (s.layers[0].paint & s.layers[1].paint).any()  # Painted apart …
    made = R.write(s, tmp_path)
    project = R.project_for(made, "opencv")
    from cleanframe.masks.refine import refined
    holes = [refined(x.bitmap > 127, project.refine).hole for x in project.document.layers]
    assert (holes[0] & holes[1]).sum() > 20  # … and sharing pixels after expansion and feathering.


# -- do the checks notice?
def _spoil(monkeypatch, where):
    """Let the blending also change one stored brightness sample, at ``where(yuv)``."""
    real = composite._put

    def put(codec, yuv, region, pixels):
        real(codec, yuv, region, pixels)
        y, x = where(yuv)
        yuv[0][y, x] = (int(yuv[0][y, x]) + 1) % 256

    monkeypatch.setattr(composite, "_put", put)


def test_one_level_of_change_outside_the_mask_is_noticed(tmp_path, monkeypatch):
    _spoil(monkeypatch, lambda _yuv: (3, 5))
    numbers, _ = R.run_case(scene("flat_colour"), "opencv", tmp_path)
    assert numbers["outside_luma"] == 1
    assert any("outside the mask" in line for line in R.invariants(numbers))


def test_one_level_of_change_to_a_protected_pixel_is_noticed(tmp_path, monkeypatch):
    s = scene("protected")
    y, x = (int(v[len(v) // 2]) for v in np.nonzero(s.layers[0].protect))
    _spoil(monkeypatch, lambda _yuv: (y, x))
    numbers, _ = R.run_case(s, "opencv", tmp_path)
    assert numbers["protected_luma"] == 1
    assert any("protected" in line for line in R.invariants(numbers))


def test_a_missing_frame_and_a_moved_frame_are_noticed(tmp_path):
    s = scene("flat_colour")
    made = R.write(s, tmp_path)
    numbers, _ = R.run_case(s, "opencv", tmp_path, made=made, keep_export=True)
    pieces_of = {}

    def pieces():
        if not pieces_of:
            from cleanframe.pipeline.reconstruct import Job
            job = Job(R.project_for(made, "opencv"), made.info, made.index, Engines(), R.quiet)
            job.run([(0, FRAMES)])
            pieces_of["p"] = job.found.pieces
        return pieces_of["p"]

    short = synth.write_video(tmp_path / "short.mp4", s.source[:-1], fps=R.FPS, options=R.LOSSLESS)
    found = R.invariants(R.measure(made, short, pieces())[0] | {"size": numbers["size"]})
    assert any(line.startswith("frames:") for line in found)
    late = synth.write_video(tmp_path / "late.mp4", s.source, fps=R.FPS, options=R.LOSSLESS,
                             pts=[*range(FRAMES - 1), FRAMES])
    found = R.invariants(R.measure(made, late, pieces())[0] | {"size": numbers["size"]})
    assert any(line.startswith("timing:") for line in found)


class Unchanged(OpenCVBackend):
    """An engine that hands the picture back as it got it."""

    def inpaint(self, frames, masks, tick):
        return frames.copy()


class HalfSize(OpenCVBackend):
    """An engine that quietly works at half the size and scales its answer up."""

    def inpaint(self, frames, masks, tick):
        h, w = frames.shape[1:3]
        small = np.stack([cv2.resize(f, (w // 2, h // 2), interpolation=cv2.INTER_AREA) for f in frames])
        holes = np.stack([cv2.resize(m.astype(np.uint8), (w // 2, h // 2)) > 0 for m in masks])
        out = super().inpaint(small, holes, tick)
        big = np.stack([cv2.resize(f, (w, h), interpolation=cv2.INTER_LINEAR) for f in out])
        return np.where(masks[..., None], big, frames)


@pytest.mark.parametrize("name", list(SCENARIOS))
def test_an_engine_that_does_nothing_is_noticed_in_every_scene(name, tmp_path):
    numbers, _ = R.run_case(scene(name), "opencv", tmp_path, engines=Engines(lambda _id: Unchanged()))
    assert R.invariants(numbers) == []  # It breaks no exact rule …
    worse = R.compare(numbers, earlier(name), ALLOWED)
    assert worse, "… and yet nothing was reported"
    assert any(line.startswith(("psnr", "error")) for line in worse)


# Measured, not assumed: with the basic fill, half the size is reported in fifteen scenes. In the fabric scene it is
# not, because that fill smears a fine weave just as much at full size. It is left out here and named as a blind
# spot in docs/VISUAL_REGRESSION.md, "What the suite cannot see".
NOT_SEEN = ("moving_fabric",)


@pytest.mark.parametrize("name", [x for x in SCENARIOS if x not in NOT_SEEN])
def test_working_at_half_size_is_noticed(name, tmp_path):
    numbers, _ = R.run_case(scene(name), "opencv", tmp_path, engines=Engines(lambda _id: HalfSize()))
    assert R.compare(numbers, earlier(name), ALLOWED) != []


def test_pixels_from_the_other_shot_are_counted_at_a_cut():
    rng = np.random.default_rng(0)
    a, b = (np.full((4, 20, 30, 3), v, np.uint8) for v in (40, 200))
    truth = np.concatenate([a, b])
    mask = np.zeros((8, 20, 30), bool)
    mask[:, 5:15, 5:25] = True
    clean = R._at_cuts([4], truth, truth.copy(), mask, [0.0] * 8)
    assert clean["cut_leak_percent"] == 0 and clean["cut_pixels_asked"] == 4 * 200
    leaked = truth.copy()
    leaked[4][mask[4]] = 40  # The first frame of the second shot shows the first shot where it was repaired.
    per_frame = [float(np.abs(leaked[i].astype(int) - truth[i]).mean(-1)[mask[i]].mean()) for i in range(8)]
    found = R._at_cuts([4], truth, leaked, mask, per_frame)
    assert found["cut_leak_percent"] == 25.0  # One of the four frames asked.
    assert found["cut_error"] > found["shot_error"] == 0
    noisy = np.clip(truth.astype(int) + rng.integers(-10, 11, truth.shape), 0, 255).astype(np.uint8)
    assert R._at_cuts([4], truth, noisy, mask, [5.0] * 8)["cut_leak_percent"] == 0  # Being wrong is not leaking.


def test_comparing_says_what_is_missing_instead_of_passing_it():
    then = {"psnr": 20.0, "ssim": 0.8, "error": 10.0, "edge_error": 5.0, "flicker": 2.0}
    assert R.compare(dict(then), then, ALLOWED) == []
    assert R.compare(then | {"psnr": 19.95}, then, ALLOWED) == []  # Within what is allowed.
    assert R.compare(then | {"psnr": 25.0, "error": 2.0}, then, ALLOWED) == []  # Better is never reported.
    assert R.compare(then | {"psnr": 19.8}, then, ALLOWED) == ["psnr: 19.8 now, 20.0 before (allowed: 0.1)"]
    assert R.compare(then | {"flicker": None}, then, ALLOWED) == ["flicker: missing now"]
    assert R.compare(then | {"cut_leak_percent": 1.0}, then, ALLOWED) == \
        ["cut_leak_percent: not in the earlier measurement"]
    assert R.allowed({"psnr": 0.2})["psnr"] == (0.6, True) and R.allowed({"psnr": 0.01})["psnr"] == (0.1, True)


@pytest.mark.gpu
@pytest.mark.parametrize("engine", ["lama", "sttn", "propainter"])
def test_the_ai_engines_keep_the_exact_rules(engine, tmp_path):
    torch = pytest.importorskip("torch")
    from cleanframe.models import installed
    if not torch.cuda.is_available():
        pytest.skip("no usable GPU")
    if not installed(engine):
        pytest.skip(f"{engine} is not installed")
    engines = Engines()
    try:
        for name in ("hard_cut", "protected", "overlapping", "several_areas"):
            numbers, _ = R.run_case(scene(name), engine, tmp_path / name, engines=engines)
            assert R.invariants(numbers) == [], name
            assert numbers["device"] == "cuda" and numbers["scale"] == 1.0, name
            assert numbers["psnr"] > numbers["untouched_psnr"], name
    finally:
        engines.unload()
