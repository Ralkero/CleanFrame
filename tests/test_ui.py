"""The desktop app, driven the way a person would, through the real worker process."""

import shutil
import time
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QMouseEvent
from PySide6.QtWidgets import QApplication

from cleanframe.desk import results, session
from cleanframe.media import probe
from cleanframe.pipeline import store
from cleanframe.project import ExportSettings
from cleanframe.ui import storage, theme, window
from cleanframe.ui.dialogs import ExportDialog
from cleanframe.ui.viewport import ORIGINAL


@pytest.fixture(scope="session")
def app():
    app = QApplication.instance() or QApplication([])
    theme.apply(app)
    return app


def until(app, condition, seconds=60):
    end = time.monotonic() + seconds
    while not condition():
        app.processEvents()
        time.sleep(0.002)
        assert time.monotonic() < end, "timed out"


@pytest.fixture
def messages(monkeypatch):
    """Collect message boxes instead of showing them."""
    seen = []
    monkeypatch.setattr(window, "tell", lambda parent, title, text, detail="", kind=None: seen.append((title, text)))
    monkeypatch.setattr(window, "ask", lambda parent, title, text, *more: seen.append((title, text)) or True)
    return seen


@pytest.fixture
def win(app, clip, messages, monkeypatch, tmp_path):
    monkeypatch.setenv("CLEANFRAME_HOME", str(tmp_path / "home"))
    w = window.Window()
    w.exported = []
    monkeypatch.setattr(w, "_exported", w.exported.append)
    w.show()
    w.open(str(clip))
    until(app, lambda: w.viewport.shown)
    w.panel.preset.setCurrentIndex(w.panel.preset.findData("opencv"))
    yield w
    w.job, w._dirty = "", False
    w.close()


def drag(app, win, start, stop):
    """Drag the mouse between two places given in video pixels."""
    v = win.viewport
    a, b = (v.transform().map(QPointF(*p)) for p in (start, stop))
    kinds = [(QEvent.Type.MouseButtonPress, a), *((QEvent.Type.MouseMove, a + (b - a) * k / 8) for k in range(1, 9)),
             (QEvent.Type.MouseButtonRelease, b)]
    for kind, at in kinds:
        left = Qt.MouseButton.LeftButton
        app.sendEvent(v, QMouseEvent(kind, at, v.mapToGlobal(at), left, left, Qt.KeyboardModifier.NoModifier))


def paint_caption(app, win):
    win.tool_buttons["rect"].click()
    drag(app, win, (90, 180), (336, 225))


def test_paint_preview_undo_and_export(app, win, clip, tmp_path):
    paint_caption(app, win)
    assert len(win.document.used_layers()) == 1
    win.panel.length.setValue(1)
    win.preview_clip()
    assert win.job and not win.export_button.isEnabled()
    until(app, lambda: not win.job)
    until(app, lambda: win.viewport.shown.cleaned is not None)
    until(app, lambda: win.playing)  # By itself. A finished part can be seen a moment before that.
    win.seek(win.preview[0])
    until(app, lambda: not win.playing and win.viewport.shown.index == win.position)
    shown = win.viewport.shown
    assert not np.array_equal(shown.original, shown.cleaned)

    drag(app, win, (10, 10), (60, 60))  # A change makes the preview out of date...
    until(app, lambda: win.viewport.shown.cleaned is None)
    assert "Preview again" in win.panel.status.text()
    win.undo()  # ...and undoing it brings the preview back.
    until(app, lambda: win.viewport.shown.cleaned is not None)

    target = tmp_path / "out.mp4"
    win.start_export(str(target), ExportSettings("libx264", "high"))
    until(app, lambda: win.exported)
    a, b = probe(clip), probe(target)
    assert len(a[1]) == len(b[1]) and len(b[0].audio) == len(a[0].audio)


