"""What helps with jobs that take hours: estimates from earlier work, the taskbar, the tray, notifications, sleep."""

import sys

import numpy as np
import pytest
from PySide6.QtGui import QWindow

from cleanframe.desk import awake, taskbar
from cleanframe.desk.forecast import Ask, workload
from cleanframe.desk.queue import DONE, FAILED, PAUSED, RUNNING, Task
from cleanframe.pipeline.course import Course
from cleanframe.pipeline.speeds import Speeds
from cleanframe.project import ExportSettings


# -- speeds
def test_speeds_only_speak_about_what_was_measured(tmp_path):
    s = Speeds(tmp_path / "speeds.json")
    assert s.seconds("render propainter cuda", 1e5) is None
    s.learn("render propainter cuda", 100_000, 0.4, crop=400_000, scale=0.5)
    assert s.seconds("render propainter cuda", 100_000) == pytest.approx(0.4)
    assert s.seconds("render propainter cuda", 200_000) == pytest.approx(0.8)  # It goes by the size.
    assert s.seconds("render propainter cuda", 400_000) is None  # Too far away to say.
    assert s.seconds("render sttn cuda", 100_000) is None and s.seconds("render propainter cuda", 0) is None
    assert s.scale("render propainter cuda", 400_000) == 0.5 and s.scale("render propainter cuda", 90_000) == 1.0


def test_the_nearest_speeds_count_and_one_odd_one_does_not(tmp_path):
    s = Speeds(tmp_path / "speeds.json")
    for seconds in (1.0, 1.1, 9.0, 1.05, 0.95):
        s.learn("x", 1000, seconds)
    s.learn("x", 2000, 40.0)
    assert Speeds(tmp_path / "speeds.json").seconds("x", 1000) == pytest.approx(1.05)
    for n in range(60):
        s.learn("x", 1000, 2.0 + n / 1000)
    assert len(s._kinds["x"]) == 24 and s.seconds("x", 1000) == pytest.approx(2.0, abs=0.1)


@pytest.mark.parametrize("text", ["", "[]", "{", '{"format": 9, "kinds": {"x": []}}', '{"format": 1, "kinds": 4}',
                                  '{"format": 1, "kinds": {"x": [1, {}, {"pixels": 0, "seconds": 1}]}}'])
def test_a_damaged_file_of_speeds_is_no_problem(tmp_path, text):
    (tmp_path / "s.json").write_text(text)
    s = Speeds(tmp_path / "s.json")
    assert s.seconds("x", 10) is None
    s.learn("x", 10, float("nan"))
    s.learn("x", 10, 1.0)
    assert Speeds(tmp_path / "s.json").seconds("x", 10) == 1.0


def test_a_course_says_how_long_only_if_everything_was_measured(tmp_path):
    said = {}

    def report(_stage, _fraction):
        pass

    report.status = said.update
    speeds = Speeds(tmp_path / "s.json")
    course = Course(report, speeds, export=100, check=100)
    course.expect("render", 300.0, True)
    course("render", "", 0.0)
    assert said["expected"] is None  # Nobody knows how long the export takes.
    speeds.learn("export", 1000, 0.5)
    speeds.learn("check", 1000, 0.1)
    course.expect_like("export", "export", 1000, 100)
    course.expect_like("check", "check", 1000, 100)
    course("render", "", 0.0, own=150.0)
    assert said["expected"] == 360 and said["own"] == pytest.approx(150 / 360, abs=0.001)
    course.lead = 12
    course("render", "", 0.5)
    assert said["expected"] == 222 and "own" not in said or said["own"] is not None
    course.lead = 0
    course("export", "", 0.5, own=None)
    assert said["expected"] == 35 and said["overall"] == pytest.approx(325 / 360, abs=0.001) and said["own"] is None


def test_how_much_a_waiting_job_is(make_project, clip, tmp_path):
    project, info, index = make_project(clip, stop=40)
    project.export = ExportSettings("libx264", "high")
    project.save(tmp_path / "p.cleanframe")
    speeds = Speeds(tmp_path / "s.json")

    def ask(kind="preview", ranges=((10, 50),), **more):
        return workload(Ask("a", (), tmp_path / "p.cleanframe", kind, ranges, codec="h264", **more), ("cpu",), speeds)

    load = ask()
    assert (load.frames, load.ready, load.seconds) == (30, 0, None)
    speeds.learn("render opencv cpu", 60_000, 0.01)
    load = ask()
    assert load.seconds is not None and 0.05 < load.seconds < 1.0
    assert ask("export").seconds is None  # Encoding was not measured.
    speeds.learn("export libx264 high", info.width * info.height, 0.5)
    assert ask("export").seconds == pytest.approx(load.seconds + 40 * 0.5)
    assert ask("export", clean=False).seconds == pytest.approx(20) and ask("export", clean=False).frames == 0
    assert ask(areas=("other",)).frames == 0


