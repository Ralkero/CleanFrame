"""Finished work must be kept. An engine that records every call shows what was really run, not just what is shown."""

import json
import os
import shutil
import time
from collections import namedtuple
from dataclasses import replace
from pathlib import Path

import av
import numpy as np
import pytest

from cleanframe.backends.base import Backend, Sizing
from cleanframe.errors import Cancelled, CleanFrameError
from cleanframe.evaluation import synth
from cleanframe.masks import AreaSettings, MaskDocument, RefineSettings
from cleanframe.media import FrameReader, probe
from cleanframe.pipeline import reconstruct, store
from cleanframe.pipeline.composite import Compositor
from cleanframe.pipeline.export import export
from cleanframe.pipeline.reconstruct import Engines
from cleanframe.pipeline.resolve import Resolution, runs_of
from cleanframe.pipeline.scenes import walk
from cleanframe.pipeline.shape import ShapeCache
from cleanframe.pipeline.store import DiskFull, Library, clear_temporary, move_library
from cleanframe.project import ExportSettings, ProcessSettings, Project

FRAMES = 160
TOP, CORNER, LOW = (20, 14, 150, 30), (330, 200, 410, 222), (30, 200, 150, 220)  # Far apart.
Call = namedtuple("Call", "engine crop frames")


class Watched(Backend):
    """Fills with the average of what is visible nearby in time, so results depend on every frame it is given."""

    temporal = True

    def __init__(self, name, calls):
        super().__init__()
        self.id = self.name = name
        self.temporal = name in ("sttn", "propainter")
        self.calls, self.loads = calls, 0

    def _load(self, device):
        self.loads += 1

    def sizing(self, height, width, budget):
        return Sizing(24, 6, 6) if self.temporal else Sizing(16)

    def inpaint(self, frames, masks, tick):
        self.validate(frames, masks)
        self.calls.append(Call(self.id, frames.shape[2:0:-1], len(frames)))
        out = frames.copy()
        for i in range(len(frames)):
            near = slice(max(0, i - 4), i + 5) if self.temporal else slice(i, i + 1)
            seen = ~masks[near]
            out[i][masks[i]] = frames[near][seen].mean(0) if seen.any() else 0
        tick(1.0)
        return out


class Setup:
    """A project, its engines, and what they were asked to do."""

    def __init__(self, path):
        self.path = path
        self.info, self.index = probe(path)
        doc = MaskDocument(self.info.width, self.info.height, len(self.index))
        self.project = Project(self.info.identity(), (self.info.width, self.info.height), doc, RefineSettings(1, 1),
                               ProcessSettings(backend="propainter", device="cpu"), ExportSettings())
        self.doc, self.calls = doc, []
        self.engines = Engines(lambda name: Watched(name, self.calls))

    def area(self, box, first=False, **changes):
        if not first:
            self.doc.add_layer()
        self.doc.rectangle(*box)
        for key, value in changes.items():
            setattr(self.doc.layer, key, value)
        return self.doc.layer

    def run(self, *ranges, report=lambda *a: None, **options):
        """Returns the job, and the calls that this run made."""
        before = len(self.calls)
        job = reconstruct.Job(self.project, self.info, self.index, self.engines, report)
        job.run(list(ranges) or [(0, FRAMES)], **options)
        return job, self.calls[before:]

    def found(self):
        return Resolution(self.doc, self.project.defaults(), len(self.index), self.info.fingerprint, Library(),
                          ShapeCache(), project_id=self.project.id)

    def ready(self, name):
        """Finished stretches of an area."""
        return runs_of(next(a.ready for a in self.found().areas() if a.name == name))

    def pixels(self, name, i):
        return [p.pixels(i) for p in self.found().pieces if p.area.name == name]

    def picture(self, i, **options):
        with FrameReader(self.info, self.index) as reader:
            shown = Compositor(self.found().pieces, **options).apply(reader.frame(i), i)
        return shown, shown.frame.to_ndarray(format="rgb24").astype(int)


def crops(calls):
    return {c.crop for c in calls}


def crop(setup, name):
    r = next(p.region.rect for p in setup.found().pieces if p.area.name == name)
    return r.w, r.h