def test_switches_work_without_a_mouse(app, win):
    """Screen readers change a switch directly, which is not a click."""
    win.tool_buttons["rect"].toggle()
    assert win.viewport.tool == "rect"
    drag(app, win, (90, 180), (336, 225))
    row = win.panel.areas.itemWidget(win.panel.areas.item(0))
    for control, value in ((row.on, "enabled"), (row.eye, "visible"), (row.lock, "locked")):
        before = getattr(win.document.layer, value)
        control.toggle()
        assert getattr(win.document.layer, value) is not before, value
        control.toggle()
        assert getattr(win.document.layer, value) is before, value
    from PySide6.QtCore import Qt

    assert win.panel.areas.item(0).data(Qt.ItemDataRole.AccessibleTextRole).startswith("Area 1, ")


def test_help_and_settings_without_a_video(app, monkeypatch, tmp_path):
    monkeypatch.setenv("CLEANFRAME_HOME", str(tmp_path / "home"))
    w = window.Window()
    w.more_menu.aboutToShow.emit()
    entries = {a.text(): a.isEnabled() for a in w.welcome_more.menu().actions() if a.text()}
    assert entries["About CleanFrame…"] and entries["Check for updates…"] and entries["Storage…"]
    assert not entries["Save project as…"]
    w.close()


def test_missing_steps_are_explained(app, win, messages, monkeypatch):
    win.preview_clip()
    win.export()
    assert [m[0] for m in messages] == ["Nothing painted yet"] * 2
    paint_caption(app, win)
    asked = []
    monkeypatch.setattr(win, "show_models", lambda focus="": asked.append(focus))
    win.panel.preset.setCurrentIndex(win.panel.preset.findData("lama"))  # Not installed in this test's folder.
    assert not win.panel.missing.isHidden()
    win.preview_clip()
    assert asked == ["lama"] and not win.job


def test_frame_preview_is_labelled_as_one_frame(app, win):
    paint_caption(app, win)
    win.seek(20)
    win.preview_frame()
    until(app, lambda: not win.job)
    assert not win.previews and "one frame only" in win.panel.status.text()
    assert not win.playing


def test_playback_stepping_and_range(app, win):
    win.speed.setCurrentIndex(win.speed.findData(2.0))
    win.toggle_play()
    until(app, lambda: win.position > 8)
    win.toggle_play()
    at = win.position
    win.step(1)
    until(app, lambda: win.viewport.shown.index == at + 1)
    win.seek(10)
    win._starts_here()
    win.seek(19)
    win._ends_here()
    assert (win.document.layer.start, win.document.layer.stop) == (10, 20)
    win.undo()
    assert (win.document.layer.start, win.document.layer.stop) == (10, 50)
    win.speed.setCurrentIndex(win.speed.findData(2.0))
    win.seek(40)
    win.toggle_play()
    until(app, lambda: not win.playing)
    assert win.position == 49, "playback stops on the last frame"


def test_project_reopens_with_its_paint(app, win, tmp_path, messages):
    paint_caption(app, win)
    win._project_path = tmp_path / "work.cleanframe"
    assert win.save_project()
    before = win.document.layer.bitmap.copy()
    win.document.layer.bitmap[:] = 0
    win.info = None
    win.open(str(tmp_path / "work.cleanframe"))
    until(app, lambda: win.info and not win._loader)
    assert np.array_equal(win.document.layer.bitmap, before) and not messages


def test_unreadable_file_keeps_the_current_video(app, win, messages, tmp_path):
    bad = tmp_path / "bad.mp4"
    bad.write_bytes(b"not a video" * 100)
    win.open(str(bad))
    until(app, lambda: messages)
    assert messages[0][0] == "Could not open" and win.pages.currentIndex() == 1 and win.info


def test_worker_crash_is_reported_and_recovered(app, win, messages):
    paint_caption(app, win)
    until(app, lambda: win.engine.hardware)
    win.preview_clip()
    win.engine.process.kill()
    until(app, lambda: messages)
    assert "stopped unexpectedly" in messages[0][1] and not win.job
    win.preview_clip()
    until(app, lambda: not win.job)
    assert win.preview, "a new worker should take over"


def test_cancel_and_pause(app, win):
    paint_caption(app, win)
    until(app, lambda: win.engine.hardware)
    win.preview_clip()
    win.toggle_pause()
    end = time.monotonic() + 1
    until(app, lambda: time.monotonic() > end)
    assert win.job, "a paused job must not finish"
    win.cancel()
    until(app, lambda: not win.job, 11)
    assert win.preview is None and "Stopped" in win.status.text()