# -- the system's side
@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_the_request_to_stay_awake_is_given_back():
    import ctypes

    kernel, a = ctypes.windll.kernel32, awake.Awake()
    a.set(True)
    assert a.on and kernel.SetThreadExecutionState(ctypes.c_uint(0x80000001)) & 1  # What was asked for before.
    a.set(False)
    assert not a.on and not kernel.SetThreadExecutionState(ctypes.c_uint(0x80000000)) & 1


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_windows_takes_the_progress(desk, monkeypatch):
    """The real interface, for a window that nobody sees."""
    d = desk()
    monkeypatch.delenv("CLEANFRAME_SILENT")
    bar = taskbar.Taskbar()
    if bar._it is None:
        pytest.skip("This Windows has no taskbar")
    import ctypes

    user = ctypes.windll.user32
    user.CreateWindowExW.restype = ctypes.c_void_p
    user.CreateWindowExW.argtypes = [ctypes.c_ulong, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_ulong,
                                     *[ctypes.c_int] * 4, *[ctypes.c_void_p] * 4]
    handle = user.CreateWindowExW(0, "Static", "test", 0, 0, 0, 1, 1, None, None, None, None)
    for state in (taskbar.UNKNOWN, taskbar.NORMAL, taskbar.PAUSED, taskbar.ERROR, taskbar.NONE):
        bar.show(handle, state, 0.5)
        assert bar._shown[0] == state
    user.DestroyWindow(ctypes.c_void_p(handle))
    assert d


# -- in the window
@pytest.fixture
def busy(desk, clip, monkeypatch):
    """A window whose queue is played by the test."""
    d = desk(clip)
    s = d.s
    s.edit.document.rectangle(100, 180, 320, 220)
    s.edit.edited()
    asleep = []
    monkeypatch.setattr(awake.Awake, "_windows", staticmethod(lambda on: asleep.append(on) or True))
    monkeypatch.setattr(awake.Awake, "_linux", lambda _s, on, _why: asleep.append(on) or True)
    d.asleep = asleep
    q = s.work.queue

    class Bench:
        hardware, jobs, process = {"gpu": "Test", "devices": ["cpu"]}, [], object()

        def busy(self):
            return bool(self.jobs)

        def request(self, op, **more):
            self.jobs.append(more)

        def control(self, _what):
            pass

        def end(self, how, *what):
            self.jobs.pop()[how](*what)
            d.spin(0.05)

        def close(self):
            pass

    q.engine = s.work.engine = d.bench = Bench()
    monkeypatch.setattr(QWindow, "isActive", lambda _w: False)  # The user looks at something else.

    def add(n, kind="preview", **more):
        return q.add(Task(kind, f"Job {n}", s.project_id, "v.mp4", ranges=[(n, n + 5)], **more), s.project())

    d.add, d.q, d.look = add, q, s.attention
    return d


def test_sleep_is_held_off_only_while_something_runs(busy):
    d = busy
    d.add(1)
    assert d.look.awake.on
    d.q.pause()
    assert not d.look.awake.on
    d.q.resume()
    assert d.look.awake.on
    d.bench.end("failed", "No.", "")
    assert not d.look.awake.on and d.asleep == [True, False, True, False]
    d.s.prefs.set("stay_awake", False)
    d.add(2)
    assert not d.look.awake.on
    d.s.prefs.set("stay_awake", True)
    assert d.look.awake.on
    d.close()
    assert d.asleep[-1] is False


def test_one_notification_for_the_whole_queue(busy, tmp_path):
    d = busy
    a, b, c = d.add(1), d.add(2), d.add(3)
    d.bench.end("done", {})
    assert d.look.told == [] and b.state == RUNNING
    d.bench.end("failed", "It broke.", "")
    assert [t for t, _ in d.look.told] == ["A job did not work"]
    d.bench.end("done", {})
    assert d.look.told[1:] == [("Everything is finished", "2 of 3 jobs are done, 1 did not work.")]
    d.spin(0.1)
    d.q.next()
    d.q.changed.emit()
    assert len(d.look.told) == 2 and (a.state, b.state, c.state) == (DONE, FAILED, DONE)


