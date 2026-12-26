"""Sound: what is decoded, that it stays with the pictures, and that nothing which happens to it stops them.

``speakers.py`` pretends to be the sound output. What the real one of a computer does is measured by
tools/check_sync.py."""

import statistics
import time

import numpy as np
import pytest
from PySide6.QtCore import QCoreApplication

from cleanframe.desk.playback import Player
from cleanframe.desk.sound import Plan, Sound
from cleanframe.media import probe
from cleanframe.media.sound import SoundReader, programme

from .clips import CLICK, clicks, film, onsets
from .speakers import Speakers

TIMES = [0.5, 1.0, 1.7, 2.3, 3.1, 3.6]


def track(codec="aac", rate=48000, channels=2, seconds=4.0, times=TIMES, **more) -> dict:
    return {"samples": clicks(times, seconds, rate, channels), "rate": rate, "codec": codec, **more}


@pytest.fixture(scope="module")
def flashes(tmp_path_factory):
    """Four seconds with 60 pictures each, flashing and clicking together."""
    return film(tmp_path_factory.mktemp("sound") / "a.mp4", fps=60, frames=240, tracks=[
        track(language="eng"), track(times=[1.0], language="deu")], flashes=TIMES)


def heard(path, start=0.0, stop=4.0, speed=1.0, loop=None, seconds=None, number=0) -> list[float]:
    info, index = probe(path)
    reader = SoundReader(info, index, info.audio[number].index, 48000)
    parts, n = [], 0
    try:
        for block in programme(reader, (start, stop), loop, speed, 0.0):
            parts.append(block)
            n += len(block)
            if seconds and n >= seconds * 48000:
                break
    finally:
        reader.close()
    return onsets(np.concatenate(parts), 48000, CLICK * 0.35)


def near(found, wanted, within=0.0015):
    assert len(found) == len(wanted), (found, wanted)
    assert max(abs(a - b) for a, b in zip(found, wanted, strict=True)) <= within, (found, wanted)


# -- decoding
@pytest.mark.parametrize(("codec", "rate", "channels", "ending"), [
    ("aac", 48000, 2, ".mp4"), ("aac", 44100, 1, ".mp4"), ("libmp3lame", 44100, 2, ".mp4"),
    ("libopus", 48000, 2, ".mkv"),
    ("flac", 96000, 2, ".mkv"), ("ac3", 48000, 6, ".mkv"), ("eac3", 48000, 6, ".mkv"),
    ("pcm_s16le", 22050, 1, ".mkv"),
    ("vorbis", 48000, 2, ".mkv")])
def test_every_format_is_heard_when_it_should_be(tmp_path, codec, rate, channels, ending):
    path = film(tmp_path / f"a{ending}", tracks=[track(codec, rate, channels, options={"strict": "-2"})])
    near(heard(path), TIMES)
    near(heard(path, 1.5), [t - 1.5 for t in TIMES if t > 1.5])


def test_the_time_in_the_file_decides(tmp_path):
    late = film(tmp_path / "late.mkv", tracks=[track("flac", delay=1.0, seconds=2.9)], start=2.0)
    near(heard(late), [t + 1 for t in TIMES if t < 2.9])
    hole = film(tmp_path / "hole.mkv", tracks=[track("pcm_s16le", holes=[(1.2, 2.0)])])
    near(heard(hole), [t for t in TIMES if not 1.2 <= t < 2.0])
    short = film(tmp_path / "short.mkv", tracks=[track("flac", seconds=2.0, times=[0.5, 1.0])])
    near(heard(short), [0.5, 1.0])


@pytest.mark.parametrize("speed", [0.5, 0.75, 1.25, 1.5])
def test_other_speeds_keep_the_time(flashes, speed):
    near(heard(flashes, speed=speed), [t / speed for t in TIMES], 0.014)


def test_a_loop_has_no_gap_and_no_drift(flashes):
    found = heard(flashes, 0.9, 1.2, loop=(0.8, 1.2), seconds=12)
    near(found, [0.1] + [0.3 + 0.2 + 0.4 * n for n in range(len(found) - 1)])
    assert len(found) >= 29


