"""CF-09: one rule decides whether a finished result may be used under the settings for unreadable frames, for whole
runs and for quick checks of single frames, in the window and in the engine: ``Piece.admits``.

The results here are real ones, made by the real job with an engine that paints grey, from a video whose decoder
passes over frames. Numbers as in the list of the audit (B01 … B20)."""

import json
import struct
import subprocess
import sys
import textwrap
import zlib

import numpy as np
import pytest

from cleanframe.desk.report import text as report_text
from cleanframe.media import FrameReader
from cleanframe.pipeline.composite import Compositor
from cleanframe.pipeline.integrity import InputError
from cleanframe.pipeline.resolve import Resolution
from cleanframe.pipeline.shape import ShapeCache
from cleanframe.pipeline.store import Library, named

from .test_input_integrity import CUT, RECT, Seeing, damaged, film, go, lose, make, wait, watched  # noqa: F401

try:
    from cleanframe.pipeline.integrity import KEPT_OUT, kept_out_text
    from cleanframe.pipeline.resolve import policy
except ImportError:  # The audited commit, which these tests are also run against, to see them fail there.
    KEPT_OUT = {}

    def kept_out_text(_frames):
        return ""

    def policy(process):
        return {"strict": process.strict_input}

N = 72


def engine():
    return Seeing(window=16, overlap=4)


def look(project, info):
    """What the window and the engine both do before anything else."""
    return Resolution(project.document, project.defaults(), N, info.fingerprint, Library(), ShapeCache(),
                      **policy(project.process))


def files(job_or_found) -> dict:
    found = getattr(job_or_found, "found", job_or_found)
    return {p.name: (p.stat().st_size, p.stat().st_mtime_ns)
            for piece in found.pieces for store in (piece.store, piece.drafts) for p in store.folder.glob("*.run")}


def rewrite(path, change):
    """Change what a result says about itself, and nothing of its pixels."""
    raw = path.read_bytes()
    length, _ = struct.unpack("<II", raw[4:12])
    head = json.loads(raw[12 : 12 + length])
    change(head)
    new = json.dumps(head).encode()
    data = raw[:4] + struct.pack("<II", len(new), zlib.crc32(new)) + new + raw[12 + length :]
    parts = path.name[:-4].split("-")
    parts[5] = str(len(data))  # The name says how long the file is.
    path.unlink()
    path = path.with_name("-".join(parts) + ".run")
    path.write_bytes(data)
    return path


def far(lost):
    return max(min(abs(i - k) for k in range(N) if k not in lost and (k < CUT) == (i < CUT)) for i in lost)


# -- B01, B02: the quick check of one frame
def test_b01_a_quick_check_with_a_stand_in_is_not_used_under_strict_input(make_project, film, monkeypatch):  # noqa: F811
    project, info, index = make(make_project, film)
    with monkeypatch.context() as broken:
        frames = FrameReader.frames
        broken.setattr(FrameReader, "frames", lambda self, a=0, b=None: (
            (i, f) for i, f in frames(self, a, b) if i != 41))
        first = go(project, info, index, engine(), (40, 41), quick=True)
        assert [(e["requested"], e["actual"]) for e in first.summary.stand_ins] == [(41, 40)]
        kept = files(first)
        assert len(kept) == 1 and named(first.found.pieces[0].drafts.folder / next(iter(kept))).stood_in == 1

        # Without strictness the same frame again uses it, as before.
        again = go(project, info, index, engine(), (40, 41), quick=True)
        assert (again.summary.frames_rendered, again.summary.frames_reused) == (0, 1)
        assert again.summary.message == "This frame was already finished."

        strict, _, _ = make(make_project, film, strict_input=True)
        found = look(strict, info)
        piece = found.pieces[0]
        assert not piece.has_draft(40) and piece.pixels(40) is None, "it is not shown as the result either"
        assert piece.reasons == {"stand_in": [(40, 41)]} and found.kept_out() == {"stand_in": [40]}
        seen = engine()
        with pytest.raises(InputError, match="Frame 42 of the video cannot be read"):
            go(strict, info, index, seen, (40, 41), quick=True)
        assert not seen.given, "nothing was made from other frames in its place"
        assert files(found) == kept, "and the check that is not used stays where it is"

    # The video can be read again: the frame is made from what is there, and that is what counts from now on.
    seen = engine()
    made = go(strict, info, index, seen, (40, 41), quick=True)
    assert (made.summary.frames_rendered, made.summary.frames_reused) == (1, 0) and made.summary.message == ""
    assert made.summary.stand_ins == [] and seen.given and 41 in seen.given[0]
    assert look(strict, info).pieces[0].has_draft(40)
    again = go(strict, info, index, engine(), (40, 41), quick=True)
    assert (again.summary.frames_rendered, again.summary.frames_reused) == (0, 1), "b18: and it is not made twice"


