"""The first-launch setup, the components window and starting the worker, with a made-up engine and small packages."""

import sys
import time
from dataclasses import replace

import pytest
from PySide6.QtCore import QObject, QProcess, QSettings, QTimer, Signal

from cleanframe import hardware, paths
from cleanframe.components import runtimes
from cleanframe.desk import engine as engine_module
from cleanframe.ui import components, installer, setup, updates, window

from .test_components import DATA, SHARED, engine, home, server, sha, torch  # noqa: F401
from .test_ui import app, until  # noqa: F401
from .test_updates import release


class Worker(QObject):
    """Stands in for the worker process. ``problem`` is what goes wrong when it starts."""

    ready = Signal(dict)
    broken = Signal(str)

    def __init__(self):
        super().__init__()
        self.problem, self.hardware, self.log = "", {}, []

    def stop(self):
        self.log.append("stop")

    def start(self):
        self.log.append("start")

    def restart(self):
        self.log.append(f"restart {runtimes.active_id()} {runtimes.active() and runtimes.active().name}")
        if self.problem and runtimes.active_id() in self.problem:
            QTimer.singleShot(0, lambda: self.broken.emit("DLL load failed"))
        else:
            QTimer.singleShot(0, lambda: self.ready.emit({"devices": ["cpu"]}))

    def request(self, op, done=None, **_more):
        good = {"installed": True, "ok": True, "device": "cpu", "problem": ""}
        QTimer.singleShot(0, lambda: done({"result": {"gpu": "", "device": "cpu", "engines": {"opencv": good}}}))


COMPUTER = hardware.Computer("Windows", "Processor", 32 << 30, (), 100 << 30)


@pytest.fixture
def boxes(monkeypatch):
    seen = []
    for module in (setup, components):
        monkeypatch.setattr(module, "tell", lambda parent, *text: seen.append(text))
        monkeypatch.setattr(module, "ask", lambda parent, *text: seen.append(text) or True)
    return seen


@pytest.fixture
def dialog(app, engine, home, boxes):  # noqa: F811
    engine(torch(), SHARED)
    worker = Worker()
    d = setup.SetupDialog(None, worker, QSettings(str(home / "s.ini"), QSettings.Format.IniFormat), COMPUTER)
    for tick in d.models.values():
        tick.setChecked(False)
    d.show()
    yield d
    if d.installer:
        d.installer.cancel()
        d.installer.wait()
    d.switch = None
    d.close()


def page(d):
    return d.pages.currentIndex()


def test_from_start_to_finish(app, dialog):  # noqa: F811
    assert setup.wanted(dialog.settings)
    dialog.next.click()
    assert dialog.engine_choice() == "cpu", "the recommended engine is chosen beforehand"
    dialog.next.click()
    assert page(dialog) == setup.STORAGE and dialog.next.text() == "Install" and "Together" in dialog.summary.text()
    assert not paths.runtime_dir().exists() or not any(paths.runtime_dir().iterdir()), "nothing before Install"
    dialog.next.click()
    until(app, lambda: page(dialog) == setup.READY)
    assert dialog.worked and runtimes.active_id() == "cpu" and "Basic fill works" in dialog.outcome.text()
    dialog.next.click()
    assert not setup.wanted(dialog.settings), "it must not come back by itself"


def test_non_commercial_models_are_never_chosen_beforehand(app, engine, home):  # noqa: F811
    engine(torch())
    d = setup.SetupDialog(None, Worker(), QSettings(str(home / "s.ini"), QSettings.Format.IniFormat), COMPUTER)
    assert d.models["lama"].isChecked() and not d.models["propainter"].isChecked()


def test_without_ai(dialog):
    dialog.next.click()
    dialog.choices[""].setChecked(True)
    dialog.next.click()
    assert page(dialog) == setup.READY and not runtimes.ready()


def test_skipping_is_remembered(dialog):
    dialog.later.click()
    assert not setup.wanted(dialog.settings)


