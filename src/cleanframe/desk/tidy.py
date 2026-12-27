"""Lets Python look for unused objects in the thread of the window only.

Python does that in whichever thread happens to make the next object. If a forgotten group of objects contains
something of Qt, such as a timer, it would then be deleted in a thread that it does not belong to, while the window
may be about to use it. Qt does not allow that: the program ends without a message. Most objects never need this,
because they go when nothing refers to them any more. It is only for groups that refer to each other.
"""

from __future__ import annotations

import gc

from PySide6.QtCore import QObject, QTimer


class Tidy(QObject):
    """Make one after the application object, in its thread, and keep it."""

    EVERY = 500  # Milliseconds.
    SETTLED = 5000  # When everything that stays until the end is there.

    def __init__(self, parent: QObject) -> None:
        super().__init__(parent)
        gc.disable()
        self.limits = gc.get_threshold()
        self._timer = QTimer(self, interval=self.EVERY)
        self._timer.timeout.connect(self.look)
        self._timer.start()
        QTimer.singleShot(self.SETTLED, self, self.settle)

    def look(self) -> None:
        """As Python would by itself: new objects often, those that stayed for longer less often."""
        for age, (count, limit) in reversed(list(enumerate(zip(gc.get_count(), self.limits, strict=True)))):
            if count > limit:
                gc.collect(age)
                return

    def settle(self) -> None:
        """Modules, classes and the window itself need no looking at again, which makes every later look short."""
        gc.collect()
        gc.freeze()