def test_b02_the_same_in_another_process(make_project, film, lose, tmp_path):  # noqa: F811
    project, info, index = make(make_project, film)
    lose(index, [41])
    go(project, info, index, engine(), (40, 41), quick=True)
    for name, strict in (("ordinary", False), ("strict", True)):
        project.process.strict_input = strict
        project._write(tmp_path / f"{name}.cleanframe")
    code = textwrap.dedent("""
        import json, sys
        from pathlib import Path
        from cleanframe.pipeline.resolve import Resolution, policy
        from cleanframe.pipeline.shape import ShapeCache
        from cleanframe.pipeline.store import Library
        from cleanframe.project import Project
        out = {}
        for name in ("ordinary", "strict"):
            p = Project.load(Path(sys.argv[1]) / f"{name}.cleanframe")
            found = Resolution(p.document, p.defaults(), p.document.n_frames, p.source["fingerprint"], Library(),
                               ShapeCache(), **policy(p.process))
            out[name] = [found.pieces[0].has_draft(40), found.pieces[0].reasons, found.kept_out()]
        print(json.dumps(out))
    """)
    ran = subprocess.run([sys.executable, "-c", code, str(tmp_path)], capture_output=True, text=True, timeout=120)
    assert ran.returncode == 0, ran.stderr[-1500:]
    said = json.loads(ran.stdout.strip().splitlines()[-1])
    assert said == {"ordinary": [True, {}, {}], "strict": [False, {"stand_in": [[40, 41]]}, {"stand_in": [40]}]}


# -- B03 to B08: finished runs, strictness and distance
@pytest.fixture
def bridged(make_project, film, monkeypatch):  # noqa: F811
    """``bridged(lost, limit)``: a finished result of the whole film, made while these frames could not be read."""
    def made(lost, limit=5):
        project, info, index = make(make_project, film, stand_in_limit=limit)
        with monkeypatch.context() as broken:
            frames = FrameReader.frames
            broken.setattr(FrameReader, "frames", lambda self, a=0, b=None: (
                (i, f) for i, f in frames(self, a, b) if i not in lost))
            job = go(project, info, index, engine())
        assert job.summary.frames_rendered == N and max(e["distance"] for e in job.summary.stand_ins) == far(lost)
        return project, info, index, job

    return made


def marked(job):
    """The runs that say a frame stood in, and the frames they decide."""
    piece = job.found.pieces[0]
    runs = [e for e in piece.runs.values() if e.stood_in]
    return runs, {i for e in runs for i in range(e.window.start, e.window.stop)}


def test_b03_strict_input_keeps_runs_with_stand_ins_out(bridged):
    project, info, index, job = bridged([20])
    before = files(job)
    runs, frames = marked(job)
    project.process.strict_input = True
    found = look(project, info)
    piece = found.pieces[0]
    assert sorted(piece.reasons["stand_in"]) == sorted((e.first, e.last) for e in runs) and len(piece.reasons) == 1
    assert set(np.flatnonzero(~piece.ready)) == frames and found.stood_in() == []
    assert found.kept_out() == {"stand_in": sorted(frames)}
    assert "Only from frames that can be read" in kept_out_text(found.kept_out())
    seen = engine()
    again = go(project, info, index, seen)  # The video can be read now.
    assert again.summary.frames_rendered == len(frames) and again.summary.frames_reused == N - len(frames)
    assert again.summary.stand_ins == [] and sorted({i for given in seen.given for i in given}) == sorted(frames)
    assert look(project, info).pieces[0].ready.all() and look(project, info).kept_out() == {}
    assert {k: v for k, v in files(again).items() if not named_stood(k)}.keys() >= {
        k for k in before if not named_stood(k)}


