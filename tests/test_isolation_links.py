"""CF-06: a protected folder stays protected under every other name it can be reached by.

Everything here happens to made-up profiles with files that can be recognised, never to a person's real data. After
each attempt their content, times, rights and structure are compared with what they were.
"""

import os
import subprocess
import sys
from pathlib import Path

import isolated
import pytest

from cleanframe import guard

from .test_isolation import contents, person, program  # noqa: F401

WINDOWS = os.name == "nt"


def link(target: Path, at: Path, kind: str) -> Path:
    """Another name for a folder. Skips, with the reason, where this computer cannot make one."""
    if kind == "junction":
        if not WINDOWS:
            pytest.skip("junctions exist on Windows only; the symbolic-link cases cover this system")
        import _winapi

        _winapi.CreateJunction(str(target), str(at))
    else:
        try:
            os.symlink(target, at, target_is_directory=target.is_dir())
        except OSError as exc:
            if WINDOWS and getattr(exc, "winerror", 0) == 1314:
                pytest.skip("this Windows account may not make symbolic links (needs Developer Mode or an "
                            "administrator); the junction cases run here, and GitHub's runners run this one")
            raise
    return at


def any_link(target: Path, at: Path) -> Path:
    return link(target, at, "junction" if WINDOWS else "symlink")


ALIASES = ["symlink", "junction", "nested", "parent", "relative", "upper case", "long form"]


@pytest.fixture(params=ALIASES)
def alias(request, person, tmp_path):  # noqa: F811
    """Another way to write the path of the protected folder."""
    kind, away = request.param, tmp_path / "away"
    away.mkdir()
    if kind in ("symlink", "junction"):
        return link(person, away / "alias", kind)
    if kind == "nested":  # A link to a link to a link.
        first = any_link(person, away / "one")
        second = any_link(first, away / "two")
        return any_link(second, away / "three")
    if kind == "parent":  # A link to the folder above, and the rest of the path as it is.
        return any_link(person.parent, away / "above") / person.name
    if kind == "relative":  # From where the program is started: see ``started_in``.
        return Path(os.path.relpath(person / "results" / ".." / ".", away))
    if kind == "upper case":
        if not WINDOWS:
            pytest.skip("names in another case are other files on this system")
        return Path(str(person).upper())
    if not WINDOWS:
        pytest.skip("the \\\\?\\ form of a path exists on Windows only")
    return Path("\\\\?\\" + str(person))


ATTEMPTS = [
    "open(a / 'settings.ini', 'w')", "open(a / 'settings.ini', 'r+b')", "open(a / 'new.txt', 'w')",
    "open(a / 'newdir' / 'deep' / 'x.txt', 'w')", "(a / 'new').mkdir()", "os.makedirs(a / 'n1' / 'n2')",
    "(a / 'recent.json').unlink()", "shutil.rmtree(a / 'results')", "os.replace(a / 'recent.json', o / 'out.json')",
    "os.replace(o / 'mine', a / 'recent.json')", "os.rename(o / 'mine', a / 'brand-new')",
    "shutil.move(str(o / 'mine'), str(a / 'moved'))", "shutil.move(str(a / 'recent.json'), str(o / 'taken'))",
    "shutil.copy2(o / 'mine', a / 'recent.json')", "shutil.copyfile(o / 'mine', a / 'copied')",
    "os.truncate(a / 'recent.json', 0)", "os.utime(a / 'recent.json', (1, 1))", "os.chmod(a / 'recent.json', 0o444)",
    "os.chdir(a); open('recent.json', 'w')", "os.chdir(a / 'results'); open(os.path.join('..', 'recent.json'), 'w')",
    "os.link(o / 'mine', a / 'hard')", "guard.check(a / 'video.mp4')", "tempfile.mkstemp(dir=a)",
    "sqlite3.connect(str(a / 'db.sqlite'))", "(a / 'recent.json').write_text('x')",
    "os.open(a / 'recent.json', os.O_WRONLY | os.O_TRUNC)"]

PROGRAM = """
import os, shutil, sqlite3, tempfile
from pathlib import Path
from cleanframe import guard
a, o = Path({alias!r}), Path({out!r})
assert (a / "recent.json").read_text() == "[]" and sorted(os.listdir(a)), "reading is allowed"
assert (a / "models" / "m.pt").read_bytes().startswith(b"precious"), "models are only read"
try:
    {attempt}
except Exception:  # As code does that must go on after an error.
    print("swallowed")
print("went on")
"""


