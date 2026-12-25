"""The AI engines on a real GPU. Skipped where there is no GPU or the model is not installed."""

import numpy as np
import pytest

from cleanframe.evaluation import metrics, synth
from cleanframe.models import installed

pytestmark = pytest.mark.gpu
torch = pytest.importorskip("torch")
if not torch.cuda.is_available():
    pytest.skip("no usable GPU", allow_module_level=True)

from cleanframe.backends import create  # noqa: E402


@pytest.fixture(scope="module")
def scene():
    truth = synth.moving_camera(30, 192, 384)
    colour, alpha = synth.caption(192, 384)
    masks = np.repeat(synth.brush_over(alpha)[None], len(truth), 0)
    return truth, synth.overlay(truth, colour, alpha), masks


@pytest.fixture(scope="module")
def results(scene):
    truth, source, masks = scene
    out = {}
    for name in ("lama", "sttn", "propainter"):
        if not installed(name):
            continue
        engine = create(name)
        assert not engine.unavailable_reason("cuda")
        engine.load("cuda")
        engine.sizing(192, 384, 8 << 30)
        torch.cuda.reset_peak_memory_stats()
        out[name] = engine.inpaint(source.copy(), masks, lambda f: None)
        assert torch.cuda.max_memory_allocated() > 200e6, "the work did not happen on the GPU"
        engine.unload()
        assert torch.cuda.memory_allocated() < 50e6, "unloading should free the GPU"
    return out


@pytest.mark.parametrize("name", ["lama", "sttn", "propainter"])
def test_engine_removes_the_caption_and_nothing_else(name, scene, results):
    if name not in results:
        pytest.skip(f"{name} is not installed")
    truth, source, masks = scene
    assert metrics.outside_change(results[name], source, masks) == 0
    assert metrics.psnr(results[name], truth, masks) > metrics.psnr(source, truth, masks) + 5


def test_temporal_engine_is_steadier_than_single_frames(scene, results):
    if not {"lama", "propainter"} <= results.keys():
        pytest.skip("needs both models")
    truth, _, masks = scene
    assert metrics.flicker(results["propainter"], truth, masks) < 0.8 * metrics.flicker(results["lama"], truth, masks)
    assert metrics.warp_error(results["propainter"], truth, masks) < 0.8 * metrics.warp_error(
        results["lama"], truth, masks)


def test_the_window_hears_about_the_card_at_once_and_a_preview_uses_it(monkeypatch, tmp_path, clip):
    """The new window with the real worker and the card, from start to picture."""
    import sys
    from pathlib import Path

    from cleanframe import paths

    installed = paths.components_dir()
    monkeypatch.setenv("CLEANFRAME_HOME", str(tmp_path / "home"))
    paths.set_components_dir(installed)
    sys.path.insert(0, str(Path(__file__).parents[1] / "tools"))
    from quick_driver import Driver

    d = Driver()
    try:
        d.until(lambda: d.s.engine.hardware, 40, "hardware")
        assert "cuda" in d.s.engine.hardware["devices"]
        d.open(clip)
        d.key("R")
        d.drag([d.at(100, 180), d.at(320, 220)])
        d.s.edit.setValue("backend", "lama")
        d.s.prefs.set("autoplay", False)
        d.click("preview.frame")
        d.until(lambda: d.s.work.queue.tasks[0].state in ("done", "failed"), 90, "preview")
        [task] = d.s.work.queue.tasks
        assert task.state == "done" and task.reply["device"] == "cuda", (task.error, task.reply)
    finally:
        d.close()


def test_memory_limit_is_enforced_and_survivable(clip, make_project):
    if not installed("propainter"):
        pytest.skip("propainter is not installed")
    from cleanframe.hardware import memory_budget
    from cleanframe.pipeline.reconstruct import Engines, Job

    total = torch.cuda.get_device_properties(0).total_memory
    assert memory_budget("cuda") < total - (1 << 30), "room must be left for the desktop"
    project, info, index = make_project(clip, backend="propainter")
    project.process.vram_limit_gb, project.process.device = 2.0, "cuda"
    engines = Engines()
    torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats()
    try:
        job = Job(project, info, index, engines, lambda *a: None)
        job.run([(0, 50)])
        assert job.found.pieces[0].ready.all()
        assert torch.cuda.max_memory_reserved() <= 2 << 30
    finally:
        engines.unload()
        memory_budget("cuda")