def test_loud_channels_together_do_not_crackle(tmp_path):
    loud = np.repeat(0.95 * np.sin(np.arange(96000) * 2 * np.pi * 300 / 48000).astype(np.float32)[None], 6, 0)
    path = film(tmp_path / "a.mkv", frames=50, tracks=[{"samples": loud, "rate": 48000, "codec": "flac"}])
    info, index = probe(path)
    reader = SoundReader(info, index, info.audio[0].index, 48000)
    assert np.abs(np.concatenate(list(programme(reader, (0.0, 2.0), None, 1.0, 0.0)))).max() <= 1.0
    reader.close()


# -- together with the pictures
class Simple(Player):
    """Only says which picture it is."""

    def prepare(self, i, frame, compositor, moving):
        return i


@pytest.fixture
def cinema(qapp):
    made = []

    def start(path, speakers=None, track=0):
        speakers = speakers or Speakers()
        info, index = probe(path)
        player, sound = Simple(), Sound(speakers)
        player.sound, seen = sound, []

        def shown(picture) -> None:
            seen.append((time.perf_counter(), picture))
            player.drawn()

        player.shown.connect(shown)
        player.open(info, index)
        if info.audio:
            sound.open(info, index, info.audio[track].index)
        else:
            sound.open(info, index, None)
        made.append((player, sound))
        return player, sound, speakers, seen

    yield start
    for player, sound in made:
        player.sound = None
        sound.close()
        player.close()


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def spin(seconds=0.0, until=None, most=10.0) -> None:
    end = time.perf_counter() + (most if until else seconds)
    while time.perf_counter() < end:
        QCoreApplication.processEvents()
        if until and until():
            return
        time.sleep(0.001)
    assert not until, "waited in vain"


def apart(seen, speakers, times=TIMES, fps=60) -> list[float]:
    """Milliseconds from each flash to its click."""
    lit = {round(t * fps) for t in times}
    sounds = speakers.clicks()
    return [1000 * (min(sounds, key=lambda s, t=t: abs(s - t)) - t) for t, i in seen if i in lit] if sounds else []


@pytest.mark.parametrize("skew", [0.0, 0.0005])
def test_flash_and_click_come_together(cinema, flashes, skew):
    player, sound, speakers, seen = cinema(flashes, Speakers(skew=skew))
    done = []
    player.stopped.connect(lambda *_: done.append(1))
    player.play(0, 240)
    spin(until=lambda: done)
    spin(0.15)
    sound.stop()
    spin(0.05)
    gaps = apart(seen, speakers)
    assert len(gaps) == len(speakers.clicks()) == len(TIMES)
    assert abs(statistics.median(gaps)) < 8 and max(map(abs, gaps)) < 17, gaps
    assert sound.restarts == 0


def test_going_somewhere_else_leaves_nothing_of_the_old_sound(cinema, flashes):
    player, sound, speakers, seen = cinema(flashes)
    player.play(0, 240)
    spin(0.75)  # After the click at 0.5, before the one at 1.0.
    player.show_frame(0)
    spin(0.5)
    assert len(speakers.clicks()) == 1, "it went on after the pause"
    player.play(round(3.0 * 60), 240)
    spin(0.45)
    player.show_frame(0)
    spin(0.05)
    assert len(speakers.clicks()) == 2
    assert abs(apart(seen, speakers)[-1]) < 17


def test_a_loop_stays_together(cinema, flashes):
    player, sound, speakers, seen = cinema(flashes)
    player.play(54, 72, loop=(54, 72))  # 0.9 to 1.2 seconds, with one click.
    spin(3.0)
    player.show_frame(0)
    spin(0.05)
    gaps = apart(seen[:-3], speakers, [1.0])
    assert len(gaps) >= 8 and max(map(abs, gaps)) < 17, gaps
    assert sound.restarts == 0