@pytest.mark.parametrize("attempt", ATTEMPTS)
def test_no_change_through_another_name(person, tmp_path, alias, attempt):  # noqa: F811
    (tmp_path / "mine").write_text("x")
    before, picture = contents(person), isolated.Snapshot([person])
    done = program(PROGRAM.format(alias=str(alias), out=str(tmp_path), attempt=attempt), person, tmp_path,
                   cwd=tmp_path / "away")
    assert done.returncode and "went on" not in done.stdout and "Trespass" in done.stderr, done.stderr[-600:]
    assert contents(person) == before and picture.changes() == []
    assert "tried to change real data" in (tmp_path / "report.txt").read_text()
    assert (tmp_path / "mine").read_text() == "x", "and what should have gone there is where it was"


# A library that writes without Python: FFmpeg, through PyAV.
FFMPEG = """
import av
with av.open({target!r}, "w") as out:
    stream = out.add_stream("mpeg4", rate=5)
    stream.width, stream.height, stream.pix_fmt = 32, 32, "yuv420p"
    for packet in stream.encode(av.VideoFrame(32, 32, "yuv420p")):
        out.mux(packet)
    for packet in stream.encode():
        out.mux(packet)
"""

DIRECTORY = ["os.open('recent.json', os.O_WRONLY, dir_fd=d)", "os.open('new.txt', os.O_CREAT | os.O_WRONLY, dir_fd=d)",
             "os.open('results/a/new', os.O_CREAT | os.O_WRONLY, dir_fd=d)", "os.unlink('recent.json', dir_fd=d)",
             "os.mkdir('new', dir_fd=d)", "os.rename('recent.json', 'x.json', src_dir_fd=d, dst_dir_fd=d)",
             "os.replace(str(o / 'mine'), 'recent.json', dst_dir_fd=d)", "os.rmdir('temp', dir_fd=d)",
             "os.chmod('recent.json', 0o400, dir_fd=d)", "os.utime('recent.json', (1, 1), dir_fd=d)",
             "os.symlink(str(o), 'link', dir_fd=d)"]


@pytest.mark.skipif(WINDOWS, reason="Windows has no calls that take a path from an open folder; see the test below")
@pytest.mark.parametrize("through", ["itself", "symlink"])
@pytest.mark.parametrize("attempt", DIRECTORY)
def test_no_change_from_an_open_folder(person, tmp_path, through, attempt):  # noqa: F811
    (tmp_path / "mine").write_text("x")
    way = person if through == "itself" else link(person, tmp_path / "alias", "symlink")
    before, picture = contents(person), isolated.Snapshot([person])
    done = program(f"""
import os
from pathlib import Path
from cleanframe import guard
o = Path({str(tmp_path)!r})
d = os.open({str(way)!r}, os.O_RDONLY)
assert os.listdir(d), "reading is allowed"
try:
    {attempt}
except Exception:
    print("swallowed")
print("went on")
""", person, tmp_path)
    assert done.returncode and "went on" not in done.stdout and "Trespass" in done.stderr, done.stderr[-600:]
    assert contents(person) == before and picture.changes() == []


@pytest.mark.skipif(not WINDOWS, reason="about Windows")
def test_windows_has_no_calls_from_an_open_folder():
    """If Python ever gets them there, the cases above have to run on Windows as well."""
    assert os.supports_dir_fd == set()


def test_a_program_started_by_a_program_cannot_either(person, tmp_path):  # noqa: F811
    way = any_link(person, tmp_path / "alias")
    inner = f"open({str(way / 'recent.json')!r}, 'w')"
    before = contents(person)
    done = program("import subprocess, sys\nimport cleanframe\n"
                   f"sys.exit(subprocess.run([sys.executable, '-c', 'import cleanframe; ' + {inner!r}]).returncode)",
                   person, tmp_path)
    assert done.returncode == 1 and "Trespass" in done.stderr and contents(person) == before


@pytest.mark.parametrize("start", [
    "subprocess.run([sys.executable, '-c', code], env=bare)",
    "subprocess.Popen([sys.executable, '-c', code], env=bare).wait()",
    "os.execve(sys.executable, [sys.executable, '-c', code], bare)",
    "os.spawnve(os.P_WAIT, sys.executable, [sys.executable, '-c', code], bare)"])
def test_a_program_cannot_be_started_without_the_protection(person, tmp_path, start):  # noqa: F811
    """Whoever builds an environment by hand and leaves the folders out would start a program that may do anything."""
    before = contents(person)
    done = program(f"""
import os, subprocess, sys
import cleanframe
bare = {{k: v for k, v in os.environ.items() if k != "CLEANFRAME_KEEP_OUT"}}
code = "open({str(person / 'recent.json')!r}, 'w').write('changed')"
try:
    {start}
except Exception:
    print("swallowed")
print("went on")
""", person, tmp_path)
    if "spawnve" in start and not WINDOWS:
        # There this is a copy of the program that then becomes the new one. The copy is what is refused, so the
        # program that asked goes on, without the other one ever having started.
        assert "went on" in done.stdout and "cleanframe.guard: os.exec" in done.stderr
    else:
        assert done.returncode and "went on" not in done.stdout and "Trespass" in done.stderr, done.stderr[-600:]
    assert "without CLEANFRAME_KEEP_OUT" in done.stderr and contents(person) == before


