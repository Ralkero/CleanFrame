"""CF-03: when an engine needs a frame that cannot be read, what it is given instead is written down, kept within
limits, and can be refused."""

import numpy as np
import pytest

from cleanframe.evaluation import synth
from cleanframe.media import FrameReader, YuvCodec, probe
from cleanframe.media.color import planes, to_planar
from cleanframe.pipeline import integrity
from cleanframe.pipeline import reconstruct as R
from cleanframe.pipeline.integrity import InputError
from cleanframe.pipeline.plan import Window
from cleanframe.pipeline.reconstruct import Engines, Job
from cleanframe.pipeline.resolve import Resolution
from cleanframe.pipeline.shape import ShapeCache
from cleanframe.pipeline.store import Library, named

from .test_pipeline import Recorder

N, CUT, RECT = 72, 36, (60, 50, 100, 40)
TABLE = np.zeros(N)


class Seeing(Recorder):
    """Also remembers which frames it was given: the video says in its green which frame each one is."""

    def __init__(self, temporal=True, **more):
        super().__init__(**more)
        self.temporal, self.given = temporal, []
        self.id = "propainter" if temporal else "lama"

    def inpaint(self, frames, masks, tick):
        self.given.append([int(np.abs(TABLE - float(f[..., 1].mean())).argmin()) for f in frames])
        return super().inpaint(frames, masks, tick)


@pytest.fixture(scope="module")
def film(tmp_path_factory):
    """72 frames in two scenes. Green says which frame it is, red which scene."""
    frames = np.zeros((N, 160, 240, 3), np.uint8)
    for i in range(N):
        frames[i] = (220 if i >= CUT else 0, 20 + 3 * i, 40)
    path = synth.write_video(tmp_path_factory.mktemp("film") / "film.mp4", frames, fps=24,
                             options={"crf": "10", "g": "12"})
    info, index = probe(path)
    with FrameReader(info, index) as reader:  # How green each frame is once it has been through the codec.
        for i, frame in reader.frames(0, N):
            frame = to_planar(frame)
            TABLE[i] = (YuvCodec.for_frame(frame).crop_rgb(planes(frame), 0, 0, 240, 160) * 255)[..., 1].mean()
    assert (np.diff(TABLE) > 1.5).all()
    return path


@pytest.fixture
def lose(monkeypatch):
    """``lose(index, [frames])``: the decoder passes over these without a word, as it does with some damage."""
    def go(index, lost):
        frames = FrameReader.frames
        monkeypatch.setattr(FrameReader, "frames", lambda self, a=0, b=None: (
            (i, f) for i, f in frames(self, a, b) if i not in lost))

    return go


@pytest.fixture
def watched(monkeypatch):
    """The runs in the order in which they were given to the engine."""
    order, real = [], Job._infer_window

    def infer(self, engine, piece, window, *more):
        order.append(window)
        return real(self, engine, piece, window, *more)

    monkeypatch.setattr(Job, "_infer_window", infer)
    return order


def make(make_project, film, backend="propainter", **process):
    project, info, index = make_project(film, backend=backend, rect=RECT)
    for name, value in process.items():
        setattr(project.process, name, value)
    return project, info, index


def go(project, info, index, engine, *ranges, **options):
    job = Job(project, info, index, Engines(lambda _id: engine), lambda *a: None)
    job.run(list(ranges) or [(0, len(index))], **options)
    return job


def heads(job):
    """What every result in use says about stand-ins, by run."""
    piece = job.found.pieces[0]
    return {(w.start, w.stop): [tuple(p) for p in piece.store.head(e).get("stood_in", [])]
            for w, e in sorted(piece.runs.items())}


def expect(lost, cuts, windows, limit=5):
    """By hand: the nearest frame that is there, in the same run and scene, the earlier of two."""
    out = {}
    for a, b in windows:
        pairs = []
        for i in range(a, b):
            if i in lost:
                scene = [c for c in [0, *cuts, 10**9]]
                low = max(c for c in scene if c <= i)
                high = min(c for c in scene if c > i)
                near = [k for k in range(max(a, low), min(b, high)) if k not in lost and abs(k - i) <= limit]
                pairs.append((i, min(near, key=lambda k: (abs(k - i), k))))
        out[a, b] = pairs
    return out


def test_the_film_says_which_frame_is_which(make_project, film, watched):
    """Without this, nothing below would mean anything."""
    project, info, index = make(make_project, film)
    engine = Seeing(window=16, overlap=4)
    job = go(project, info, index, engine)
    assert job.found.cuts == [CUT] and len(watched) == len(engine.given) > 4
    for window, given in zip(watched, engine.given, strict=True):
        assert given == list(range(window.start, window.stop))


