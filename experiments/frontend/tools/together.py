"""Can today's dialogs work in one program with the Qt Quick window? (They are Widgets, the new window is not.)

    python tools/hidden_desktop.py <python> experiments/frontend/tools/together.py OUT
"""

import ctypes
import faulthandler
import os
import sys
import time
from pathlib import Path

from bench import BUILD, HERE, environment

out = Path(sys.argv[1]).resolve()
out.mkdir(parents=True, exist_ok=True)
os.environ.update(environment(out), QT_D3D_NO_VBLANK_THREAD="1", QSG_RENDER_LOOP="basic")
faulthandler.enable()
faulthandler.dump_traceback_later(60, exit=True)
sys.path.insert(0, str(HERE.parent / "quick"))

import main  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from cleanframe.ui import theme  # noqa: E402

app = QApplication([])
theme.apply(app)
_, studio, engine, win = main.build(True)
bad = 0


def spin(done=lambda: False, seconds=1.0) -> bool:
    end = time.time() + seconds
    while not done() and time.time() < end:
        app.processEvents()
        time.sleep(0.001)
    return bool(done())


def check(what, good, seen="") -> None:
    global bad
    bad += not good
    print("ok   " if good else "WRONG", what, seen, flush=True)


studio.open(str(BUILD / "media" / "1080p24.mp4"))
check("the Qt Quick window shows video", spin(lambda: studio.shown is not None, 20))
check("the AI engine answers", spin(lambda: bool(studio.hardware), 60))
encoders: dict = {}
from cleanframe.media.color import planar_format  # noqa: E402

studio.engine.request("encoders", pix_fmt=planar_format(studio.info.pix_fmt), size=[studio.info.width, studio.info.height],
                      done=encoders.update, failed=lambda *a: print(a))
check("and says which formats can be written", spin(lambda: bool(encoders), 20))
studio.togglePlay(1.0, False)

from cleanframe.ui.about import AboutDialog  # noqa: E402
from cleanframe.ui.components import ComponentsDialog  # noqa: E402
from cleanframe.ui.dialogs import ExportDialog  # noqa: E402
from cleanframe.ui.storage import StorageDialog  # noqa: E402

for name, make in {
    "About": lambda: AboutDialog(None, studio.engine, lambda: None),
    "Components": lambda: ComponentsDialog(None, studio.engine),
    "Export": lambda: ExportDialog(None, studio.info, studio.index, encoders["encoders"], True, ""),
    "Storage": lambda: StorageDialog(None, "", studio.info.fingerprint, set, lambda _what, _then: None, studio.engine, False),
}.items():
    try:
        d = make()
        d.winId()
        d.windowHandle().setTransientParent(win)
        d.setModal(True)
        d.show()
        before = studio.shown.index
        spin(seconds=0.8)
        ok = d.isVisible() and d.grab().save(str(out / f"{name}.png"))
        check(f"{name}: opens over the Qt Quick window, and the video goes on", ok and studio.shown.index != before, (before, studio.shown.index))
        d.close()
    except Exception as exc:  # What does not fit is the result here.
        check(f"{name}: opens", False, repr(exc))
studio.close()
print("problems:", bad, flush=True)
ctypes.windll.kernel32.TerminateProcess(ctypes.c_void_p(-1), int(bool(bad)))