def test_stop_and_continue(app, dialog, server):  # noqa: F811
    dialog._show(setup.STORAGE)
    big = next(n for n in server.files if n.startswith("numbers"))
    # The connection is cut after every 10 bytes for as long as it takes, so the 5 MB cannot be there before "Stop"
    # is clicked. (It was cut 50 times, which a fast computer gets through first: the click then met the test of
    # the engines, which cannot be stopped, and this test waited for a page that was not to come. Seen on Linux.)
    server.cut[big] = [10] * 200_000
    dialog.next.click()
    until(app, lambda: "numbers" in dialog.stage.text())
    dialog.later.click()
    until(app, lambda: page(dialog) == setup.STORAGE)
    assert dialog.next.text() == "Continue installing" and not runtimes.ready()
    server.cut.clear()
    dialog.next.click()
    until(app, lambda: page(dialog) == setup.READY)
    assert dialog.worked


def test_a_failed_download_can_be_tried_again(app, dialog, server, boxes):  # noqa: F811
    server.status[next(iter(server.files))] = 404
    dialog._show(setup.STORAGE)
    dialog.next.click()
    until(app, lambda: boxes)
    assert boxes[0][0] == "Not finished" and dialog.next.text() == "Try again"
    server.status.clear()
    dialog.next.click()
    until(app, lambda: page(dialog) == setup.READY)


def test_installed_is_not_the_same_as_working(app, dialog):  # noqa: F811
    dialog.engine.problem = "cpu"
    dialog._show(setup.STORAGE)
    dialog.next.click()
    until(app, lambda: page(dialog) == setup.READY)
    assert dialog.worked is False
    assert "did not succeed" in dialog.outcome.text() and "DLL load failed" in dialog.outcome.text()


