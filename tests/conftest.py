import gc
import os
import sys
from pathlib import Path

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.name == "nt":
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

sys.path.insert(0, str(Path(__file__).parents[1] / "tools"))
import isolated

SESSION = isolated.enter(models=True)  # Before anything of CleanFrame is imported. See tools/isolated.py.
REPORT = SESSION / "attempts.txt"
os.environ["CLEANFRAME_KEEP_OUT_REPORT"] = str(REPORT)

from cleanframe.evaluation import synth  # noqa: E402
from cleanframe.masks import MaskDocument, RefineSettings  # noqa: E402
from cleanframe.media import probe  # noqa: E402
from cleanframe.pipeline.reconstruct import Engines, Job  # noqa: E402
from cleanframe.project import ExportSettings, ProcessSettings, Project  # noqa: E402

gc.disable()  # Python would delete objects of Qt in other threads. In the app, desk/tidy.py takes care of that.


@pytest.fixture(autouse=True)
def tidy():
    yield
    gc.collect()


@pytest.fixture(autouse=True)
def private_folders(request, tmp_path, monkeypatch):
    """Every test has data folders of its own, and none may touch the real ones, in any thread or process."""
    for name in ("CACHE", "RESULTS", "TEMP"):
        monkeypatch.setenv(f"CLEANFRAME_{name}", str(tmp_path / name.lower()))
    if not request.node.get_closest_marker("gpu"):  # Those use the installed models, through the session's folder.
        monkeypatch.setenv("CLEANFRAME_HOME", str(tmp_path / "home"))
    yield
    if REPORT.exists():
        found = REPORT.read_text("utf-8")
        REPORT.unlink()
        pytest.fail(f"Real data was about to be changed:\n{found}")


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


# -- the new window
@pytest.fixture
def home(tmp_path):
    return tmp_path / "home"


@pytest.fixture
def answers(monkeypatch):
    """Dialogs that would wait for a person. What was asked, and what to say to it."""
    from cleanframe.quick import dialogs

    said = {"ask": True, "save_first": "drop", "pick": "", "project_name": "", "seen": []}

    def reply(name):
        def answer(_self, *args, **_more):
            said["seen"].append((name, *(str(a) for a in args[:2])))
            return said[name]
        return answer

    for name in ("ask", "save_first", "pick", "project_name"):
        monkeypatch.setattr(dialogs.Dialogs, name, reply(name))
    monkeypatch.setattr(dialogs.Dialogs, "tell", lambda _s, *a, **k: said["seen"].append(("tell", *a[:2])))
    return said


@pytest.fixture
def desk(home, answers):
    """``desk(file, ai=False)``: a window with that file. All of them are closed at the end, without complaints."""
    from quick_driver import Driver

    made = []

    def start(file=None, ai=False, size=(1440, 900)):
        d = Driver(size, ai)
        made.append(d)
        if file:
            d.open(file)
            d.s.edit.setValue("backend", "opencv")
            d.s.view.setProperty("compare", "cleaned")
        return d

    yield start
    for d in made:
        warnings = d.shell.warnings
        if not d.s._closed:
            d.close()
        assert not warnings, "\n".join(warnings)