def test_drawing_tools(app, win):
    doc = win.document
    win.viewport.set_brush(20)
    drag(app, win, (50, 50), (150, 50))
    assert doc.layer.bitmap[50, 100] and not doc.layer.bitmap[80, 100]
    win.tool_buttons["eraser"].click()
    drag(app, win, (90, 50), (110, 50))
    assert not doc.layer.bitmap[50, 100] and doc.layer.bitmap[50, 55]
    win.tool_buttons["polygon"].click()
    for corner in ((200, 50), (260, 50), (230, 100), (200, 50)):
        drag(app, win, corner, corner)
    assert doc.layer.bitmap[60, 230]
    win.compare.setCurrentIndex(win.compare.findData(ORIGINAL))
    win.viewport.set_zoom(2.0)
    assert win.zoom.text() == "200%"


def test_export_dialog_never_offers_to_replace_the_source(app, win, clip, monkeypatch, tmp_path):
    said = []
    monkeypatch.setattr("cleanframe.ui.dialogs.tell", lambda *a, **k: said.append(a[1]))
    dialog = ExportDialog(win, win.info, win.index, ["libx264", "libvpx-vp9"], True)
    assert Path(dialog.path.text()) != clip
    dialog.path.setText(str(clip))
    dialog._accept()
    assert said == ["Choose another name"] and not dialog.result()
    dialog.container.setCurrentIndex(dialog.container.findData(".webm"))
    assert dialog.codec.currentData().id == "libvpx-vp9" and dialog.path.text().endswith(".webm")
    assert "cannot hold the audio" in dialog.note.text()


def test_paint_can_be_saved_and_loaded_as_a_picture(app, win, tmp_path, messages):
    paint_caption(app, win)
    before = win.document.layer.bitmap.copy()
    win.save_mask(str(tmp_path / "paint é.png"))
    win.document.clear()
    win.load_mask(str(tmp_path / "paint é.png"))
    assert np.array_equal(win.document.layer.bitmap, before)
    (tmp_path / "x.png").write_bytes(b"no")
    win.load_mask(str(tmp_path / "x.png"))
    assert messages[-1][0] == "Not a picture"


def test_areas_of_another_project(app, win, tmp_path, messages):
    from cleanframe.masks import MaskDocument
    from cleanframe.project import Project

    doc = MaskDocument(win.document.width, win.document.height, 7)
    doc.rectangle(90, 180, 336, 225)
    Project({"path": "gone.mp4", "size": 1}, (doc.width, doc.height), doc).save(tmp_path / "other.cleanframe")
    win.load_areas(str(tmp_path / "other.cleanframe"))
    assert np.array_equal(win.document.layer.bitmap, doc.layer.bitmap) and len(win.document.layers) == 1
    assert win.document.layer.stop == len(win.index) and win._dirty
    win.undo()
    assert win.document.layer.is_empty()
    (tmp_path / "x.cleanframe").write_bytes(b"no")
    win.load_areas(str(tmp_path / "x.cleanframe"))
    assert messages[-1][0] == "No areas were added"


# -- areas, saved results and everything around them


def settle(app, win):
    """Until results have been looked up and the picture shows them."""
    app.processEvents()
    until(app, lambda: not win.job and not win.results.busy)
    for _ in range(20):
        app.processEvents()
        time.sleep(0.005)


def word(win, n):
    return win.panel.row(n).state.text().split()[-1]


def second_area(app, win):
    win._area_action("add_layer")
    win.tool_buttons["rect"].click()
    drag(app, win, (20, 20), (70, 50))


def preview(app, win, **options):
    win.preview_clip(**options)
    assert win.job
    until(app, lambda: not win.job)
    settle(app, win)


@pytest.fixture
def ranges_asked(win, monkeypatch):
    """What the window asks the worker for."""
    asked, real = [], win.engine.request
    monkeypatch.setattr(win.engine, "request", lambda op, **data: (asked.append((op, data)), real(op, **data)))
    return asked