def named_stood(name: str) -> bool:
    return name[:-4].split("-")[-1].startswith("s")


def test_b04_a_lower_limit_keeps_out_what_came_from_farther_away(bridged, lose):  # noqa: F811
    lost = list(range(40, 51))  # The one in the middle is six frames from the nearest that can be read.
    project, info, index, job = bridged(lost, limit=6)
    before = files(job)
    project.process.stand_in_limit = 3
    found = look(project, info)
    piece = found.pieces[0]
    too_far = [e for e in piece.store.entries()[0] if e.stood_in and max(
        abs(i - k) for i, k in piece.store.head(e)["stood_in"]) > 3]
    assert too_far and sorted(piece.reasons["distance"]) == sorted((e.first, e.last) for e in too_far)
    assert set(piece.reasons) == {"distance"}
    assert all(e["distance"] <= 3 for e in found.stood_in()), "what is still in use is within the limit"
    assert not piece.ready[45] and "farther away" in kept_out_text(found.kept_out())
    lose(index, lost)
    seen = engine()
    with pytest.raises(InputError, match="no readable frame of the same scene is within 3 frames"):
        go(project, info, index, seen)  # Not forced: asked for in the ordinary way.
    assert files(found) == before, "nothing was removed"

    # b07: the limit is raised again after that refusal, and what was there is used as it is.
    project.process.stand_in_limit = 6
    seen = engine()
    again = go(project, info, index, seen)
    assert not seen.given and again.summary.frames_reused == N and again.summary.frames_rendered == 0
    assert max(e["distance"] for e in again.summary.stand_ins) == 6
    assert {e["made"] for e in again.summary.stand_ins} == {"earlier"}


def test_b05_what_counts_is_how_far_away_it_really_was(bridged, lose):  # noqa: F811
    lost = [44, 45, 46, 47]  # At most two away, although six were allowed.
    project, info, index, job = bridged(lost, limit=6)
    assert far(lost) == 2
    project.process.stand_in_limit = 3
    found = look(project, info)
    assert found.pieces[0].ready.all() and found.pieces[0].reasons == {} and found.kept_out() == {}
    lose(index, lost)
    seen = engine()
    again = go(project, info, index, seen)
    assert not seen.given and again.summary.frames_reused == N and again.summary.frames_rendered == 0
    project.process.stand_in_limit = 1
    assert not look(project, info).pieces[0].ready[45], "and at two away it ends"


def test_b06_a_limit_of_zero_allows_no_stand_in_at_all(bridged, lose):  # noqa: F811
    project, info, index, job = bridged([20])
    runs, frames = marked(job)
    project.process.stand_in_limit = 0
    found = look(project, info)
    assert set(np.flatnonzero(~found.pieces[0].ready)) == frames and set(found.pieces[0].reasons) == {"distance"}
    assert found.stood_in() == []
    lose(index, [20])
    seen = engine()
    with pytest.raises(InputError, match="within 0 frames"):
        go(project, info, index, seen)
    assert not seen.given
    quick = engine()
    with pytest.raises(InputError, match="within 0 frames"):
        go(project, info, index, quick, (20, 21), quick=True)


def test_b06_a_quick_check_obeys_the_limit_as_well(make_project, film, lose):  # noqa: F811
    project, info, index = make(make_project, film)
    lose(index, [41, 42, 43, 44, 45])
    first = go(project, info, index, engine(), (40, 41), quick=True)
    assert max(e["distance"] for e in first.summary.stand_ins) == 3
    assert go(project, info, index, engine(), (40, 41), quick=True).summary.frames_reused == 1
    project.process.stand_in_limit = 2
    found = look(project, info)
    assert not found.pieces[0].has_draft(40) and set(found.pieces[0].reasons) == {"distance"}
    with pytest.raises(InputError, match="within 2 frames"):
        go(project, info, index, engine(), (40, 41), quick=True)
    project.process.stand_in_limit = 3
    assert go(project, info, index, engine(), (40, 41), quick=True).summary.frames_reused == 1