@pytest.fixture(scope="session")
def long_clip(tmp_path_factory):
    folder = tmp_path_factory.mktemp("long")
    a = synth.moving_camera(110, 240, 426, speed=1, seed=5)
    b = synth.moving_camera(FRAMES - 110, 240, 426, speed=1, seed=8)
    frames = np.concatenate([a, b])
    for x0, y0, x1, y1 in (TOP, CORNER, LOW):
        frames[:, y0 + 3 : y1 - 3, x0 + 3 : x1 - 3] = 255
    return synth.write_video(folder / "long.mp4", frames)


@pytest.fixture
def setup(long_clip):
    return Setup(long_clip)


def changed(setup, box, i):
    """How much a frame differs from the source inside a box."""
    x0, y0, x1, y1 = box
    with FrameReader(setup.info, setup.index) as reader:
        source = reader.frame(i).to_ndarray(format="rgb24").astype(int)
    return np.abs(setup.picture(i)[1] - source)[y0:y1, x0:x1].mean()


def test_01_adding_a_distant_area_leaves_the_first_alone(setup):
    setup.area(TOP, first=True)
    job, _ = setup.run((0, 60))
    before = [setup.pixels("Area 1", i) for i in range(60)]
    files = {p: p.stat().st_mtime_ns for p in job.found.pieces[0].store.folder.iterdir()}
    setup.area(CORNER)
    assert setup.ready("Area 1")[0][0] == 0 and changed(setup, TOP, 30) > 20, "must stay visible before processing"
    job, calls = setup.run((0, 60))
    assert crops(calls) == {crop(setup, "Area 2")} and "already rendered. Processing 1 area" in job.summary.message
    assert files == {p: p.stat().st_mtime_ns for p in files}
    assert all(np.array_equal(a, b) for i in range(60) for a, b in zip(before[i], setup.pixels("Area 1", i),
                                                                      strict=True))
    assert changed(setup, TOP, 30) > 20 and changed(setup, CORNER, 30) > 20


def test_02_03_editing_and_settings_of_one_area_do_not_touch_others(setup):
    setup.area(TOP, first=True)
    setup.area(CORNER, settings=AreaSettings("sttn", 5, 3, 1.5))
    setup.run((0, 40))
    first = setup.pixels("Area 1", 20)
    setup.doc.rectangle(326, 198, 412, 224)
    _, calls = setup.run((0, 40))
    assert calls and {c.engine for c in calls} == {"sttn"}
    for change in ({"expand": 8}, {"feather": 0}, {"context": 2.0}, {"backend": "lama"}, {"backend": "propainter"}):
        setup.doc.layer.settings = replace(setup.doc.layer.settings, **change)
        job, calls = setup.run((0, 40))
        # More surroundings can round to the crop it already had, and then nothing has changed.
        assert calls or "context" in change
        assert {a for a, *_ in job.summary.log} <= {setup.doc.layer.id}, change
    assert np.array_equal(first[0], setup.pixels("Area 1", 20)[0])


def test_04_switching_off_deleting_and_undo_need_no_work(setup):
    setup.area(TOP, first=True)
    second = setup.area(CORNER)
    setup.run((0, 40))
    second.enabled = False
    assert changed(setup, TOP, 20) > 20 and changed(setup, CORNER, 20) == 0, "the original shows where it is off"
    assert not setup.run((0, 40))[1]
    second.enabled = True
    second.visible = False
    assert changed(setup, CORNER, 20) == 0 and setup.ready("Area 2")
    second.visible = True
    assert changed(setup, CORNER, 20) > 20 and not setup.run((0, 40))[1]
    setup.doc.remove_layer(1)
    assert changed(setup, CORNER, 20) == 0 and not setup.run((0, 40))[1]
    setup.doc.undo()
    assert changed(setup, CORNER, 20) > 20 and not setup.run((0, 40))[1]


def test_display_names_and_export_choices_need_no_work(setup):
    layer = setup.area(TOP, first=True)
    setup.area(CORNER)
    setup.run((0, 40))
    layer.name, setup.doc.current = "Upper text", 0
    setup.doc.layers.reverse()
    setup.project.export = ExportSettings("libx265", "smaller")
    setup.project.process = replace(setup.project.process, vram_limit_gb=6, ram_limit_gb=4)
    job, calls = setup.run((0, 40))
    assert not calls and job.summary.message == "All selected areas are ready."