def test_a_second_area_leaves_the_first_ready_and_everything_survives_a_restart(app, win, clip, messages, tmp_path,
                                                                                monkeypatch):
    win.panel.length.setValue(1)
    paint_caption(app, win)
    preview(app, win)
    assert word(win, 0) == "Partly" and win.found.areas[win.document.layer.id].done == 32
    second_area(app, win)
    settle(app, win)
    assert word(win, 0) == "Partly" and word(win, 1) == "rendered"  # "Not rendered"
    assert win.viewport.shown.cleaned is not None, "the first area must stay clean on screen"
    assert "“Area 2” is not finished" in win.panel.status.text()
    win.panel.own.click()
    win.panel.expand.setValue(9)
    assert win.document.layers[0].settings is None and win.document.layers[1].settings.expand == 9
    preview(app, win)
    assert "finished frames were reused" in win.panel.status.text()
    win.panel.expand.setValue(7)
    settle(app, win)
    assert word(win, 1) == "Modified" and word(win, 0) == "Partly" and "expansion changed" in win.panel.about.text()
    preview(app, win)
    win.undo()
    settle(app, win)
    assert word(win, 1) == "Partly", "the version before is still there"
    win.redo()
    win._project_path = tmp_path / "work.cleanframe"
    assert win.save_project()
    expected = win.previews
    win.close()

    again = window.Window()
    again.show()
    again.open(str(tmp_path / "work.cleanframe"))
    until(app, lambda: again.viewport.shown)
    settle(app, again)
    assert again.previews == expected and (word(again, 0), word(again, 1)) == ("Partly", "Partly")
    until(app, lambda: again.viewport.shown.cleaned is not None)
    again.panel.length.setValue(1)
    preview(app, again)
    assert again.panel.status.text().startswith("All selected areas are ready.")
    second = again.document.layers[1]
    again._select_area(1)
    again.clear("area")
    until(app, lambda: messages and not again.job)
    until(app, lambda: not again.job)
    settle(app, again)
    assert messages[-1][0] == "Clear results?" and "cannot be undone" in messages[-1][1]
    assert not again.found.areas[second.id].done and word(again, 0) == "Partly"
    # While playing, a few frames that were prepared before may still pass.
    until(app, lambda: again.viewport.shown.done == [again.document.layers[0].id], 1)
    again._dirty = False
    again.close()


def test_changing_the_defaults_does_not_undo_finished_areas(app, win):
    win.panel.length.setValue(1)
    paint_caption(app, win)
    preview(app, win)
    before = win.document.defaults
    second_area(app, win)
    settle(app, win)
    win.panel.expand.setValue(11)
    settle(app, win)
    first, second = win.document.layers
    assert first.settings == before and second.settings is None and win.document.defaults.expand == 11
    assert "keeps its settings" in win.status.text() and win.found.areas[first.id].done
    win._share_settings()
    settle(app, win)
    assert first.settings is None and not win.found.areas[first.id].done and word(win, 0) == "Modified"
    win.undo()
    settle(app, win)
    assert win.found.areas[first.id].done


def test_a_locked_area_cannot_change(app, win):
    paint_caption(app, win)
    before = win.document.layer.bitmap.copy()
    win._lock_area(0, True)
    drag(app, win, (10, 10), (60, 60))
    assert "locked" in win.status.text()
    win._clear()
    win._delete_area()
    win._ends_here()
    win.undo()
    layer = win.document.layer
    assert np.array_equal(layer.bitmap, before) and layer.stop == 50 and layer.settings is not None
    assert not win.panel.preset.isEnabled() and not win.panel.clear.isEnabled()
    win._lock_area(0, False)
    win._clear()
    assert layer.is_empty()


def test_switching_areas_off_and_hiding_them_is_instant(app, win, ranges_asked):
    win.panel.length.setValue(1)
    paint_caption(app, win)
    preview(app, win)
    win._stop_playing()
    asked = len(ranges_asked)
    row = win.panel.row(0)
    row.on.click()
    settle(app, win)
    assert win.viewport.shown.cleaned is None and word(win, 0) == "Off"
    win.panel.row(0).on.click()
    settle(app, win)
    assert win.viewport.shown.cleaned is not None
    win.panel.row(0).eye.click()
    settle(app, win)
    assert win.viewport.shown.cleaned is None and win.document.used_layers()
    win.panel.row(0).eye.click()
    settle(app, win)
    assert win.viewport.shown.cleaned is not None and len(ranges_asked) == asked