def test_healthy_videos_give_no_warnings(make_project, film, watched):
    """Context frames, the ends of the video, a cut and the engines' own padding are not stand-ins."""
    project, info, index = make(make_project, film)
    project.document.set_range(5, 60)  # So that runs reach beyond the area for context.
    job = go(project, info, index, Seeing(window=16, overlap=4))
    quick = go(project, info, index, Seeing(window=16, overlap=4), (40, 41), quick=True)
    assert job.summary.stand_ins == [] and quick.summary.stand_ins == [] and job.found.stood_in() == []
    assert all(pairs == [] for pairs in heads(job).values())
    folder = job.found.pieces[0].store.folder
    assert all(named(p).stood_in == 0 and "-s" not in p.name for p in folder.glob("*.run"))
    assert all("stood_in" not in job.found.pieces[0].store.head(e) for e in job.found.pieces[0].runs.values())
    assert integrity.stood(job.summary.stand_ins) == ""


@pytest.mark.parametrize(("lost", "what"), [
    ([10], "one"), ([20, 21, 22, 23], "four in a row"), (list(range(40, 50)), "ten in a row"),
    ([0], "the first of the video"), ([71], "the last of the video"), ([12, 13], "where two runs overlap"),
    ([33, 34, 35], "the last of a scene"), ([36, 37], "the first of a scene"), ([5, 30, 31, 60], "several places")])
def test_stand_ins_are_what_the_engine_gets_and_what_is_written_down(make_project, film, lose, watched, lost, what):
    project, info, index = make(make_project, film)
    go(project, info, index, Seeing(window=16, overlap=4))  # The scenes are known from here on.
    watched.clear()
    lose(index, lost)
    engine = Seeing(window=16, overlap=4)
    job = go(project, info, index, engine, force=True)
    windows = sorted({(w.start, w.stop) for w in watched})
    wanted = expect(lost, [CUT], windows)
    assert any(wanted.values()), "a frame is missing in some run"
    # What the engine was given.
    for window, given in zip(watched, engine.given, strict=True):
        stood = dict(wanted[window.start, window.stop])
        assert given == [stood.get(i, i) for i in range(window.start, window.stop)], window
    # What the results say, and the job.
    assert heads(job) == wanted
    said = sorted((tuple(e["window"]), e["requested"], e["actual"]) for e in job.summary.stand_ins)
    assert said == sorted((w, i, k) for w, pairs in wanted.items() for i, k in pairs)
    for e in job.summary.stand_ins:
        assert e["distance"] == abs(e["requested"] - e["actual"]) <= 5 and e["made"] == "now"
        assert e["reason"] == integrity.UNREAD and e["area"] == "Area 1" and e["area_id"]
        assert (e["requested"] < CUT) == (e["actual"] < CUT), "never from the other scene"
        assert e["window"][0] <= e["actual"] < e["window"][1]
    files = {named(p).window: named(p).stood_in for p in job.found.pieces[0].store.folder.glob("*.run")}
    assert files == {Window(*w): len(pairs) for w, pairs in wanted.items()}
    text = integrity.stood(job.summary.stand_ins)
    assert f"{len(lost)} frame" in text and "“Area 1”" in text and "stood in" in text


def test_a_frame_of_another_scene_never_stands_in(make_project, film, lose, watched):
    """35 is the nearest frame to 36 that is there, and the earlier of the two nearest. It is not used."""
    project, info, index = make(make_project, film)
    go(project, info, index, Seeing(window=16, overlap=4))
    lose(index, [36])
    job = go(project, info, index, Seeing(window=16, overlap=4), force=True)
    assert [(e["requested"], e["actual"]) for e in job.summary.stand_ins] == [(36, 37)]
    # An engine that looks at one frame at a time has runs that reach over cuts. The same holds there.
    project, info, index = make(make_project, film, backend="lama")
    single = Seeing(temporal=False, window=16, overlap=0)
    watched.clear()
    job = go(project, info, index, single)
    assert any(w.start < CUT < w.stop for w in watched), "a run reaches over the cut"
    assert [(e["requested"], e["actual"]) for e in job.summary.stand_ins] == [(36, 37)]
    assert integrity.stand_ins([36], [35, 37], [], 5)[0] == {36: 35}, "without the cut it would have been 35"