def test_b08_back_from_strict_input_everything_counts_again(bridged):
    project, info, index, job = bridged([20, 50])
    before = files(job)
    project.process.strict_input = True
    assert not look(project, info).pieces[0].ready.all()
    project.process.strict_input = False
    found = look(project, info)
    assert found.pieces[0].ready.all() and found.kept_out() == {} and len(found.stood_in()) >= 2
    seen = engine()
    lost = FrameReader.frames
    again = go(project, info, index, seen)
    assert lost is FrameReader.frames and not seen.given and again.summary.frames_reused == N
    assert files(again) == before


# -- B09 to B11: what a result says about itself
def test_b09_healthy_results_are_used_under_strict_input(make_project, film):  # noqa: F811
    """Engines that look at several frames fill up a run that is shorter than they like by repeating frames inside
    themselves. That is their way of working and no stand-in: CleanFrame writes down only the frames it could not
    read, so nothing of it is in the record, and nothing is kept out, however strict the settings."""
    project, info, index = make(make_project, film)
    first = go(project, info, index, engine(), (0, 36), (36, 41))  # The second stretch is shorter than one run.
    piece = first.found.pieces[0]
    assert not any(e.stood_in or piece.store.head(e).get("stood_in") for e in piece.runs.values())
    project.process.strict_input = True
    project.process.stand_in_limit = 0
    found = look(project, info)
    assert found.pieces[0].ready[:41].all() and found.pieces[0].reasons == {} and found.kept_out() == {}
    seen = engine()
    again = go(project, info, index, seen, (0, 41))
    assert not seen.given and again.summary.frames_reused == 41 and again.summary.frames_rendered == 0
    quick = go(project, info, index, seen, (10, 11), quick=True)
    assert quick.summary.frames_reused == 1 and not seen.given


def as_before_preview_3(job) -> int:
    """Take away what versions before 0.4.0-preview.3 did not write: how a result was made."""
    def older(head):
        for key in ("app", "engine", "model", "window", "planned_scale", "retries", "stood_in", "stood_reason"):
            head.pop(key, None)

    n = 0
    for piece in job.found.pieces:
        for entry in piece.store.entries()[0]:
            rewrite(entry.path, older)
            n += 1
    return n


def test_b10_results_of_earlier_versions(make_project, film):  # noqa: F811
    project, info, index = make(make_project, film)
    first = go(project, info, index, engine())
    assert as_before_preview_3(first) == len(first.found.pieces[0].runs)
    before = files(first)

    # Without strict input they are used as ever.
    found = look(project, info)
    assert found.pieces[0].ready.all() and found.kept_out() == {}
    seen = engine()
    assert go(project, info, index, seen).summary.frames_reused == N and not seen.given

    # With it, nobody can say whether a frame stood in, and so nothing calls them made only from readable frames.
    project.process.strict_input = True
    found = look(project, info)
    piece = found.pieces[0]
    assert not piece.ready.any() and set(piece.reasons) == {"unverified"} and len(found.kept_out()["unverified"]) == N
    assert "before 0.4.0-preview.3" in kept_out_text(found.kept_out())
    assert files(found) == before, "they stay where they are"
    project.process.strict_input = False
    assert look(project, info).pieces[0].ready.all(), "and count again when that is switched off"
    project.process.strict_input = True
    seen = engine()
    again = go(project, info, index, seen, (0, 16))
    assert again.summary.frames_rendered == 16 and again.summary.frames_reused == 0 and seen.given
    found = look(project, info)
    assert found.pieces[0].ready[:16].all() and not found.pieces[0].ready[28:].any(), "only the runs it needed"


def test_b10_a_locked_area_is_no_exception(bridged):
    """Locking keeps an area's results when the areas around it change. It does not make a result count as made
    only from frames that could be read. That was so before, and stays so for the distance as well."""
    project, info, index, job = bridged([20])
    runs, frames = marked(job)
    project.document.layers[0].locked = True
    assert look(project, info).pieces[0].ready.all()
    for name, value, why in (("strict_input", True, "stand_in"), ("stand_in_limit", 0, "distance")):
        setattr(project.process, name, value)
        found = look(project, info)
        assert set(np.flatnonzero(~found.pieces[0].ready)) == frames and set(found.pieces[0].reasons) == {why}
        assert found.stood_in() == []
        project.process.strict_input = False


