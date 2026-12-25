"""The window about new versions. It downloads and checks one on request; starting it is left to the user."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSettings, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QProgressBar,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from .. import __version__, about, updates
from ..errors import Cancelled, CleanFrameError
from .widgets import button, label, size_window


class Check(QThread):
    found = Signal(object)  # All releases.
    failed = Signal(str, str)

    def __init__(self, api: str = updates.API) -> None:
        super().__init__()
        self.api = api

    def run(self) -> None:
        try:
            self.found.emit(updates.check(self.api))
        except CleanFrameError as exc:
            self.failed.emit(str(exc), exc.hint)
        except Exception as exc:  # Never let this disturb anything else.
            self.failed.emit("New versions could not be looked up.", f"{type(exc).__name__}: {exc}")


class Download(QThread):
    progress = Signal(float)
    finished_file = Signal(str)
    failed = Signal(str, str)
    stopped = Signal()

    def __init__(self, asset: updates.Asset) -> None:
        super().__init__()
        self.asset, self.cancelled = asset, False

    def run(self) -> None:
        done = 0

        def tick(n: int) -> None:
            nonlocal done
            if self.cancelled:
                raise Cancelled
            done += n
            self.progress.emit(done / self.asset.size)

        try:
            self.finished_file.emit(str(updates.fetch(self.asset, tick)))
        except Cancelled:
            self.stopped.emit()
        except CleanFrameError as exc:
            self.failed.emit(str(exc), exc.hint)
        except OSError as exc:
            self.failed.emit("The update could not be saved.", str(exc))


class UpdateDialog(QDialog):
    def __init__(self, parent: QWidget | None, settings: QSettings, releases: list[updates.Release] | None = None,
                 api: str = updates.API) -> None:
        super().__init__(parent)
        self.setWindowTitle("Updates")
        size_window(self, (560, 460), (560, 460))
        self.settings, self.api = settings, api
        self.release: updates.Release | None = None
        self.releases = releases
        self.download: Download | None = None
        self.file = ""
        box = QVBoxLayout(self)
        box.setSpacing(12)
        self.headline = label("", "title", True)
        box.addWidget(self.headline)
        self.detail = label(f"You have {__version__}.", "muted", True)
        box.addWidget(self.detail)
        self.notes = QTextBrowser()
        self.notes.setOpenExternalLinks(True)
        box.addWidget(self.notes, 1)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setRange(0, 1000)
        self.bar.hide()
        box.addWidget(self.bar)
        self.auto = QCheckBox("Look for new versions at most once a day")
        self.auto.setChecked(settings.value("updates/auto", False, type=bool))
        self.auto.toggled.connect(lambda on: settings.setValue("updates/auto", on))
        self.betas = QCheckBox("Include beta versions")
        self.betas.setChecked(use_betas(settings))
        self.betas.toggled.connect(self._betas)
        box.addWidget(self.auto)
        box.addWidget(self.betas)
        row = QHBoxLayout()
        self.again = button("Check now")
        self.again.clicked.connect(self.check)
        self.page = button("Open release page", "In your browser")
        self.page.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(self.release.page if self.release
                                                                        else about.RELEASES)))
        self.get = button("Download", name="primary")
        self.get.clicked.connect(self._get)
        row.addWidget(self.again)
        row.addWidget(self.page)
        row.addStretch()
        row.addWidget(self.get)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.reject)
        row.addWidget(close)
        box.addLayout(row)
        self.checking: Check | None = None
        if releases is None:
            self.check()
        else:
            self._show()

    def check(self) -> None:
        self.headline.setText("Looking for new versions…")
        self.again.setEnabled(False)
        self.get.hide()
        self.notes.clear()
        self.checking = Check(self.api)
        self.checking.found.connect(self._found)
        self.checking.failed.connect(self._failed)
        self.checking.start()

    def _found(self, releases: list) -> None:
        self.releases = releases
        self.again.setEnabled(True)
        self._show()

    def _failed(self, message: str, hint: str) -> None:
        self.again.setEnabled(True)
        self.headline.setText(message)
        self.notes.setPlainText(hint)

    def _betas(self, on: bool) -> None:
        self.settings.setValue("updates/betas", on)
        if self.releases is not None and not self.download:
            self._show()

    def _show(self) -> None:
        self.release = r = updates.newer(self.releases, betas=self.betas.isChecked())
        self.file = ""
        if r is None:
            self.headline.setText("You have the newest version.")
            self.detail.setText(f"You have {__version__}.")
            self.notes.hide()
            return self.get.hide()
        self.headline.setText(f"CleanFrame {r.version} is available{' (beta)' if r.beta else ''}")
        asset, kind = r.assets.get(about.kind()), about.kind()
        text = f"You have {__version__}. Published {r.published[:10]}."
        if asset:
            what = "installer" if kind == "installed" else "portable version"
            text += (f" The {what} is a download of {about.file_size(asset.size)}. AI engines and models you already "
                     "have are kept.")
        elif kind == "source":
            text += " This copy runs from source, so update it with Git or the release page."
        else:
            text += " It has no file for this kind of installation. See the release page."
        self.detail.setText(text)
        self.notes.show()
        self.notes.setMarkdown(r.notes or "No release notes.")
        self.get.setText("Download")
        self.get.setVisible(asset is not None)

    def _get(self) -> None:
        if self.file:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(self.file).parent)))
            return
        if self.download:
            self.download.cancelled = True
            return
        self.download = job = Download(self.release.assets[about.kind()])
        self.bar.setValue(0)
        self.bar.show()
        self.get.setText("Stop")
        self.again.setEnabled(False)

        def end() -> None:
            job.wait()
            self.download = None
            self.bar.hide()
            self.again.setEnabled(True)
            self.get.setText("Download")

        def done(file: str) -> None:
            end()
            self.file = file
            self.get.setText("Show in folder")
            self.detail.setText("Downloaded, and its checksum is right. " + (
                "Close CleanFrame, then start the installer from its folder. Your settings, projects, models and "
                "finished previews stay." if about.kind() == "installed" else
                "Close CleanFrame, unpack the file over the old folder. Your Data folder stays."))

        def fail(message: str, hint: str) -> None:
            end()
            self.detail.setText(f"{message} {hint}")

        job.progress.connect(lambda f: self.bar.setValue(int(f * 1000)))
        job.finished_file.connect(done)
        job.failed.connect(fail)
        job.stopped.connect(end)
        job.start()

    def reject(self) -> None:
        for thread in (self.download, self.checking):
            if thread and thread.isRunning():
                if isinstance(thread, Download):
                    thread.cancelled = True
                thread.wait(16000)
        super().reject()


def use_betas(settings: QSettings) -> bool:
    return settings.value("updates/betas", "-" in __version__, type=bool)
