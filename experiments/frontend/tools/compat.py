"""Do projects and finished results travel between today's CleanFrame and both prototypes?

    python tools/hidden_desktop.py <python> experiments/frontend/tools/compat.py OUT

CleanFrame's own code makes a project with everything the format knows and the real worker cleans a part of it. Each
prototype opens it and saves it under a new name. Then today's window opens those.
"""

import ctypes
import json
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
from bench import BUILD, HERE, environment
from quick import Driver

bad = 0


def check(what: str, good: bool, seen="") -> None:
    global bad
    bad += not good
    print("ok   " if good else "WRONG", what, seen, flush=True)


def make(path: Path, env: dict):
    from cleanframe.masks import AreaSettings, MaskDocument, RefineSettings
    from cleanframe.media import probe
    from cleanframe.project import ProcessSettings, Project

    info, index = probe(BUILD / "media" / "1080p24.mp4")
    doc = MaskDocument(info.width, info.height, len(index))
    doc.rectangle(470, 870, 1450, 950)
    a = doc.add_layer()
    doc.rectangle(1510, 40, 1790, 90)
    a.start, a.stop, a.locked, a.name = 100, 330, True, "Studio credit"
    a.settings = AreaSettings("opencv", 3, 2, 1.5, 0)
    b = doc.add_layer()
    doc.rectangle(60, 50, 560, 115)
    b.enabled, b.visible, b.name = False, False, "Folge 4 · Überschrift"
    doc.current = 1
    doc.defaults = replace(doc.defaults, backend="opencv", expand=1, feather=1)
    p = Project(info.identity(), (info.width, info.height), doc, refine=RefineSettings(1, 1),
                process=ProcessSettings(backend="opencv"), previews=[(120, 145)])
    p.save(path)
    w = subprocess.Popen([sys.executable, "-m", "cleanframe.worker"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env, text=True, encoding="utf-8")
    w.stdin.write(json.dumps({"id": 1, "op": "reconstruct", "project": str(path), "ranges": [[120, 145]], "areas": None, "force": False, "quick": False}) + "\n")
    w.stdin.flush()
    while (m := json.loads(w.stdout.readline())).get("event") not in ("done", "failed"):
        pass
    w.stdin.write('{"op": "shutdown"}\n')
    w.stdin.close()
    w.wait(30)
    check("today's worker cleans a part of it", m["event"] == "done", m.get("message", ""))
    return p


def rust(source: Path, target: Path, out: Path, env: dict) -> None:
    steps = [{"open": str(source)}, {"wait": "shown"}, {"wait": 800}, {"wait": "looked"},
             {"expect": {"areas": 3, "current": 1, "name": "Studio credit", "start": 100, "stop": 330, "locked": True, "own": True,
                         "expand": 3, "feather": 2, "previews": 1, "finished": [24, 40]}},
             {"set": {"frame": 130, "area": {"n": 0}}}, {"wait": "shown"},
             {"expect": {"finished": [24, 40], "state": "done", "cleaned": True, "own": False, "expand": 1}},
             {"set": {"area": {"n": 2}}}, {"expect": {"enabled": False, "visible": False, "name": "Folge 4 · Überschrift"}}, {"run": "marker"},
             {"set": {"area": {"n": 1}}}, {"set": {"save": str(target)}}, {"wait": 500}, {"expect": {"unsaved": False}}]
    (out / "steps.json").write_text(json.dumps(steps), "utf-8")
    text = subprocess.run([str(BUILD / "target" / "release" / "cleanframe-studio.exe"), "--script", str(out / "steps.json"), "--out", str(out / "rust"),
                           "--data", str(out / "rust-data"), "--no-ai"], env=env, capture_output=True, text=True, encoding="utf-8").stdout
    lines = [x for x in text.splitlines() if x.startswith(("ok", "WRONG", "GAVE", "unknown"))]
    wrong = [x for x in lines if not x.startswith("ok")]
    check(f"Rust window: {len(lines)} checks of the opened project", not wrong and len(lines) > 10, wrong)


def quick(source: Path, target: Path, out: Path) -> None:
    d = Driver(out)
    s = d.studio
    s.open(str(source))
    d.shown(0)
    s.seek(130)
    d.check("shows finished results", d.shown(130) and d.spin(lambda: s.shown.repaired, 5))
    layers = s.document.layers
    d.check("three areas with their details", [(x.name, x.start, x.stop, x.enabled, x.visible, x.locked) for x in layers][1:] ==
            [("Studio credit", 100, 330, True, True, True), ("Folge 4 · Überschrift", 0, 480, False, False, False)])
    d.check("settings of its own", layers[1].settings is not None and layers[1].settings.expand == 3)
    s.save(str(target))
    s.close()
    check("Qt Quick window: the opened project", d.bad == 0)


def back(name: str, made, path: Path, d) -> None:
    """Today's own code and window with a project saved by a prototype."""
    from cleanframe.project import Project
    from cleanframe.ui import window

    p = Project.load(path)
    same = all(np.array_equal(a.bitmap, b.bitmap) and (a.id, a.name, a.start, a.stop, a.enabled, a.visible, a.locked, a.settings) ==
               (b.id, b.name, b.start, b.stop, b.enabled, b.visible, b.locked, b.settings) for a, b in zip(made.document.layers, p.document.layers))
    check(f"{name}: paint, areas and settings are exactly the same", same and len(p.document.layers) == 3)
    check(f"{name}: identity, previews and defaults are the same", (p.id, p.previews, p.defaults(), p.source) == (made.id, made.previews, made.defaults(), made.source))
    w = window.Window()
    w.resize(1440, 900)
    w.show()
    w.open(str(path))
    d.spin(lambda: w.document is not None and w.viewport.shown is not None, 20)
    w.seek(130)
    d.spin(seconds=1.5)
    states = [w._state(x)[0] for x in w.document.layers]
    check(f"{name}: today's window finds the finished results", states[:2] == ["part", "part"] and states[2] == "off", states)
    check(f"{name}: and shows them", bool(w.viewport.shown and w.viewport.shown.cleaned is not None))
    w._dirty = False
    w.close()


if __name__ == "__main__":
    out = Path(sys.argv[1]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    env = environment(out)
    store = out / f"results-{len(list(out.glob('results-*')))}"
    env.update(CLEANFRAME_RESULTS=str(store), CLEANFRAME_HOME=str(out / "home"))
    store.mkdir()
    import os
    os.environ.update(env, QSG_RENDER_LOOP="basic")
    way = sys.argv[2] if len(sys.argv) > 2 else ""
    if way == "today":  # A program of its own, as Widgets and Qt Quick want different application objects.
        from PySide6.QtWidgets import QApplication

        from cleanframe.ui import theme, window

        os.environ["CLEANFRAME_RESULTS"] = str(store.with_name(sys.argv[3]))
        store.rmdir()
        app = QApplication([])
        theme.apply(app)
        window.Engine = type("Silent", (), {"__init__": lambda *a: None, "__getattr__": lambda s, n: Nothing()})

        class Nothing:
            def __call__(self, *a, **k):
                return None

            def connect(self, *_a):
                pass

        class D:
            def spin(self, done=lambda: False, seconds=5.0):
                import time
                end = time.time() + seconds
                while not done() and time.time() < end:
                    app.processEvents()
                    time.sleep(0.005)
        from cleanframe.project import Project
        made = Project.load(out / "made.cleanframe")
        for name in ("rust", "quick"):
            back(name, made, out / f"{name}.cleanframe", D())
    else:
        made = make(out / "made.cleanframe", env)
        rust(out / "made.cleanframe", out / "rust.cleanframe", out, env)
        quick(out / "made.cleanframe", out / "quick.cleanframe", out)
        code = subprocess.run([sys.executable, str(HERE / "compat.py"), str(out), "today", store.name], env=os.environ).returncode
        bad += bool(code)
    print("problems:", bad, flush=True)
    ctypes.windll.kernel32.TerminateProcess(ctypes.c_void_p(-1), int(bool(bad)))