@pytest.mark.parametrize("speed", [0.5, 1.5])
def test_other_speeds_stay_together(cinema, flashes, speed):
    player, sound, speakers, seen = cinema(flashes)
    player.play(20, 130, speed=speed)
    spin(110 / 60 / speed + 0.4)
    gaps = apart(seen, speakers, [0.5, 1.0, 1.7])
    assert len(gaps) == 3 and max(map(abs, gaps)) < 20, gaps


def test_a_speed_without_sound_says_so_and_plays(cinema, flashes):
    player, sound, speakers, seen = cinema(flashes)
    player.play(0, 240, speed=3.0)
    spin(until=lambda: len(seen) > 20)
    assert sound.state == "speed" and not speakers.clicks()
    player.show_frame(0)
    player.play(0, 240, speed=1.0)
    spin(0.7)
    player.show_frame(0)
    spin(0.05)
    assert sound.state == "ok" and len(speakers.clicks()) == 1


def test_without_sound_it_plays(cinema, tmp_path):
    player, sound, speakers, seen = cinema(film(tmp_path / "a.mp4", frames=30))
    done = []
    player.stopped.connect(lambda *_: done.append(1))
    player.play(0, 30)
    spin(until=lambda: done)
    assert sound.state == "none" and seen[-1][1] == 29
    assert 1.0 < seen[-1][0] - seen[0][0] < 1.35


# -- outputs that fail
def test_unplugged_and_plugged_in_again(cinema, flashes):
    speakers = Speakers()
    player, sound, _, seen = cinema(flashes, speakers)
    sound.RETRY = 0.1
    player.play(0, 240)
    spin(0.7)
    was, speakers.present = speakers.present, {}
    spin(0.5)
    assert sound.state == "device"
    count = len(seen)
    spin(0.3)
    assert len(seen) > count + 10, "the pictures stopped"
    speakers.present = was
    spin(until=lambda: sound.state == "ok")
    spin(1.5)
    player.show_frame(0)
    spin(0.05)
    late = [g for g in apart(seen, speakers, [2.3])]
    assert late and abs(late[-1]) < 17, late


def test_no_output_at_all(cinema, flashes):
    speakers = Speakers()
    speakers.refuse = True
    player, sound, _, seen = cinema(flashes, speakers)
    player.play(0, 60)
    spin(until=lambda: seen and seen[-1][1] >= 59)
    assert sound.state == "device" and seen[-1][0] - seen[0][0] < 1.3


def test_the_system_changes_its_output(cinema, flashes):
    speakers = Speakers()
    player, sound, _, seen = cinema(flashes, speakers)
    sound.RETRY = 0.1
    player.play(0, 240)
    spin(0.6)
    speakers.usual = "b"
    spin(1.4)
    assert speakers.opened == ["a", "b"] and sound.used == "b"
    player.show_frame(0)
    spin(0.05)
    assert abs(apart(seen, speakers, [1.7])[-1]) < 17


def test_a_chosen_output_that_is_not_there_is_taken_when_it_comes(cinema, flashes):
    speakers = Speakers()
    del speakers.present["b"]
    player, sound, _, _seen = cinema(flashes, speakers)
    sound.RETRY = 0.1
    sound.choose_output("b")
    player.play(0, 240)
    spin(0.4)
    assert sound.used == "a" and sound.state == "ok"
    speakers.present["b"] = "Headphones"
    spin(until=lambda: sound.used == "b", most=2)


def test_other_track_while_playing(cinema, flashes):
    player, sound, speakers, _seen = cinema(flashes, track=1)
    player.play(0, 240)
    spin(1.3)
    assert sound.state == "ok"
    sound.choose_track(probe(flashes)[0].audio[0].index)
    spin(0.75)
    player.show_frame(0)
    spin(0.05)
    assert len(speakers.clicks()) == 2, "1.0 of the second track and 1.7 of the first"


