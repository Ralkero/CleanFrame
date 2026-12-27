"""Each finding of the 1.4D integrity audit, shown from outside: ``tools/audit_repro.py`` in a process of its own.

The other tests of this phase look closely, and several of them use modules that the corrections introduced, so
with the audited source they cannot even be loaded. These seven only use what both versions have. Run with
``CLEANFRAME_SOURCE`` set to the audited ``src`` folder, each of them fails because the defect is seen; with this
source each passes. docs/audits/PHASE_1_4D_INTEGRITY_AUDIT.md has the results of both.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

TOOL = Path(__file__).parents[1] / "tools" / "audit_repro.py"
DEFECT, COULD_NOT_RUN = 1, 2


@pytest.mark.parametrize("finding", ["cf01", "cf02", "cf03", "cf04", "cf05", "cf06", "cf07"])
def test_the_finding_is_gone(finding):
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONUTF8": "1"}
    # CF-06 tries, on a made-up profile, exactly what the guard refuses. Those refusals are the point there and
    # must not be written into this run's list of attempts on real data.
    env.pop("CLEANFRAME_KEEP_OUT_REPORT", None)
    done = subprocess.run([sys.executable, str(TOOL), finding], env=env, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=300)
    said = done.stdout[-1500:] + done.stderr[-1500:]
    if "not shown on this system" in done.stdout:
        assert finding == "cf07" and os.name == "nt", said
        pytest.skip("CF-07 is about renaming on POSIX; Windows refuses an existing name in every version")
    assert done.returncode != COULD_NOT_RUN, "the check could not run:\n" + said
    assert "DEFECT" not in done.stdout and done.returncode != DEFECT, said
    assert done.returncode == 0 and "\n  ok" in done.stdout, said