def test_05_separate_previews_coexist(setup):
    setup.area(TOP, first=True)
    ranges = [(0, 10), (60, 70), (92, 100), (140, 150)]
    for r in ranges:
        assert setup.run(r)[1]
    for a, b in ranges:
        job, calls = setup.run((a, b))
        assert not calls and job.summary.message == "Preview loaded from saved results."
        assert any(x <= a and b <= y for x, y in setup.ready("Area 1"))
    assert changed(setup, TOP, 64) > 20 and changed(setup, TOP, 40) == 0


def test_06_overlapping_previews_only_make_the_missing_part(setup):
    setup.area(TOP, first=True)
    setup.run((0, 60))
    job, calls = setup.run((30, 90))
    s = job.summary
    assert s.frames_reused >= 30 and s.frames_reused + s.frames_rendered == 60
    assert "frames reused. Rendering" in s.message
    assert {(a, b) for _, a, b in s.log} == {(72, 96), (86, 110)}, "only runs that did not exist"
    start, stop = setup.ready("Area 1")[0]
    assert start == 0 and stop >= 90, "one continuous stretch"


def test_07_reopened_project_finds_everything(setup, long_clip, tmp_path):
    setup.area(TOP, first=True)
    setup.area(CORNER, settings=AreaSettings("lama", 5, 3), locked=True)
    setup.project.previews = [(0, 40), (120, 140)]
    setup.run((0, 40))
    setup.run((120, 140))
    setup.project.save(tmp_path / "p.cleanframe")
    moved = shutil.copy(long_clip, tmp_path / "moved and renamed.mp4")
    again = Setup(moved)
    again.project = Project.load(tmp_path / "p.cleanframe")
    again.doc = again.project.document
    assert again.project.previews == [(0, 40), (120, 140)] and again.doc.layers[1].locked
    assert again.doc.layers[1].settings == AreaSettings("lama", 5, 3)
    job, calls = again.run((0, 40), (120, 140))
    assert not calls and not again.engines.loaded(), "not even a model should be loaded"
    assert job.summary.frames_reused == 120


def test_08_nothing_finished_is_deleted_automatically(setup, monkeypatch):
    setup.area(TOP, first=True)
    job, _ = setup.run((0, 60))
    folder = Library().root
    long_ago = time.time() - 400 * 86400
    for path, _ in store.files(folder):
        os.utime(path, (long_ago, long_ago))
    before = sorted(p for p, _ in store.files(folder))
    (folder / "x.part").write_bytes(b"unfinished")
    clear_temporary(Library())
    assert sorted(p for p, _ in store.files(folder)) == before
    assert not setup.run((0, 60))[1]


