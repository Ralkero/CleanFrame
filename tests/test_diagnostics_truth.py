"""CF-12: one record says how an export went, and everything that tells a person about it reads that record.

No check is called passed for something else than it looked at, a report is never better than the export's own
record, and what the checks rest on (counted, every frame, a sample, measured, nothing) is said. Numbers as in the
list of the audit (E01 … E24)."""

# ruff: noqa: F811  (fixtures of other test files are used by their names)
import json
from dataclasses import asdict
from pathlib import Path

import av
import pytest

import cleanframe.pipeline.export as exporter
from cleanframe.desk import previews
from cleanframe.desk import report as reporting
from cleanframe.desk.queue import DONE, FAILED, STOPPED, Task
from cleanframe.evaluation import synth
from cleanframe.media import probe
from cleanframe.pipeline import diagnostics, integrity
from cleanframe.pipeline.export import export
from cleanframe.pipeline.integrity import (
    FAILED as BAD,
)
from cleanframe.pipeline.integrity import (
    INCONCLUSIVE,
    NOT_APPLICABLE,
    NOT_PERFORMED,
    PASSED,
    WARNINGS,
    Frames,
    IntegrityError,
)
from cleanframe.project import ExportSettings

from .clips import clicks, film
from .test_export_integrity import healthy, numbered, quiet  # noqa: F401
from .test_export_integrity import lose as lose_frames
from .test_input_integrity import CUT, N, Seeing, go, lose, make  # noqa: F401
from .test_input_integrity import film as scenes_film  # noqa: F401
from .test_report import detail, states, task_of

NEW = hasattr(integrity, "findings")  # The audited version put the record into words in the report itself.
EXPORT = ("source", "decoding", "frames", "order", "timing", "pictures", "size", "sound", "subtitles", "chapters",
          "publication", "recovery")


def made(source, target, span=None, settings=None, **more) -> Task:
    """An export, as the queue holds it afterwards: done with its record, or failed with what was found so far."""
    info, index = probe(source)
    task = Task("export", f"Export of {Path(source).name}", "p", Path(source).name, target=str(target), clean=False,
                recover=more.get("recover", False), settings={"encoder": "", "quality": "very_high"})
    try:
        done = export(info, index, None, target, settings or ExportSettings(quality="very_high"), quiet, span, **more)
    except IntegrityError as exc:
        task.state, task.error, task.hint, task.details = FAILED, str(exc), exc.hint, exc.details
        return task
    result = asdict(done)
    task.state = DONE
    task.reply = {**result, "diagnostics": diagnostics.collect(
        "export", info, index, [span or (0, len(index))], export=result)}
    return task


def record(task) -> dict:
    return task.reply["integrity"] if task.state == DONE else task.details


def consistent(task) -> dict:
    """Every form in which the job is told agrees with the record, and none is better. Returns the report."""
    report, rec = reporting.make(task), record(task)
    order = list(integrity.WORST_FIRST) if NEW else [BAD, WARNINGS, INCONCLUSIVE, PASSED]
    if task.state == DONE:
        assert report["state"] == rec["state"], "the report and the export's own record say the same"
    for check in report["checks"]:
        if check["key"] in rec.get("checks", {}):
            assert check["state"] == rec["checks"][check["key"]], check
    assert order.index(report["state"]) <= min(
        (order.index(c["state"]) for c in report["checks"] if c["state"] in order), default=9)
    text, data = reporting.text(report), json.loads(reporting.as_json(report))
    assert f"Result: {reporting.LABEL[report['state']]}" in text and data["state"] == report["state"]
    assert [(c["key"], c["state"], c["detail"]) for c in data["checks"]] == [
        (c["key"], c["state"], c["detail"]) for c in report["checks"]]
    for check in report["checks"]:
        assert f"  {check['title']}: {reporting.LABEL[check['state']]}" in text
    return report


# -- E01, E02: nothing wrong
def test_e01_a_healthy_strict_export(healthy, tmp_path):
    task = made(healthy, tmp_path / "out.mp4")
    report, rec = consistent(task), record(task)
    assert report["state"] == PASSED and previews.qualified(task.reply) == ""
    assert {k: states(report)[k] for k in EXPORT} == {
        "source": PASSED, "decoding": PASSED, "frames": PASSED, "order": PASSED, "timing": PASSED, "pictures": PASSED,
        "size": PASSED, "sound": PASSED, "subtitles": NOT_APPLICABLE, "chapters": NOT_APPLICABLE,
        "publication": PASSED, "recovery": NOT_APPLICABLE}
    assert rec["counts"] == {"asked_for": 100, "decoded": 100, "given_to_encoder": 100, "in_file": 100}
    assert rec["recovery"] == {"chosen": False, "used": []} and rec["read_to_the_end"]
    assert "Counted: asked for 100, decoded 100, given to the encoder 100, in the file 100" in reporting.text(report)


def test_e02_recovery_that_was_chosen_and_not_needed(healthy, tmp_path):
    task = made(healthy, tmp_path / "out.mp4", recover=True)
    report = consistent(task)
    assert report["state"] == PASSED and states(report)["recovery"] == PASSED
    assert detail(report, "recovery").startswith("Chosen, and not needed")
    assert record(task)["recovery"] == {"chosen": True, "used": []}