def test_too_far_is_refused_and_the_limit_can_be_changed(make_project, film, lose):
    project, info, index = make(make_project, film)
    lost = list(range(40, 51))  # Eleven: the one in the middle is six frames from the nearest.
    lose(index, lost)
    with pytest.raises(InputError, match="Frame 46 of the video cannot be read.*within 5 frames") as failure:
        go(project, info, index, Seeing(window=16, overlap=4))
    d = failure.value.details
    assert d["lost"] == [[45, 46]] and d["unread"] == [[40, 51]] and d["window"] == [36, 52] and d["area"] == "Area 1"
    assert d["stand_in_limit"] == 5 and not d["strict_input"] and "Bridge unreadable frames" in failure.value.hint
    project.process.stand_in_limit = 6
    job = go(project, info, index, Seeing(window=16, overlap=4))
    assert max(e["distance"] for e in job.summary.stand_ins) == 6
    assert "at most 6 frames away" in integrity.stood(job.summary.stand_ins)
    project.process.stand_in_limit = 0
    with pytest.raises(InputError, match="Frames 41 to 51"):
        go(project, info, index, Seeing(window=16, overlap=4), force=True)


def test_a_run_of_which_nothing_can_be_read(make_project, film, lose):
    project, info, index = make(make_project, film, stand_in_limit=120)
    lose(index, range(12, 36))
    with pytest.raises(InputError, match="cannot be read, and no readable frame of the same scene") as failure:
        go(project, info, index, Seeing(window=16, overlap=4))
    assert failure.value.details["lost"] == [[failure.value.details["window"][0], failure.value.details["window"][1]]]


def test_strict_refuses_stand_ins_and_names_the_frames(make_project, film, lose, watched):
    project, info, index = make(make_project, film, strict_input=True)
    lose(index, [20, 21])
    engine = Seeing(window=16, overlap=4)
    with pytest.raises(InputError, match="Frames 21 to 22 of the video cannot be read") as failure:
        go(project, info, index, engine)
    d = failure.value.details
    assert d["unread"] == [[20, 22]] and d["strict_input"] and d["area"] == "Area 1" and d["window"][0] <= 20
    assert "Only from frames that can be read" in failure.value.hint
    assert all(20 not in given and 21 not in given for given in engine.given), "the engine never saw that run"
    assert not any(w.start <= 20 < w.stop for w in map(named, Library().store(
        info.fingerprint, Resolution(project.document, project.defaults(), N, info.fingerprint, Library(),
                                     ShapeCache()).pieces[0].recipe).folder.glob("*.run")) for w in [w.window])


def test_strict_does_not_use_results_made_with_stand_ins(make_project, film, lose, monkeypatch):
    project, info, index = make(make_project, film)
    lose(index, [20])
    loose = go(project, info, index, Seeing(window=16, overlap=4))
    folder = loose.found.pieces[0].store.folder
    before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in folder.glob("*.run")}
    marked = [named(folder / name) for name in before if named(folder / name).stood_in]
    assert marked and all(e.window.start <= 20 < e.window.stop for e in marked)

    strict, _, _ = make(make_project, film, strict_input=True)
    found = Resolution(strict.document, strict.defaults(), N, info.fingerprint, Library(), ShapeCache(), strict=True)
    piece = found.pieces[0]
    assert sorted(piece.refused) == sorted((e.first, e.last) for e in marked)
    for e in marked:
        assert not piece.ready[e.window.start : e.window.stop].any()
    assert piece.ready.sum() == N - len({i for e in marked for i in range(e.window.start, e.window.stop)})
    assert found.stood_in() == [], "nothing that is in use was made that way"
    engine = Seeing(window=16, overlap=4)
    with pytest.raises(InputError, match="Frame 21 of the video cannot be read"):
        go(strict, info, index, engine)
    assert not engine.given, "what was fine was used again, and the rest was refused before any engine ran"
    assert {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in folder.glob("*.run")} == before

    # Without strictness they are used again as before, and still say what they are.
    engine = Seeing(window=16, overlap=4)
    again = go(project, info, index, engine)
    assert not engine.given and again.summary.runs_rendered == 0 and again.summary.frames_reused == N
    assert {(e["requested"], e["actual"], e["made"]) for e in again.summary.stand_ins} == {
        (20, 19, "earlier"), (20, 21, "earlier")}, "each of the two runs that hold frame 20 says what it was given"