@pytest.mark.parametrize("harm", ["delete", "truncate", "flip", "empty"])
def test_09_damage_is_found_and_only_that_is_repaired(setup, harm, tmp_path):
    setup.area(TOP, first=True)
    setup.area(CORNER)
    job, _ = setup.run()
    piece = job.found.pieces[0]
    good = [p.pixels(60) for p in job.found.pieces]
    victim = next(e for w, e in piece.runs.items() if w.start <= 60 < w.stop).path
    data = victim.read_bytes()
    if harm == "delete":
        victim.unlink()
    elif harm == "truncate":
        victim.write_bytes(data[: len(data) // 2])
    elif harm == "flip":
        victim.write_bytes(data[:-50] + bytes([data[-50] ^ 255]) + data[-49:])
    else:
        victim.write_bytes(bytes(len(data)))
    seen = setup.found()
    assert len(runs_of(seen.pieces[1].ready)) == 1 and seen.pieces[1].ready.all(), "the other area is not affected"
    if harm not in ("flip", "empty"):  # Those are found when the file is next read in full.
        assert not seen.pieces[0].ready[60]
        with pytest.raises(CleanFrameError, match="not been repaired"):
            export(setup.info, setup.index, Compositor(seen.pieces, strict=True), tmp_path / "no.mkv",
                   ExportSettings("ffv1", "lossless"), lambda *a: None)
        assert not (tmp_path / "no.mkv").exists() and not list(tmp_path.glob("*exporting*"))
    else:
        with pytest.raises(CleanFrameError, match="missing or damaged"):
            export(setup.info, setup.index, Compositor(seen.pieces, strict=True), tmp_path / "no.mkv",
                   ExportSettings("ffv1", "lossless"), lambda *a: None)
        told = []
        with FrameReader(setup.info, setup.index) as reader:
            last = next(e for w, e in piece.runs.items() if e.path == victim).last - 1
            shown = Compositor(seen.pieces, on_damage=told.append).apply(reader.frame(last), last)
        assert told == [victim] and shown.pending == [setup.doc.layers[0].id] and shown.done == [setup.doc.layers[1].id]
    job, calls = setup.run()
    assert len(calls) == 1 and crops(calls) == {crop(setup, "Area 1")}
    assert all(np.array_equal(a, b) for a, b in zip(good, [p.pixels(60) for p in setup.found().pieces], strict=True))


def test_09b_a_lost_recipe_file_costs_work_but_never_wrong_pictures(setup):
    setup.area(TOP, first=True)
    job, _ = setup.run((0, 40))
    (job.found.pieces[0].store.folder / "recipe.json").write_text("{", "utf-8")
    assert setup.ready("Area 1") == []
    setup.run((0, 40))
    assert setup.ready("Area 1")


def test_10_touching_areas_are_made_again_only_where_both_are_active(setup):
    setup.area(TOP, first=True)
    setup.run()
    alone = setup.pixels("Area 1", 70)
    second = setup.area((145, 14, 200, 30), start=60, stop=80)  # Overlaps the first, for a while.
    found = setup.found().areas()[0]
    assert found.blocked == ["Area 2"] and not found.ready[70] and found.ready[:50].all() and found.ready[110:].all()
    job, calls = setup.run()
    assert "touches “Area 2”" in job.summary.message
    assert len([c for c in calls if c.crop == crop(setup, "Area 1")]) == 2, "the runs around frames 60 to 80 only"
    assert not np.array_equal(alone[0], setup.pixels("Area 1", 70)[0])
    x0, y0, x1, y1 = 20, 14, 200, 30
    _, picture = setup.picture(70)
    assert picture[y0 + 3 : y1 - 3, x0 + 3 : x1 - 3].max() < 250, "no white is left on either side or between them"
    second.enabled = False  # The larger mask did no harm to the first area, so nothing needs repeating.
    assert not setup.run()[1]
    second.enabled = True
    assert not setup.run()[1]


def test_10b_a_near_area_that_does_not_touch_keeps_what_exists(setup):
    setup.area(TOP, first=True)
    setup.run((0, 40))
    setup.area((20, 45, 150, 55))  # Inside the same crop, some pixels lower.
    pieces = setup.found().pieces
    assert pieces[0].neighbours and not pieces[0].neighbours[0].touching
    job, _ = setup.run((0, 40))
    assert {a for a, *_ in job.summary.log} == {setup.doc.layer.id}, "only the new area"
    assert {a for a, *_ in setup.run((0, 40), force=True)[0].summary.log} == {x.id for x in setup.doc.layers}


def test_10c_a_locked_area_is_kept_even_when_touched(setup):
    first = setup.area(TOP, first=True)
    setup.run((0, 40))
    kept = setup.pixels("Area 1", 20)
    first.locked = True
    setup.area((140, 14, 200, 30))
    job, _ = setup.run((0, 40))
    assert {a for a, *_ in job.summary.log} == {setup.doc.layer.id}
    assert np.array_equal(kept[0], setup.pixels("Area 1", 20)[0])


def test_11_incremental_results_equal_one_uninterrupted_run(setup, tmp_path, monkeypatch):
    setup.area(TOP, first=True)
    for r in ((100, 130), (50, 99), (0, 10), (125, 160), (5, 60)):
        setup.run(r)
    setup.run()
    pieces = setup.found().pieces
    assert pieces[0].ready.all() and pieces[0].temporal
    assert not any(w.start < 110 < w.stop for w in pieces[0].runs), "a run crossed the scene cut"
    incremental = [pieces[0].pixels(i) for i in range(FRAMES)]
    monkeypatch.setenv("CLEANFRAME_RESULTS", str(tmp_path / "other"))
    setup.run()
    whole = setup.found().pieces[0]
    assert all(np.array_equal(whole.pixels(i), incremental[i]) for i in range(FRAMES))
    steps = [np.abs(incremental[i].astype(int) - incremental[i - 1]).mean() for i in range(1, FRAMES) if i != 110]
    assert max(steps) < 12, "a jump between neighbouring frames"


def test_11b_looking_for_all_scene_cuts_later_changes_nothing(setup):
    setup.area(TOP, first=True)
    setup.run((0, 20))
    before = setup.ready("Area 1")
    scenes = setup.found().scenes
    assert not scenes.unknown(0, 20) and scenes.unknown(0, FRAMES)
    with FrameReader(setup.info, setup.index) as reader:
        for a, b in scenes.unknown(0, FRAMES):
            scenes.record(a, np.array([score for _, score in walk(reader, a, b)], np.float32))
    assert setup.found().scenes.cuts() == [110] and setup.ready("Area 1") == before
    assert not setup.run((0, 20))[1]


def test_12_export_reuses_previews_and_a_second_format_needs_nothing(setup, tmp_path):
    setup.area(TOP, first=True)
    setup.area(CORNER, settings=AreaSettings("lama", 3, 2))
    setup.run((0, 100))
    job, calls = setup.run()
    assert job.summary.frames_reused >= 200 and job.summary.frames_rendered <= 120
    outside = np.ones((setup.info.height, setup.info.width), bool)
    for x0, y0, x1, y1 in (TOP, CORNER):
        outside[y0 - 10 : y1 + 10, x0 - 10 : x1 + 10] = False
    results = []
    for name, enc, quality in (("a.mkv", "ffv1", "lossless"), ("b.mp4", "libx264", "high")):
        job, calls = setup.run()
        assert not calls
        result = export(setup.info, setup.index, Compositor(job.found.pieces, strict=True), tmp_path / name,
                        ExportSettings(enc, quality), lambda *a: None)
        assert result.frames == FRAMES
        results.append(synth.read_rgb(tmp_path / name))
    source = synth.read_rgb(setup.path)
    assert np.array_equal(source[:, outside], results[0][:, outside])
    x0, y0, x1, y1 = TOP
    assert results[0][:, y0 + 4 : y1 - 4, x0 + 4 : x1 - 4].max() < 250


def test_13_cancelling_or_failing_keeps_finished_work(setup):
    setup.area(TOP, first=True)
    setup.run((0, 60))
    setup.area(CORNER)
    done = []

    def stop(stage, fraction):
        if len(setup.calls) >= stop.at:
            raise Cancelled

    stop.at = len(setup.calls) + 2
    stop.event = lambda **data: done.append(data) if "finished" in data else None
    with pytest.raises(Cancelled):
        setup.run((0, 100), report=stop)
    assert setup.ready("Area 1")[0][1] >= 60 and done
    job, calls = setup.run((0, 100))
    assert job.summary.runs_reused >= 5 and setup.ready("Area 1")[0][1] >= 100 and setup.ready("Area 2")[0][1] >= 100

    def crash(*_args):
        raise RuntimeError("driver reset")

    engine = setup.engines.get("propainter")
    engine.inpaint, real = crash, engine.inpaint
    with pytest.raises(RuntimeError):
        setup.run()
    engine.inpaint = real
    assert setup.ready("Area 1")[0][1] >= 100 and not list(Library().leftovers())


def test_14_undo_and_redo_restore_both_versions(setup):
    setup.area(TOP, first=True)
    setup.run((0, 40))
    old = setup.pixels("Area 1", 20)[0].copy()
    setup.doc.checkpoint()
    setup.doc.rectangle(20, 14, 170, 34)
    state = setup.found().areas()[0]
    assert state.changed == "its paint changed" and not state.ready.any()
    setup.run((0, 40))
    new = setup.pixels("Area 1", 20)[0].copy()
    setup.doc.undo()
    assert not setup.run((0, 40))[1] and np.array_equal(setup.pixels("Area 1", 20)[0], old)
    setup.doc.redo()
    assert not setup.run((0, 40))[1] and np.array_equal(setup.pixels("Area 1", 20)[0], new)


def test_15_full_disk_stops_safely(setup, monkeypatch):
    setup.area(TOP, first=True)
    setup.run((0, 40))
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(store.shutil, "disk_usage", lambda p: usage(1, 1, 1000))
    calls = len(setup.calls)
    with pytest.raises(DiskFull) as error:
        setup.run((0, 120))
    assert len(setup.calls) == calls, "no time wasted on work that cannot be saved"
    assert "kept" in error.value.hint
    monkeypatch.undo()


def test_15b_clearing_removes_only_what_was_chosen(setup, tmp_path):
    from cleanframe.worker import Worker

    setup.area(TOP, first=True)
    second = setup.area(CORNER)
    setup.run((0, 40))
    setup.run((100, 140))
    setup.project.save(tmp_path / "p.cleanframe")
    worker = Worker(lambda m: None)

    def clear(**message):
        setup.project.save(tmp_path / "p.cleanframe")
        return worker.do_clear({"project": str(tmp_path / "p.cleanframe"), **message}, lambda *a: None)

    planned = clear(areas=[second.id], range=[0, 40], dry=True)["freed"]
    assert planned > 0 and setup.ready("Area 2")[0][0] == 0, "asking must not delete"
    assert clear(areas=[second.id], range=[0, 40])["freed"] == planned
    assert setup.ready("Area 2")[0][0] >= 40 and setup.ready("Area 1")[0][0] == 0
    # Another project with the same paint shares the files, so they are protected.
    other = replace(setup.project, id="other")
    reconstruct.Job(other, setup.info, setup.index, setup.engines, lambda *a: None).run([(100, 140)])
    assert clear(areas=[second.id])["kept"] and setup.ready("Area 2")
    (Library().projects / "other.json").unlink()
    assert clear(areas=[second.id])["freed"] > 0
    assert not setup.ready("Area 2") and setup.ready("Area 1")[0][0] == 0
    # Earlier versions.
    setup.doc.current = 0
    setup.doc.checkpoint()
    setup.doc.rectangle(20, 14, 180, 34)
    setup.run((0, 40))
    usage = Library().usage(setup.project.id, setup.info.fingerprint, setup.found().recipes())
    assert usage.unused > 0 and usage.project > usage.unused and usage.total >= usage.project
    assert clear(unused=True)["freed"] == usage.unused and setup.ready("Area 1")


def test_15c_results_can_move_to_another_folder(setup, tmp_path, monkeypatch):
    setup.area(TOP, first=True)
    setup.run((0, 40))
    monkeypatch.setenv("CLEANFRAME_HOME", str(tmp_path / "home"))
    old, new = Library().root, tmp_path / "elsewhere"
    with pytest.raises(CleanFrameError, match="outside"):
        move_library(old, old / "inside", lambda *a: None)
    move_library(old, new, lambda *a: None)
    monkeypatch.delenv("CLEANFRAME_RESULTS")
    assert Library().root == new.resolve() and not setup.run((0, 40))[1]
    shutil.rmtree(new)
    with pytest.raises(CleanFrameError, match="not available"):
        Library()


def test_18_another_video_with_the_same_name_and_size_is_not_mixed_up(setup, long_clip, tmp_path):
    setup.area(TOP, first=True)
    path = Path(shutil.copy(long_clip, tmp_path / "same.mp4"))
    mine = Setup(path)
    mine.doc.rectangle(*TOP)
    mine.run((0, 40))
    stat = path.stat()
    data = bytearray(path.read_bytes())
    # Same name, size, time and format; other pictures. The bytes that are changed are those of a picture: the middle
    # of the file itself can be a piece of the sound (an eighth of this file is), which does not make a video another
    # video. Where the middle falls depends on how the encoder laid the file out, and on GitHub's Linux machine it
    # once fell into the sound.
    with av.open(str(path)) as container:
        pictures = sorted((p.pos, p.size) for p in container.demux(container.streams.video[0]) if p.size > 400)
    pos, size = pictures[len(pictures) // 2]
    data[pos + size // 2 : pos + size // 2 + 64] = bytes(64)
    path.write_bytes(data)
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    other = Setup(path)
    assert other.info.fingerprint != mine.info.fingerprint
    other.doc.rectangle(*TOP)
    assert other.found().areas()[0].done == 0
    remuxed = synth.write_video(tmp_path / "x.mkv", synth.read_rgb(long_clip)[:10])
    assert probe(remuxed)[0].fingerprint != mine.info.fingerprint


def test_quick_check_is_shown_but_never_exported(setup):
    setup.area(TOP, first=True)
    job, calls = setup.run((70, 71), quick=True)
    assert len(calls) == 1 and calls[0].frames == 21
    assert changed(setup, TOP, 70) > 20 and changed(setup, TOP, 71) == 0
    assert setup.ready("Area 1") == [] and Compositor(setup.found().pieces, strict=True).first_gap() == 0
    assert not setup.run((70, 71), quick=True)[1]


def test_the_render_says_which_place_and_frame_it_is_at(setup):
    setup.area((20, 14, 70, 30), first=True)
    setup.doc.rectangle(*CORNER)
    seen, about = [], {}

    def report(_stage, _fraction):
        if about.get("layer"):
            seen.append((about["area"], about["at"]))

    report.status = about.update
    job, _ = setup.run(report=report)
    assert len(job.found.pieces) == 2
    assert list(dict.fromkeys(name for name, _ in seen)) == ["Area 1 of 2", "Area 2 of 2"]
    for name in ("Area 1 of 2", "Area 2 of 2"):
        frames = [at for n, at in seen if n == name]
        assert frames[0] == 0 and frames[-1] == FRAMES and frames == sorted(frames) and len(set(frames)) > 5
    # Finished in one place only is neither finished nor nothing.
    job.found.pieces[1].store.folder.joinpath("recipe.json").unlink()
    for path in job.found.pieces[1].store.folder.glob("*.run"):
        path.unlink()
    state = setup.found().areas()[0]
    assert state.some.all() and not state.ready.any()
    setup.doc.layer.name = "Logo"
    seen.clear()
    about.clear()
    setup.run(report=report)
    assert {name for name, _ in seen} == {"Logo, spot 2 of 2"}


def test_forced_repeat_and_model_loading(setup):
    setup.area(TOP, first=True)
    setup.area(CORNER, settings=AreaSettings("lama", 3, 2))
    setup.run((0, 40))
    setup.run((40, 80))
    pro, lama = setup.engines.get("propainter"), setup.engines.get("lama")
    assert pro.loads + lama.loads == 3, "the engine that is loaded goes first"
    job, calls = setup.run((0, 40), areas=[setup.doc.layers[0].id], force=True)
    assert calls and {c.engine for c in calls} == {"propainter"} and "again, as you asked" in job.summary.message
    names = [p.name for p in job.found.pieces[0].store.folder.glob("*.run")]
    assert len(names) == len(set(n.rsplit("-", 1)[0] for n in names)), "a repeat replaces, it does not pile up"


def test_project_of_version_0_1_opens_and_keeps_a_copy(setup, tmp_path):
    import zipfile

    setup.area(TOP, first=True)
    new, old = tmp_path / "new.cleanframe", tmp_path / "old.cleanframe"
    setup.project.save(new)
    with zipfile.ZipFile(new) as a, zipfile.ZipFile(old, "w") as b:
        data = json.loads(a.read("project.json"))
        data["format"] = 1
        del data["id"], data["previews"], data["source"]["fingerprint"]
        for layer in data["layers"]:
            for key in ("visible", "locked", "settings"):
                del layer[key]
        b.writestr("project.json", json.dumps(data))
        b.writestr(data["layers"][0]["mask"], a.read(data["layers"][0]["mask"]))
    before = old.read_bytes()
    project = Project.load(old)
    assert project.id and project.document.layer.visible and project.opened_format == 1
    project.save(old)
    assert (tmp_path / "old (before update).cleanframe").read_bytes() == before
    assert Project.load(old).id == project.id