@pytest.mark.parametrize("what", ["not a list", "fewer than the name says", "not numbers", "gone"])
def test_b11_a_record_that_cannot_be_read(bridged, what):
    project, info, index, job = bridged([20])
    runs, frames = marked(job)

    def spoil(head):
        if what == "not a list":
            head["stood_in"] = "yes"
        elif what == "fewer than the name says":
            head["stood_in"] = head["stood_in"] + [[21, 22]]
        elif what == "not numbers":
            head["stood_in"] = [[str(i), k] for i, k in head["stood_in"]]
        else:
            del head["stood_in"]

    for e in runs:
        rewrite(e.path, spoil)
    found = look(project, info)
    piece = found.pieces[0]
    assert set(np.flatnonzero(~piece.ready)) == frames
    assert set(piece.reasons) == {"record"} and found.stood_in() == []
    assert "cannot be read" in kept_out_text(found.kept_out())
    project.process.strict_input = True
    strict = look(project, info).pieces[0]
    assert set(strict.reasons) == {"stand_in"} and set(np.flatnonzero(~strict.ready)) == frames


def test_b11_a_head_that_is_damaged_is_set_aside_as_before(bridged):
    project, info, index, job = bridged([20])
    runs, frames = marked(job)
    raw = bytearray(runs[0].path.read_bytes())
    raw[14] ^= 0xFF
    runs[0].path.write_bytes(bytes(raw))
    from cleanframe.pipeline import store

    store._HEADS.clear()  # As in another process; in this one the file was read before it was damaged.
    for strict in (False, True):
        project.process.strict_input = strict
        piece = look(project, info).pieces[0]
        assert runs[0].path in piece.damaged and not piece.ready[runs[0].window.start]


# -- B14, B15
def test_b14_an_area_that_is_not_affected_stays_usable(make_project, film, monkeypatch):  # noqa: F811
    project, info, index = make(make_project, film)
    project.document.add_layer()
    project.document.rectangle(10, 110, 60, 150)
    project.document.set_range(0, 30)  # The second area ends before the frame that cannot be read.
    with monkeypatch.context() as broken:
        frames = FrameReader.frames
        broken.setattr(FrameReader, "frames", lambda self, a=0, b=None: (
            (i, f) for i, f in frames(self, a, b) if i != 50))
        job = go(project, info, index, engine())
    assert {e["area"] for e in job.summary.stand_ins} == {"Area 1"}
    project.process.strict_input = True
    found = look(project, info)
    first, second = found.pieces
    assert second.ready[:30].all() and second.reasons == {} and not first.ready[50] and first.ready[:36].all()
    seen = engine()
    again = go(project, info, index, seen)
    assert all(min(given) >= 36 for given in seen.given), "only the first area, and only around that frame"
    assert again.summary.stand_ins == []


def test_b15_runs_that_overlap(bridged):
    """A frame is decided by every run it is in. One of them out means that the frame is not finished, and the
    frames that only the other runs decide stay finished."""
    project, info, index, job = bridged([20])
    piece = job.found.pieces[0]
    holding = sorted(w for w, e in piece.runs.items() if e.stood_in)
    assert len(holding) == 2 and holding[0].stop > holding[1].start, "frame 20 is in the overlap of two runs"
    one = piece.runs[holding[0]]
    rewrite(one.path, lambda head: head.update(stood_in=[[20, 27]]))  # As if this one took it from far away.
    project.process.stand_in_limit = 3
    found = look(project, info)
    ready = found.pieces[0].ready
    assert not ready[holding[0].start : holding[0].stop].any(), "also where the other run would have a share"
    assert ready[holding[0].stop : holding[1].stop].all() and ready[: holding[0].start].all()
    compositor = Compositor(found.pieces, strict=True)
    assert compositor.first_gap() == holding[0].start