# -- E03 to E09: what reading the video brought
def test_e03_one_frame_is_missing(healthy, tmp_path, monkeypatch):
    lose_frames(monkeypatch, probe(healthy)[1], lost=[40])
    task = made(healthy, tmp_path / "out.mp4", recover=True)
    report, rec = consistent(task), record(task)
    assert report["state"] == WARNINGS and states(report)["source"] == WARNINGS
    assert detail(report, "source") == ("99 of 100 frames asked for. Frame 41 could not be read and is not in the "
                                        "file.")
    assert states(report)["frames"] == PASSED
    assert detail(report, "frames") == "99 frames given to the encoder, 99 counted in the file."
    assert rec["counts"] == {"asked_for": 100, "decoded": 99, "given_to_encoder": 99, "in_file": 99}
    assert rec["recovery"]["used"] == ["missing"] and states(report)["recovery"] == WARNINGS
    assert "Frames that are missing leave a gap" in detail(report, "timing")
    assert previews.qualified(task.reply) == "Saved with frames missing"
    # What the audit saw: a passed check that speaks of the frames of the video with one of them gone.
    for check in report["checks"]:
        if check["state"] == PASSED:
            assert "of 100" not in check["detail"] and "asked for" not in check["title"], check


def test_e04_frames_are_missing_in_several_places(healthy, tmp_path, monkeypatch):
    lost = [3, 4, 5, 40, 77, 78, 99]
    lose_frames(monkeypatch, probe(healthy)[1], lost=lost)
    task = made(healthy, tmp_path / "out.mp4", recover=True)
    report = consistent(task)
    assert states(report)["source"] == WARNINGS and detail(report, "source") == (
        "93 of 100 frames asked for. Frames 4 to 6, 41, 78 to 79, 100 could not be read and are not in the file.")
    assert record(task)["missing"] == [[3, 6], [40, 41], [77, 79], [99, 100]] and record(task)["missing_count"] == 7
    assert "Missing: frames 4 to 6, 41, 78 to 79, 100" in reporting.text(report)


def refuse_once(monkeypatch):
    """The decoder refuses one piece of the file that holds no picture of its own. Every frame still comes."""
    real, state = exporter._decoded, {}

    def decoded(packet):
        frames = real(packet)
        if not frames and not state:
            state["done"] = True
            raise av.error.InvalidDataError(1094995529, "Invalid data found when processing input")
        return frames

    monkeypatch.setattr(exporter, "_decoded", decoded)
    return state


def test_e05_a_damaged_piece_and_every_frame_there(healthy, tmp_path, monkeypatch):
    """The audit's first case: the export said "completed with warnings", the report "passed" and "not needed"."""
    state = refuse_once(monkeypatch)
    task = made(healthy, tmp_path / "out.mp4", recover=True)
    assert state, "the piece was refused"
    report, rec = consistent(task), record(task)
    assert rec["state"] == WARNINGS == report["state"] and rec["damaged_pieces"] == 1 and rec["missing_count"] == 0
    assert states(report)["source"] == PASSED and states(report)["decoding"] == WARNINGS
    assert detail(report, "decoding") == ("1 damaged piece of the file was refused by the decoder; every frame asked "
                                          "for came all the same.")
    assert states(report)["recovery"] == WARNINGS and rec["recovery"]["used"] == ["damaged"]
    assert detail(report, "recovery") == "Chosen, and used: damaged pieces of the file were passed over."
    assert previews.qualified(task.reply) == "Saved, with warnings", "not \"with frames missing\": none is"
    assert any("1 damaged piece of the video was refused by the decoder; every frame still came." in n
               for n in task.reply["notes"])


@pytest.mark.parametrize("fault,key,words", [
    pytest.param({"twice": [30, 31]}, "repeated", "Frames 31 to 32 came a second time.", id="e06 twice"),
    pytest.param({"late": [50]}, "late", "Frame 51 came after later ones.", id="e07 late")])
def test_e06_e07_frames_twice_and_out_of_order(healthy, tmp_path, monkeypatch, fault, key, words):
    lose_frames(monkeypatch, probe(healthy)[1], **fault)
    task = made(healthy, tmp_path / "out.mp4", recover=True)
    report, rec = consistent(task), record(task)
    assert states(report)["decoding"] == WARNINGS and detail(report, "decoding") == words
    assert rec["recovery"]["used"] == [k for k in ("missing", key) if rec[k if k != "missing" else "missing_count"]]
    assert report["state"] == WARNINGS and states(report)["recovery"] == WARNINGS
    if key == "repeated":
        assert states(report)["source"] == PASSED and rec["counts"]["decoded"] == 102
        assert rec["counts"]["given_to_encoder"] == 100 == rec["counts"]["in_file"]
    else:
        assert states(report)["source"] == WARNINGS, "a frame that comes too late is left out"