def test_the_volume_is_a_setting_of_the_output(cinema, flashes):
    player, sound, speakers, _seen = cinema(flashes)
    sound.set_level(0.5)
    player.play(0, 240)
    spin(0.3)
    assert speakers.level == pytest.approx(0.25)
    sound.set_level(0.0)
    spin(0.1)
    assert speakers.level == 0


def test_a_broken_track_does_not_stop_the_video(cinema, tmp_path, monkeypatch):
    path = film(tmp_path / "a.mkv", frames=50, tracks=[track("flac", seconds=2.0, times=[0.5])])
    player, sound, _speakers, seen = cinema(path)
    monkeypatch.setattr("cleanframe.desk.sound.programme", lambda *_a: (_ for _ in ()).throw(ValueError("broken")))
    player.play(0, 50)
    spin(until=lambda: seen and seen[-1][1] >= 49)
    assert sound.state == "damaged" and "broken" in sound.detail


def test_the_file_is_let_go(cinema, tmp_path):
    path = film(tmp_path / "a.mkv", frames=50, tracks=[track("flac", seconds=2.0, times=[0.5])])
    player, sound, _speakers, _seen = cinema(path)
    player.play(0, 50)
    spin(0.4)
    player.unload()
    sound.unload()

    def free() -> bool:
        try:
            path.rename(path.with_name("b.mkv"))
        except PermissionError:
            return False
        return True

    spin(until=free, most=3)


def test_a_plan_knows_its_length():
    assert Plan((1.0, 3.0), None, 2.0).length() == 1.0
    assert Plan((1.0, 3.0), (0.0, 3.0), 2.0).length() == float("inf")


# -- in the window
def test_the_controls(desk, flashes):
    d = desk(flashes)
    s, likes = d.s, d.s.prefs
    assert s.hearing.now["has"] and s.hearing.now["icon"] == "volume-2" and len(s.hearing.tracks) == 2
    assert [t["name"] for t in s.hearing.tracks] == ["1. English", "2. German"]
    s.commands.run("mute")
    assert likes.get("muted") and s.hearing.now["icon"] == "volume-x"
    s.commands.run("volume.up")
    assert not likes.get("muted") and likes.get("volume") == pytest.approx(0.85)
    s.commands.run("volume.down")
    s.commands.run("volume.down")
    assert likes.get("volume") == pytest.approx(0.75)
    s.commands.run("sound.track")
    assert s.hearing.current == s.info.audio[1].index
    assert not s.dirty, "how it sounds here is not part of the project"
    s.play.setSpeed(4.0)
    s.play.play()
    d.until(lambda: s.hearing.now["state"] == "speed", 3, "the note about the speed")
    assert "0.5×" in s.hearing.now["problem"]
    s.play.setSpeed(1.0)
    d.until(lambda: s.hearing.now["state"] == "ok", 3, "sound again")
    s.play.halt()


def test_comparing_does_not_start_the_sound_again(desk, flashes):
    d = desk(flashes)
    d.s.prefs.set("loop", "off")
    d.s.play.play()
    d.spin(0.5)
    plan = d.s.hearing.box._plan
    for view in ("original", "split", "cleaned"):
        d.s.view.setProperty("compare", view)
        d.spin(0.1)
    assert plan is not None and d.s.hearing.box._plan is plan and d.s.hearing.box.restarts == 0
    d.s.play.halt()
    assert d.s.hearing.box._plan is None


def test_a_video_without_sound_says_so(desk, tmp_path):
    d = desk(film(tmp_path / "a.mp4", frames=30))
    assert not d.s.hearing.now["has"] and "no sound" in d.s.hearing.now["problem"]
    assert d.s.commands.why("sound.track", 0) == "This video has no sound"


def test_moving_the_playhead_is_silent_unless_wanted(desk, flashes):
    d = desk(flashes)
    d.s.play.seek(60)
    d.spin(0.15)
    assert d.s.hearing.box._plan is None
    d.s.prefs.set("scrub_sound", True)
    d.s.play.seek(70)
    d.spin(0.12)
    assert d.s.hearing.box._plan is not None and d.s.hearing.box._plan.length() < 0.2