def test_the_timeline_shows_what_is_finished(app, win):
    win.panel.length.setValue(1)
    paint_caption(app, win)
    win.seek(12)
    preview(app, win)
    t = win.timeline
    assert t.level(5) == results.FULL and t.level(45) == results.NOTHING
    second_area(app, win)
    settle(app, win)
    assert t.level(5) == results.PART and "✓ Area 1" in win._describe_frame(5) and "○ Area 2" in win._describe_frame(5)
    win.coverage_of.setCurrentIndex(1)
    assert t.level(5) == results.NOTHING  # Only the second area now.
    win._select_area(0)
    assert t.level(5) == results.FULL
    win.document.layers[1].enabled = False
    win._document_changed()
    win.coverage_of.setCurrentIndex(0)
    settle(app, win)
    assert t.level(5) == results.FULL
    drawn = t._bar
    win.seek(7)
    t.grab()
    assert t._bar is drawn or drawn is None, "moving the playhead must not redraw the coverage"


def test_editing_goes_on_while_a_job_runs(app, win):
    paint_caption(app, win)
    until(app, lambda: win.engine.hardware)
    win.preview_clip()
    win.toggle_pause()
    second_area(app, win)
    assert len(win.document.used_layers()) == 2 and win.job
    win.undo()
    win.toggle_pause()
    until(app, lambda: not win.job)
    settle(app, win)
    assert win.found.areas[win.document.layers[0].id].done == 50


def test_unsaved_work_is_recovered_with_its_previews(app, win, clip, monkeypatch):
    win.panel.length.setValue(1)
    paint_caption(app, win)
    preview(app, win)
    paint = win.document.layer.bitmap.copy()
    settle(app, win)
    file, note = win.session.file, win.session.note
    assert file.exists() and not session.recoverable(), "work that is open now is not offered"
    data = {**store.read_json(note), "pid": 999999}  # As after a crash.
    kept = file.read_bytes()
    win._dirty = False
    win.close()
    file.write_bytes(kept)
    store.write_json(note, data)
    again = window.Window()
    assert not again.recover_button.isHidden() and "did not close normally" in again.hero.text()
    again.show()
    again.open(str(session.recoverable()[0].file))
    until(app, lambda: again.viewport.shown)
    settle(app, again)
    assert np.array_equal(again.document.layer.bitmap, paint) and again._dirty and again._project_path is None
    assert word(again, 0) == "Partly"
    again._dirty = False
    again.close()


def test_a_copy_gets_its_own_identity(app, win, tmp_path, monkeypatch):
    paint_caption(app, win)
    win._project_path = tmp_path / "a.cleanframe"
    win.save_project()
    preview(app, win)
    first = win.project_id
    monkeypatch.setattr(window.QFileDialog, "getSaveFileName", lambda *a: (str(tmp_path / "b.cleanframe"), ""))
    win.save_project(True)
    assert win.project_id != first and win._project_path.name == "b.cleanframe"
    library = store.Library()
    assert library.recipes_of(first) == library.recipes_of(win.project_id) != {}


def test_video_that_moved_with_its_project_is_found(app, win, clip, tmp_path):
    folder = tmp_path / "moved"
    folder.mkdir()
    paint_caption(app, win)
    video = Path(shutil.copy(clip, tmp_path / "original.mp4"))
    win._dirty = False
    win.open(str(video))
    until(app, lambda: win.info.path == str(video) and win.viewport.shown)
    win._project_path = folder / "p.cleanframe"
    win.save_project()
    win.open(str(clip))
    until(app, lambda: win.info.path == str(clip) and win.viewport.shown and win.viewport.shown.index == 0)
    settle(app, win)
    video.rename(folder / video.name)
    win.info = None
    win.open(str(folder / "p.cleanframe"))
    until(app, lambda: win.info)
    assert Path(win.info.path) == folder / video.name