# -- B16, B17
def test_b16_a_job_goes_by_the_settings_it_was_queued_with(bridged, tmp_path):
    from cleanframe.project import Project

    project, info, index, job = bridged([20])
    project._write(tmp_path / "queued.cleanframe")  # What a job in the queue has: the project as it was.
    project.process.strict_input = True  # The open project goes on.
    assert not look(project, info).pieces[0].ready.all()
    queued = Project.load(tmp_path / "queued.cleanframe")
    assert not queued.process.strict_input
    seen = engine()
    done = go(queued, info, index, seen)
    assert not seen.given and done.summary.frames_reused == N
    assert {e["requested"] for e in done.summary.stand_ins} == {20}, "and its report says what it used"


def test_b17_a_strict_export_has_nothing_to_blend_that_is_kept_out(bridged, lose):  # noqa: F811
    from cleanframe.errors import CleanFrameError

    project, info, index, job = bridged([20])
    runs, frames = marked(job)
    project.process.strict_input = True
    found = look(project, info)
    compositor = Compositor(found.pieces, strict=True)  # As the worker makes it for an export.
    assert compositor.first_gap() == min(frames)
    with FrameReader(info, index) as reader:
        with pytest.raises(CleanFrameError):
            compositor.apply(reader.frame(min(frames)), min(frames))
        assert compositor.apply(reader.frame(0), 0).done
    lose(index, [20])
    with pytest.raises(InputError):  # And the job that an export runs first ends there.
        go(project, info, index, engine())


# -- B18: nothing is made twice
def test_b18_checking_again_makes_nothing_again(make_project, film, watched):  # noqa: F811
    project, info, index = make(make_project, film, strict_input=True)
    go(project, info, index, engine())
    go(project, info, index, engine(), (10, 11), quick=True)
    watched.clear()
    for _ in range(3):
        seen = engine()
        again = go(project, info, index, seen)
        quick = go(project, info, index, seen, (10, 11), quick=True)
        assert again.summary.frames_rendered == 0 and quick.summary.frames_rendered == 0 and not seen.given
    assert watched == []


def test_b18_looking_up_reads_each_result_once(bridged, monkeypatch):
    from cleanframe.pipeline import store

    project, info, index, job = bridged([20])
    project.process.strict_input = True
    store._HEADS.clear()
    opened, real = [], type(job.found.pieces[0].store.folder).open

    def counting(self, *a, **k):
        if self.suffix == ".run":
            opened.append(self.name)
        return real(self, *a, **k)

    monkeypatch.setattr(type(job.found.pieces[0].store.folder), "open", counting)
    look(project, info)
    first = len(opened)
    assert first == len(set(opened)) > 0
    for _ in range(5):
        look(project, info)
    assert len(opened) == first, "what a result says about itself is read once for the whole process"


# -- B19: the report
def test_b19_the_report_says_what_was_kept_out_and_why(bridged):
    project, info, index, job = bridged(list(range(40, 51)), limit=6)
    project.process.stand_in_limit = 3
    again = go(project, info, index, engine(), (0, 36))  # A job on the part that is fine.
    from cleanframe.desk import report as reporting

    from .test_report import task_of

    report = reporting.make(task_of(again))
    (area,) = report["reconstruction"]["areas"]
    refused = area["refused"]
    assert set(refused) == {"distance"} and refused["distance"]["count"] == len(again.found.kept_out()["distance"])
    assert refused["distance"]["frames"][0][0] >= 36
    said = report_text(report)
    assert f"Results not used ({refused['distance']['count']} frames" in said and KEPT_OUT["distance"] in said
    assert "They are kept." in said
    assert json.loads(reporting.as_json(report))["reconstruction"]["areas"][0]["refused"] == refused
    assert set(KEPT_OUT) == {"stand_in", "unverified", "distance", "scene", "record"}


# -- B20: a cut that is found later
def test_b20_a_cut_found_later_keeps_out_what_reached_across_it(bridged):
    project, info, index, job = bridged([20])
    assert {(e["requested"], e["actual"]) for e in job.found.stood_in()} == {(20, 19), (20, 21)}
    scenes = job.found.scenes
    scores = scenes.scores.copy()
    scores[20] = 200.0  # The video is examined again and a cut is found between frames 19 and 20.
    scenes.record(0, scores)
    assert 20 in look(project, info).cuts
    found = look(project, info)
    piece = found.pieces[0]
    assert piece.reasons["scene"] == [(12, 28)], "the run that was given frame 19 in the place of frame 20"
    assert not piece.ready[16:20].any()
    assert all(e["actual"] != 19 for e in found.stood_in()), "no result in use took frame 20 from the other scene"


