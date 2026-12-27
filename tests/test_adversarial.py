"""The last look at this phase's corrections, against the grain: for each finding one way it could still fail that
neither the audit nor the reviews had described. Each was thought of first and then tried. They hold, and stay here so
that they go on holding. (A way that did not hold would have been a finding, and is in tests/test_review_paths.py.)"""

import os
import sys
from pathlib import Path

import pytest

import cleanframe.pipeline.export as exporter
from cleanframe.desk.keep import Keep, wrong
from cleanframe.desk.queue import Queue
from cleanframe.media import FrameReader, probe
from cleanframe.media.writer import ENCODERS, supports
from cleanframe.pipeline.composite import Compositor
from cleanframe.pipeline.export import PublishError
from cleanframe.project import ExportSettings

from .test_baseline_enforcement import outcome, tool, trusted  # noqa: F401
from .test_cache_policy import bridged, look  # noqa: F401
from .test_diagnostics_truth import consistent, made, record
from .test_export_integrity import healthy, quiet, run  # noqa: F401
from .test_input_integrity import film, lose  # noqa: F401
from .test_queue import (
    Bench,
    ask,
    project,  # noqa: F401
)
from .test_queue_identity import export as asked_export
from .test_report import detail, states


# -- CF-08: can another window take away what makes this one's queue "saved"?
def test_k01_another_window_that_tidies_leaves_this_windows_copies(tmp_path, desk, project):  # noqa: F811
    """Two windows keep their lists in one folder. One of them finishes its work, takes its job off the list and
    closes, which tidies the folder. The other one's job still has its copy, and still says so truthfully."""
    desk()
    folder = tmp_path / "queue"
    mine, theirs = (Queue(Bench(), tmp_path / name, Keep(folder)) for name in ("window 1", "window 2"))
    for q in (mine, theirs):
        q.held = "Not now."
    job = mine.add(ask(project), project)
    assert mine.save() and mine.persistence()["state"] == "saved"
    other = theirs.add(ask(project, ranges=[(5, 9)]), project)
    assert theirs.save() and theirs.persistence()["state"] == "saved"
    kept = folder / job.snapshot["name"]
    theirs.remove(other.id)
    theirs.save()
    theirs.close()
    assert kept.is_file() and not wrong(kept, job.snapshot), "the other window's tidying took nothing of this one's"
    assert mine.save() and mine.persistence()["state"] == "saved" and not mine.persistence()["at_risk"]
    mine.close()


# -- CF-09: does an export that is not strict about input blend a result that the distance keeps out?
def test_k02_an_export_does_not_blend_what_the_distance_keeps_out(bridged, lose):  # noqa: F811
    """B17 is about strict input. The other setting, on the same way: the limit is lowered after the result was
    made, and the export is asked for with the usual (not strict) input."""
    lost = list(range(40, 51))
    made_from, info, index, job = bridged(lost, limit=6)
    made_from.process.stand_in_limit = 3
    found = look(made_from, info)
    kept_out = sorted(i for frames in found.kept_out().values() for i in frames)
    assert 45 in kept_out
    compositor = Compositor(found.pieces, strict=True)  # As the engine makes it for every export.
    assert compositor.first_gap() == kept_out[0], "the export finds the frames unfinished, and does not blend them"
    assert not any(compositor.state(i)[0] for i in kept_out)


# -- CF-10: leave to replace, and the name cannot be replaced
def test_k03_leave_to_replace_does_not_cost_the_video_when_replacing_fails(healthy, tmp_path):  # noqa: F811
    """With leave, the name is taken by ``os.replace``. Where that fails (here: a folder has the name), the video is
    complete and checked like any other, and must be kept like any other."""
    target = tmp_path / "out.mp4"
    target.mkdir()
    (target / "theirs.txt").write_text("theirs")
    with pytest.raises(PublishError) as caught:
        run(healthy, target, replace=True)
    kept = Path(caught.value.details["kept"])
    assert kept.is_file() and ".finished-" in kept.name and len(probe(kept)[1]) == len(probe(healthy)[1])
    assert (target / "theirs.txt").read_text() == "theirs" and sorted(p.name for p in tmp_path.iterdir()) == sorted(
        [kept.name, "out.mp4"])


@pytest.mark.skipif(os.name != "nt", reason="names that differ only in capitals are one name on Windows alone")
def test_k03_the_same_name_in_other_capitals_is_not_replaced(healthy, tmp_path):  # noqa: F811
    (tmp_path / "Out.MP4").write_bytes(b"theirs")
    done = run(healthy, tmp_path / "out.mp4")
    assert (tmp_path / "Out.MP4").read_bytes() == b"theirs" and Path(done.path).name.lower() == "out (2).mp4"
    assert sorted(p.name.lower() for p in tmp_path.iterdir()) == ["out (2).mp4", "out.mp4"]