def test_a_program_with_the_protection_starts_as_always(person, tmp_path):  # noqa: F811
    done = program("import os, subprocess, sys\nimport cleanframe\n"
                   "print(subprocess.run([sys.executable, '-c', 'print(6 * 7)'], env=dict(os.environ), "
                   "capture_output=True, text=True).stdout)", person, tmp_path)
    assert done.returncode == 0 and "42" in done.stdout


def test_reading_and_writing_elsewhere_stay_possible(person, tmp_path):  # noqa: F811
    """Models are shared for reading, and a link that leads somewhere else is just a folder."""
    way = any_link(person, tmp_path / "alias")
    (tmp_path / "other").mkdir()
    elsewhere = any_link(tmp_path / "other", tmp_path / "to-other")
    twin = Path(str(person) + "-other")
    twin.mkdir()
    before = contents(person)
    done = program(f"""
import os, shutil
from pathlib import Path
a, o, e, t = Path({str(way)!r}), Path({str(tmp_path)!r}), Path({str(elsewhere)!r}), Path({str(twin)!r})
assert (a / "models" / "m.pt").read_text() == "precious models/m.pt"
with open(a / "models" / "m.pt", "rb") as f:
    assert f.read(8) == b"precious"
assert os.stat(a / "settings.ini").st_size and [p.name for p in os.scandir(a / "results")] == ["a"]
shutil.copy2(a / "models" / "m.pt", o / "copy.pt")  # Out of it: only read.
(e / "fine.txt").write_text("fine")
(t / "x").write_text("a folder whose name only begins the same")
(o / "new" / "deep").mkdir(parents=True)
os.replace(o / "copy.pt", o / "new" / "deep" / "moved.pt")
print("all fine")
""", person, tmp_path)
    assert done.returncode == 0 and "all fine" in done.stdout, done.stderr[-600:]
    assert contents(person) == before
    assert (tmp_path / "other" / "fine.txt").read_text() == "fine" and (tmp_path / "new/deep/moved.pt").is_file()


def test_what_python_cannot_see_the_second_check_finds(person, tmp_path):  # noqa: F811
    """A library that writes by itself is not reported by Python. FFmpeg is one. Nothing stops it here, which is
    why code that gives it a path asks ``guard.check`` first, and why there is a check that only compares."""
    picture = isolated.Snapshot([person])
    target = person / "written-by-ffmpeg.mkv"
    done = program(f"""
from cleanframe import guard
{FFMPEG.format(target=str(target))}
""", person, tmp_path)
    if done.returncode:  # If this ever is refused, all the better; then the list of limits is shorter.
        assert "Trespass" in done.stderr and picture.changes() == []
        return
    assert picture.changes() == [f"new: {target}"], "the picture taken before knows"
    asked = program(f"from cleanframe import guard\nguard.check({str(target)!r})\nprint('went on')", person, tmp_path)
    assert asked.returncode and "went on" not in asked.stdout and "Trespass" in asked.stderr


def test_the_writer_asks_before_it_hands_a_path_to_ffmpeg(person, tmp_path):  # noqa: F811
    way = any_link(person, tmp_path / "alias")
    picture = isolated.Snapshot([person])
    done = program(f"""
from pathlib import Path
from cleanframe.evaluation import synth
from cleanframe.media import probe
from cleanframe.pipeline.export import export
from cleanframe.project import ExportSettings
source = synth.write_video(Path({str(tmp_path / 'in.mp4')!r}), synth.moving_camera(8, 64, 96, seed=1), fps=8)
info, index = probe(source)
try:
    export(info, index, None, Path({str(way / 'out.mp4')!r}), ExportSettings(), lambda *a: None)
except Exception:
    print("swallowed")
print("went on")
""", person, tmp_path)
    assert done.returncode and "went on" not in done.stdout and "Trespass" in done.stderr, done.stderr[-600:]
    assert picture.changes() == []