# -- B12, B13: the settings change while results are on screen
class Rules:
    """Stands in for a compositor: which frames have a result under one set of rules."""

    def __init__(self, name, without=()):
        self.name, self.without = name, set(without)

    def covers(self, i, earlier):
        return i not in self.without or i in earlier.without


def test_b13_a_picture_prepared_under_other_rules_is_not_shown(clip):
    """Playing prepares a few pictures ahead. Those made with results that the new rules keep out are left out;
    the others are shown as they are, so nothing stutters without need."""
    import time

    from PySide6.QtCore import QCoreApplication, Qt
    from PySide6.QtWidgets import QApplication

    from cleanframe.desk.playback import Player
    from cleanframe.media import probe

    _app = QCoreApplication.instance() or QApplication([])  # The kind that windows of later tests need as well.
    before, after = Rules("before"), Rules("after", without={12, 13, 30})
    seen, made = [], []

    class Noting(Player):
        def prepare(self, i, frame, compositor, moving):
            made.append((i, compositor.name if compositor else None))
            return i, compositor.name if compositor else None

    player = Noting()

    def note(shown):
        seen.append(shown)
        player.drawn()
        if shown == (10, "before"):
            player.set_compositor(after)  # In the middle of playing, as a change of the setting does.

    player.shown.connect(note, Qt.ConnectionType.DirectConnection)
    try:
        info, index = probe(clip)
        player.open(info, index)
        end = time.monotonic() + 10
        while not seen and time.monotonic() < end:
            time.sleep(0.005)
        player.set_compositor(before)
        seen.clear()
        player.play(0, 40, 1.0)
        while (39, "after") not in seen and time.monotonic() < end:
            time.sleep(0.005)
    finally:
        player.close()
    assert (10, "before") in seen and (39, "after") in seen
    late = [made_with for i, made_with in made if i in (12, 13)]
    assert "before" in late, "they had been prepared with the results of before, or this shows nothing"
    assert (12, "before") not in seen and (13, "before") not in seen, "and were not shown"
    old = [i for i, name in seen if name == "before" and i > 10]
    assert old and set(old) <= {11, 14, 15}, "what the new rules still allow was shown as prepared"
    assert all(name == "after" for i, name in seen if i >= 16)


def test_b13_what_the_real_compositor_says(bridged):
    project, info, index, job = bridged([20])
    runs, frames = marked(job)
    before = Compositor(look(project, info).pieces)
    project.process.strict_input = True
    after = Compositor(look(project, info).pieces)
    for i in range(N):
        assert after.covers(i, before) == (i not in frames)
        assert before.covers(i, after) and before.covers(i, before)
    project.process.strict_input = False
    project.document.layers[0].visible = False  # Hidden areas are not blended in, so nothing of them can be stale.
    assert all(Compositor(look(project, info).pieces).covers(i, before) is False for i in (0, 20))


