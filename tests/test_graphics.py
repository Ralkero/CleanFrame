"""What the new window really draws, read back from a desktop that nobody sees. See tools/check_pixels.py."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="needs a desktop of its own")
FORMS = ("yuv420p10le", "yuv444p", "yuv422p10le", "yuv420p")
EVERYTHING = [*(f"frame {i}" for i in (0, 1, 2, 3, 7, 6, 5, 11, 0)), "cleaned", "original", "held original",
              "difference x1", "difference x4", "split", "stack", "side",
              *(f"mask view: {v}" for v in ("all", "paint", "expanded", "feather", "effective", "blend", "protected")),
              "another colour", *(f"two areas: {v}" for v in ("all", "effective", "blend", "paint")), "magnifier",
              "effective after a stroke", "effective after undo",
              *(f"{form}: {n}" for form in FORMS for n in ("first", "fifth"))]


def check(*options: str) -> tuple[int, dict]:
    env = {k: v for k, v in os.environ.items() if k != "QT_QPA_PLATFORM"}
    done = subprocess.run([sys.executable, ROOT / "tools/hidden_desktop.py", sys.executable,
                           ROOT / "tools/check_pixels.py", *options], capture_output=True, text=True, encoding="utf-8",
                          env=env, cwd=ROOT, timeout=110)
    lines = done.stdout.strip().splitlines()
    assert lines and lines[-1].startswith("{"), f"It ended early.\n{done.stdout}\n{done.stderr}"
    return done.returncode, json.loads(lines[-1])


@pytest.mark.parametrize("options", [("--software",), pytest.param((), marks=pytest.mark.gpu)], ids=["warp", "card"])
def test_every_pixel_is_what_it_should_be(options):
    code, found = check(*options)
    assert not found["error"], found["error"]
    assert found["api"] != "Software"
    assert found["wrong"] == [] and found["warnings"] == []
    assert found["done"] == EVERYTHING, "not every check ran"
    assert code == 0


def test_an_old_picture_on_screen_is_noticed():
    code, found = check("--software", "--stale")
    assert code == 1
    assert [w.split(":")[0] for w in found["wrong"]] == ["frame 2"], found
