"""Runs the Rust prototype from a script on a desktop that nobody sees, with test data only.

    python tools/drive.py SCRIPT.json OUT [--profile quick] [--size 1440x900] [--visible] [VIDEO]

A script may use {media}, {out} and {root} in its strings. Prints what the window printed and ends with its exit code.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
BUILD = ROOT / "build" / "p14"
sys.path.insert(0, str(ROOT / "tools"))
import isolated  # noqa: E402



def environment() -> dict:
    """The test copies of everything CleanFrame keeps. The user's own data is never touched."""
    env = {**os.environ, **isolated.variables(ROOT / "local" / "home")}
    env.update(CLEANFRAME_RESULTS=str(BUILD / "results"),
               CLEANFRAME_TEMP=str(BUILD / "temp"), PYTHONUTF8="1")
    for key in ("CLEANFRAME_RESULTS", "CLEANFRAME_TEMP"):
        Path(env[key]).mkdir(parents=True, exist_ok=True)
    env["PATH"] = str(BUILD / "ffmpeg" / "bin") + os.pathsep + env["PATH"]
    return env


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("script", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("video", nargs="?")
    p.add_argument("--profile", default="release")
    p.add_argument("--size", default="1440x900")
    p.add_argument("--visible", action="store_true")
    p.add_argument("--no-ai", action="store_true")
    p.add_argument("--results", type=Path, help="keep finished results here, instead of starting with none")
    a = p.parse_args()
    out = a.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    text = a.script.read_text(encoding="utf-8")
    for key, value in {"{media}": BUILD / "media", "{out}": out, "{root}": ROOT}.items():
        text = text.replace(key, str(value).replace("\\", "/"))
    json.loads(text)
    script = out / "script.json"
    script.write_text(text, encoding="utf-8")
    exe = BUILD / "target" / a.profile / ("cleanframe-studio.exe" if os.name == "nt" else "cleanframe-studio")
    data = out / "data"
    shutil.rmtree(data, ignore_errors=True)
    command = [str(exe), "--script", str(script), "--out", str(out), "--data", str(data), "--size", a.size]
    if a.no_ai:
        command.append("--no-ai")
    if a.video:
        command.append(a.video)
    if os.name == "nt" and not a.visible:
        command = [sys.executable, str(ROOT / "tools" / "hidden_desktop.py"), *command]
    env = environment()
    results = a.results.resolve() if a.results else out / "results"
    if not a.results:
        shutil.rmtree(results, ignore_errors=True)
    results.mkdir(parents=True, exist_ok=True)
    env["CLEANFRAME_RESULTS"] = str(results)
    return subprocess.run(command, env=env).returncode


if __name__ == "__main__":
    sys.exit(main())
