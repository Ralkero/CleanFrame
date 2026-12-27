"""Choosing in the window what an export contains."""

from pathlib import Path

import pytest

from cleanframe.media import probe
from cleanframe.project import ExportSettings, Project
from cleanframe.ui.dialogs import ExportDialog, Options

from .clips import clicks, film


def finish(d, seconds=60):
    d.until(lambda: not d.s.work.queue.running() and not d.s.work.queue.waiting(), seconds, "the queue")


def test_the_range_only_changes_when_asked_to(desk, clip, tmp_path, answers):
    d = desk(clip)
    s, run = d.s, d.s.cmd.run
    assert s.part is None and s.line.partText == ""
    s.go("f11")
    run("part.start")
    assert s.part == (10, 50)
    s.go("f20")
    run("part.stop")
    assert s.part == (10, 20) and "10 frames" in s.line.partText
    # Neither another loop nor a preview change it.
    s.line.set_loop((3, 30))
    s.work._remember([(20, 40)])
    assert s.part == (10, 20)
    run("part.loop")
    assert s.part == (3, 30)
    s.go("f25")
    run("part.preview")
    assert s.part == (20, 40)
    s.edit.document.set_range(5, 45)
    run("part.area")
    assert s.part == (5, 45)
    for frame in (8, 33):
        s.play.seek(frame)
        s.line.addMarker("")
    s.play.seek(20)
    run("part.markers")
    assert s.part == (8, 33)
    answers["project_name"] = str(tmp_path / "work.cleanframe")
    d.key("Ctrl+S")
    assert Project.load(tmp_path / "work.cleanframe").export_range == (8, 33)
    d.close()
    e = desk()
    e.open(tmp_path / "work.cleanframe")
    assert e.s.part == (8, 33)
    e.s.cmd.run("part.off")
    assert e.s.part is None and e.s.dirty


def test_an_end_that_would_make_it_empty_moves_the_other_one(desk, clip):
    d = desk(clip)
    d.s.line.set_part((10, 20))
    d.s.go("f31")
    d.s.cmd.run("part.start")
    assert d.s.part == (30, 50)
    d.s.go("f6")
    d.s.cmd.run("part.stop")
    assert d.s.part == (0, 6)
    d.s.line.set_part((0, 50))
    assert d.s.part is None


def test_pulling_the_ends_on_the_timeline(desk, clip):
    d = desk(clip)
    s, line = d.s, d.s.line
    s.prefs.set("snap", False)
    line.set_part((10, 30))
    y = line.lanes().ruler / 2
    x = line.x(30) + 3
    assert line.hit(x, y) == {"kind": "part", "part": "stop"} and line.cursor(x, y) == "horizontal"
    line.press(x, y, 1, 0)
    line.move(line.x(40), y, 0)
    line.release(line.x(40), y)
    assert s.part == (10, 40) and s.dirty
    line.press(line.x(10) - 3, y, 1, 0)
    line.move(line.x(48), y, 0)  # Not beyond the other end.
    line.release(line.x(48), y)
    assert s.part == (39, 40)
    s.play.seek(0)
    line.press(line.x(20), y, 1, 0)  # Between them it is still the ruler.
    line.release(line.x(20), y)
    assert s.play.position == 20 and s.part == (39, 40)
    line.doubleClick(line.x(40) + 3, y)
    assert line.view.pps > 0


def test_playing_the_range(desk, clip):
    d = desk(clip)
    d.s.line.set_part((10, 20))
    d.s.cmd.run("part.watch")
    seen = set()
    for _ in range(60):
        d.spin(0.015)
        seen.add(d.s.play.position)
    d.s.play.halt()
    assert seen <= set(range(10, 20)) and len(seen) >= 8


def test_a_finished_preview_is_exported_without_making_it_again(desk, clip, tmp_path):
    d = desk(clip, ai=True)
    s = d.s
    s.prefs.set("autoplay", False)
    d.key("R")
    d.drag([d.at(100, 180), d.at(320, 220)])
    s.line.set_part((12, 27))
    s.cmd.run("part.make")
    finish(d)
    d.until(lambda: s.work.found.overall is not None and (s.work.found.overall[12:27] == 3).all(), 10, "results")
    assert "Everything in it is finished" in s.dialogs._unfinished(12, 27)
    assert "not finished" in s.dialogs._unfinished(0, 50)
    target = tmp_path / "done.mp4"
    target.write_bytes(b"mine")
    s.work.export(str(target), ExportSettings(), True, (12, 27), False)
    finish(d, 90)
    reply = next(t for t in s.work.queue.tasks if t.kind == "export").reply
    assert reply["summary"]["frames_rendered"] == 0 and reply["frames"] == 15 and reply["first"] == 12
    assert target.read_bytes() == b"mine" and Path(reply["path"]).name == "done (2).mp4"
    assert any("already was a file" in n for n in reply["notes"])
    assert len(probe(reply["path"])[1]) == 15
    assert s.work.found.overall[12:27].min() == 3  # Exporting does not touch the results.


