"""AI engines and models: what is installed, whether it works, and where it is kept."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QMessageBox,
    QProgressBar,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .. import paths
from ..about import file_size
from ..components import runtimes
from ..desk.engine import Engine
from ..errors import CleanFrameError
from ..hardware import Advice, advise, inspect
from ..models import CATALOG, installed, remove, verify
from .dialogs import ask, tell
from .installer import Installer, Step, Switch
from .widgets import button, label, line, link, size_window


class Checker(QThread):
    """Reads all files of an engine or a model again."""

    result = Signal(bool)

    def __init__(self, engine: Path | None = None, model: str = "") -> None:
        super().__init__()
        self.engine, self.model = engine, model

    def run(self) -> None:
        self.result.emit(not runtimes.check(self.engine) if self.engine else verify(self.model))


def proof(result: dict, model: str) -> str:
    """Installed is not the same as working: what the last self test showed for a model, or for any with ``""``."""
    engines = [e for name, e in result.get("engines", {}).items() if e["installed"] and
               (name == model if model else name != "opencv")]
    good = [e for e in engines if e["ok"]]
    if not engines:
        return "not tested yet"
    if not good:
        return "test failed"
    return "works on the graphics card" if any(e["device"] == "cuda" for e in good) else "works on the processor"


def describe_result(result: dict) -> str:
    """The self test in words, one line per engine that ran."""
    lines = []
    for name, e in result.get("engines", {}).items():
        if not e["installed"]:
            continue
        title = next((m.name for m in CATALOG.values() if m.id == name), "Basic fill")
        where = "on the graphics card" if e["device"] == "cuda" else "on the processor"
        lines.append(f"✓ {title} works {where}" if e["ok"] else f"✗ {title}: {e['problem']}")
    return "\n".join(lines)


class ComponentsDialog(QDialog):
    def __init__(self, parent: QWidget | None, engine: Engine, focus: str = "", busy: bool = False,
                 advice: Advice | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("AI components")
        size_window(self, (660, 560), (660, 560))
        self.engine, self.locked = engine, busy
        self.advice = advice or advise(inspect())
        self.installer: Installer | None = None
        self.switch: Switch | None = None
        self.checker: Checker | None = None
        self.working = ""  # The row that is being worked on.
        self.rows: dict[str, dict] = {}
        self.damaged: set[str] = set()

        outer = QVBoxLayout(self)
        outer.setSpacing(10)
        area = QScrollArea()
        area.setWidgetResizable(True)
        inside = QWidget()
        inside.setObjectName("panel")
        area.setWidget(inside)
        outer.addWidget(area, 1)
        box = QVBoxLayout(inside)
        box.setSpacing(10)
        box.addWidget(label("Everything here is downloaded once from its publisher, checked, and then works offline.",
                            "muted", True))
        box.addWidget(label("AI engine", "title"))
        if runtimes.managed():
            box.addWidget(label("The AI models need one of these. The Fast setting works without.", "muted", True))
            for runtime in runtimes.catalog().values():
                extra = "Recommended for this computer. " if runtime.id == self.advice.runtime else ""
                if runtime.targets and not self.advice.supported:
                    extra = "Not for the graphics card in this computer. "
                self._row(box, runtime.id, "engine", f"{runtime.name}  ·  {file_size(runtime.download_size)}",
                          f"{runtime.summary}\n{extra}{runtime.versions}. Uses {file_size(runtime.installed_size)} of "
                          "disk space.", link(runtime.license, runtime.license_url))
        else:
            box.addWidget(label("This copy runs from source and uses the PyTorch of its own Python environment.",
                                "muted", True))
        box.addSpacing(6)
        box.addWidget(label("AI models", "title"))
        for spec in CATALOG.values():
            self._row(box, spec.id, "model", f"{spec.name}  ·  {file_size(spec.size)}", spec.summary,
                      f"{link(spec.license, spec.license_url)}. {spec.license_note}",
                      agree=not spec.commercial_use, focus=spec.id == focus)
        box.addStretch()

        self.place = label("", "muted", True)
        outer.addWidget(self.place)
        self.note = label("", "", True)
        self.note.hide()
        outer.addWidget(self.note)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setRange(0, 1000)
        self.bar.hide()
        outer.addWidget(self.bar)
        row = QHBoxLayout()
        self.move_button = button("Change folder…", "Keep engines and models somewhere else, such as another drive")
        self.move_button.clicked.connect(self._move)
        self.test_button = button("Test everything", "Run every installed model on a few small frames")
        self.test_button.clicked.connect(lambda: self._switch(runtimes.active()))
        self.cancel_button = button("Cancel", "Stop. What was downloaded is kept for the next time.")
        self.cancel_button.clicked.connect(self._cancel)
        row.addWidget(self.move_button)
        row.addWidget(self.test_button)
        row.addStretch()
        row.addWidget(self.cancel_button)
        self.close_button = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self.close_button.rejected.connect(self.reject)
        row.addWidget(self.close_button)
        outer.addLayout(row)
        if busy:
            self._say("Changes are possible when the current job has finished.")
        self._refresh()

    def _row(self, box, key: str, kind: str, title: str, summary: str, licence: str, agree=False, focus=False) -> None:
        box.addWidget(line())
        head = QHBoxLayout()
        head.addWidget(label(title, "heading"))
        head.addStretch()
        state = label("", "muted")
        head.addWidget(state)
        box.addLayout(head)
        box.addWidget(label(summary, "", True))
        terms = label(f"Licence: {licence}", "muted", True)
        terms.setOpenExternalLinks(True)
        box.addWidget(terms)
        row = QHBoxLayout()
        tick = QCheckBox("I will only use it for non-commercial work")
        tick.toggled.connect(self._refresh)
        row.addWidget(tick)
        row.addStretch()
        actions = {"check": button("Check files", "Read every file again and compare its checksum"),
                   "repair": button("Repair", "Download the damaged parts again"),
                   "drop": button("Remove", "Delete it from this computer"),
                   "use": button("Use this one"), "get": button("Install", name="primary" if focus else "")}
        for name, b in actions.items():
            row.addWidget(b)
            b.clicked.connect(lambda _=False, n=name: getattr(self, f"_{n}")(key, kind))
        box.addLayout(row)
        self.rows[key] = {"kind": kind, "state": state, "agree": tick, "needs_agree": agree, **actions}

    # -- what is shown
    def _refresh(self) -> None:
        idle = not self.working and not self.locked
        tested = runtimes.last_result(runtimes.active())
        for key, row in self.rows.items():
            engine = row["kind"] == "engine"
            have = runtimes.installed(key) if engine else installed(key)
            used = engine and runtimes.active_id() == key
            old = engine and runtimes.outdated() == key
            bad = key in self.damaged
            row["state"].setText("Working…" if self.working == key else "Damaged" if bad else
                                 "In use, update available" if old else
                                 f"In use, {proof(tested, '')}" if used else
                                 f"Installed, {proof(tested, key)}" if have and not engine and runtimes.ready() else
                                 "Installed" if have else "Not installed")
            row["agree"].setVisible(row["needs_agree"] and not have)
            allowed = not row["needs_agree"] or row["agree"].isChecked()
            row["get"].setVisible(not have)
            row["get"].setText("Update" if old else "Install")
            row["get"].setEnabled(idle and allowed)
            row["get"].setToolTip("" if allowed else "Tick the box to accept the licence first")
            row["use"].setVisible(engine and have and not used)
            row["repair"].setVisible(have and bad)
            row["drop"].setVisible(have)
            row["check"].setVisible(have)
            for name in ("use", "repair", "drop", "check"):
                row[name].setEnabled(idle)
        self.move_button.setEnabled(idle)
        self.test_button.setEnabled(idle and runtimes.ready())
        self.cancel_button.setVisible(self.installer is not None)
        self.close_button.setEnabled(self.switch is None)
        self.place.setText(f"Kept in {paths.components_dir()}")
        if not paths.components_dir().is_dir():
            self._say("That folder is not available. Reconnect its drive, or choose another folder.")

    def _say(self, text: str) -> None:
        self.note.setText(text)
        self.note.setVisible(bool(text))

    # -- actions, called with the key and kind of a row
    def _get(self, key: str, kind: str) -> None:
        self._install([Step(kind, key)], key, then=(lambda: self._after_engine(key)) if kind == "engine" else None)

    def _after_engine(self, key: str) -> None:
        self._switch(runtimes.location(runtimes.catalog()[key]), key)

    def _use(self, key: str, _kind: str) -> None:
        self._after_engine(key)

    def _repair(self, key: str, kind: str) -> None:
        self.damaged.discard(key)
        if kind == "model":
            remove(key)
            return self._install([Step("model", key)], key)
        folder = runtimes.location(runtimes.catalog()[key])
        self.engine.stop()  # Windows cannot replace a library that is loaded.
        self._install([Step("repair", key, folder)], key, then=lambda: self._after_engine(key), stopped=True)

    def _drop(self, key: str, kind: str) -> None:
        name = CATALOG[key].name if kind == "model" else runtimes.catalog()[key].name
        if not ask(self, "Remove it?", f"Delete “{name}” from this computer? You can install it again.", "Remove"):
            return
        self.damaged.discard(key)
        if kind == "model":
            self.engine.request("unload", done=lambda _r: None, failed=lambda *_a: None)
            remove(key)
        else:
            self.engine.stop()
            try:
                runtimes.remove(runtimes.location(runtimes.catalog()[key]))
            except CleanFrameError as exc:
                tell(self, "Not removed", str(exc), exc.hint, QMessageBox.Icon.Warning)
            self.engine.start()
        self._refresh()

    def _check(self, key: str, kind: str) -> None:
        self.working = key
        self._busy_bar("Reading every file…")
        folder = runtimes.location(runtimes.catalog()[key]) if kind == "engine" else None
        self.checker = Checker(folder, key)

        def finish(good: bool) -> None:
            self.checker.wait()
            self.damaged.discard(key) if good else self.damaged.add(key)
            self._idle("All files are correct." if good else "Some files are missing or damaged. Choose Repair.")

        self.checker.result.connect(finish)
        self.checker.start()
        self._refresh()

    def _move(self) -> None:
        now = str(paths.components_dir())
        chosen = QFileDialog.getExistingDirectory(self, "Choose a folder for AI components", now)
        if not chosen or Path(chosen) == paths.components_dir():
            return
        if not paths.writable(Path(chosen)):
            return tell(self, "Choose another folder", "CleanFrame may not write to that folder.")
        if not paths.components_dir().is_dir():  # Its drive is gone, so there is nothing to move.
            paths.set_components_dir(Path(chosen))
            return self._refresh()
        self.engine.stop()
        self._install([Step("move", folder=Path(chosen))], "move", then=self._restarted, stopped=True)

    def _restarted(self) -> None:
        self.engine.start()
        self._idle("Everything was moved.")

    # -- running them
    def _busy_bar(self, text: str) -> None:
        self._say(text)
        self.bar.setRange(0, 0)
        self.bar.show()

    def _idle(self, text: str = "") -> None:
        self.working, self.installer, self.switch = "", None, None
        self.bar.hide()
        self._say(text)
        self._refresh()

    def _install(self, steps: list[Step], key: str, then=None, stopped: bool = False) -> None:
        """``stopped`` means that the worker was ended for this and has to run again whatever happens."""
        self.working = key
        self.installer = job = Installer(steps)
        self.bar.setRange(0, 1000)
        self.bar.setValue(0)
        self.bar.show()

        def progress(text: str, fraction: float) -> None:
            self._say(text)
            self.bar.setValue(int(fraction * 1000))

        def end(message: str = "", hint: str = "") -> None:
            job.wait()
            if stopped:
                self.engine.start()
            if steps[0].kind == "repair":
                self.damaged.add(key)
            self._idle()
            if message:
                tell(self, "Not finished", message, hint, QMessageBox.Icon.Warning)

        def done() -> None:
            job.wait()
            self.installer = None
            if then:
                then()
            else:
                self._idle("Installed.")

        job.progress.connect(progress)
        job.failed.connect(end)
        job.stopped.connect(lambda: end())
        job.done.connect(done)
        job.start()
        self._refresh()

    def _switch(self, folder: Path | None, key: str = "") -> None:
        self.working = key or "test"
        self.switch = Switch(self.engine, folder, self)
        self._busy_bar("")
        self.switch.progress.connect(self._say)

        def done(result: dict, problem: str) -> None:
            self._idle(describe_result(result) if not problem else "")
            if problem:
                tell(self, "The AI engine does not work", "It was installed, but the test failed." if key else
                     "The test failed.", problem, QMessageBox.Icon.Warning)

        self.switch.done.connect(done)
        self.switch.start()
        self._refresh()

    def _cancel(self) -> None:
        if self.installer:
            self._say("Stopping…")
            self.installer.cancel()

    def reject(self) -> None:
        if self.switch:
            return
        if self.checker and self.checker.isRunning():
            self.setCursor(Qt.CursorShape.WaitCursor)
            self.checker.wait()
        if self.installer:
            if not ask(self, "Stop installing?", "What was downloaded is kept, so it continues from there next time.",
                       "Stop", "Continue"):
                return
            if self.installer:
                self.installer.cancel()
                self.installer.wait()
            self.engine.start()  # If it was stopped for this.
        super().reject()
