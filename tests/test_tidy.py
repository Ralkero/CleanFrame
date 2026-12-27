"""Unused objects of Qt are only deleted in the thread of the window."""

import gc
import threading

from PySide6.QtCore import QObject, QTimer

from cleanframe.desk.tidy import Tidy


class Ring(QObject):
    """Refers to itself, so only a search finds out that nobody needs it."""

    went: list[str] = []

    def __init__(self):
        super().__init__()
        self.timer = QTimer(self)
        self.me = self

    def __del__(self):
        Ring.went.append(threading.current_thread().name)


def busy_elsewhere() -> None:
    """Makes so many objects that Python would search."""
    t = threading.Thread(target=lambda: [[k] for k in range(200_000)], name="elsewhere")
    t.start()
    t.join()


def test_only_in_the_thread_of_the_window(desk):
    d = desk()
    gc.collect()
    Ring.went = []
    gc.enable()
    try:
        Ring()
        busy_elsewhere()
        assert Ring.went == ["elsewhere"]  # What Python does by itself, and what Qt does not survive for long.
        tidy = Tidy(d.app)
        assert not gc.isenabled()
        Ring()
        busy_elsewhere()
        assert Ring.went == ["elsewhere"]
        # Everything that was made is gone again, so nothing is counted that would make ``look`` search: it is the
        # search of ``settle`` that finds it, five seconds after ``Tidy`` was made. Qt may be a twentieth late with
        # a timer of that length, and on Linux it is; waiting five seconds from here was then a little too short.
        d.until(lambda: len(Ring.went) == 2, Tidy.SETTLED / 1000 * 1.5, "the search")
        assert Ring.went[1] == "MainThread"
        tidy.setParent(None)
        tidy.deleteLater()
        d.spin(0.05)
    finally:
        gc.disable()  # As in all tests, see conftest.py.
