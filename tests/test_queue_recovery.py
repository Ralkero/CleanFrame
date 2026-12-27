"""CF-04: a job that a window left behind is taken over by exactly one of the windows that start afterwards.

These are real processes that start at the same moment or stop at chosen points. One process after the other cannot
show what this is about."""

import hashlib
import json
import multiprocessing
import os
import queue as queues
import time

import psutil
import pytest

from cleanframe.desk import keep as keeping
from cleanframe.desk.keep import Keep

from .queue_actors import window

CTX = multiprocessing.get_context("spawn")
NEW = hasattr(Keep, "_at")  # False with the audited source, which these tests also run on.


def write(folder, name, ids, *, pid=999999, started=1.0, closed=False, **more):
    """A list as a window leaves it that is gone. By default nobody has that process number."""
    folder.mkdir(exist_ok=True)
    tasks = [{"id": i, "title": i} for i in ids]
    data = {"format": 1, "owner": {"pid": pid, "started": started}, "closed": closed, "changed": time.time(),
            "sum": hashlib.sha256(json.dumps(tasks, sort_keys=True).encode()).hexdigest()[:32], "tasks": tasks, **more}
    (folder / f"{name}.json").write_text(json.dumps(data), "utf-8")
    for i in ids:
        (folder / f"{i}.cleanframe").write_text("a project", "utf-8")
    return folder / f"{name}.json"


class Stage:
    """Starts windows and listens to them."""

    def __init__(self, folder):
        self.folder, self.said, self.made = folder, CTX.Queue(), []

    def start(self, name, **options):
        p = CTX.Process(target=window, args=(str(self.folder), name, self.said), kwargs=options, daemon=True)
        p.start()
        self.made.append(p)
        return p

    def hear(self, count=1, seconds=40):
        try:
            return [self.said.get(timeout=seconds) for _ in range(count)]
        except queues.Empty:
            pytest.fail("a window did not answer")

    def end(self):
        for p in self.made:
            p.join(20)
            if p.is_alive():
                p.kill()
                p.join(5)

    def on_disk(self):
        """Which list holds which job, for every list that can be read. Backups are not lists."""
        out = {}
        for file in self.folder.glob("*.json*"):
            data = json.loads(file.read_text("utf-8"))
            out[file.name] = [t["id"] for t in data["tasks"]]
        return out


@pytest.fixture
def stage(tmp_path):
    made = Stage(tmp_path / "queue")
    yield made
    for p in made.made:
        if p.is_alive():
            p.kill()
    made.end()


def once(found, ids):
    """Every job is with exactly one window."""
    held = sorted(i for answer in found for i in answer["tasks"])
    assert held == sorted(ids), {a["name"]: a["tasks"] for a in found}


def test_a_second_window_that_starts_while_the_first_is_taking_over(stage):
    """What the audit showed: the first has the list in its hands, and the second takes it too."""
    write(stage.folder, "old", ["a", "b", "c"])
    paused, go_on, stay = CTX.Event(), CTX.Event(), CTX.Event()
    stage.start("first", pause="claimed", paused=paused, go_on=go_on, stay=stay)
    assert paused.wait(30), "the first never came to take the list"
    stage.start("second", stay=stay)
    second = stage.hear()
    go_on.set()
    first = stage.hear()
    once(first + second, ["a", "b", "c"])
    lists = stage.on_disk()
    assert sorted(i for ids in lists.values() for i in ids) == ["a", "b", "c"], lists
    stay.set()


@pytest.mark.parametrize("windows", [2, 6])
def test_windows_that_start_at_the_same_moment(stage, windows):
    for round_ in range(3):
        ids = [f"r{round_}-{q}-{n}" for q in range(3) for n in range(2)]
        for q in range(3):
            write(stage.folder, f"old{round_}{q}", ids[2 * q : 2 * q + 2])
        gate, stay = CTX.Barrier(windows), CTX.Event()
        for n in range(windows):
            stage.start(f"w{round_}{n}", gate=gate, stay=stay, close=True)
        found = stage.hear(windows)
        once(found, ids)
        lists = stage.on_disk()
        assert sorted(i for name, got in lists.items() for i in got if not name.startswith("old")) == sorted(ids)
        assert not [name for name in lists if name.startswith("old")], "what was taken over is gone"
        stay.set()
        stage.end()
        for file in stage.folder.glob("*.json*"):  # The next round starts with nothing but its own lists.
            file.unlink()