def test_storage_is_shown_and_cleared(app, win, messages):
    paint_caption(app, win)
    preview(app, win)
    win.document.layer.enabled = True
    drag(app, win, (100, 100), (160, 130))
    preview(app, win)
    dialog = storage.StorageDialog(win, win.project_id, win.info.fingerprint, lambda: win.found.recipes, win.clear,
                                   win.engine, False)
    until(app, lambda: dialog.values["total"].text() != "…")
    assert dialog.values["unused"].text() not in ("0 KB", "…")
    dialog.actions_[0].click()  # Earlier versions.
    until(app, lambda: win.job)
    until(app, lambda: not win.job and "Freed" in win.status.text())
    until(app, lambda: dialog.values["unused"].text() == "0 KB")
    settle(app, win)
    assert win.found.areas[win.document.layer.id].done == 50
    dialog.reject()


def test_scrubbing_through_finished_frames_stays_quick(app, win):
    paint_caption(app, win)
    preview(app, win)
    win._stop_playing()
    began = time.monotonic()
    for i in [*range(0, 50, 3), *range(49, 0, -5)]:
        win.seek(i)
        until(app, lambda i=i: win.viewport.shown.index == i and win.viewport.shown.cleaned is not None, 5)
    assert time.monotonic() - began < 10


def test_damage_is_reported_and_repaired(app, win):
    paint_caption(app, win)
    preview(app, win)
    win._stop_playing()
    area = win.found.areas[win.document.layer.id]
    folder = store.Library().video(win.info.fingerprint) / area.recipes[0]
    victim = sorted(folder.glob("*.run"))[2]
    data = bytearray(victim.read_bytes())
    data[-20] ^= 255
    victim.write_bytes(data)
    win._check_results()
    settle(app, win)
    for i in range(50):
        win.seek(i)
        until(app, lambda i=i: win.viewport.shown.index == i, 5)
        app.processEvents()
        if "damaged" in win.status.text():
            break
    until(app, lambda: word(win, 0) == "Damaged")
    preview(app, win)
    assert word(win, 0) == "Rendered"
    assert win.timeline.level(20) == results.FULL


def test_playback_after_a_preview_never_shows_the_original(app, win):
    paint_caption(app, win)
    seen = []
    win.player.shown.connect(lambda x: seen.append((x.index, x.cleaned is not None)) if win.playing else None)
    win.preview_clip()
    until(app, lambda: len(seen) > 20)
    assert all(cleaned for _, cleaned in seen), seen
    assert [i for i, _ in seen] == sorted(i for i, _ in seen), "frames came out of order"


def test_a_low_window_keeps_the_preview_buttons_in_view(app, win):
    """A 1080p laptop at 150% leaves 1280 by 672."""
    win.resize(win.minimumSize())
    app.processEvents()
    assert win.height() <= 672
    for w in (win.panel.clip, win.panel.frame, win.panel.status):
        bottom = w.mapTo(win, w.rect().bottomLeft()).y()
        assert w.visibleRegion().boundingRect() == w.rect() and bottom < win.height()


def test_dropping_a_video_opens_it(app, win, clip, tmp_path):
    other = tmp_path / "dropped here.mp4"
    other.write_bytes(clip.read_bytes())
    data = QMimeData()
    data.setUrls([QUrl.fromLocalFile(str(other))])
    copy, left, none = Qt.DropAction.CopyAction, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    enter = QDragEnterEvent(QPoint(300, 300), copy, data, left, none)
    app.sendEvent(win, enter)
    assert enter.isAccepted()
    app.sendEvent(win, QDropEvent(QPointF(300, 300), copy, data, left, none))
    until(app, lambda: win.info and Path(win.info.path).name == other.name)


def test_the_classic_window_keeps_what_only_the_new_one_shows(app, win, tmp_path):
    from cleanframe.project import Marker, Project

    win.document.rectangle(5, 5, 60, 60)
    p, file = win._project(), tmp_path / "p.cleanframe"
    p.markers, p.loop, p.export_range = [Marker(3, "Here")], (2, 9), (4, 20)
    p.save(file)
    win._dirty = False
    win.open(str(file))
    until(app, lambda: win._project_path == file)
    win._project().save(file)
    again = Project.load(file)
    assert (again.markers, again.loop, again.export_range) == (p.markers, p.loop, p.export_range)