def strange(monkeypatch, index, untimed=(), elsewhere=()):
    """Pictures come with no time, or with a time that is none of the video's."""
    real = exporter._decoded
    step = int(index.pts[1] - index.pts[0])

    def decoded(packet):
        out = []
        for frame in real(packet):
            i = index.lookup(frame.pts)
            if i in untimed:
                frame.pts = None
            elif i in elsewhere:
                frame.pts = int(index.pts[-1]) + step * 1000 + 1
            out.append(frame)
        return out

    monkeypatch.setattr(exporter, "_decoded", decoded)


def test_e08_pictures_without_a_time_of_the_video(healthy, tmp_path, monkeypatch):
    strange(monkeypatch, probe(healthy)[1], untimed=[20], elsewhere=[60, 61])
    task = made(healthy, tmp_path / "out.mp4", recover=True)
    report, rec = consistent(task), record(task)
    assert (rec["untimed"], rec["strangers"], rec["missing_count"]) == (1, 2, 3)
    assert states(report)["decoding"] == WARNINGS
    assert detail(report, "decoding") == ("2 pictures came with a time that is none of the video's; 1 picture came "
                                          "without a time.")
    assert "strangers" in rec["recovery"]["used"] and states(report)["source"] == WARNINGS
    assert any("3 pictures came without a time of the video and were left out." in n for n in task.reply["notes"])


def test_e08_in_strict_mode_they_are_frames_that_are_missing(healthy, tmp_path, monkeypatch):
    strange(monkeypatch, probe(healthy)[1], untimed=[20])
    task = made(healthy, tmp_path / "out.mp4")
    report = consistent(task)
    assert task.state == FAILED and report["state"] == BAD and not (tmp_path / "out.mp4").exists()
    assert states(report)["source"] == BAD and "Frame 21 could not be read" in detail(report, "source")
    assert states(report)["decoding"] == BAD and "1 picture came without a time" in detail(report, "decoding")
    assert {states(report)[k] for k in ("frames", "order", "timing", "pictures", "size", "publication")} == {
        NOT_PERFORMED}


def test_e09_several_things_at_once(healthy, tmp_path, monkeypatch):
    index = probe(healthy)[1]
    state = refuse_once(monkeypatch)
    lose_frames(monkeypatch, index, lost=[10, 11], twice=[30], late=[50])
    task = made(healthy, tmp_path / "out.mp4", recover=True)
    assert state
    report, rec = consistent(task), record(task)
    assert rec["recovery"]["used"] == ["missing", "repeated", "late", "damaged"]
    assert report["state"] == WARNINGS and states(report)["source"] == WARNINGS == states(report)["decoding"]
    said = detail(report, "decoding")
    for part in ("1 damaged piece of the file was refused by the decoder", "frame 31 came a second time",
                 "frame 51 came after later ones"):
        assert part in said, said
    assert "every frame asked for came" not in said
    told = detail(report, "recovery")
    assert told.startswith("Chosen, and used: 3 frames of the source could not be read and are not in the file: "
                           "frames 11 to 12, 51;")
    for measure in ("frames that came a second time were written once", "damaged pieces of the file were passed over"):
        assert measure in told
    assert len(task.reply["notes"]) >= 4


# -- E10, E16, E24: checks that failed or never ran
def test_e10_e24_a_frame_at_the_wrong_time(healthy, tmp_path, monkeypatch):
    """The file is there with every frame, and one of them is at another time. What came after that check did not
    run, and says so."""
    real = exporter.probe

    def probing(path, *a, **k):
        info, index = real(path, *a, **k)
        if ".exporting-" in Path(path).name:
            index.pts[50] += int(index.pts[1] - index.pts[0]) // 2
        return info, index

    monkeypatch.setattr(exporter, "probe", probing)
    task = made(healthy, tmp_path / "out.mp4")
    report = consistent(task)
    assert task.state == FAILED and report["state"] == BAD and not (tmp_path / "out.mp4").exists()
    assert [states(report)[k] for k in EXPORT[:5]] == [PASSED, PASSED, PASSED, PASSED, BAD]
    assert "Frame 51 moved by" in detail(report, "timing")
    for key in ("pictures", "size", "sound", "subtitles", "chapters", "publication"):
        assert states(report)[key] == NOT_PERFORMED, key
        assert detail(report, key) == "The export ended before this was looked at."


@pytest.mark.parametrize("state", [STOPPED, "interrupted", "waiting"])
def test_e16_an_export_that_ended_before_its_file_was_checked(state):
    task = Task("export", "Export “film.mp4”", "p", "film.mp4", target="C:/x/film.mp4", clean=False, state=state)
    report = reporting.make(task)
    assert report["state"] == NOT_PERFORMED
    for key in EXPORT[:-1]:
        assert states(report)[key] == NOT_PERFORMED and "ended before the file was checked" in detail(report, key)
    assert PASSED not in states(report).values()


