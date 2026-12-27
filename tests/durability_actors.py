"""A process of its own for test_queue_durability.py: a new CleanFrame that finds a queue on disk and works on it with
the real engine. Run as ``python durability_actors.py <queue folder> <temporary folder> <answer file>``."""

from __future__ import annotations

import hashlib
import json
import sys
import time
from pathlib import Path


def main(folder: str, temp: str, answer: str) -> int:
    from PySide6.QtCore import QCoreApplication

    app = QCoreApplication(sys.argv[:1])
    from cleanframe.desk.engine import Engine
    from cleanframe.desk.keep import Keep
    from cleanframe.desk.queue import DONE, Queue

    engine = Engine()
    queue = Queue(engine, Path(temp), Keep(Path(folder)))
    found = [{"id": t.id, "state": t.state, "hold": t.hold, "error": t.error,
              "file": str(t.file), "sum": hashlib.sha256(t.file.read_bytes()).hexdigest() if t.file.is_file() else ""}
             for t in queue.tasks]
    engine.ready.connect(lambda _h: queue.next())
    end = time.monotonic() + 240
    while not engine.hardware and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.02)
    queue.resume_all()
    while any(t.state != DONE and not t.error for t in queue.tasks) and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.02)
    after = [{"id": t.id, "state": t.state, "error": t.error, "reply": t.reply} for t in queue.tasks]
    Path(answer).write_text(json.dumps({"found": found, "after": after, "saved": queue.close()}), "utf-8")
    engine.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:4]))