@pytest.mark.parametrize("point", ["start", "claiming", "claimed", "saved", "cleaned"])
def test_a_window_that_dies_while_taking_over(stage, point):
    """Before, during and after. Whoever comes next finds every job, once."""
    if not NEW and point in ("claiming", "saved", "cleaned"):
        pytest.skip("the audited version has no such point to stop at; 'start' and 'claimed' cover it")
    write(stage.folder, "old", ["a", "b"])
    write(stage.folder, "other", ["c"])
    died = stage.start("dies", die=point)
    died.join(30)
    assert died.exitcode == 9
    assert all((stage.folder / f"{i}.cleanframe").is_file() for i in "abc"), "the copies of the projects are there"
    gate, stay = CTX.Barrier(3), CTX.Event()
    for n in range(3):
        stage.start(f"next{n}", gate=gate, stay=stay)
    found = stage.hear(3)
    once(found, ["a", "b", "c"])
    stay.set()
    stage.end()
    last = stage.start("last", close=True)
    (answer,) = stage.hear()
    last.join(30)
    assert sorted(answer["tasks"]) == ["a", "b", "c"], "and it is all still there after those are gone as well"
    assert all((stage.folder / f"{i}.cleanframe").is_file() for i in "abc")


def test_a_window_that_dies_while_another_waits_to_take_over(stage):
    write(stage.folder, "old", ["a", "b"])
    paused, go_on, stay = CTX.Event(), CTX.Event(), CTX.Event()
    first = stage.start("first", pause="claimed", paused=paused, go_on=go_on, die="saved" if NEW else "")
    assert paused.wait(30)
    stage.start("second", stay=stay)
    second = stage.hear()
    if NEW:
        assert second[0]["tasks"] == [], "it is in the first one's hands"
        go_on.set()
        first.join(30)
        assert first.exitcode == 9
    else:
        first.kill()
        first.join(30)
    stage.start("third", stay=stay)
    third = stage.hear()
    once(second + third, ["a", "b"])
    stay.set()


def test_a_window_that_is_open_keeps_its_jobs(stage):
    stay = CTX.Event()
    stage.start("owner", add=3, stay=stay)
    (owner,) = stage.hear()
    before = (stage.folder / owner["file"]).read_bytes()
    gate = CTX.Barrier(4)
    for n in range(4):
        stage.start(f"w{n}", gate=gate, stay=stay)
    found = stage.hear(4)
    assert all(a["tasks"] == [] for a in found)
    assert (stage.folder / owner["file"]).read_bytes() == before
    stay.set()
    stage.end()
    stage.start("later", stay=None)
    assert sorted(stage.hear()[0]["tasks"]) == ["owner-0", "owner-1", "owner-2"]


def test_a_process_number_that_was_given_to_another_program(stage):
    """The window is gone, and a program that has nothing to do with it has its number now. The time at which a
    process started tells them apart; here even that is the same, as far as the list says."""
    me = psutil.Process()
    write(stage.folder, "old", ["a"], pid=me.pid, started=me.create_time() + 30)  # Same number, another start.
    stage.start("w0")
    assert stage.hear()[0]["tasks"] == ["a"]
    if not NEW:
        pytest.skip("the audited version only has the number and the time to go by")
    write(stage.folder, "held", ["b"], pid=me.pid, started=me.create_time(), locks=True)
    stage.start("w1")
    assert "b" in stage.hear()[0]["tasks"], "nobody holds it, whatever number is in it"