def test_e24_nothing_passes_that_did_not_run():
    """Whatever is given, a check passes only if it was looked at: what reading showed is decided by what was
    counted, and everything else is "not performed" until somebody says otherwise."""
    frames = Frames(0, 10)
    assert set(frames.report()["checks"].values()) == {NOT_PERFORMED} and frames.report()["state"] == INCONCLUSIVE
    for i in range(10):
        frames.take(i)
    assert frames.report()["checks"]["source"] == NOT_PERFORMED, "all ten came, but reading has not ended"
    frames.end()
    rec = frames.report()
    assert {k for k, v in rec["checks"].items() if v == PASSED} == {"source", "decoding"}
    assert rec["state"] == INCONCLUSIVE
    said = {f["key"]: f for f in integrity.findings(rec)}
    assert {k for k, f in said.items() if f["state"] == PASSED} == {"source", "decoding"}
    for key in ("frames", "order", "timing", "pictures", "size", "sound", "subtitles", "chapters", "publication"):
        assert said[key]["state"] == NOT_PERFORMED and said[key]["detail"].startswith("The export ended before")
    # The facts cannot be talked over from outside.
    lossy = Frames(0, 10, mode="recover")
    for i in (0, 1, 2, 5):
        lossy.take(i)
    lossy.damaged = 1
    lossy.end()
    told = lossy.report({name: PASSED for name in integrity.CHECKS})
    assert told["checks"]["source"] == WARNINGS == told["checks"]["decoding"] and told["state"] == WARNINGS


# -- E11 to E15: the other tracks, and pictures that are copied
def test_e11_no_sound_track(tmp_path):
    source = synth.write_video(tmp_path / "mute.mp4", numbered(40), fps=24, audio=False)
    for span in (None, (5, 30)):
        task = made(source, tmp_path / f"out{span}.mp4", span)
        report = consistent(task)
        assert states(report)["sound"] == NOT_APPLICABLE and detail(report, "sound") == "There is none in this video."
        assert report["state"] == PASSED and record(task)["sound_compared"] == ""


def test_e12_sound_that_is_silent(tmp_path):
    source = film(tmp_path / "silent.mkv", tracks=[{"samples": clicks([], 4.0, 48000), "rate": 48000,
                                                    "codec": "aac"}])
    # A part: the sound is measured against the source where it can be heard, and here it cannot.
    part = made(source, tmp_path / "part.mkv", (25, 75))
    report, rec = consistent(part), record(part)
    assert states(report)["sound"] == INCONCLUSIVE and report["state"] == INCONCLUSIVE
    assert detail(report, "sound") == ("Its timing could not be measured: it is silent where CleanFrame listened, in "
                                       "the video too. Its pieces lie within the range.")
    assert rec["evidence"]["sound"]["kind"] == "silent" and rec["sound_compared"] == "not possible: it is silent"
    assert previews.qualified(part.reply) == "Saved; not everything could be checked"
    assert any(n == "Could not be checked: sound." for n in part.reply["notes"])
    assert "the sound against the source" not in part.reply["checked"]
    # The whole video: the sound is copied piece by piece, and that is all that is claimed.
    whole = made(source, tmp_path / "whole.mkv")
    report = consistent(whole)
    assert states(report)["sound"] == PASSED and report["state"] == PASSED
    assert "The pieces were counted in the file" in detail(report, "sound")
    assert detail(report, "sound").endswith("it was not listened to.")


def test_e13_sound_that_cannot_be_measured_on_one_of_two_tracks(tmp_path):
    loud = clicks([0.2, 1.2, 1.5, 2.0, 2.4, 2.9, 3.5], 4.0, 48000, hum=0.05)
    source = film(tmp_path / "two.mkv", tracks=[
        {"samples": loud, "rate": 48000, "codec": "aac"},
        {"samples": clicks([], 4.0, 48000), "rate": 48000, "codec": "aac"}])
    task = made(source, tmp_path / "part.mkv", (25, 75))
    report, rec = consistent(task), record(task)
    assert rec["evidence"]["sound"]["kind"] == "measured" and rec["evidence"]["sound"]["unmeasured"] == 1
    assert rec["evidence"]["sound"]["places"] >= 1
    assert states(report)["sound"] == INCONCLUSIVE, "one track was measured; the other one is not known"
    assert "1 track could not be measured" in detail(report, "sound") and "compared with the source" in detail(
        report, "sound")


def test_e13_sound_that_was_measured(tmp_path):
    loud = clicks([0.2, 1.2, 1.5, 2.0, 2.4, 2.9, 3.5], 4.0, 48000, hum=0.05)
    source = film(tmp_path / "one.mkv", tracks=[{"samples": loud, "rate": 48000, "codec": "aac"}])
    task = made(source, tmp_path / "part.mkv", (25, 75))
    report, rec = consistent(task), record(task)
    assert states(report)["sound"] == PASSED and report["state"] == PASSED
    assert rec["evidence"]["sound"]["kind"] == "measured" and rec["evidence"]["sound"]["unmeasured"] == 0
    assert "Listened to at" in detail(report, "sound") and "ms apart" in detail(report, "sound")
    assert "the sound against the source" in task.reply["checked"]


