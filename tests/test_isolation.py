"""Tests and tools must not be able to change a person's data. Tried on made-up profiles, never on the real one."""

import os
import re
import subprocess
import sys
from pathlib import Path

import isolated
import pytest

from cleanframe import guard, paths

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def person(tmp_path):
    """A profile that belongs to nobody, with everything CleanFrame keeps in it, where this system keeps it."""
    data = tmp_path / "somebody" / (".cleanframe" if os.name == "nt" else ".local/share/cleanframe")
    for name in ("results/a/1.run", "sessions/x.json", "queue/1.json", "models/m.pt", "logs/app.log", "temp/t"):
        (data / name).parent.mkdir(parents=True, exist_ok=True)
        (data / name).write_text(f"precious {name}")
    (data / "settings.ini").write_text("[quick]\nfolder=mine\n")
    (data / "recent.json").write_text("[]")
    return data


def contents(folder: Path) -> dict:
    return {str(p.relative_to(folder)): (p.read_bytes(), p.stat().st_mtime_ns) if p.is_file() else None
            for p in folder.rglob("*")}


def program(code: str, person: Path, tmp_path: Path, cwd: Path | None = None, **more) -> subprocess.CompletedProcess:
    # PYTHONPATH: the program has to use the same source as this run, which CLEANFRAME_SOURCE can change.
    profile = str(person.parent if os.name == "nt" else person.parents[2])
    env = {**os.environ, "CLEANFRAME_KEEP_OUT": str(person), "USERPROFILE": profile, "XDG_DATA_HOME": "",
           "PYTHONPATH": os.pathsep.join(filter(None, [str(isolated.SOURCE), os.environ.get("PYTHONPATH", "")])),
           "HOME": profile, "CLEANFRAME_KEEP_OUT_REPORT": str(tmp_path / "report.txt"), **more}
    env = {k: v for k, v in env.items() if v}
    return subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=60,
                          encoding="utf-8", cwd=cwd)


def test_this_very_run_is_isolated():
    kept = guard.active()
    for home in isolated.real_homes():
        assert guard.forbidden(home / "settings.ini", kept) and guard.forbidden(home, kept)
        for folder in (paths.home(), paths.results_dir(), paths.temp_dir(), paths.sessions_dir(), paths.logs_dir(),
                       paths.updates_dir(), paths.old_cache_dir(), Path(os.environ["QML_DISK_CACHE_PATH"])):
            assert not guard.forbidden(folder, kept)
    assert not guard.forbidden(str(isolated.real_homes()[0]) + "-other/x", kept)


@pytest.mark.parametrize("attempt", [
    "open(f / 'settings.ini', 'w')", "open(f / 'settings.ini', 'a')", "open(f / 'settings.ini', 'r+b')",
    "(f / 'new').mkdir()", "f.mkdir(exist_ok=True)", "(f / 'recent.json').unlink()", "shutil.rmtree(f / 'results')",
    "os.replace(f / 'recent.json', o / 'recent.json')", "os.replace(o / 'mine', f / 'recent.json')",
    "shutil.copy2(o / 'mine', f / 'recent.json')", "os.truncate(f / 'recent.json', 0)",
    "os.chdir(f); open('recent.json', 'w')", "guard.check(f / 'video.mp4')",
    "open(str(f).upper() + '/RECENT.JSON', 'w')" if os.name == "nt" else "open(f / 'x', 'w')"])
def test_every_way_to_change_something_is_refused(person, tmp_path, attempt):
    (tmp_path / "mine").write_text("x")
    before = contents(person)
    done = program(f"""
import os, shutil
from pathlib import Path
from cleanframe import guard
f, o = Path({str(person)!r}), Path({str(tmp_path)!r})
assert (f / "recent.json").read_text() == "[]" and list(f.iterdir()), "reading is allowed"
try:
    {attempt}
except Exception:  # As code does that must go on after an error.
    print("swallowed")
print("went on")
""", person, tmp_path)
    assert done.returncode and "went on" not in done.stdout and "Trespass" in done.stderr
    assert contents(person) == before
    assert "tried to change real data" in (tmp_path / "report.txt").read_text()


@pytest.mark.parametrize("code", [
    "from cleanframe import paths; paths.home()",
    "from cleanframe.worker import main; main()",
    "from cleanframe.quick.studio import Studio; Studio(False)",
    "import sys; from cleanframe.__main__ import main; sys.exit(main(['--new']))"])
def test_a_program_that_forgot_to_be_isolated_stops(person, tmp_path, code):
    """What went wrong in an earlier phase: a tool without a folder of its own used the person's."""
    before = contents(person)
    forgotten = dict.fromkeys(("CLEANFRAME_HOME", "CLEANFRAME_RESULTS", "CLEANFRAME_TEMP", "CLEANFRAME_CACHE"), "")
    done = program(code, person, tmp_path, **forgotten)
    assert done.returncode and "Trespass" in done.stderr, done.stderr
    assert contents(person) == before


def test_protection_reaches_a_program_started_by_a_program(person, tmp_path):
    inner = f"open({str(person / 'recent.json')!r}, 'w')"
    done = program("import subprocess, sys\nimport cleanframe\n"
                   f"sys.exit(subprocess.run([sys.executable, '-c', 'import cleanframe; ' + {inner!r}]).returncode)",
                   person, tmp_path)
    assert done.returncode == 1 and "Trespass" in done.stderr and (person / "recent.json").read_text() == "[]"


def test_installed_models_are_lent_and_not_copied(person, tmp_path, monkeypatch):
    monkeypatch.setattr(isolated, "real_homes", lambda: [person])
    assert isolated.installed() == person
    home = tmp_path / "home"
    assert isolated.lend(home)
    monkeypatch.setenv("CLEANFRAME_HOME", str(home))
    assert paths.models_dir() == person / "models" and [p.name for p in home.iterdir()] == ["storage.json"]
    for wrong in (person, person / "results", person.parent):
        with pytest.raises(SystemExit):
            isolated.enter(wrong)


def test_every_tool_uses_the_shared_helper():
    """A new script that runs CleanFrame has to use ``isolated``, itself or through one that does."""
    # These only build, compile or generate, and never open CleanFrame's data folder.
    harmless = {"isolated.py", "hidden_desktop.py", "test.py", "shaders.py", "watch.ps1", "bench_tables.py",
                "footage.py", "setup.ps1", "check.ps1", "starters.ps1", "make_icons.py", "pin_runtime.py",
                "inspect_app.py", "test_clean_windows.ps1"}  # The last one runs in a container of its own.
    forgot = []
    for folder in ("tools", "experiments/frontend/tools", "packaging"):
        for file in [*(ROOT / folder).glob("*.py"), *(ROOT / folder).glob("*.ps1")]:
            text = file.read_text("utf-8")
            if file.name in harmless or not re.search(r"\bcleanframe\b", text):
                continue
            if not re.search(r"isolated|quick_driver|from (bench|quick|drive) import|KEEP_OUT|build\.py", text):
                forgot.append(f"{folder}/{file.name}")
    assert not forgot