# -- the dialog
@pytest.fixture
def ask(desk, tmp_path):
    app = desk()
    source = film(tmp_path / "Trip.mkv", frames=100, subtitles=[[(0.5, 1.0, "x")]], tracks=[
        {"samples": clicks([1.5], 4.0, 48000), "rate": 48000, "codec": "aac"}])
    info, index = probe(source)
    made = []

    def make(clean=True, **options):
        made.append(dialog := ExportDialog(None, info, index, ["libx264", "libx265", "libsvtav1"], clean, "",
                                           Options(**options)))
        return dialog

    make.app = app
    yield make
    for dialog in made:
        dialog.close()


def test_the_dialog_says_what_is_exported(ask, tmp_path):
    d = ask(spans=[("Current preview", (25, 50), ""), ("Loop range", None, "none yet")])
    assert d.span is None and "The entire video" in d.note.text() and d.path.text().endswith("Trip - cleaned.mkv")
    assert "copied without any loss" in d.note.text()
    assert not d.what.model().item(2).isEnabled()
    d.what.setCurrentIndex(1)
    assert d.span == (25, 50) and "Only 0:01.00 to 0:02.00, 25 frames" in d.note.text()
    assert "encoded again as AAC" in d.note.text()
    assert Path(d.path.text()).name == "Trip - cleaned 00m01s-00m02s.mkv"
    assert [n.value() for n in d.numbers] == [26, 50] and [t.text() for t in d.times] == ["0:00:01.000", "0:00:02.000"]


def test_typing_a_range(ask):
    d = ask(here=59)
    d.what.setCurrentIndex(d.what.count() - 1)
    assert d.span == (0, 100)
    d.times[0].setText("1.01")
    d.times[0].editingFinished.emit()
    d.times[1].setText("0:03")
    d.times[1].editingFinished.emit()
    assert d.span == (25, 75) and d.numbers[1].value() == 75
    d._bound(1, d.o.here + 1)  # The button for the playhead: that frame is the last one.
    assert d.span == (25, 60) and d.numbers[1].value() == 60
    d.numbers[0].setValue(61)
    assert "empty" in d.note.text() and not d.go.isEnabled()
    d.numbers[0].setValue(60)
    assert d.span == (59, 60) and d.go.isEnabled() and "1 frame." in d.length.text()
    d.times[0].setText("nonsense")
    d.times[0].editingFinished.emit()
    assert d.span == (59, 60)


def test_pictures_are_only_copied_when_nothing_else_is_possible(ask):
    d = ask(clean=False)
    assert d.codec.currentData().id == "copy" and "copied without any loss" in d.note.text()
    assert not d.subtitles.isChecked() and not d.quality.isEnabled()
    assert d.result_settings()[1].encoder == "copy" and d.remember()["encoder"] == ""
    d.what.setCurrentIndex(d.what.count() - 1)
    assert d.codec.currentData().id == "libx264" and "encoded again" in d.note.text()
    e = ask()
    assert "copy" not in [e.codec.itemData(n).id for n in range(e.codec.count())]
    e.clean.setChecked(False)
    assert e.codec.itemData(0).id == "copy"


def test_choices_are_remembered_and_names_stay_free(ask, tmp_path, monkeypatch):
    d = ask(last={"suffix": ".mp4", "encoder": "libx265", "quality": "very_high", "subtitles": False})
    assert (d._suffix(), d.codec.currentData().id, d.quality.currentData()) == (".mp4", "libx265", "very_high")
    assert not d.subtitles.isChecked()
    assert d.remember() == {"suffix": ".mp4", "encoder": "libx265", "quality": "very_high", "subtitles": False}
    (tmp_path / "Trip.v.mkv").touch()
    e = ask(pattern="{name}.v", taken=[str(tmp_path / "Trip.v (2).mkv")])
    assert Path(e.path.text()).name == "Trip.v (3).mkv"
    said = []
    monkeypatch.setattr("cleanframe.ui.dialogs.tell", lambda *a, **k: said.append(a[2]))
    e.path.setText(str(tmp_path / "Trip.v (2).mkv"))
    e._accept()
    e.path.setText(str(tmp_path / "Trip.mkv"))
    e._accept()
    assert "Another export" in said[0] and "original" in said[1] and not e.result()
    monkeypatch.setattr("cleanframe.ui.dialogs.ask", lambda *a, **k: True)
    e.path.setText(str(tmp_path / "Trip.v.mkv"))
    e._accept()
    assert e.replace and e.result()


def test_the_format_follows_the_end_of_a_typed_name(ask, tmp_path):
    d = ask(last={"suffix": ".mp4", "encoder": "libx265", "quality": "very_high", "subtitles": True})
    d.path.setText(str(tmp_path / "Trip 1.mkv"))
    d.path.editingFinished.emit()
    assert (d._suffix(), d.codec.currentData().id, Path(d.path.text()).name) == (".mkv", "libx265", "Trip 1.mkv")
    d.path.setText(str(tmp_path / "Trip v1.5"))  # Not the end of a format.
    d._accept()
    assert d.result() and Path(d.path.text()).name == "Trip v1.5.mkv"


def test_a_bad_pattern_is_not_kept(desk, clip):
    d = desk(clip)
    assert "{x}" in d.s.badName("{x}") and not d.s.badName("{name} {date}")
    assert d.s.sampleName("{name}-{quality}") == "captioned-high.mp4"