def test_e14_subtitles_are_counted_not_read(tmp_path):
    source = film(tmp_path / "subs.mkv", tracks=[{"samples": clicks([1.5], 4.0, 48000), "rate": 48000,
                                                  "codec": "aac"}],
                  subtitles=[[(0.1, 0.6, "one"), (1.5, 2.0, "two"), (2.8, 3.6, "three")]],
                  chapters=[(0, 2.0, "One"), (2.0, 4.0, "Two")])
    for span, pieces in ((None, "3"), ((25, 75), None)):
        task = made(source, tmp_path / f"out{bool(span)}.mkv", span)
        report, rec = consistent(task), record(task)
        assert states(report)["subtitles"] == PASSED and rec["evidence"]["subtitles"]["kind"] == "counted"
        said = detail(report, "subtitles")
        assert "That was counted; what they say was not compared." in said
        assert ("No subtitle reaches out of the range." in said) == bool(span)
        if pieces:
            assert f"({pieces})" in said
        assert states(report)["chapters"] == PASSED and "counted in the file" in detail(report, "chapters")
    dropped = made(source, tmp_path / "none.mkv", settings=ExportSettings(quality="very_high", keep_subtitles=False))
    assert states(consistent(dropped))["subtitles"] == NOT_APPLICABLE


def test_e15_pictures_that_are_copied(healthy, tmp_path):
    task = made(healthy, tmp_path / "copy.mp4", settings=ExportSettings(encoder="copy"))
    report, rec = consistent(task), record(task)
    assert states(report)["pictures"] == NOT_APPLICABLE and rec["evidence"]["pictures"] == {"kind": "copied"}
    assert detail(report, "pictures").startswith("The pictures were copied as they are in the video")
    assert rec["pictures_compared"] == 0 and report["state"] == PASSED
    assert states(report)["frames"] == PASSED and rec["counts"]["in_file"] == 100
    encoded = record(made(healthy, tmp_path / "made.mp4"))
    assert encoded["evidence"]["pictures"] == {"kind": "sampled", "compared": 8, "of": 100}


def test_a_sample_of_pictures_is_called_a_sample(healthy, tmp_path):
    report = consistent(made(healthy, tmp_path / "out.mp4"))
    assert detail(report, "pictures") == ("A sample: 8 of 100 pictures were compared, the first and the last among "
                                          "them. The other 92 were not looked at.")
    assert "every" not in detail(report, "pictures").lower()
    assert detail(report, "timing").startswith("The time of every frame was compared with the source")


# -- E17: a file that is finished and has no name
def test_e17_a_checked_file_that_could_not_be_named(healthy, tmp_path, monkeypatch):
    def refuse(partial, out):
        raise PermissionError(13, "Permission denied", str(out))

    monkeypatch.setattr(exporter, "_place", refuse)
    info, index = probe(healthy)
    with pytest.raises(exporter.PublishError) as caught:
        export(info, index, None, tmp_path / "out.mp4", ExportSettings(quality="very_high"), quiet, replace=False)
    d = caught.value.details
    task = Task("export", "Export “out.mp4”", "p", "healthy.mp4", target=str(tmp_path / "out.mp4"), clean=False,
                state=FAILED, error=str(caught.value), hint=caught.value.hint,
                details={k: d[k] for k in ("kept", "target", "publication", "reason", "left")},
                finished={"file": d["kept"], "expect": d["expect"], "result": d["result"], "diagnostics":
                          diagnostics.collect("export", info, index, [(0, 100)], export=d["result"])})
    report = reporting.make(task)
    assert report["state"] == BAD and report["recorded"]
    assert states(report)["publication"] == BAD
    assert detail(report, "publication") == (
        "The file is finished and checked, and could not be given its name: Permission denied. It was kept as "
        f"“{Path(d['kept']).name}”.")
    for key in ("source", "decoding", "frames", "order", "timing", "pictures", "size", "sound"):
        assert states(report)[key] == PASSED, "what was found of the file stands"
        assert "Permission denied" not in detail(report, key), "and the failure is told once, where it belongs"
    rec = d["result"]["integrity"]
    assert rec["state"] == BAD and rec["checks"]["publication"] == BAD
    # Saved later: the same record, with what has happened since.
    later = integrity.published(rec, "wanted.mp4", "wanted.mp4", later=True)
    assert later["state"] == PASSED and {f["key"]: f for f in integrity.findings(later)}["publication"]["detail"] == (
        "Saved later, without making anything again. Saved as “wanted.mp4”.")


def test_a_numbered_name_is_part_of_the_record(healthy, tmp_path):
    (tmp_path / "out.mp4").write_text("mine")
    info, index = probe(healthy)
    done = export(info, index, None, tmp_path / "out.mp4", ExportSettings(quality="very_high"), quiet, replace=False)
    said = {f["key"]: f for f in integrity.findings(done.integrity, done=True)}["publication"]
    assert said["state"] == PASSED and said["detail"] == (
        "Saved as “out (2).mp4”, because there already was a “out.mp4”.")


# -- E18, E19: a quick look at one frame
def test_e18_a_frame_check_in_which_another_frame_stood_in(make_project, scenes_film, lose):
    project, info, index = make(make_project, scenes_film)
    lose(index, [41])
    job = go(project, info, index, Seeing(window=16, overlap=4), (40, 41), quick=True)
    task = task_of(job, "frame", [(40, 41)], quick=True)
    report = reporting.make(task)
    assert report["state"] == WARNINGS and states(report) == {"job": PASSED, "reconstruction": WARNINGS}
    said = detail(report, "reconstruction")
    assert "1 frame around it could not be read" in said and "frame 42 was given frame" in said
    assert "never exported" in said and "(in a result made earlier)" not in said
    assert "Stand-in: " in reporting.text(report)