# -- CF-11: two jobs that are not the same, for one file spelled two ways
def test_k04_one_file_spelled_two_ways_is_one_name(tmp_path, desk, project):  # noqa: F811
    """The identity holds the target as it was asked for. Two different exports to the same file, one of them through
    another spelling of the folder, must still not both be given that file, and the second gets no leave to replace."""
    desk()
    q = Queue(Bench(), tmp_path / "window", Keep(tmp_path / "queue"))
    q.held = "Not now."
    (tmp_path / "out").mkdir()
    first = q.add(asked_export(project, tmp_path / "out"), project)
    again = asked_export(project, tmp_path / "out" / ".." / "out", clean=False, replace=True)
    second = q.add(again, project)
    assert second is not first and len(q.tasks) == 2
    assert os.path.normcase(os.path.abspath(second.target)) != os.path.normcase(os.path.abspath(first.target))
    assert Path(second.target).name == "out (2).mp4" and not second.replace
    q.close()


# -- CF-12: a part of a video, with frames missing in it
def test_k05_the_report_of_a_part_speaks_of_the_part(healthy, tmp_path, monkeypatch):  # noqa: F811
    """"Every frame asked for" has to mean the frames of the part. A count against the whole video would make a
    part with nothing missing look short, or one with frames missing look whole."""
    report = consistent(made(healthy, tmp_path / "part.mp4", span=(10, 40)))
    assert states(report)["source"] == "passed"
    assert detail(report, "source") == "All 30 frames asked for, counted as the video was read."
    frames = FrameReader.frames  # A part is read this way. The third frame that is lost is outside the part.
    monkeypatch.setattr(FrameReader, "frames", lambda self, a=0, b=None: (
        (i, f) for i, f in frames(self, a, b) if Path(self.info.path) != healthy or i not in (20, 21, 70)))
    task = made(healthy, tmp_path / "short.mp4", span=(10, 40), recover=True)
    report = consistent(task)
    assert states(report)["source"] == "completed with warnings"
    assert detail(report, "source").startswith("28 of 30 frames asked for. Frames 21 to 22 could not be read")
    assert record(task)["counts"] == {"asked_for": 30, "decoded": 28, "given_to_encoder": 28, "in_file": 28}
    assert not [c for c in report["checks"] if c["state"] == "passed" and "of 30" in c["detail"]]


# -- CF-13: do the new checks of a finished file refuse what a healthy encoder writes?
@pytest.fixture(scope="module")
def healthy_at_720p(tmp_path_factory):
    from cleanframe.evaluation import synth

    return synth.write_video(tmp_path_factory.mktemp("hd") / "healthy.mp4",
                             synth.moving_camera(30, 720, 1280, speed=2, seed=3), fps=24)


@pytest.mark.parametrize("encoder, suffix", [(e.id, s) for e in ENCODERS for s in (".mp4", ".mkv", ".webm")
                                             if s in e.containers])
def test_k06_every_encoder_and_container_passes_the_checks_of_its_own_file(healthy, tmp_path, encoder, suffix,  # noqa: F811
                                                                           request):
    """The check counts the pictures of the new file, decoded and stored, and asks for each a time of its own, in
    order. Codecs store pictures in another order, keep pictures that are never shown, or pack two into one piece.
    None of that is a fault, and none may be taken for one."""
    import av

    kind = next(e for e in ENCODERS if e.id == encoder)
    if kind.hardware:  # An encoder of a graphics card has a smallest picture, and the usual test video is below it.
        healthy = request.getfixturevalue("healthy_at_720p")
    info, index = probe(healthy)
    with av.open(str(healthy)) as c:
        pix_fmt = c.streams.video[0].codec_context.pix_fmt
    if encoder not in av.codecs_available or not supports(encoder, pix_fmt, (info.width, info.height)):
        pytest.skip(f"{encoder} cannot write a video of this size and kind on this computer, and says so if asked")
    quality = "high" if "high" in kind.quality else next(iter(kind.quality))
    done = exporter.export(info, index, None, tmp_path / f"out{suffix}", ExportSettings(encoder, quality), quiet)
    n = len(probe(healthy)[1])
    assert done.frames == n and done.integrity["state"] == "passed", done.integrity
    assert {k: v for k, v in done.integrity["checks"].items() if v not in ("passed", "not applicable")} == {}
    assert len(probe(Path(done.path))[1]) == n and not probe(Path(done.path))[0].warnings


# -- CF-14: a comparison of nothing with something
def test_k07_a_plan_without_cases_is_not_a_comparison(trusted, tmp_path):  # noqa: F811
    """Every planned case judged, when no case is planned, is true and worth nothing. A plan that names nothing
    that exists does not start, says why, ends with another code than 0 and leaves no record that could be read as
    a run."""
    import subprocess

    from .test_baseline_enforcement import TOOL

    done = subprocess.run([sys.executable, str(TOOL), str(tmp_path / "run"), "--scenarios", "no_such_scene",
                           "--engines", "opencv", "--sizes", "180p", "--frames", "8", "--baseline", str(trusted)],
                          env=dict(os.environ), capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert done.returncode != 0 and "Not known: no_such_scene" in done.stderr, (done.returncode, done.stderr[-600:])
    assert "passed" not in done.stdout.lower() and not (tmp_path / "run" / "results.json").exists()