def test_notifications_as_the_user_wants_them(busy, monkeypatch):
    d = busy
    rang = []
    monkeypatch.setattr(d.look, "sound", lambda: rang.append(1))
    d.s.prefs.set("notify", "job")
    d.s.prefs.set("notify_sound", True)
    d.add(1), d.add(2)
    d.bench.end("done", {})
    assert d.look.told == [("Finished", "Job 1")] and not rang
    d.bench.end("done", {})
    assert len(d.look.told) == 2 and rang == [1]
    d.s.prefs.set("notify", "off")
    d.add(3)
    d.bench.end("failed", "No.", "")
    d.add(4)
    d.bench.end("done", {})
    assert len(d.look.told) == 2 and rang == [1]
    monkeypatch.setattr(QWindow, "isActive", lambda _w: True)
    d.s.prefs.set("notify", "job")
    d.add(5)
    d.bench.end("done", {})
    assert len(d.look.told) == 2  # Whoever looks at the window sees it there.


def test_what_the_taskbar_shows(busy):
    d, shown = busy, []

    class Bar:
        def show(self, _window, state, share=0.0):
            if not shown or shown[-1] != state:
                shown.append(state)

    d.look.taskbar = Bar()
    d.add(1)
    d.bench.jobs[-1]["status"]({"stage": "Rendering", "overall": 0.3})
    d.look.update()
    d.q.pause()
    assert d.q.running().state == PAUSED
    d.q.resume()
    d.bench.end("failed", "No.", "")
    d.look.update()
    assert shown[-5:] == [taskbar.UNKNOWN, taskbar.NORMAL, taskbar.PAUSED, taskbar.NORMAL, taskbar.ERROR]
    d.look._failed = False
    d.s.prefs.set("taskbar", False)
    d.add(2)
    assert shown[-1] == taskbar.NONE


def test_into_the_tray_and_back(busy):
    d = busy
    d.s.prefs.set("to_tray", True)
    d.add(1)
    d.window.showMinimized()
    d.spin(0.2)
    assert not d.window.isVisible() and d.look._hidden and d.q.running()
    d.bench.jobs[-1]["status"]({"stage": "Rendering Area 1", "overall": 0.42})
    assert "42%" in d.look.tip(d.s.work.progress) and "Rendering Area 1" in d.look.tip(d.s.work.progress)
    assert len(d.look.tip({**d.s.work.progress, "stage": "x" * 300})) <= 127
    d.look.show()
    d.spin(0.2)
    assert d.window.isVisible() and d.window.visibility() != QWindow.Visibility.Minimized and not d.s._closed


def test_the_queue_as_a_whole_and_the_details(busy):
    d, w = busy, busy.s.work
    d.add(1)
    assert w.progress["behind"] == "" and not w.overall["on"]
    d.add(10), d.add(20)
    d.until(lambda: w.forecast.idle, 20, "the forecast")
    status = {"stage": "Rendering Area 1", "overall": 0.5, "area": "Area 1", "layer": "x", "at": 3, "frames": [2, 5],
              "engine": "opencv", "size": [640, 360], "scale": 0.5, "window": 40, "expected": 600.0, "own": 0.5,
              "ram": 1 << 30, "reused": [3, 8], "blending": None}
    d.bench.jobs[-1]["status"](status)
    assert w.overall["text"] == "Job 1 of 3   ·   0 done, 2 to come" and "13 area frames to make" in w.overall["work"]
    rows = {r["name"]: r["value"] for r in w.progress["rows"] + w.progress["more"]}
    assert rows["The model sees"] == "320 × 176, 50% of 640 × 360" and rows["At a time"] == "40 frames"
    assert rows["Device"] == "Test" and rows["Used again"].startswith("3 of 8")
    assert "10 min" in rows["Time left"] and "5 min" in rows["Left for this area"]
    assert "Graphics memory" not in rows and "Blending" not in rows  # What is not known is not shown.
    assert w.progress["behind"] == "2 more jobs"  # Nothing is known about how long those take.
    d.s.prefs.set("queue_details", True)
    d.s.cmd.run("queue")
    d.spin(0.2)
    d.bench.end("done", {})
    assert w.overall["text"].startswith("Job 2 of 3   ·   1 done")


def test_the_worker_learns_how_fast_it_is(desk, clip, tmp_path):
    d = desk(clip, ai=True)
    s = d.s
    s.edit.document.rectangle(100, 180, 320, 220)
    s.edit.edited()
    s.work.export(str(tmp_path / "a.mp4"), ExportSettings("libx264", "high"), True)
    d.until(lambda: s.work.queue.running() is None and not s.work.queue.waiting(), 90, "the export")
    [task] = s.work.queue.tasks
    assert task.state == DONE, task.error
    assert task.about["ram"] > 1 << 20 and "at" in task.about
    assert np.isfinite(task.took or task.worked())
