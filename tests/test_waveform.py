"""The waveform: right places at every zoom, little memory, and a file of its own that survives masks but not another
video."""

import numpy as np
import pytest

from cleanframe.media import probe, waveform
from cleanframe.media.waveform import Maker, Waveform

from .clips import clicks, film

TIMES = [0.5, 1.7, 3.1, 24.25, 38.0]


@pytest.fixture(scope="module")
def talk(tmp_path_factory):
    return film(tmp_path_factory.mktemp("wave") / "talk.mkv", frames=1000, tracks=[
        {"samples": clicks(TIMES, 40, 48000), "rate": 48000, "codec": "aac"},
        {"samples": np.stack([clicks([2.0], 38, 24000, 1)[0], clicks([5.0], 38, 24000, 1)[0]]), "rate": 24000,
         "codec": "flac", "delay": 1.5}])


def made(path, track=0) -> Waveform:
    info, index = probe(path)
    wave = Waveform(index.duration)
    maker = Maker(info, index, info.audio[track].index, wave)
    for part in reversed(range(len(wave.done))):  # In any order.
        maker.make(part)
    maker.close()
    return wave


@pytest.mark.parametrize("per_second", [3.0, 25.0, 90.0, 700.0, 6000.0])
def test_clicks_are_where_they_are_heard(talk, per_second):
    wave = made(talk)
    for t in TIMES:
        begin = max(0.0, t - 200 / per_second)
        bins, known = wave.columns(begin, per_second, 400)
        assert known[: int((40 - begin) * per_second)].all()
        loud = np.flatnonzero(bins[..., 1].max(1) > 25)
        at = begin + loud / per_second
        near = loud[np.abs(at - t) < 0.1 + 1 / per_second]
        assert len(near), (t, per_second)
        assert abs(begin + near[0] / per_second - t) <= 2 / per_second + 1 / wave.rate + 0.0015


def test_a_late_track_and_its_channels(talk):
    wave = made(talk, 1)
    bins, _ = wave.columns(0, 10, 400)
    left, right = (np.flatnonzero(bins[:, c, 1] > 25) for c in (0, 1))
    assert left.tolist() == [35] and right.tolist() == [65]
    assert not bins[:14].any(), "silent until it begins"


def test_what_is_not_made_yet_is_not_silence():
    wave = Waveform(100)
    wave.put(1, np.full((wave.part, 2, 2), 5, np.int8))
    _, known = wave.columns(0, 10, 1100)
    assert not known[:200].any() and known[200:400].all() and not known[400:].any()
    assert wave.missing(10, 30) == [0] and wave.missing(21, 39) == []


def test_every_column_has_the_loudest_of_its_time(rng):
    wave = Waveform(60)
    bins = rng.integers(-127, 127, (60 * wave.rate, 2, 2), np.int8)
    bins.sort(-1)
    for part in range(len(wave.done)):
        wave.put(part, bins[part * wave.part : (part + 1) * wave.part])
    got, _ = wave.columns(0, 10, 600)  # Exactly 40 bins each. A coarser level is used, so it may look a little wider.
    real = bins.reshape(600, 40, 2, 2)
    assert (got[..., 1] >= np.maximum(real[..., 1].max(1), 0)).all()
    assert (got[..., 0] <= np.minimum(real[..., 0].min(1), 0)).all()


def test_memory_stays_small():
    for hours in (2, 24):
        assert Waveform(hours * 3600).size() < 16 << 20


def test_kept_and_found_again(talk, tmp_path):
    info, _index = probe(talk)
    wave = made(talk)
    path = waveform.place(info, info.audio[0].index)
    assert path != waveform.place(info, info.audio[1].index)
    waveform.save(path, wave)
    again = waveform.load(path, wave.duration)
    assert again.done.all() and all(np.array_equal(a, b) for a, b in zip(again.levels, wave.levels, strict=True))
    path.write_bytes(path.read_bytes()[: 500])
    assert waveform.load(path, wave.duration) is None
    assert waveform.load(path.with_name("none.npz"), 3) is None


def test_old_ones_make_room():
    import os

    for n in range(5):
        file = waveform.folder() / f"{n}.npz"
        file.write_bytes(b"x" * 1000)
        os.utime(file, (n, n))
    waveform.tidy(2500)
    assert sorted(f.name for f in waveform.folder().iterdir()) == ["3.npz", "4.npz"]


def test_in_the_window(desk, talk):
    d = desk(talk)
    s = d.s
    d.until(lambda: s.waves.idle, 10, "the waveform")
    first, parts = s.waves.wave, s.waves.parts
    assert first.done.all() and s.line.lanes().wave_high > 0
    # Paint changes nothing about it.
    s.edit.document.rectangle(5, 5, 30, 30)
    s.edit.edited()
    d.spin(0.1)
    assert s.waves.wave is first
    s.commands.run("sound.track")
    d.until(lambda: s.waves.wave is not None and s.waves.wave is not first and s.waves.idle, 10, "the other track")
    more = s.waves.parts
    assert more > parts
    s.hearing.setTrack(s.info.audio[0].index)  # From its file this time.
    d.until(lambda: s.waves.wave is not None and s.waves.idle, 10, "the first track")
    assert s.waves.parts == more
    s.commands.run("wave")
    d.spin(0.05)
    assert s.line.lanes().wave_high == 0
    s.commands.run("wave")
    high = s.line.lanes().wave_high
    s.prefs.set("wave_height", 60.0)
    assert s.line.lanes().wave_high > high


def test_what_is_visible_comes_first(desk, tmp_path):
    from cleanframe.quick.waves import Waves

    waves = Waves()
    wave = Waveform(400)
    waves.want(130, 170)
    assert waves._next(wave) == 6
    for part in (6, 7, 8):
        wave.done[part] = True
    assert waves._next(wave) == 9
    waves.rest(True)  # While playing, nothing that is not visible.
    assert waves._next(wave) is None
    waves.close()


def test_no_room_no_waveform():
    from cleanframe.quick.timeline import Lanes

    for height in range(80, 420, 7):
        for rows in (1, 3, 9):
            lanes = Lanes.fit(height, rows, height < 150, 36)
            assert lanes.wave_high in (0,) or lanes.wave_high >= 12
            assert lanes.tracks == pytest.approx(lanes.wave + lanes.wave_high)
            if height >= 110:
                assert lanes.bottom - lanes.tracks >= lanes.row - 1, "no room for an area"
