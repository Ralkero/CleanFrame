"""Which window opens, and what happens if the new one cannot. In processes of their own, as Qt can only start once."""

import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest

from cleanframe.ui import app

RUN = """
import sys
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox
from cleanframe.ui import app
import cleanframe.quick.app as quick
import cleanframe.ui.window as classic
boxes = []
def answer(box):
    boxes.append(box.text())
    wanted = sys.argv[2]
    button = next((b for b in box.buttons() if wanted and wanted in b.text()), box.buttons()[0])
    button.click()
    box.clickedButton = lambda: button
    return 0
QMessageBox.exec = answer
broken = sys.argv[1]
if broken == "raises":
    def shell(*_a, **_k): raise quick.Failed("No graphics")
    quick.Shell = shell
elif broken == "never":
    quick.PATIENCE = 300
    import PySide6.QtQuick as q
    old = quick.start
    def start(file, drawn, failed):
        return old(file, lambda: None, failed)
    quick.start = start
elif broken == "dies":
    def start(*_a):
        import os; os._exit(7)
    quick.start = start
timers = []
real = QApplication.exec
def go(*_a):
    def look():
        l = found[0]
        print("NEW" if l.shell else "CLASSIC" if l.window else "NOTHING", "|".join(boxes),
              l.settings.value("interface", "-"), l.settings.value("quick/starting", "-"), sep=";", flush=True)
        if l.shell: l.shell.window.close()
        if l.window: l.window._dirty = False; l.window.close()
        QTimer.singleShot(0, QApplication.quit)
    QTimer.singleShot(3500 if broken == "never" else 1500, look)
    return real()
found = []
first = app.Launcher.__init__
def init(self, *a): first(self, *a); found.append(self)
app.Launcher.__init__ = init
QApplication.exec = go
sys.exit(app.run(sys.argv[3:]))
"""


def start(home, *arguments, broken="", answer="", settings=""):
    home.mkdir(exist_ok=True)
    if settings:
        (home / "settings.ini").write_text(settings, "utf-8")
    env = {**os.environ, "CLEANFRAME_HOME": str(home), "QT_QPA_PLATFORM": "offscreen", "PYTHONUTF8": "1"}
    done = subprocess.run([sys.executable, "-c", RUN, broken, answer, *arguments], env=env, capture_output=True,
                          text=True, encoding="utf-8", timeout=60)
    line = next((x for x in done.stdout.splitlines() if ";" in x), "")
    return done.returncode, line.split(";"), done.stderr


def test_the_choice_is_read_from_arguments_and_settings(monkeypatch, tmp_path):
    monkeypatch.setenv("CLEANFRAME_HOME", str(tmp_path))
    assert app._choice([]) == ("classic", "")
    assert app._choice(["--new", "a.mp4"]) == ("new", "a.mp4")
    (tmp_path / "settings.ini").write_text("[General]\ninterface=new\n", "utf-8")
    assert app._choice(["a.mp4"]) == ("new", "a.mp4")
    assert app._choice(["--legacy"]) == ("classic", "")


def test_every_way_to_start(tmp_path):
    """Side by side, because each needs a few seconds."""
    chosen = "[General]\ninterface=new\n"
    died = chosen + "[quick]\nstarting=yes\n"
    cases = {
        "plain": (dict(), ["CLASSIC", "", "-", "-"]),
        "asked": (dict(arguments=("--new",)), ["NEW", "", "-", "-"]),
        "chosen": (dict(settings=chosen), ["NEW", "", "new", "-"]),
        "legacy": (dict(arguments=("--legacy",), settings=chosen), ["CLASSIC", "", "new", "-"]),
        "broken": (dict(arguments=("--new",), broken="raises"),
                   ["CLASSIC", "The new window cannot be shown on this computer.", "-", "-"]),
        "for good": (dict(settings=chosen, broken="raises", answer="Always"),
                     ["CLASSIC", "The new window cannot be shown on this computer.", "classic", "-"]),
        "died before": (dict(settings=died, answer="classic"),
                        ["CLASSIC", "The new window did not open last time.", "classic", "-"]),
        "once more": (dict(settings=died, answer="again"),
                      ["NEW", "The new window did not open last time.", "new", "-"]),
    }
    with ThreadPoolExecutor(4) as pool:
        running = {name: pool.submit(start, tmp_path / name, *how.pop("arguments", ()), **how)
                   for name, (how, _) in cases.items()}
        for name, (_, wanted) in cases.items():
            code, seen, errors = running[name].result()
            assert (code, seen) == (0, wanted), (name, errors[-2000:])


def test_a_start_that_takes_the_program_down_is_remembered(tmp_path):
    code, _, _ = start(tmp_path / "h", "--new", broken="dies")
    assert code == 7
    assert "starting=yes" in (tmp_path / "h" / "settings.ini").read_text("utf-8")


@pytest.mark.parametrize("switch", ["--new", "--legacy"])
def test_switching_starts_the_other_window(monkeypatch, switch):
    started = []
    monkeypatch.setattr(subprocess, "Popen", lambda command, **_: started.append(command))
    app._start_again([switch, "a.mp4"])
    assert started == [[sys.executable, "-m", "cleanframe", switch, "a.mp4"]]
