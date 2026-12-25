"""Which build this is, and a report for bug reports that leaves out private details."""

from __future__ import annotations

import functools
import getpass
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from . import __version__, paths

REPOSITORY = "https://github.com/Ralkero/CleanFrame"
RELEASES = f"{REPOSITORY}/releases"
ISSUES = f"{REPOSITORY}/issues/new/choose"
MEDIA = "mp4|mkv|mov|avi|webm|m4v|ts|m2ts|mpg|mpeg|wmv|flv|cleanframe|png|jpg|jpeg|bmp|webp"


@functools.cache
def build() -> dict:
    """``commit``, ``date``, ``number`` and ``kind``. The build script writes them into the packaged app."""
    try:
        found = json.loads(Path(__file__).with_name("build.json").read_text("utf-8"))
    except (OSError, ValueError):
        found = {}
    if not found and not paths.frozen():
        try:
            done = subprocess.run(["git", "rev-parse", "--short=12", "HEAD"], cwd=Path(__file__).parent, text=True,
                                  capture_output=True, timeout=5,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            found = {"commit": done.stdout.strip()}
        except (OSError, subprocess.SubprocessError):
            pass
    return {"commit": "", "date": "", "number": "", **found}


def channel() -> str:
    return "Beta" if "-" in __version__ else "Stable"


def preview() -> bool:
    """A build for trying the new window. It opens that one unless the classic window was chosen."""
    return bool(build().get("preview"))


def name() -> str:
    return "CleanFrame UI Preview" if preview() else "CleanFrame"


def kind() -> str:
    """How this copy was installed. The update checker offers the matching file."""
    if not paths.frozen():
        return "source"
    return "portable" if paths.portable() is not None else "installed"


def licenses_folder() -> Path | None:
    """Licence texts of everything in the packaged app."""
    folder = paths.app_dir() / "licenses" if paths.frozen() else Path(__file__).parents[2] / "licenses"
    return folder if folder.is_dir() else None


def redact(text: str) -> str:
    """Remove user and computer names, folders, media names and anything that looks like a credential."""
    for folder, name in ((paths.home(), "<data>"), (paths.components_dir(), "<components>"),
                         (paths.app_dir(), "<app>"), (Path.home(), "<user>")):
        for form in {str(folder), folder.as_posix(), str(folder).replace("\\", "\\\\")}:
            text = re.sub(re.escape(form), lambda _m, n=name: n, text, flags=re.IGNORECASE)
    # Rather too much than too little: a path ends at a quote or colon, whatever else its folders are called. An
    # apostrophe inside a word is not a quote.
    rest = r"(?:[^\"“”'<>|*?\n:]|(?<=\w)'(?=\w))*"
    text = re.sub(rf"(?:\b[A-Za-z]:|\\)[\\/]{rest}", "<path>", text)
    text = re.sub(rf"(<user>){rest}", r"\1", text)
    text = re.sub(rf"(?:[^\"“”'<>|:*?\\/\n]|(?<=\w)'(?=\w))*\.({MEDIA})\b", r"<name>.\1", text, flags=re.IGNORECASE)
    text = re.sub(r"(?<![\w<])/(?:home|Users|mnt|media|run/media)/[^\s\"':,;)]*", "<path>", text)
    text = re.sub(r"\b(gh[pousr]_|github_pat_|hf_|sk-)[\w-]+", "<secret>", text)
    text = re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "<email>", text)
    for private in {getpass.getuser(), os.environ.get("COMPUTERNAME", ""), Path.home().name}:
        if len(private) > 2:
            text = re.sub(rf"(?<!\w){re.escape(private)}(?!\w)", "<private>", text, flags=re.IGNORECASE)
    return text


def _tail(file: Path, lines: int) -> str:
    try:
        return "\n".join(file.read_text("utf-8", "replace").splitlines()[-lines:])
    except OSError:
        return ""


def report(worker: dict | None = None, log_lines: int = 60) -> str:
    """Text for a bug report. ``worker`` is what the processing engine said about itself."""
    from .components import runtimes
    from .hardware import inspect
    from .models import CATALOG, installed

    computer, made = inspect(), build()
    engine = runtimes.active()
    tested = runtimes.last_result(engine)
    lines = [
        f"CleanFrame {__version__} ({channel()}, {kind()}), build {made['number'] or '-'}, "
        f"commit {made['commit'] or '-'}, {made['date'] or '-'}",
        f"System      {computer.system}",
        f"Processor   {computer.processor}, {computer.memory / 2**30:.0f} GB memory",
        *(f"Graphics    {c.name}, {c.memory / 2**30:.0f} GB, driver {c.driver}, {c.architecture or c.vendor}"
          for c in computer.cards),
        f"Free disk   {computer.disk_free / 1e9:.0f} GB",
        f"AI engine   {engine.name if engine else 'none' if runtimes.managed() else 'from the Python environment'}",
        "Models      " + (", ".join(m for m in CATALOG if installed(m)) or "none"),
    ]
    if worker:
        lines.append("Worker      " + ", ".join(f"{k}={v}" for k, v in worker.items() if v not in ("", None)))
    if tested:
        done = ", ".join(f"{n}: {'OK on ' + e['device'] if e['ok'] else e['problem']}"
                         for n, e in tested.get("engines", {}).items())
        lines.append(f"Last test   {done}")
    for name in ("app.log", "worker.log", "worker-output.log"):
        if text := _tail(paths.logs_dir() / name, log_lines):
            lines += ["", f"--- {name} (last {log_lines} lines)", text]
    return redact("\n".join(lines))


def file_size(n: float) -> str:
    """Decimal units, as disk makers and download pages use them."""
    if n >= 999.5e6:
        return f"{n / 1e9:,.1f} GB"
    return f"{n / 1e6:,.0f} MB" if n >= 999.5e3 else f"{n / 1e3:,.0f} KB"


if __name__ == "__main__":
    sys.stdout.write(report() + "\n")