def test_what_was_written_down_is_there_after_starting_again(make_project, film, lose, monkeypatch):
    project, info, index = make(make_project, film)
    with monkeypatch.context():
        lose(index, [20, 50])
        made = go(project, info, index, Seeing(window=16, overlap=4)).summary.stand_ins
    found = Resolution(project.document, project.defaults(), N, info.fingerprint, Library(), ShapeCache())
    assert found.stood_in() == [{k: v for k, v in e.items() if k != "made"} for e in made] and len(made) >= 2
    assert {e["requested"] for e in found.stood_in(40, 60)} == {50}


def test_only_the_affected_runs_are_made_again(make_project, film, lose, monkeypatch, watched):
    """The frames could not be read once, for instance from a drive that was not quite there. Later they can."""
    project, info, index = make(make_project, film)
    with monkeypatch.context() as broken:
        frames = FrameReader.frames
        broken.setattr(FrameReader, "frames", lambda self, a=0, b=None: (
            (i, f) for i, f in frames(self, a, b) if i not in (20, 50)))
        first = go(project, info, index, Seeing(window=16, overlap=4))
    folder = first.found.pieces[0].store.folder
    affected = sorted({tuple(e["window"]) for e in first.found.stood_in()})
    before = {p.name: p.stat().st_mtime_ns for p in folder.glob("*.run")}
    watched.clear()
    engine = Seeing(window=16, overlap=4)
    again = go(project, info, index, engine, *affected, force=True, areas=[project.document.layer.id],
               only=affected)
    assert sorted({(w.start, w.stop) for w in watched}) == affected, "nothing else was given to the engine"
    assert again.summary.runs_rendered == len(affected) and again.summary.runs_reused > 0
    assert again.summary.stand_ins == [] and again.found.stood_in() == []
    after = {p.name: p.stat().st_mtime_ns for p in folder.glob("*.run")}
    assert not any(named(folder / name).stood_in for name in after)
    untouched = {name for name in before if (named(folder / name).window.start, named(folder / name).window.stop)
                 not in affected}
    assert untouched and all(after[name] == before[name] for name in untouched)
    assert len(after) == len(before), "each run is there once"


def test_a_quick_check_of_one_frame_says_it_too(make_project, film, lose):
    project, info, index = make(make_project, film)
    lose(index, [41])
    job = go(project, info, index, Seeing(window=16, overlap=4), (40, 41), quick=True)
    assert [(e["requested"], e["actual"], e["made"]) for e in job.summary.stand_ins] == [(41, 40, "now")]
    strict, _, _ = make(make_project, film, strict_input=True)
    with pytest.raises(InputError):
        go(strict, info, index, Seeing(window=16, overlap=4), (44, 45), quick=True)


def test_run_names(tmp_path):
    plain = named(tmp_path / "00000012-00000028-00000012-00000028-0-4711.run")
    marked = named(tmp_path / "00000012-00000028-00000012-00000028-ab12cd34ef-4711-s3.run")
    assert (plain.window, plain.size, plain.stood_in) == (Window(12, 28), 4711, 0)
    assert (marked.neighbours, marked.size, marked.stood_in) == ("ab12cd34ef", 4711, 3)
    for name in ("00000012-00000028-00000012-00000028-0-4711-x3.run", "1-2-3-4-0-5-s1-s2.run", "1-2-3.run"):
        with pytest.raises(ValueError):
            named(tmp_path / name)


def test_choosing_stand_ins():
    choose = integrity.stand_ins
    assert choose([5], [3, 4, 6, 7], [], 5) == ({5: 4}, [])
    assert choose([5, 6, 7], [4, 8], [], 5) == ({5: 4, 6: 4, 7: 8}, [])
    assert choose([5], [4, 6], [5], 5) == ({5: 6}, []), "frame 5 begins a scene"
    assert choose([4], [3, 5], [5], 5) == ({4: 3}, [])
    assert choose([10], [4, 16], [], 5) == ({}, [10])
    assert choose([10], [4, 16], [], 6) == ({10: 4}, [])
    assert choose([10], [9], [], 0) == ({}, [10])
    assert choose([3], [], [], 5) == ({}, [3])


def test_the_setting_travels_with_the_project(make_project, film, tmp_path):
    from cleanframe.project import ProcessSettings, Project

    assert (ProcessSettings().strict_input, ProcessSettings().stand_in_limit) == (False, integrity.STAND_IN_LIMIT)
    project, _, _ = make(make_project, film, strict_input=True, stand_in_limit=9)
    project.save(tmp_path / "p.cleanframe")
    back = Project.load(tmp_path / "p.cleanframe").process
    assert (back.strict_input, back.stand_in_limit) == (True, 9)
    assert R.STAND_IN_LIMIT if hasattr(R, "STAND_IN_LIMIT") else integrity.STAND_IN_LIMIT == 5