def test_e19_a_frame_check_that_shows_a_picture_made_earlier(make_project, scenes_film, lose):
    """The picture is there from the first look. The second look makes nothing, and still says what it is."""
    project, info, index = make(make_project, scenes_film)
    lose(index, [41])
    first = go(project, info, index, Seeing(window=16, overlap=4), (40, 41), quick=True)
    assert first.summary.frames_rendered == 1
    again = go(project, info, index, Seeing(window=16, overlap=4), (40, 41), quick=True)
    assert again.summary.frames_rendered == 0 and again.summary.frames_reused == 1
    report = reporting.make(task_of(again, "frame", [(40, 41)], quick=True))
    assert report["state"] == WARNINGS and states(report)["reconstruction"] == WARNINGS
    said = detail(report, "reconstruction")
    assert "frame 42 was given frame" in said and "(in a result made earlier)" in said
    (told,) = [s for s in again.summary.stand_ins if s["requested"] == 41]
    assert told["made"] == "earlier" and told["reason"]


def test_e19_a_frame_check_over_a_finished_result(make_project, scenes_film, lose):
    project, info, index = make(make_project, scenes_film)
    lose(index, [41])
    go(project, info, index, Seeing(window=16, overlap=4))
    look = go(project, info, index, Seeing(window=16, overlap=4), (40, 41), quick=True)
    assert look.summary.frames_rendered == 0
    report = reporting.make(task_of(look, "frame", [(40, 41)], quick=True))
    assert states(report)["reconstruction"] == WARNINGS and "(in a result made earlier)" in detail(
        report, "reconstruction")
    clean = go(project, info, index, Seeing(window=16, overlap=4), (5, 6), quick=True)
    assert states(reporting.make(task_of(clean, "frame", [(5, 6)], quick=True)))["reconstruction"] == PASSED


# -- E20: records written by earlier versions
def old_record(**more) -> dict:
    """As 0.4.0-preview.3 wrote it."""
    checks = {"frames": "passed", "order": "passed", "timing": "passed", "pictures": "passed", "size": "passed",
              "sound": "passed", "subtitles": "not applicable", "chapters": "not applicable"}
    return {"mode": "strict", "state": "passed", "first": 0, "expected": 12, "written": 12, "missing": [],
            "missing_count": 0, "repeated": [], "late": [], "strangers": 0, "damaged_pieces": 0, "kept": [[0, 12]],
            "read_to": 12, "checks": checks, "timing_ms": 0.0, "shift_ms": 0.0, "pictures_compared": 8,
            "sound_compared": "by counting its pieces"} | more


def old_task(rec: dict) -> Task:
    export_ = {"encoder": "libx264", "frames": rec["written"], "size": 1000, "integrity": rec, "file": "old.mp4",
               "checked": [], "notes": []}
    return Task("export", "Export “old.mp4”", "p", "old.mp4", target="C:/x/old.mp4", clean=False, state=DONE,
                recover=rec["mode"] == "recover",
                reply={"path": "C:/x/old.mp4", "integrity": rec, "diagnostics": {"format": 1, "export": export_}})


def test_e20_an_old_record_is_read_for_what_it_says():
    report = reporting.make(old_task(old_record()))
    assert report["state"] == PASSED
    assert states(report)["source"] == PASSED and states(report)["decoding"] == PASSED
    assert states(report)["publication"] == PASSED and detail(report, "publication") == (
        "The job ended with the file saved.")
    assert detail(report, "sound") == "Compared by counting its pieces."


def test_e20_an_old_record_with_a_damaged_piece_is_not_passed():
    """What the audit reproduced, as a record that is already on somebody's disk."""
    rec = old_record(mode="recover", state="completed with warnings", damaged_pieces=1)
    report = reporting.make(old_task(rec))
    assert report["state"] == WARNINGS and states(report)["decoding"] == WARNINGS
    assert states(report)["recovery"] == WARNINGS and "not needed" not in detail(report, "recovery")
    assert previews.qualified({"integrity": rec}) == "Saved, with warnings"


def test_e20_an_old_record_with_frames_missing():
    rec = old_record(mode="recover", state="completed with warnings", written=11, missing=[[5, 6]], missing_count=1,
                     kept=[[0, 5], [6, 12]])
    report = reporting.make(old_task(rec))
    assert states(report)["source"] == WARNINGS and states(report)["frames"] == PASSED
    assert detail(report, "source").startswith("11 of 12 frames asked for. Frame 6 could not be read")
    # No more than that version looked at: its list of frames, which could not show a picture stored twice.
    assert detail(report, "frames") == ("11 frames given to the encoder; the list of frames of the file had as many, "
                                        "as the version that made it counted them.")
    assert "could not show a picture that is stored twice" in detail(report, "order")
    assert not [c for c in report["checks"] if c["state"] == PASSED and "of 12" in c["detail"]]


