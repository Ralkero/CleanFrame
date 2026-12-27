"""The worker process, spoken to over its own protocol."""

import json
import os
import subprocess
import sys

import pytest


@pytest.fixture
def worker(tmp_path):
    env = {**os.environ, "PYTHONUTF8": "1", "CLEANFRAME_HOME": str(tmp_path / "home")}
    process = subprocess.Popen([sys.executable, "-m", "cleanframe.worker"], env=env, text=True, encoding="utf-8",
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    def send(**message):
        process.stdin.write(json.dumps(message) + "\n")
        process.stdin.flush()

    def last(job):
        for line in process.stdout:
            message = json.loads(line)
            if message["id"] == job and message["event"] not in ("progress", "event"):
                return message
        raise AssertionError("the worker ended early")

    process.send, process.last = send, last
    yield process
    if process.poll() is None:
        process.kill()
    process.wait()


@pytest.fixture
def saved(clip, make_project, tmp_path):
    project, *_ = make_project(clip)
    project.save(tmp_path / "p.cleanframe")
    return str(tmp_path / "p.cleanframe")


def test_replies_while_waiting_for_input(worker):
    """Regression: on Windows, loading numpy waited forever while the protocol was being read."""
    worker.send(id=1, op="hello")
    assert worker.last(1)["hardware"]["devices"][-1] == "cpu"


def test_queued_work_can_be_cancelled_and_the_next_job_runs(worker, saved):
    worker.send(id=1, op="hello")  # Keeps the worker busy while the next messages arrive.
    worker.send(id=2, op="reconstruct", project=saved, ranges=[[0, 50]])
    worker.send(op="pause")
    worker.send(op="cancel")
    assert worker.last(2)["event"] == "cancelled"
    worker.send(id=3, op="reconstruct", project=saved, ranges=[[0, 50]])
    assert worker.last(3)["event"] == "done"


def test_failures_are_explained(worker, saved, clip, tmp_path):
    worker.send(id=1, op="export", project=saved, target=str(clip), clean=True)
    reply = worker.last(1)
    assert reply["event"] == "failed" and "original" in (reply["message"] + reply["hint"]).lower()
    worker.send(id=2, op="reconstruct", project=str(tmp_path / "missing"), ranges=[[0, 1]])
    assert worker.last(2)["event"] == "failed"


def test_ends_when_the_window_does(worker):
    worker.send(id=1, op="hello")
    worker.last(1)
    worker.stdin.close()
    assert worker.wait(timeout=10) == 0


def test_cleaning_from_the_terminal(clip, tmp_path, capsys):
    from cleanframe.__main__ import main

    out = tmp_path / "clean.mp4"
    assert main(["clean", str(clip), str(out), "--rect", "100,180,220,40", "--engine", "opencv", "--device", "cpu"]) \
        == 0, capsys.readouterr().out
    assert out.stat().st_size and "(50 frames, " in capsys.readouterr().out
