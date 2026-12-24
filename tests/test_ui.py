"""The desktop app, driven the way a person would, through the real worker process."""

import time
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from cleanframe.media import probe
from cleanframe.project import ExportSettings
from cleanframe.ui import theme, window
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
    assert win.playing, "a clip preview should start playing by itself"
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
    assert win.preview == (20, 21) and "one frame only" in win.panel.status.text()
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
    win.preview_frame()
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