def test_e20_what_an_old_record_cannot_say_is_inconclusive():
    rec = old_record(sound_compared="with the source")
    report = reporting.make(old_task(rec))
    assert states(report)["sound"] == INCONCLUSIVE and report["state"] == INCONCLUSIVE
    assert "did not record whether the sound could be measured" in detail(report, "sound")
    assert integrity.current(rec)["checks"]["publication"] == INCONCLUSIVE, "nobody said that the job ended well"
    assert integrity.current(old_record(state="failed"), done=True)["state"] == "failed", "never better than it was"
    assert integrity.current(rec)["from_format"] == 1 and "format" not in rec, "and the old record is left as it is"


def test_e20_a_job_without_any_record():
    task = Task("export", "Export “old.mp4”", "p", "old.mp4", target="C:/x/old.mp4", clean=False, state=DONE,
                reply={"path": "C:/x/old.mp4"})
    report = reporting.make(task)
    assert report["state"] == INCONCLUSIVE and not report["recorded"]
    for key in EXPORT[:-1]:
        assert states(report)[key] == INCONCLUSIVE and "did not record its checks" in detail(report, key)


# -- E21, E22: lists that are longer than the window shows
def test_e21_more_stand_ins_than_are_listed(make_project, scenes_film, lose, tmp_path, monkeypatch):
    monkeypatch.setattr(diagnostics, "MOST", 10)
    monkeypatch.setattr(reporting, "MOST", 10)
    project, info, index = make(make_project, scenes_film)
    lost = [i for i in range(2, N - 2) if i % 2 and abs(i - CUT) > 1]
    lose(index, lost)
    job = go(project, info, index, Seeing(window=16, overlap=4))
    assert len(lost) > 10
    file = tmp_path / "queue" / "abcd1234.records"
    d = diagnostics.collect("reconstruct", info, index, [(0, N)], job=job, summary=job.summary, records=file)
    task = Task("preview", "Preview", "p", "film.mp4", names=["Area 1"], engines=["propainter"], ranges=[(0, N)],
                state=DONE, reply={"summary": asdict(job.summary), "diagnostics": d})
    listed = d["reconstruction"]["stand_ins"]
    assert listed["count"] >= len(lost) and len(listed["listed"]) == 10 and len(json.dumps(d)) < 40_000
    assert d["complete"]["file"] == str(file) and d["complete"]["why_not"] == "" and file.is_file()
    assert "stand_ins" in d["complete"]["lists"]
    report = reporting.make(task)
    assert reporting.cut_lists(report)[0] == "stand-ins"
    # The window says where the rest is; a saved report has it.
    shown, saved = reporting.text(report), reporting.text(report, True)
    assert "The whole lists were kept. A report saved as a file has them" in shown
    assert shown.count("Stand-in: ") == 10 and saved.count("Stand-in: ") == 10 + listed["count"]
    for i in lost:
        assert f"frame {i + 1} was given frame" in saved, i
    data = json.loads(reporting.as_json(report))["complete_records"]
    assert data["available"] and len(data["stand_ins"]) == listed["count"]
    assert sorted({s["requested"] for s in data["stand_ins"]}) == lost
    (area,) = data["areas"].values()
    assert [i for a, b in area["stood_in_frames"] for i in range(a, b)] == lost
    assert sorted({i for i, _ in area["stood_in"]}) == lost
    # Gone, or never kept: said, and nothing is made up.
    file.unlink()
    assert "The whole lists are not to be had." in reporting.text(reporting.make(task), True)
    gone = json.loads(reporting.as_json(reporting.make(task)))["complete_records"]
    assert gone["available"] is False and "cannot be read any more" in gone["why_not"]
    unkept = diagnostics.collect("reconstruct", info, index, [(0, N)], job=job, summary=job.summary)
    assert unkept["complete"]["file"] == "" and unkept["complete"]["why_not"]
    older = {k: v for k, v in d.items() if k != "complete"}
    task.reply = {"diagnostics": older}
    assert json.loads(reporting.as_json(reporting.make(task)))["complete_records"] == {
        "cut_off_in_the_report": reporting.cut_lists(report), "available": False, "why_not": "They were not kept."}


def test_e21_a_report_in_which_nothing_is_cut_has_no_file(make_project, scenes_film, lose, tmp_path):
    project, info, index = make(make_project, scenes_film)
    lose(index, [41])
    job = go(project, info, index, Seeing(window=16, overlap=4))
    file = tmp_path / "abcd1234.records"
    d = diagnostics.collect("reconstruct", info, index, [(0, N)], job=job, summary=job.summary, records=file)
    assert "complete" not in d and not file.exists()
    task = Task("preview", "Preview", "p", "film.mp4", ranges=[(0, N)], state=DONE, reply={"diagnostics": d})
    assert json.loads(reporting.as_json(reporting.make(task)))["complete_records"] == {
        "available": True, "nothing_was_cut_off": True}
    assert "LISTS THAT ARE CUT OFF" not in reporting.text(reporting.make(task), True)


