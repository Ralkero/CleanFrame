"""CleanFrame Quick: the Qt Quick prototype. ``python main.py [FILE] [--no-ai]``"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

STARTED = time.perf_counter()
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
# Draw on the window's own thread. With a thread for drawing, Python and Qt can wait for each other for ever, and it is
# not faster: docs/ui/FRONTEND_EVALUATION.md.
os.environ.setdefault("QSG_RENDER_LOOP", "basic")

from PySide6.QtCore import QUrl  # noqa: E402
from PySide6.QtGui import QFontDatabase, QGuiApplication, QIcon  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterType  # noqa: E402
from studio import Studio  # noqa: E402
from video import VideoItem  # noqa: E402


def build(ai: bool = True):
    os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")
    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    app.setApplicationName("CleanFrame Quick")
    app.setWindowIcon(QIcon(str(HERE.parents[2] / "src" / "cleanframe" / "ui" / "app.png")))
    assets = HERE.parent / "assets"
    for font in assets.glob("*.ttf"):
        QFontDatabase.addApplicationFont(str(font))
    qmlRegisterType(VideoItem, "Video", 1, 0, "VideoItem")
    studio = Studio(ai)
    engine = QQmlApplicationEngine()
    engine.addImageProvider("thumbs", studio.thumbs)
    context = engine.rootContext()
    context.setContextProperty("studio", studio)
    context.setContextProperty("tokens", json.loads((assets / "tokens.json").read_text("utf-8")))
    engine.load(QUrl.fromLocalFile(str(HERE / "ui" / "Main.qml")))
    if not engine.rootObjects():
        raise SystemExit("The window could not be made.")
    return app, studio, engine, engine.rootObjects()[0]


def main() -> int:
    files = [a for a in sys.argv[1:] if not a.startswith("--")]
    app, studio, engine, _window = build("--no-ai" not in sys.argv)
    if files:
        studio.open(files[0])
    code = app.exec()
    studio.close()
    del engine
    return code


if __name__ == "__main__":
    sys.exit(main())
