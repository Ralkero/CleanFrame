"""The first start: look at the computer, choose AI components, install them, and see whether they really work."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QMessageBox,
    QProgressBar,
    QRadioButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import __version__, about, paths
from ..about import file_size
from ..components import runtimes
from ..desk.engine import Engine
from ..hardware import advise, inspect
from ..models import CATALOG, installed
from . import theme
from .components import describe_result
from .dialogs import ask, tell
from .installer import Installer, Step, Switch
from .widgets import button, label, link, size_window

HARDWARE, CHOICE, STORAGE, INSTALL, READY = range(5)
TITLES = ("Welcome to CleanFrame", "What should it be able to do?", "Where to keep it", "Installing", "Ready")


def _card() -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("card")
    box = QVBoxLayout(frame)
    box.setContentsMargins(14, 12, 14, 12)
    box.setSpacing(6)
    return frame, box


class SetupDialog(QDialog):
    """Can be closed at any time and started again from the menu. Nothing is downloaded before "Install"."""

    def __init__(self, parent: QWidget | None, engine: Engine, settings: QSettings, computer=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("CleanFrame setup")
        size_window(self, (740, 700), (700, 560))
        self.engine, self.settings = engine, settings
        self.computer = computer or inspect()
        self.advice = advise(self.computer)
        self.installer: Installer | None = None
        self.switch: Switch | None = None
        self.folder = paths.components_dir()
        self.restart_needed = False
        self.worked: bool | None = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 18)
        outer.setSpacing(12)
        head = QHBoxLayout()
        art = label()
        art.setPixmap(theme.app_icon().pixmap(40, 40))
        head.addWidget(art)
        head.addSpacing(8)
        self.title = label("", "hero")
        head.addWidget(self.title, 1)
        self.where = label("", "muted")
        head.addWidget(self.where)
        outer.addLayout(head)
        self.pages = QStackedWidget()
        outer.addWidget(self.pages, 1)
        for build in (self._hardware_page, self._choice_page, self._storage_page, self._install_page, self._ready_page):
            page = QWidget()
            box = QVBoxLayout(page)
            box.setContentsMargins(0, 8, 6, 0)
            box.setSpacing(12)
            build(box)
            box.addStretch()
            area = QScrollArea()  # On a small screen, or with large letters, everything can still be reached.
            area.setWidgetResizable(True)
            area.setWidget(page)
            self.pages.addWidget(area)
        row = QHBoxLayout()
        self.later = button("Skip for now", "You can set this up later under More, Set up CleanFrame")
        self.later.clicked.connect(self.reject)
        self.back = button("Back")
        self.back.clicked.connect(lambda: self._show(self.pages.currentIndex() - 1))
        self.next = button("Next", name="primary")
        self.next.setDefault(True)
        self.next.clicked.connect(self._next)
        row.addWidget(self.later)
        row.addStretch()
        row.addWidget(self.back)
        row.addWidget(self.next)
        outer.addLayout(row)
        self._show(HARDWARE)

    # -- pages
    def _hardware_page(self, box: QVBoxLayout) -> None:
        box.addWidget(label("CleanFrame rebuilds what is behind text, logos and objects in a video. Everything happens "
                            "on this computer. This takes a few minutes and can be skipped.", "", True))
        frame, card = _card()
        card.addWidget(label("This computer", "heading"))
        grid = QGridLayout()
        c = self.computer
        cards = "\n".join(f"{g.name}{f', {g.memory / 2**30:.0f} GB' if g.memory else ''}"
                          f"{f', driver {g.driver}' if g.driver else ''}" for g in c.cards) or "None found"
        have = [m.name for m in CATALOG.values() if installed(m.id)]
        engine = runtimes.active_id()
        if engine:
            have.insert(0, runtimes.catalog()[engine].name if engine in runtimes.catalog() else engine)
        for n, (name, value) in enumerate((
                ("Graphics card", cards), ("Processor", c.processor),
                ("Memory", f"{c.memory / 2**30:.0f} GB"), ("System", c.system),
                ("Free disk space", file_size(c.disk_free)), ("Already installed", ", ".join(have) or "Nothing yet"))):
            grid.addWidget(label(name, "muted"), n, 0, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(label(value, "", True), n, 1)
        grid.setColumnStretch(1, 1)
        grid.setHorizontalSpacing(18)
        card.addLayout(grid)
        box.addWidget(frame)
        frame, card = _card()
        card.addWidget(label(self.advice.title, "good" if self.advice.supported else "heading"))
        card.addWidget(label(self.advice.text, "", True))
        box.addWidget(frame)
        self.updates = QCheckBox("Look for new versions of CleanFrame on GitHub, at most once a day")
        self.updates.setChecked(self.settings.value("updates/auto", True, type=bool))
        self.updates.setToolTip("Only asks for the list of versions. Nothing about you or your videos is sent, and "
                                "nothing is installed by itself.")
        box.addWidget(self.updates)

    def _choice_page(self, box: QVBoxLayout) -> None:
        self.engines = QButtonGroup(self)
        self.choices: dict[str, QRadioButton] = {}
        if runtimes.managed():
            frame, card = _card()
            card.addWidget(label("How AI should run", "heading"))
            for runtime in runtimes.catalog().values():
                fits = not runtime.targets or self.advice.supported
                best = runtime.id == self.advice.runtime
                have = runtimes.installed(runtime.id)
                size = "installed" if have else f"{file_size(runtime.download_size)} download"
                r = QRadioButton(f"{runtime.name}{' (recommended)' if best else ''}  ·  {size}")
                r.setEnabled(fits)
                self._option(card, r, runtime.summary if fits else
                             "Not for the graphics card in this computer, so it cannot be chosen.")
                self.choices[runtime.id] = r
            r = QRadioButton("No AI for now")
            self._option(card, r, "The Fast setting works right away. It is fine for small marks on plain backgrounds.")
            self.choices[""] = r
            for r in self.choices.values():
                self.engines.addButton(r)
                r.toggled.connect(self._chosen)
            box.addWidget(frame)
        frame, card = _card()
        card.addWidget(label("AI models", "heading"))
        self.models: dict[str, QCheckBox] = {}
        for spec in CATALOG.values():
            have = installed(spec.id)
            text = {"lama": "for still or slow shots", "sttn": "steady but soft",
                    "propainter": "best quality for most video"}.get(spec.id, "")
            tick = QCheckBox(f"{spec.name}, {text}  ·  {'installed' if have else file_size(spec.size)}")
            tick.setChecked(have or spec.commercial_use)
            tick.setEnabled(not have)
            tick.toggled.connect(self._chosen)
            self.models[spec.id] = tick
            terms = "" if spec.commercial_use else " Tick it only if you agree to use it non-commercially."
            self._option(card, tick, f"{spec.summary} Licence: {link(spec.license, spec.license_url)}. "
                                     f"{spec.license_note}{terms}")
        box.addWidget(frame)
        if self.choices:
            now = runtimes.active_id()
            self.choices.get(now or self.advice.runtime, self.choices[""]).setChecked(True)

    @staticmethod
    def _option(card: QVBoxLayout, control: QWidget, text: str) -> None:
        card.addWidget(control)
        about_it = label(text, "muted", True)
        about_it.setContentsMargins(24, 0, 0, 4)
        about_it.setOpenExternalLinks(True)
        card.addWidget(about_it)

    def _storage_page(self, box: QVBoxLayout) -> None:
        frame, card = _card()
        card.addWidget(label("Folder for AI components", "heading"))
        self.place = label("", "", True)
        card.addWidget(self.place)
        row = QHBoxLayout()
        change = button("Choose another folder…")
        change.clicked.connect(self._choose_folder)
        row.addWidget(change)
        row.addStretch()
        card.addLayout(row)
        box.addWidget(frame)
        self.share = QCheckBox("Use the data of the CleanFrame that is already on this computer")
        self.share.setToolTip("This portable copy then shares its components, results and settings, and nothing has to "
                              "be downloaded twice.")
        self.share.setVisible(self._can_share())
        self.share.toggled.connect(self._summary)
        box.addWidget(self.share)
        frame, card = _card()
        card.addWidget(label("What will happen", "heading"))
        self.summary = label("", "", True)
        self.summary.setTextFormat(Qt.TextFormat.RichText)
        card.addWidget(self.summary)
        box.addWidget(frame)
        self.space = label("", "warning", True)
        box.addWidget(self.space)
        data = "next to the app, in" if about.kind() == "portable" and paths.home() != paths.shared_home() else "in"
        box.addWidget(label(f"Settings, finished previews and logs are kept {data} {paths.home()}", "muted", True))

    def _can_share(self) -> bool:
        shared = paths.shared_home()
        return paths.portable() is not None and paths.home() != shared and any(
            (shared / name).is_dir() and any((shared / name).iterdir()) for name in ("models", "runtime"))

    def _install_page(self, box: QVBoxLayout) -> None:
        self.stage = label("", "", True)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        box.addWidget(self.stage)
        box.addWidget(self.bar)
        self.hint = label("You can stop at any time. What was downloaded is kept, and it continues from there.",
                          "muted", True)
        box.addWidget(self.hint)

    def _ready_page(self, box: QVBoxLayout) -> None:
        self.outcome = label("", "", True)
        self.outcome.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        box.addWidget(self.outcome)
        box.addWidget(label("1. Open or drop a video.\n2. Paint over what should go.\n3. Preview a clip, then export.",
                            "", True))
        box.addWidget(label("Models and engines can be changed later under AI components.", "muted", True))

    # -- choices
    def engine_choice(self) -> str:
        return next((key for key, r in self.choices.items() if r.isChecked()), "")

    def steps(self) -> list[Step]:
        """What still has to be done for the current choices."""
        out = []
        if self.folder != paths.components_dir() and self._something_installed():
            out.append(Step("move", folder=self.folder))
        if (key := self.engine_choice()) and not runtimes.installed(key):
            out.append(Step("engine", key))
        if self.engine_choice() or not self.choices:
            out += [Step("model", m) for m, tick in self.models.items() if tick.isChecked() and not installed(m)]
        return out

    @staticmethod
    def _something_installed() -> bool:
        return any(installed(m) for m in CATALOG) or any(runtimes.installed(r) for r in runtimes.catalog())

    def _chosen(self) -> None:
        if self.choices and hasattr(self, "models"):
            for key, tick in self.models.items():
                tick.setEnabled(bool(self.engine_choice()) and not installed(key))
        if hasattr(self, "next"):
            self._summary()

    def _choose_folder(self) -> None:
        name = QFileDialog.getExistingDirectory(self, "Choose a folder for AI components", str(self.folder))
        if name and paths.writable(Path(name)):
            self.folder = Path(name)
            self._summary()
        elif name:
            tell(self, "Choose another folder", "CleanFrame may not write to that folder.")

    def _summary(self) -> None:
        steps = self.steps()
        self.place.setText(str(self.folder))
        free = inspect(self.folder).disk_free
        download, remains = sum(s.download for s in steps), sum(s.on_disk for s in steps)
        peak = max([remains, *(sum(s.on_disk for s in steps[:n]) + s.space for n, s in enumerate(steps))])
        rows = []
        for s in steps:
            if s.kind == "move":
                rows.append(("Move what is installed already", "", ""))
            else:
                name = runtimes.catalog()[s.name].name if s.kind == "engine" else CATALOG[s.name].name
                rows.append((name, file_size(s.download), file_size(s.on_disk)))
        if download:
            rows.append(("<b>Together</b>", f"<b>{file_size(download)}</b>", f"<b>{file_size(remains)}</b>"))
        if self.share.isChecked():
            text = "Nothing is downloaded. CleanFrame closes, and uses the shared data when you start it again."
        elif rows:
            cells = "".join(f"<tr><td width='300'>{a}</td><td width='110' align='right'>{b}</td>"
                            f"<td width='110' align='right'>{c}</td></tr>" for a, b, c in rows)
            text = ("<table cellpadding='3'><tr><td></td><td align='right'>Download</td><td align='right'>On disk</td>"
                    f"</tr>{cells}</table>")
        else:
            text = "Everything you chose is installed already. It will be tested."
        self.summary.setText(text)
        lacking = bool(steps) and not self.share.isChecked() and free < peak
        key = self.engine_choice()
        too_long = bool(key) and not self.share.isChecked() and not runtimes.fits(self.folder, runtimes.catalog()[key])
        free_text = f"Free on that disk: {file_size(free)}."
        if steps and not self.share.isChecked():
            free_text += f" While installing, up to {file_size(peak)} are used."
        self.space.setText(free_text + (" That is not enough. Choose another folder or fewer components." if lacking
                                        else ""))
        if too_long:
            self.space.setText("The path of that folder is too long for Windows, because the AI engine contains files "
                               "with very long names. Choose a folder with a shorter path, such as one directly on a "
                               "drive.")
        lacking = lacking or too_long
        self.space.setObjectName("warning" if lacking else "muted")
        self.space.style().polish(self.space)
        if self.pages.currentIndex() == STORAGE:
            self.next.setEnabled(not lacking)
            self.next.setText("Close CleanFrame" if self.share.isChecked() else "Install" if download else "Continue")

    # -- moving on
    def _show(self, page: int) -> None:
        self.pages.setCurrentIndex(page)
        self.title.setText(TITLES[page])
        self.where.setText(f"Step {page + 1} of {len(TITLES)}")
        self.back.setVisible(page in (CHOICE, STORAGE))
        self.later.setVisible(page != READY)
        self.later.setText("Stop" if page == INSTALL else "Skip for now")
        self.next.setVisible(page != INSTALL)
        self.next.setEnabled(True)
        self.next.setText("Start using CleanFrame" if page == READY else "Next")
        if page == STORAGE:
            self._summary()

    def _next(self) -> None:
        page = self.pages.currentIndex()
        if page == READY:
            return self.accept()
        if page == CHOICE and self.choices and not self.engine_choice():
            self.worked = None
            self.outcome.setText("The Fast setting is ready to use. You can set up AI at any time under More.")
            return self._show(READY)
        if page == STORAGE:
            if self.share.isChecked():
                paths.set_portable_data(False)
                self.restart_needed = True
                return self.accept()
            return self._install()
        self._show(page + 1)

    def _install(self) -> None:
        steps = self.steps()
        self._show(INSTALL)
        self.bar.setRange(0, 1000)
        self.bar.setValue(0)
        if steps and steps[0].kind == "move":
            self.engine.stop()
        elif self.folder != paths.components_dir():
            paths.set_components_dir(self.folder)
        if not steps:
            return self._try()
        self.installer = job = Installer(steps)

        def progress(text: str, fraction: float) -> None:
            self.stage.setText(text)
            self.bar.setValue(int(fraction * 1000))

        def end() -> None:
            job.wait()
            self.installer = None
            self.engine.start()

        def fail(message: str, hint: str) -> None:
            end()
            self._show(STORAGE)
            self.next.setText("Try again")
            tell(self, "Not finished", message, hint, QMessageBox.Icon.Warning)

        def stop() -> None:
            end()
            self._show(STORAGE)
            self.next.setText("Continue installing")

        def done() -> None:
            end()
            self._try()

        job.progress.connect(progress)
        job.failed.connect(fail)
        job.stopped.connect(stop)
        job.done.connect(done)
        job.start()

    def _try(self) -> None:
        self.hint.setText("CleanFrame now runs each model on a few small frames, to be sure that it works here.")
        self.bar.setRange(0, 0)
        self.later.setEnabled(False)
        key = self.engine_choice()
        folder = runtimes.location(runtimes.catalog()[key]) if key else runtimes.active()
        self.switch = Switch(self.engine, folder, self)
        self.switch.progress.connect(self.stage.setText)
        self.switch.done.connect(self._tried)
        self.switch.start()

    def _tried(self, result: dict, problem: str) -> None:
        self.switch = None
        self.later.setEnabled(True)
        self.worked = not problem
        if problem:
            text = ("Installed, but the test did not succeed, so AI may not work on this computer yet. The Fast "
                    f"setting works.\n\n{problem}\n\nUnder More, About, you can copy details for a bug report.")
        else:
            on = f"on your {result['gpu']}" if result["device"] == "cuda" else "on the processor"
            text = f"Tested {on}:\n{describe_result(result)}"
        self.outcome.setText(text)
        self._show(READY)

    def done(self, code: int) -> None:
        self.settings.setValue("setup/seen", __version__)
        self.settings.setValue("updates/auto", self.updates.isChecked())
        super().done(code)

    def reject(self) -> None:
        if self.switch:
            return
        if self.installer:
            if ask(self, "Stop installing?", "What was downloaded is kept, so it continues from there next time.",
                   "Stop", "Continue") and self.installer:
                self.stage.setText("Stopping…")
                self.installer.cancel()
            return
        super().reject()


def wanted(settings: QSettings) -> bool:
    """Whether to offer the setup by itself: once, in the packaged app, if it was never finished or skipped."""
    return runtimes.managed() and not settings.value("setup/seen", "")


def offer(parent: QWidget, show) -> None:
    QTimer.singleShot(0, parent, show)