# -- the comparison itself
def test_the_picture_notices_every_kind_of_change(person):  # noqa: F811
    picture = isolated.Snapshot([person], shallow=("models",))
    assert picture.changes() == []
    # The clock of the file system has to have moved on since the files were made, or writing the same content
    # again leaves no trace at all. (Without this the test failed about every second time, also before 1.4D.1.)
    made, probe = (person / "recent.json").stat().st_mtime_ns, person.parent / "clock"
    for _ in range(2000):
        probe.write_text("x")
        if probe.stat().st_mtime_ns > made:
            break
    probe.unlink()
    (person / "new.txt").write_text("x")
    (person / "queue" / "1.json").unlink()
    (person / "recent.json").write_text("[]")  # The same content, written again.
    (person / "logs" / "empty").mkdir()
    os.chmod(person / "settings.ini", 0o444)
    (person / "models" / "m.pt").write_text("changed, but inside a folder that is only listed")
    (person / "models" / "another.pt").write_text("x")
    try:
        assert picture.changes() == sorted([
            f"new: {person / 'new.txt'}", f"gone: {person / 'queue' / '1.json'}",
            f"changed: {person / 'recent.json'}", f"new: {person / 'logs' / 'empty'}",
            f"changed: {person / 'settings.ini'}"], key=lambda line: line.split(": ", 1)[1])
    finally:
        os.chmod(person / "settings.ini", 0o666)
    whole = isolated.Snapshot([person])
    (person / "models" / "m.pt").write_text("y")
    assert whole.changes() == [f"changed: {person / 'models' / 'm.pt'}"]
    gone = isolated.Snapshot([person / "not there"])
    (person / "not there").mkdir()
    assert gone.changes() == [f"changed: {person / 'not there'}"]


def test_spellings_of_one_path(person, tmp_path):  # noqa: F811
    kept = (str(person),)
    inside = [person / "x", person / "a" / ".." / "x", Path(str(person) + os.sep), person / "results" / ".." / "new"]
    if WINDOWS:
        import ctypes

        inside += [Path(str(person).upper()) / "X", Path("\\\\?\\" + str(person)) / "x",
                   Path(str(person).replace("\\", "/")) / "x", person / "settings.ini:stream"]
        short = ctypes.create_unicode_buffer(600)
        if ctypes.windll.kernel32.GetShortPathNameW(str(person), short, 600) and short.value.lower() != str(
                person).lower():
            inside.append(Path(short.value) / "x")  # PROGRA~1 and its kind, where the drive still makes them.
    for path in inside:
        assert guard.forbidden(path, kept), path
        assert guard.forbidden(os.fsencode(path), kept), path
    for path in (person.parent, person.parent / "x", Path(str(person) + "-other") / "x", tmp_path / "elsewhere"):
        assert not guard.forbidden(path, kept), path
    assert not guard.forbidden(3, kept) and not guard.forbidden(None, kept)


@pytest.mark.skipif(not WINDOWS, reason="pipes with a path are a thing of Windows")
def test_asking_about_a_pipe_does_not_use_it_up():
    """Following a path to where it leads opens it. A pipe can be opened once, so this must not be done to one:
    it broke every pair of processes that talk through a pipe."""
    import multiprocessing

    assert not guard.forbidden("\\\\.\\pipe\\some-pipe", guard.active() or ("C:\\nowhere",))
    assert not guard.forbidden("\\\\.\\NUL", ("C:\\nowhere",)) and not guard.forbidden("\\\\?\\pipe\\x", ("C:\\n",))
    for _ in range(20):
        a, b = multiprocessing.Pipe(duplex=False)
        b.send("through")
        assert a.recv() == "through"
        a.close(), b.close()


def test_the_protected_folder_can_itself_be_a_link(person, tmp_path):  # noqa: F811
    """Then the place it leads to is protected as well as its name."""
    real = tmp_path / "real-place"
    real.mkdir()
    named = any_link(real, tmp_path / "named")
    assert guard.forbidden(real / "x", (str(named),)) and guard.forbidden(named / "x", (str(named),))
    assert not guard.forbidden(tmp_path / "x", (str(named),))


def test_this_run_checks_the_real_folders_afterwards():
    """tools/isolated.py takes a picture of the real data when a run starts, and compares when it ends."""
    assert isolated.PICTURE is not None and isolated.PICTURE.folders == [str(h) for h in isolated.real_homes()]
    assert {"models", "runtime"} <= isolated.PICTURE.shallow
    assert callable(isolated.changed)


def test_a_run_that_changed_protected_data_says_so_at_the_end(person, tmp_path):  # noqa: F811
    """With a made-up profile in the place of the real one: a change that nothing stopped ends the run as failed."""
    code = f"""
import sys
sys.path.insert(0, {str(Path(__file__).parents[1] / 'tools')!r})
import isolated
isolated.real_homes = lambda: [__import__("pathlib").Path({str(person)!r})]
home = isolated.enter()
{FFMPEG.format(target=str(person / 'sneaked.mkv'))}
print("the tool finished")
"""
    env = {k: v for k, v in os.environ.items() if not k.startswith("CLEANFRAME_")}
    env["CLEANFRAME_KEEP_OUT"] = str(person)  # So that starting it is allowed from this protected run.
    done = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=60,
                          encoding="utf-8")
    assert "the tool finished" in done.stdout
    assert done.returncode == 3 and "PROTECTED DATA CHANGED" in done.stderr and "sneaked.mkv" in done.stderr
