import os
from pathlib import Path

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.name == "nt":
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

from cleanframe.evaluation import synth
from cleanframe.masks import MaskDocument, RefineSettings
from cleanframe.media import probe
from cleanframe.pipeline.reconstruct import Engines, Job
from cleanframe.project import ExportSettings, ProcessSettings, Project


@pytest.fixture(autouse=True)
def private_folders(tmp_path, monkeypatch):
    """No test may touch the real results."""
    for name in ("CACHE", "RESULTS", "TEMP"):
        monkeypatch.setenv(f"CLEANFRAME_{name}", str(tmp_path / name.lower()))


@pytest.fixture(scope="session")
def clip(tmp_path_factory) -> Path:
    frames = synth.moving_camera(50, 240, 426)
    colour, alpha = synth.caption(240, 426)
    return synth.write_video(tmp_path_factory.mktemp("clip") / "captioned.mp4", synth.overlay(frames, colour, alpha))


@pytest.fixture
def make_project():
    def make(path, *, start=0, stop=None, backend="opencv", rect=(100, 180, 220, 40), **export):
        info, index = probe(path)
        doc = MaskDocument(info.width, info.height, len(index))
        x, y, w, h = rect
        doc.rectangle(x, y, x + w, y + h)
        doc.set_range(start, len(index) if stop is None else stop)
        project = Project(info.identity(), (info.width, info.height), doc, RefineSettings(2, 2),
                          ProcessSettings(backend=backend, device="cpu"), ExportSettings(**export))
        return project, info, index

    return make


@pytest.fixture
def small_frames():
    return synth.moving_camera(24, 120, 160, seed=3)


@pytest.fixture
def rng():
    return np.random.default_rng(0)


@pytest.fixture
def run():
    """``run(project, info, index, engine, a, b)``: reconstruct with one engine standing in for all."""
    def go(project, info, index, engine, *ranges, report=lambda *a: None, **options):
        engines = engine if isinstance(engine, Engines) else Engines(lambda _id: engine)
        job = Job(project, info, index, engines, report)
        job.run(list(ranges) or [(0, len(index))], **options)
        return job

    return go