def test_b12_the_window_takes_the_result_away_at_once(desk, damaged):  # noqa: F811
    """A frame is on screen with its result. The setting changes, and the same frame is shown without it; the bar
    of what is finished and the note beside it follow. Back again, and it is all there as it was."""
    import time

    from PySide6.QtCore import QCoreApplication

    from cleanframe.desk.queue import DONE

    path, gone = damaged
    d = desk(path, ai=True)
    d.s.prefs.set("autoplay", False)
    d.s.prefs.set("sections", {**dict(d.s.prefs.get("sections")), "advanced": True, "info": True})
    d.key("R")
    d.drag([d.at(40, 40), d.at(90, 70)])
    work = d.s.work
    d.s.limit("stand_in_limit", 30)
    work.start("area")
    wait(d)
    task = max(work.queue.tasks, key=lambda t: t.created)
    assert task.state == DONE, task.error
    here = gone[len(gone) // 2]
    far = max(min(abs(i - k) for k in range(60) if k not in gone) for i in gone)
    area = d.s.edit.document.layer.id

    def shown(cleaned: bool):
        end = time.monotonic() + 20
        while time.monotonic() < end:
            QCoreApplication.processEvents()
            now = d.s.shown
            if now is not None and now.index == here and bool(now.done) == cleaned and \
                    bool(work.found.areas[area].ready[here]) == cleaned:
                return now
        raise AssertionError(f"frame {here + 1} is {'not ' if cleaned else 'still '}shown cleaned")

    d.s.play.seek(here)
    assert not shown(True).pending
    full = work.coverage["have"]
    assert work.coverage["need"] == full and work.coverage["kept_out"] == ""
    for name, value, back, why in (("stand_in_limit", far - 1, 30, "farther away"),
                                   ("strict_input", True, False, "Only from frames that can be read")):
        d.s.limit(name, value)  # Nothing else: no seeking, no new job.
        assert shown(False).pending == [area], f"{name}: the picture on screen is the video's own again"
        assert work.coverage["have"] < full and why in work.coverage["kept_out"]
        d.settle()
        assert d.find("results kept out").property("text") == work.coverage["kept_out"]
        d.s.limit(name, back)
        shown(True)
        assert work.coverage["have"] == full and work.coverage["kept_out"] == ""


# -- found by the review of this phase
def test_b10_a_limit_of_zero_does_not_take_results_that_cannot_say(make_project, film):  # noqa: F811
    """"No stand-in at all" without strict input is the same promise for a result of an earlier version: it cannot
    say whether a frame stood in, so it is not used as one that had none."""
    project, info, index = make(make_project, film)
    first = go(project, info, index, engine())
    assert as_before_preview_3(first)
    project.process.stand_in_limit = 0
    piece = look(project, info).pieces[0]
    assert not piece.ready.any() and set(piece.reasons) == {"unverified"}
    project.process.stand_in_limit = 1
    assert look(project, info).pieces[0].ready.all(), "with a stand-in allowed they are used as ever"


def test_b19_a_quick_check_with_a_stand_in_is_listed_while_it_is_shown(make_project, film, lose):  # noqa: F811
    """What is on the screen came from another frame, and the list of such results said nothing of it."""
    project, info, index = make(make_project, film)
    lose(index, [41, 42, 43])
    go(project, info, index, engine(), (41, 42), quick=True)
    found = look(project, info)
    assert found.pieces[0].has_draft(41)
    listed = found.stood_in()
    assert 41 in {e["requested"] for e in listed} and all(e["quick"] and e["distance"] >= 1 for e in listed)


def test_b21_a_result_that_is_kept_out_goes_only_when_a_better_one_has_its_place(make_project, film):  # noqa: F811
    """What "nothing is deleted" means, exactly. A result that the settings keep out is not touched by looking it up,
    by changing a setting, or by a job that fails. It is replaced in one case: a job made the same stretch again and
    the new result is safely on disk, as with "render again" at all times. The new one was made under the rule
    that kept the old one out, so it counts under every setting the old one counted under: switching the rule off
    again finds nothing missing and makes nothing again."""
    project, info, index = make(make_project, film)
    first = go(project, info, index, engine())
    as_before_preview_3(first)
    before = files(first)
    project.process.strict_input = True
    assert files(look(project, info)) == before
    again = go(project, info, index, engine(), (0, 16))
    after = files(again)
    stretch = lambda name: name.split("-")[:4]  # noqa: E731 - the run it belongs to and the frames it holds
    replaced = {k for k in before if k not in after}
    new = {k for k in after if k not in before}
    assert replaced and sorted(map(stretch, replaced)) == sorted(map(stretch, new)), "one for one, the same stretch"
    assert {k: v for k, v in after.items() if k not in new} == {k: v for k, v in before.items() if k not in replaced}
    assert all(int(stretch(k)[2]) < 16 for k in replaced), "only what the job made again"
    project.process.strict_input = False
    found = look(project, info)
    assert found.pieces[0].ready.all() and found.kept_out() == {}
    seen = engine()
    assert go(project, info, index, seen).summary.frames_reused == N and not seen.given