def test_e22_more_missing_places_than_fit_a_line(tmp_path, monkeypatch):
    source = synth.write_video(tmp_path / "long.mp4", numbered(150), fps=24)
    lost = list(range(11, 150, 2))
    lose_frames(monkeypatch, probe(source)[1], lost=lost)
    task = made(source, tmp_path / "out.mp4", recover=True)
    report, rec = consistent(task), record(task)
    assert len(rec["missing"]) == len(lost) == 70 > 60 and rec["missing_count"] == 70
    assert "and 58 more places" in detail(report, "source"), "the window shows the first ones and counts the rest"
    text = reporting.text(report)
    line = next(x for x in text.splitlines() if x.startswith("  Missing: "))
    assert "more places" not in line and line.count(",") == 69 and line.endswith(", 150")
    data = json.loads(reporting.as_json(report))
    assert data["export"]["integrity"]["missing"] == [[i, i + 1] for i in lost]
    assert data["complete_records"] == {"available": True, "nothing_was_cut_off": True}


# -- E23: the engine, the queue, the sheet, the text and the data
def test_e23_everything_says_the_same(desk, healthy, tmp_path, monkeypatch):
    from cleanframe.worker import Worker

    d = desk(healthy)
    work, q = d.s.work, d.s.work.queue
    state = refuse_once(monkeypatch)
    lose_frames(monkeypatch, d.s.index, lost=[40])
    project = d.s.project()
    project.save(tmp_path / "p.cleanframe")
    reply = Worker(lambda m: None).do_export(
        {"project": str(tmp_path / "p.cleanframe"), "target": str(tmp_path / "out.mp4"), "clean": False,
         "recover": True, "replace": False}, type("R", (), {"__call__": lambda *a: None, "status": lambda *a, **k: None,
                                                            "event": lambda *a, **k: None, "rested": 0.0})())
    assert state
    rec = reply["integrity"]
    assert rec == reply["diagnostics"]["export"]["integrity"], "the engine sends one record, twice the same"
    assert rec["state"] == WARNINGS and rec["checks"]["publication"] == PASSED
    task = Task("export", "Export “out.mp4”", project.id, "healthy.mp4", target=str(tmp_path / "out.mp4"),
                clean=False, recover=True, state=DONE, reply=reply)
    q.tasks.append(task)
    q.changed.emit()
    (row,) = work.tasks
    assert row["qualified"] == "Saved with frames missing" == integrity.headline(rec) and row["partly"]
    assert row["warning"] == " ".join(reply["notes"]) and "Frame 41" in row["warning"].replace("frame 41", "Frame 41")
    work.show_report(task)
    shown = work.jobReport
    assert shown["state"] == rec["state"] and shown["label"] == "Completed with warnings"
    sheet = {c["key"]: (c["state"], c["detail"]) for c in shown["checks"]}
    assert {k: v[0] for k, v in sheet.items() if k in rec["checks"]} == rec["checks"]
    assert sheet == {f["key"]: (f["state"], f["detail"]) for f in [
        *[c for c in reporting.make(task)["checks"]]]}
    # A report says when it was written, to the second. The one the window shows and the one made here are compared
    # as written at the same moment: without that this failed whenever a second ended between the two (seen once, on
    # GitHub's Linux machine).
    report = {**reporting.make(task), "written_at": work._report["written_at"]}
    assert f"Result: {shown['label']}" in shown["text"] and shown["text"] == reporting.text(report)
    data = json.loads(reporting.as_json(report))
    assert data["state"] == rec["state"] and data["export"]["integrity"] == json.loads(json.dumps(rec))
    assert {c["key"]: (c["state"], c["detail"]) for c in data["checks"]} == sheet
    for key, (state_, said) in sheet.items():
        if key in EXPORT:
            assert f"{integrity.TITLES[key]}: {reporting.LABEL[state_]}. {said}" in shown["text"], key


# -- the classic window: the same record, the same words
def test_e23_the_classic_window_says_the_same(healthy, tmp_path, monkeypatch):
    """It has no queue and no report sheet. What it tells of a finished export is one box, and its title used to be
    "Export finished" whatever the export's record said."""
    from PySide6.QtWidgets import QApplication, QMessageBox

    from cleanframe.ui import window

    QApplication.instance() or QApplication([])
    shown = []
    monkeypatch.setattr(QMessageBox, "exec", lambda box: shown.append(
        (box.windowTitle(), box.icon(), box.text(), box.informativeText())) or 0)
    faults = pytest.MonkeyPatch()  # Of its own, so that taking the faults away leaves everything else in place.
    try:
        state = refuse_once(faults)
        lose_frames(faults, probe(healthy)[1], lost=[40])
        lossy = made(healthy, tmp_path / "lossy.mp4", recover=True)
    finally:
        faults.undo()
    assert state
    whole = made(healthy, tmp_path / "whole.mp4")
    for task in (lossy, whole):
        window.Window._exported(None, {**task.reply, "seconds": 1.0})
    (title, icon, text, detail), (title2, icon2, _, detail2) = shown
    assert title == "Saved with frames missing" == previews.qualified(lossy.reply)
    assert icon == QMessageBox.Icon.Warning and text == "Saved “lossy.mp4”."
    for note in lossy.reply["notes"]:
        assert note in detail
    assert "1 damaged piece" in detail and "frame 41" in detail
    assert (title2, icon2) == ("Export finished", QMessageBox.Icon.Information)
    assert "could not be read" not in detail2
