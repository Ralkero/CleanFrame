"""Processes that play CleanFrame windows for test_queue_recovery.py. Each one is a real process with a queue of its
own, as a window has, and they meet at gates that the test opens."""

from __future__ import annotations

import os
import time
from pathlib import Path


def window(folder: str, name: str, said, gate=None, pause: str = "", paused=None, go_on=None, die: str = "",
           fail_saves: int = 0, add: int = 0, stay=None, close: bool = False) -> None:
    """Start, take over what windows that are gone left behind, and tell the test what was found.

    ``gate``: wait there first, so that several start at the same moment. ``pause``: stop at this point of taking
    over until ``go_on``. ``die``: end at that point, as a crash does. ``fail_saves``: so many attempts to write fail.
    ``add``: jobs of its own, each saved. ``stay``: remain open until then. ``close``: close as a window does."""
    import cleanframe.desk.keep as keeping

    keep = keeping.Keep(Path(folder))

    def at(point: str) -> None:
        if point == pause:
            paused.set()
            go_on.wait(30)
        if point == die:
            os._exit(9)

    if hasattr(keeping.Keep, "_at"):
        keep._at = at
    else:  # The audited version: taking over is one renaming, and there is nothing else to stop at.
        rename = os.rename

        def renamed(a, b):
            rename(a, b)
            if ".json-" in str(b):
                at("claimed")

        keeping.os.rename = renamed
    if fail_saves:
        left, opened = [fail_saves], Path.open

        def no_room(self, mode="r", *more, **options):
            if self.suffix == ".part" and "w" in mode and left[0] > 0:
                left[0] -= 1
                raise OSError(28, "No space left on device")
            return opened(self, mode, *more, **options)

        Path.open = no_room
    at("start")
    if gate is not None:
        gate.wait(30)
    tasks, notes = keep.load()
    mine = [t["id"] for t in tasks]
    for n in range(add):
        tasks.append({"id": f"{name}-{n}", "title": f"{name} {n}"})
        keep.save(tasks)
        time.sleep(0.002)
    said.put({"name": name, "pid": os.getpid(), "tasks": mine, "notes": notes, "file": keep.file.name,
              "failed": keep.failed, "all": [t["id"] for t in tasks]})
    if stay is not None:
        stay.wait(60)
    if fail_saves:
        said.put({"name": name, "again": keep.save(tasks), "failed": keep.failed})
    if close:
        keep.save(tasks, closed=True)
        if hasattr(keep, "release"):
            keep.release()
        said.close()
        said.join_thread()
    else:
        said.close()
        said.join_thread()  # What was said has to be on its way before the end.
        os._exit(0)  # Without a word, as when the power goes.