# -- in the window, with a really damaged video and a real engine process
@pytest.fixture(scope="module")
def damaged(tmp_path_factory):
    from .test_export_integrity import damage, numbered, really_there

    folder = tmp_path_factory.mktemp("damaged")
    good = synth.write_video(folder / "good.mp4", numbered(60, 6), fps=24, codec="libx265",
                             options={"crf": "22", "x265-params": "keyint=10:log-level=none"})
    path = damage(good, folder / "Damaged.mp4", [23])
    return path, [i for i in range(60) if i not in really_there(path)]


def wait(d, seconds=90):
    from PySide6.QtCore import QCoreApplication, QDeadlineTimer

    limit = QDeadlineTimer(seconds * 1000)
    q = d.s.work.queue
    while (q.running() or q.waiting()) and not limit.hasExpired():
        QCoreApplication.processEvents()
    assert not q.running(), "still working"
    d.settle()


def test_the_window_tells_and_offers_to_do_it_again(desk, damaged):
    from cleanframe.desk.queue import DONE, FAILED

    path, gone = damaged
    assert gone, "the decoder passes over frames of this file"
    d = desk(path, ai=True)
    d.s.prefs.set("autoplay", False)
    d.key("R")
    d.drag([d.at(40, 40), d.at(90, 70)])
    work = d.s.work
    work.start("area")
    wait(d)
    # Eight frames in a row are gone here, so some are too far from any that can be read.
    task = max(work.queue.tasks, key=lambda t: t.created)
    far = max(min(abs(i - k) for k in range(60) if k not in gone) for i in gone)
    if far > 5:
        assert task.state == FAILED and "no readable frame of the same scene is within 5 frames" in task.error
        assert task.details["lost"] and "Bridge unreadable frames" in task.hint
        d.s.limit("stand_in_limit", 30)
        work.start("area")
        wait(d)
        task = max(work.queue.tasks, key=lambda t: t.created)
    assert task.state == DONE, task.error
    said = {e["requested"] for e in task.reply["summary"]["stand_ins"]}
    assert said == set(gone)
    assert f"{len(gone)} frames of the video could not be read" in work.report and "stood in" in work.report
    assert work.coverage["stood"].startswith(f"{len(gone)} frames") and work.coverage["need"] == work.coverage["have"]
    assert {e["requested"] for e in work.found.stood_in} == set(gone)
    assert not d.s.commands.blocked(d.s.commands.all["render.stood"])

    # Only what can be read: those results do not count any more, and making them is refused.
    d.s.limit("strict_input", True)
    d.settle()
    assert work.coverage["stood"] == "" and work.coverage["have"] < work.coverage["need"]
    assert d.s.project().process.strict_input
    work.start("area")
    wait(d)
    task = max(work.queue.tasks, key=lambda t: t.created)
    assert task.state == FAILED and "of the video cannot be read" in task.error and task.details["strict_input"]
    d.s.limit("strict_input", False)
    d.settle()
    assert work.coverage["need"] == work.coverage["have"] and work.coverage["stood"], "they were kept and count again"

    # Doing exactly those again.
    before = len(work.queue.tasks)
    d.s.commands.run("render.stood")
    task = max(work.queue.tasks, key=lambda t: t.created)
    assert len(work.queue.tasks) == before + 1 and task.force and task.kind == "again"
    assert sorted(map(tuple, task.only)) == sorted({tuple(e["window"]) for e in work.found.stood_in})
    wait(d)
    assert task.state == DONE and task.reply["summary"]["runs_rendered"] == len(task.only)
    assert {e["made"] for e in task.reply["summary"]["stand_ins"]} == {"now"}, "the video is still damaged"


def test_a_healthy_video_shows_nothing_of_this(desk, clip):
    d = desk(clip, ai=True)
    d.s.prefs.set("autoplay", False)
    d.key("R")
    d.drag([d.at(100, 180), d.at(320, 220)])
    d.s.work.start("clip")
    wait(d)
    task = max(d.s.work.queue.tasks, key=lambda t: t.created)
    assert task.reply["summary"]["stand_ins"] == [] and d.s.work.coverage["stood"] == ""
    assert "could not be read" not in d.s.work.report
    assert d.s.commands.blocked(d.s.commands.all["render.stood"]) == "No result was made that way"
    assert d.s.media["limits"]["strict_input"] is False and d.s.media["limits"]["stand_in_limit"] == 5