def test_a_window_of_the_version_before_is_respected(stage):
    """It holds nothing that could be seen, so its process is looked at, as before."""
    me = psutil.Process()
    file = write(stage.folder, "old", ["a"], pid=me.pid, started=me.create_time())
    before = file.read_bytes()
    stage.start("w0")
    assert stage.hear()[0]["tasks"] == [] and file.read_bytes() == before


def test_a_damaged_list_with_a_good_copy_of_before(stage):
    file = write(stage.folder, "old", ["a", "b"])
    file.replace(file.with_suffix(".bak"))
    file.write_text('{"format": 1, "tasks": [', "utf-8")
    gate, stay = CTX.Barrier(4), CTX.Event()
    for n in range(4):
        stage.start(f"w{n}", gate=gate, stay=stay)
    found = stage.hear(4)
    once(found, ["a", "b"])
    assert sum("was damaged" in " ".join(a["notes"]) for a in found) == 1
    stay.set()


def test_a_window_that_cannot_write_still_owns_what_it_took(stage):
    """The disk is full. The jobs are in this window now, and no other window may take them as well."""
    write(stage.folder, "old", ["a", "b"])
    stay, later = CTX.Event(), CTX.Event()
    stage.start("full", fail_saves=1, stay=stay)
    (full,) = stage.hear()
    assert sorted(full["tasks"]) == ["a", "b"] and full["failed"]
    assert stage.on_disk() == {"old.json": ["a", "b"]}, "what was there is untouched"
    stage.start("second", stay=later)
    (second,) = stage.hear()
    assert second["tasks"] == [], "it has an owner"
    stay.set()  # Now there is room again, and the first one writes.
    (again,) = stage.hear()
    assert again["again"] and not again["failed"]
    stage.made[0].join(30)
    lists = stage.on_disk()
    assert sorted(i for ids in lists.values() for i in ids) == ["a", "b"] and "old.json" not in lists
    stage.start("third")
    assert sorted(stage.hear()[0]["tasks"]) == ["a", "b"]
    later.set()


def test_opening_and_closing_again_and_again(stage):
    for n in range(8):
        p = stage.start(f"w{n}", add=1, close=n % 2 == 0)
        (answer,) = stage.hear()
        p.join(30)
        assert sorted(answer["all"]) == sorted(f"w{k}-0" for k in range(n + 1))
    lists = stage.on_disk()
    assert len(lists) == 1 and sorted(next(iter(lists.values()))) == sorted(f"w{k}-0" for k in range(8))
    if NEW:
        assert len(list(stage.folder.glob("*.lock"))) <= 1, "no pile of left-over locks"


def test_two_open_windows_each_with_work_of_its_own(stage):
    gate, stay = CTX.Barrier(2), CTX.Event()
    for name in ("left", "right"):
        stage.start(name, gate=gate, add=25, stay=stay)
    found = stage.hear(2)
    assert all(a["tasks"] == [] for a in found)
    lists = stage.on_disk()
    assert sorted(map(sorted, lists.values())) == sorted(
        sorted(f"{n}-{k}" for k in range(25)) for n in ("left", "right"))
    stay.set()
    stage.end()
    stage.start("after")
    assert sorted(stage.hear()[0]["tasks"]) == sorted(f"{n}-{k}" for k in range(25) for n in ("left", "right"))


def test_copies_of_projects_survive_tidying(tmp_path, monkeypatch):
    """A copy that only the backup of a list mentions is still needed if that list is ever damaged."""
    folder = tmp_path / "queue"
    file = write(folder, "old", ["a"], pid=os.getpid(), started=psutil.Process().create_time())
    file.replace(file.with_suffix(".bak"))
    write(folder, "old", [], pid=os.getpid(), started=psutil.Process().create_time())
    (folder / "nobody.cleanframe").write_text("left over", "utf-8")
    long_ago = time.time() - keeping.OLD - 100
    for name in ("a.cleanframe", "nobody.cleanframe"):
        os.utime(folder / name, (long_ago, long_ago))
    Keep(folder).load()
    assert (folder / "a.cleanframe").is_file() and not (folder / "nobody.cleanframe").exists()
