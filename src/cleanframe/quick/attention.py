"""What the user learns about long work while looking at something else: the taskbar, the tray and notifications.

Nothing here polls: it follows what the queue tells, at most twice a second. What is shown and when is decided here,
how the system does it is in desk/taskbar.py, desk/awake.py and Qt's tray icon. A notification goes through the system,
so its "do not disturb" counts.
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

from PySide6.QtCore import QObject, QTimer
from PySide6.QtGui import QAction, QGuiApplication, QWindow
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from ..desk import previews, taskbar
from ..desk.awake import Awake
from ..desk.queue import DONE, FAILED, PAUSED, RUNNING, STOPPING, Task

log = logging.getLogger(__name__)
WORKING = (RUNNING, STOPPING)
LINGER = 60_000  # Milliseconds that the tray icon stays after a notification, so that it can be clicked.


class Attention(QObject):
    def __init__(self, studio) -> None:
        super().__init__()
        self.s = studio
        self.window: QWindow | None = None
        self.quiet = bool(os.environ.get("CLEANFRAME_SILENT"))  # Tests must not disturb anyone.
        self.taskbar: taskbar.Taskbar | None = None
        self.awake = Awake()
        self.tray: QSystemTrayIcon | None = None
        self.told: list[tuple[str, str]] = []  # Every notification of this session.
        self._opens = None  # What a click on the last one does.
        self._hidden = False
        self._failed = False  # The button in the taskbar stays red until somebody looks.
        self._soon = QTimer(self, singleShot=True, interval=500, timeout=self.update)
        self._leave = QTimer(self, singleShot=True, interval=LINGER, timeout=self.update)
        work = studio.work
        work.queue.changed.connect(self.update)
        work.queue.progressed.connect(self._later)
        work.queue.finished.connect(self._ended)
        work.queue.emptied.connect(self._emptied)
        studio.prefs.changed.connect(lambda _name: self.update())

    def watch(self, window: QWindow) -> None:
        self.window = window
        self.taskbar = taskbar.Taskbar()
        window.visibilityChanged.connect(self._visibility)
        window.activeChanged.connect(self._looked)

    def _later(self) -> None:
        if not self._soon.isActive():
            self._soon.start()

    # -- always up to date
    def update(self) -> None:
        q, now = self.s.work.queue, self.s.work.queue.running()
        self.awake.set(bool(now and now.state in WORKING and self.s.prefs.get("stay_awake")), "Rendering a video")
        p = self.s.work.progress
        if self.window is not None and self.taskbar is not None:
            if not self.s.prefs.get("taskbar"):
                state = taskbar.NONE
            elif now is None:
                state = taskbar.ERROR if self._failed else taskbar.NONE
            elif now.state == PAUSED:
                state = taskbar.PAUSED
            else:
                state = taskbar.UNKNOWN if now.overall < 0.002 else taskbar.NORMAL
            shown = self.window.isVisible()  # A window that is in the tray has no button.
            self.taskbar.show(int(self.window.winId()) if shown else 0, state, 1.0 if now is None else now.overall)
        wanted = self._hidden or self._leave.isActive() or (now is not None and self.s.prefs.get("tray"))
        if wanted and self.tray is None and QSystemTrayIcon.isSystemTrayAvailable() and not self.quiet:
            self._make_tray()
        if self.tray is not None:
            self.tray.setVisible(bool(wanted))
            self.tray.setToolTip(self.tip(p))
            self._pause.setText("Continue" if now is not None and now.state == PAUSED else "Pause")
            self._pause.setEnabled(now is not None and now.state != STOPPING)
            self._go.setVisible(bool(q.restored()))

    def tip(self, p: dict) -> str:
        """Windows cuts it off after 127 characters."""
        if not p["on"]:
            n = self.s.work.counts["ready"]
            return "CleanFrame" + (f": {n} waiting" if n else "")
        lines = [f"CleanFrame: {int(p['overall'] * 100)}%" + (f", {p['left']}" if p["left"] else ""), p["stage"]]
        if p["behind"]:
            lines.append(p["behind"])
        return "\n".join(lines)[:127]

    # -- the tray
    def _make_tray(self) -> None:
        self.tray = QSystemTrayIcon(QGuiApplication.windowIcon(), self)
        menu = self._menu = QMenu()

        def add(text: str, action) -> QAction:
            item = menu.addAction(text)
            item.triggered.connect(lambda: action())
            return item

        add("Show CleanFrame", self.show)
        add("Open the queue", lambda: (self.show(), self.s.queueWanted.emit()))
        menu.addSeparator()
        self._pause = add("Pause", lambda: self.s.commands.run("queue.pause"))
        self._go = add("Go on with the queue from the last time", lambda: self.s.commands.run("queue.continue"))
        menu.addSeparator()
        add("Quit", lambda: (self.show(), self.window.close()))
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda why: why != QSystemTrayIcon.ActivationReason.Context and self.show())
        self.tray.messageClicked.connect(self._clicked)

    def _visibility(self, visibility) -> None:
        if visibility == QWindow.Visibility.Minimized and self.s.prefs.get("to_tray") and not self._hidden and \
                (self.quiet or QSystemTrayIcon.isSystemTrayAvailable()):
            QTimer.singleShot(0, self, self.hide)

    def hide(self) -> None:
        """Into the tray. Work goes on."""
        if self._hidden or self.window is None or self.s._closed:
            return
        self._hidden = True
        self._quits = QGuiApplication.quitOnLastWindowClosed()
        QGuiApplication.setQuitOnLastWindowClosed(False)
        self._was = self.window.windowStates() & ~self.window.windowStates().WindowMinimized
        self.update()
        self.window.hide()

    def show(self) -> None:
        w = self.window
        if w is None:
            return
        if self._hidden:
            self._hidden = False
            w.setWindowStates(self._was)
            w.show()
            QGuiApplication.setQuitOnLastWindowClosed(self._quits)
        elif w.visibility() == QWindow.Visibility.Minimized:
            w.setWindowStates(w.windowStates() & ~w.windowStates().WindowMinimized)
        w.raise_()
        w.requestActivate()
        self.update()

    def _looked(self) -> None:
        if self.window.isActive() and self._failed:
            self._failed = False
            self.update()

    # -- notifications
    def _ended(self, task: Task) -> None:
        if task.state == FAILED:
            self._failed = self.window is not None and not self.window.isActive()
            if self.s.prefs.get("notify") != "off":
                self.tell("A job did not work", f"{task.title}\n{task.error}", self._queue, bad=True)
        elif task.state == DONE and self.s.prefs.get("notify") == "job" and task.kind != "frame" and \
                not (self.s.work.queue.last_of_round()):
            short = previews.qualified(task.reply) if task.kind == "export" else ""
            self.tell("Finished, with warnings" if short else "Finished",
                      f"{task.title}. {short}." if short else task.title,
                      self._queue if short else self._reveal(task), bad=bool(short))

    def _emptied(self, tasks: list[Task]) -> None:
        """Nothing is left to do."""
        done, failed = [t for t in tasks if t.state == DONE], [t for t in tasks if t.state == FAILED]
        real = [t for t in done if t.kind != "frame"]
        if self.window is not None and not self.window.isActive() and (real or failed) and not self.quiet:
            self.window.alert(0)  # The button in the taskbar lights up until the window is opened.
        if self.s.prefs.get("notify") == "off" or not real:
            return  # A failure alone was told already.
        exports = [t for t in real if t.kind == "export"]
        if len(tasks) == 1:
            text = tasks[0].title
        else:
            text = f"{len(done)} of {len(tasks)} jobs are done" + (f", {len(failed)} did not work." if failed else ".")
        if exports and len(tasks) > 1:
            text += f" {len(exports)} video{'s were' if len(exports) > 1 else ' was'} saved."
        # As the queue says it, from each export's own record: saved with frames missing, or with warnings.
        short = [t for t in exports if previews.qualified(t.reply)]
        if short and len(tasks) == 1:
            text += f". {previews.qualified(short[0].reply)}."
        elif short:
            text += f" {len(short)} of them {'has' if len(short) == 1 else 'have'} warnings; the queue says which."
        title = "Everything is finished" if len(tasks) > 1 else "Finished, with warnings" if short else "Finished"
        self.tell(title, text, self._reveal(exports[-1]) if exports and not failed and not short else self._queue,
                  bad=bool(short), sound=True)

    def _queue(self) -> None:
        self.show()
        self.s.queueWanted.emit()

    def _reveal(self, task: Task):
        path = task.reply.get("path", "")
        return (lambda: self.s.reveal(path)) if path and Path(path).exists() else self.show

    def tell(self, title: str, text: str, opens, bad: bool = False, sound: bool = False) -> None:
        """Only if the user is looking at something else. Whoever looks at the window sees it there."""
        if self.window is not None and self.window.isActive():
            return
        self.told.append((title, text))
        self._opens = opens
        if sound and self.s.prefs.get("notify_sound"):
            self.sound()
        self._leave.start()
        self.update()
        if self.tray is not None:
            kind = QSystemTrayIcon.MessageIcon.Warning if bad else QSystemTrayIcon.MessageIcon.Information
            self.tray.showMessage(title, text, kind, 8000)

    def sound(self) -> None:
        """The system's own, as loud as the user has set it there."""
        if self.quiet:
            return
        if sys.platform == "win32":
            import winsound

            winsound.MessageBeep(winsound.MB_ICONASTERISK)
        else:
            QGuiApplication.instance().beep()

    def _clicked(self) -> None:
        if self._opens:
            self._opens()

    def close(self) -> None:
        self._soon.stop()
        self._leave.stop()
        self.awake.set(False)
        if self.taskbar and self.window is not None and self.window.isVisible():
            self.taskbar.show(int(self.window.winId()), taskbar.NONE)
        if self.tray is not None:
            self.tray.hide()
