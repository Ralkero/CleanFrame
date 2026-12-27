"""Runs the test suite in several processes at the same time.

    python tools/test.py [-n PARTS] [pytest arguments, for example -k quick or tests/test_ui.py]

Tests that need the graphics card stay together in one process, since two would compete for its memory. A part that
ends without pytest's own summary counts as failed, and so does a test that no part reports.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TIMES = ROOT / "build" / "test-times.json"  # How long each test took last time, to give every part as much work.


WITH_CARD = ("test_stopping_keeps_what_is_finished_and_the_next_job_runs", "test_a_worker_that_dies_is_started_again",
             "test_worker_crash_is_reported_and_recovered")


def main() -> int:
    args = sys.argv[1:]
    parts = min(14, max(2, (os.cpu_count() or 4) * 2 // 5))
    if args[:1] == ["-n"]:
        parts, args = int(args[1]), args[2:]
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONUTF8": "1"}
    pytest = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
    listed = subprocess.run([*pytest, "--collect-only", *args], cwd=ROOT, env=env, capture_output=True, text=True,
                            encoding="utf-8")
    tests = [line for line in listed.stdout.splitlines() if "::" in line]
    if listed.returncode or not tests:
        print(listed.stdout[-3000:], listed.stderr[-3000:])
        return 1
    marked = subprocess.run([*pytest, "--collect-only", "-m", "gpu", *args], cwd=ROOT, env=env, capture_output=True,
                            text=True, encoding="utf-8")
    # Every test that is marked as needing the card gets it, wherever it is. Without this they would skip themselves.
    needs_card = {line for line in marked.stdout.splitlines() if "::" in line}
    gpu = [t for t in tests if "test_gpu" in t or t in needs_card]
    # Stopping and replacing the worker is different while it prepares the card.
    card = [t for t in tests if t.split("::")[-1] in WITH_CARD]
    rest = [t for t in tests if t not in gpu and t not in card]
    try:
        took = json.loads(TIMES.read_text("utf-8"))
    except (OSError, ValueError):
        took = {}
    shares: list[tuple[list, list]] = [([0.0], []) for _ in range(parts)]
    for t in sorted(rest, key=lambda t: -took.get(t, 1.0)):
        least = min(shares, key=lambda s: s[0][0])
        least[0][0] += took.get(t, 1.0) + 0.05
        least[1].append(t)
    groups = [g for g in [gpu, card, *(s[1] for s in shares)] if g]
    began, running = time.time(), []
    folder = Path(tempfile.mkdtemp(prefix="cleanframe-tests-"))
    # AMD's libraries need ten seconds for the first use of the card, in each of many processes. Only the tests that are
    # about the card see it.
    hidden = {**env, "HIP_VISIBLE_DEVICES": "-1", "CUDA_VISIBLE_DEVICES": "-1"}
    for n, group in enumerate(groups):
        out = (folder / f"{n}.txt").open("w", encoding="utf-8")
        names = folder / f"{n}.args"
        names.write_text("\n".join(group), "utf-8")
        command = [*pytest, "--basetemp", str(folder / f"t{n}"), "-rsfE", "--durations=0", "--durations-min=0.1",
                   f"@{names}"]
        running.append((group, out, subprocess.Popen(command, cwd=ROOT, stdout=out,
                                                     env=env if group is gpu or group is card else hidden,
                                                     stderr=subprocess.STDOUT)))
    bad = seen = skipped = 0
    slow = []
    for group, out, process in running:
        code = process.wait()
        out.close()
        text = Path(out.name).read_text("utf-8", "replace")
        ends = re.findall(r"^(?:=+ )?((?:\d+ [a-z]+,? ?)+) in [\d.]+s", text, re.M)
        counts = dict((k, int(v)) for v, k in re.findall(r"(\d+) (\w+)", ends[-1])) if ends else {}
        done = sum(counts.get(k, 0) for k in ("passed", "failed", "skipped", "error", "errors", "xfailed"))
        seen, skipped = seen + counts.get("passed", 0), skipped + counts.get("skipped", 0)
        found = re.findall(r"^([\d.]+)s (call|setup|teardown) +(\S.*?)\s*$", text, re.M)
        slow += [(s, t) for s, kind, t in found if kind == "call"]
        if not code:
            took.update(dict.fromkeys(group, 0.0))
            for s, _, t in found:
                took[t] = took.get(t, 0.0) + float(s)
        if code or done != len(group):
            bad += 1
            print(f"--- a part with {len(group)} tests: exit {code}, {counts or 'no summary'}")
            brief = re.sub(r"^=+ (?:warnings summary|slowest durations) =+$.*?(?==+ [a-z]+)", "", text,
                           flags=re.M | re.S)
            print(brief[-8000:])
        for line in re.findall(r"^SKIPPED.*", text, re.M):
            print(line)
    TIMES.parent.mkdir(exist_ok=True)
    TIMES.write_text(json.dumps(took, indent=0), "utf-8")
    slow.sort(key=lambda s: -float(s[0]))
    print("slowest:", ", ".join(f"{t.split('::')[-1]} {s} s" for s, t in slow[:4]))
    print(f"{seen} passed, {skipped} skipped of {len(tests)}, {bad} parts with problems, {time.time() - began:.0f} s")
    return int(bool(bad) or seen + skipped != len(tests))


if __name__ == "__main__":
    sys.exit(main())