def test_too_little_space_and_too_long_paths(app, dialog, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(setup, "inspect", lambda folder=None: replace(COMPUTER, disk_free=1000))
    dialog._show(setup.STORAGE)
    assert not dialog.next.isEnabled() and "not enough" in dialog.space.text()
    monkeypatch.setattr(setup, "inspect", lambda folder=None: COMPUTER)
    dialog._summary()
    assert dialog.next.isEnabled()
    dialog.folder = tmp_path / ("x" * 200)
    dialog._summary()
    assert not dialog.next.isEnabled() and "too long" in dialog.space.text()


# -- replacing engines
def switch(app, worker, folder):  # noqa: F811
    out = []
    s = installer.Switch(worker, folder)
    s.done.connect(lambda result, problem: out.append(problem))
    s.start()
    until(app, lambda: out)
    return out[0]


def test_a_new_engine_that_fails_is_not_kept_in_use(app, engine):  # noqa: F811
    engine(torch())
    old = runtimes.install("cpu")
    runtimes.choose(old)
    engine(torch(b"2"), key="gpu")
    new, worker = runtimes.install("gpu"), Worker()
    worker.problem = "gpu"
    problem = switch(app, worker, new)
    assert "DLL load failed" in problem and "used before" in problem
    assert runtimes.active() == old and worker.log[-1].startswith("restart cpu")
    worker.problem = ""
    assert switch(app, worker, new) == "" and runtimes.active() == new


def test_check_repair_and_remove(app, engine, boxes):  # noqa: F811
    engine(torch(), SHARED)
    folder = runtimes.install("cpu")
    runtimes.choose(folder)
    worker = Worker()
    d = components.ComponentsDialog(None, worker)
    row = d.rows["cpu"]
    assert row["state"].text() .startswith("In use, ") and row["repair"].isHidden() and row["get"].isHidden()
    (folder / "torch/lib/a.dll").write_bytes(b"broken")
    row["check"].click()
    until(app, lambda: not d.working)
    assert row["state"].text() == "Damaged" and not row["repair"].isHidden()
    row["repair"].click()
    until(app, lambda: not d.working)
    assert row["state"].text() .startswith("In use, ") and runtimes.check(folder) == []
    assert worker.log[0] == "stop" and worker.log[1].startswith("restart"), "the worker has to let go of the files"
    row["drop"].click()
    assert row["state"].text() == "Not installed" and not folder.exists() and boxes
    d.close()


def test_the_non_commercial_licence_has_to_be_accepted(app, engine):  # noqa: F811
    engine(torch())
    d = components.ComponentsDialog(None, Worker())
    row = d.rows["propainter"]
    assert not row["get"].isEnabled()
    row["agree"].setChecked(True)
    assert row["get"].isEnabled()
    d.close()


# -- the worker process
def test_the_packaged_app_starts_its_own_worker_program(monkeypatch, tmp_path):
    monkeypatch.setattr("sys.frozen", True, raising=False)
    monkeypatch.setattr("sys.executable", str(tmp_path / "CleanFrame.exe"))
    program, arguments = engine_module.worker_command()
    assert program == str(tmp_path / "CleanFrameWorker.exe") and arguments == ["worker"]


@pytest.mark.parametrize("what", ["missing", "broken"])
def test_a_worker_that_cannot_start_is_explained(app, home, monkeypatch, what):  # noqa: F811
    commands = {"missing": ((str(home / "missing.exe"), []), "missing.exe"),
                "broken": ((sys.executable, ["-c", "raise SystemExit('a library is missing')"]), "library is missing")}
    command, words = commands[what]
    monkeypatch.setattr(engine_module, "worker_command", lambda: command)
    e, seen, failed = engine_module.Engine(), [], []
    e.broken.connect(seen.append)
    until(app, lambda: seen)
    assert words in seen[0]
    e.request("frames", done=lambda r: None, failed=lambda *m: failed.append(m))
    until(app, lambda: failed)
    assert len(seen) == 1, "it must not keep trying"
    e.close()


def test_the_worker_can_be_stopped_and_started(app, home):  # noqa: F811
    e, seen = engine_module.Engine(), []
    e.ready.connect(seen.append)
    until(app, lambda: seen)
    e.restart()
    until(app, lambda: len(seen) == 2)
    assert e.process.state() == QProcess.ProcessState.Running
    e.stop()
    assert e.process is None or e.process.state() == QProcess.ProcessState.NotRunning
    e.close()


# -- updates
def test_update_window(app, home, monkeypatch, server):  # noqa: F811
    from cleanframe import about
    from cleanframe import updates as logic

    monkeypatch.setattr(about, "kind", lambda: "installed")
    settings = QSettings(str(home / "s.ini"), QSettings.Format.IniFormat)
    found = logic.read([release("v9.0.0-beta.1", prerelease=True), release("v8.0.0")])
    d = updates.UpdateDialog(None, settings, found)
    assert "9.0.0-beta.1" in d.headline.text() and not d.get.isHidden()
    d.betas.setChecked(False)
    assert "8.0.0" in d.headline.text()
    server.files["u"] = DATA
    d.release = replace(d.release, assets={"installed": logic.Asset("CleanFrame-Setup-8.0.0-x64.exe", server.url("u"),
                                                                    len(DATA), sha(DATA))})
    d.get.click()
    until(app, lambda: d.file)
    assert "checksum is right" in d.detail.text() and d.get.text() == "Show in folder"
    d.close()
    d = updates.UpdateDialog(None, settings, logic.read([release("v0.1.0")]))
    assert "newest" in d.headline.text() and d.get.isHidden()
    d.close()
    d = updates.UpdateDialog(None, settings, api="http://127.0.0.1:9/")
    until(app, lambda: "could not be looked up" in d.headline.text())
    d.close()


def test_nothing_is_asked_without_permission(app, home, monkeypatch):  # noqa: F811
    asked = []
    monkeypatch.setattr(window.Window, "_look_for_updates", lambda self: asked.append(1))
    monkeypatch.setattr(window.QTimer, "singleShot", lambda ms, *rest: rest[-1]() if ms == 8000 else None)
    monkeypatch.setattr(setup, "wanted", lambda settings: False)
    w = window.Window()
    w.settings.setValue("updates/auto", False)
    w.started()
    assert not asked
    w.settings.setValue("updates/auto", True)
    w.started()
    assert asked == [1]
    w.close()


def test_components_say_what_was_really_tested():
    from cleanframe.ui.components import proof

    def ran(ok, device="cuda", installed=True):
        return {"ok": ok, "device": device, "installed": installed}

    result = {"engines": {"opencv": ran(True, "cpu"), "lama": ran(True), "sttn": ran(False),
                          "propainter": ran(False, "", False)}}
    assert proof({}, "") == proof({}, "lama") == "not tested yet"
    assert proof(result, "") == proof(result, "lama") == "works on the graphics card"
    assert proof(result, "sttn") == "test failed" and proof(result, "propainter") == "not tested yet"
    assert proof({"engines": {"opencv": ran(True, "cpu")}}, "") == "not tested yet"


SLOW_WORKER = """
import json, sys, time
first = json.loads(sys.stdin.readline())
print(json.dumps({"id": first["id"], "event": "event", "hardware": {"started": time.time()}}), flush=True)
%s
"""  # Like the real one with a graphics card: it answers at once, and is ready ten seconds later.


def test_a_worker_that_ends_while_the_card_is_prepared_is_replaced(app, home, monkeypatch):  # noqa: F811
    """It counted as one that can never start, and every later job failed."""
    command = sys.executable, ["-c", SLOW_WORKER % "sys.stdin.read()"]
    monkeypatch.setattr(engine_module, "worker_command", lambda: command)
    e, broken, failed = engine_module.Engine(), [], []
    e.broken.connect(broken.append)
    until(app, lambda: e.hardware)
    for _ in range(4):  # Any number of times, if CleanFrame itself ended it.
        old, before = e.process, e.hardware
        e.request("reconstruct", done=None, failed=lambda m, h: failed.append(m),
                  cancelled=lambda: failed.append("stopped"))
        e._force_stop([j for j in e._jobs.values() if j.op == "reconstruct"])
        until(app, lambda: e.process is not old and e.hardware != before)  # noqa: B023
    assert failed == ["stopped"] * 4 and not broken
    # What starts next, because the job was stopped, must reach the new worker and not go down with the old one.
    old = e.process
    e.request("reconstruct", done=None, failed=lambda m, h: failed.append(m), cancelled=lambda: e.request(
        "export", done=None, failed=lambda m, h: failed.append(m)))
    e._force_stop([j for j in e._jobs.values() if j.op == "reconstruct"])
    until(app, lambda: e.process is not old and any(j.op == "export" for j in e._jobs.values()))
    until(app, lambda: e._greeted)
    assert failed == ["stopped"] * 4 and any(j.op == "export" for j in e._jobs.values())
    old, before = e.process, e.hardware
    old.kill()  # Not by CleanFrame.
    until(app, lambda: e.process is not old and e.hardware != before)
    assert not broken
    e.close()


def test_a_worker_that_always_ends_at_the_card_is_not_started_forever(app, home, monkeypatch):  # noqa: F811
    log = home.parent / "starts.txt"
    command = sys.executable, ["-c", SLOW_WORKER % f"open({str(log)!r}, 'a').write('x'); sys.exit(3)"]
    monkeypatch.setattr(engine_module, "worker_command", lambda: command)
    e, broken = engine_module.Engine(), []
    e.broken.connect(broken.append)
    until(app, lambda: broken)
    for _ in range(100):
        app.processEvents()
        time.sleep(0.005)
    assert len(broken) == 1 and log.read_text() == "xxx"
    e.close()
