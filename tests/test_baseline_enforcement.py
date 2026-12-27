"""CF-14: a comparison with a baseline that was asked for either happens, or the run says that it did not.

The visual regression tool compared a case with the baseline only if the baseline had it, and ended with 0 when it
had none of them. Here the whole of that is run as a person runs it: the tool as a program, with a real baseline that
it made itself, and then with that baseline missing, cut short, short of cases, doubled, and made on something else.
Numbers as in the list of the audit (G01 … G18).

The tool is run on two small scenes with the basic fill, which needs no graphics card and takes a few seconds."""

import copy
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from cleanframe.evaluation import regression as R

ROOT = Path(__file__).parent.parent
TOOL = Path(os.environ.get("CLEANFRAME_SOURCE") or ROOT / "src").resolve().parent / "tools" / "visual_regression.py"
PLAN = ["--scenarios", "flat_colour,hard_cut", "--engines", "opencv", "--sizes", "180p", "--frames", "8"]
KEYS = ["flat_colour/opencv/180p", "hard_cut/opencv/180p"]
NEW = hasattr(R, "read_baseline")


def tool(out: Path, *more: str, plan=PLAN) -> subprocess.CompletedProcess:
    done = subprocess.run([sys.executable, str(TOOL), str(out), *plan, *map(str, more)], env=dict(os.environ),
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    assert "Traceback" not in done.stderr, done.stderr[-2000:]
    return done


def outcome(out: Path) -> dict:
    return json.loads((out / "results.json").read_text("utf-8"))["about"]


@pytest.fixture(scope="module")
def trusted(tmp_path_factory) -> Path:
    """A baseline as the tool writes it, from a run without one."""
    folder = tmp_path_factory.mktemp("trusted")
    done = tool(folder / "run", "--write-baseline", folder / "baseline.json")
    assert done.returncode == 0, done.stdout[-2000:]
    body = json.loads((folder / "baseline.json").read_text("utf-8"))
    assert [R.key(c) for c in body["cases"]] == KEYS
    return folder / "baseline.json"


def test_g13_a_baseline_is_written_whole_and_says_so(trusted):
    folder = trusted.parent
    assert outcome(folder / "run")["outcome"] == {"exact_checks": "passed", "historical_comparison": "not requested",
                                                  "execution": "complete", "exit_code": 0}
    about = json.loads(trusted.read_text("utf-8"))["about"]
    assert about["complete"] is True and about["planned"] == 2 and "unfinished" not in about
    assert "outcome" not in about and "historical_comparison" not in about
    assert not list(folder.glob(".*writing"))
    assert R.read_baseline(trusted).cases.keys() == set(KEYS)


def changed(trusted: Path, target: Path, change) -> Path:
    body = json.loads(trusted.read_text("utf-8"))
    other = change(body)
    body = body if other is None else other
    target.write_text(body if isinstance(body, str) else json.dumps(body), "utf-8")
    return target


# -- G01, G13: as it should be
def test_g01_every_planned_case_is_judged(trusted, tmp_path):
    done = tool(tmp_path / "run", "--baseline", trusted)
    assert done.returncode == 0, done.stdout[-1500:]
    assert "historical comparison: passed, all 2 cases were judged against the baseline" in done.stdout
    assert "RESULT 0: ended well" in done.stdout
    about = outcome(tmp_path / "run")
    told = about["historical_comparison"]
    assert about["outcome"]["historical_comparison"] == "passed" and told["judged"] == 2 == told["planned"]
    assert told["not_in_the_baseline"] == [] == told["worse"] and told["made_on_other_hardware"] == {}
    report = (tmp_path / "run" / "results.md").read_text("utf-8")
    assert "- judged against the baseline: 2 of 2 planned cases" in report and "- exact checks: passed" in report


def test_g13_without_a_baseline_only_the_exact_checks_are_claimed(trusted, tmp_path):
    done = tool(tmp_path / "run")
    assert done.returncode == 0
    assert "historical comparison: not requested" in done.stdout and "judged against" not in done.stdout
    assert "- exact checks: passed" in done.stdout
    refused = tool(tmp_path / "other", "--allow-partial-baseline")
    assert refused.returncode != 0 and "none was given" in refused.stderr, "an option about a baseline, without one"


# -- G02 to G04, G08 to G10: a baseline that cannot be used at all
def no_cases(body):
    body["cases"] = []


def twice(body):
    body["cases"].append(copy.deepcopy(body["cases"][0]))


def no_metric(body):
    del body["cases"][1]["psnr"]


def text_metric(body):
    body["cases"][0]["ssim"] = "0.99"


def other_format(body):
    body["format"] = 2


def case_of_other_format(body):
    body["cases"][0]["format"] = 0


def other_limits(body):
    body["about"]["allowed"] = {"sharpness": [0.1, True]}


def limits_the_wrong_way(body):
    body["about"]["allowed"]["psnr"] = [0.1, False]


def nameless(body):
    del body["cases"][0]["engine"]


def unfinished(body):
    body["about"] = {"unfinished": True}


def short_of_engines(body):
    body["about"]["engines_not_run"] = {"lama": "not installed"}


UNUSABLE = {
    "g03 no cases": (no_cases, "has no cases in it"),
    "g03 an empty file": (lambda body: "", "cannot be read"),
    "g04 cut short": (lambda body: json.dumps(body)[:400], "cannot be read"),
    "g04 not a baseline": (lambda body: json.dumps([1, 2, 3]), "is not a baseline"),
    "g04 a case without its name": (nameless, "does not say what it is"),
    "g08 a case twice": (twice, "has flat_colour/opencv/180p more than once"),
    "g09 a number missing": (no_metric, "(hard_cut/opencv/180p) has no number for psnr"),
    "g09 text for a number": (text_metric, "has no number for ssim"),
    "g10 another format": (other_format, "has format 2; this version measures in format 1"),
    "g10 a case of another format": (case_of_other_format, "is in format 0, not 1"),
    "g10 limits for other numbers": (other_limits, "allows differences for other numbers than this version"),
    "g10 a limit the wrong way round": (limits_the_wrong_way, "allows differences for other numbers"),
    "g15 a run that was cut short": (unfinished, "is the record of a run that was cut short, not a baseline"),
    "g15 a run in which an engine was missing": (short_of_engines, "something could not be run (lama)"),
}


@pytest.mark.parametrize("kind", list(UNUSABLE))
def test_g03_g04_g08_g09_g10_g15_a_baseline_that_cannot_be_used(trusted, tmp_path, kind):
    change, words = UNUSABLE[kind]
    bad = changed(trusted, tmp_path / "bad.json", change)
    with pytest.raises(R.BaselineError) as caught:
        R.read_baseline(bad)
    assert words in str(caught.value), str(caught.value)
    assert str(bad) in str(caught.value), "it says which file"


def test_g02_the_baseline_is_not_there(trusted, tmp_path):
    done = tool(tmp_path / "run", "--baseline", tmp_path / "nowhere.json")
    assert done.returncode == 4
    assert f"BASELINE UNAVAILABLE: There is no baseline at {tmp_path / 'nowhere.json'}" in done.stdout
    assert "Make one with --write-baseline" in done.stdout and "Nothing was measured" in done.stdout
    assert not (tmp_path / "run" / "results.json").exists(), "it says so before hours of measuring, not after"


@pytest.mark.parametrize("kind", ["g03 no cases", "g04 cut short", "g08 a case twice", "g15 a run that was cut short"])
def test_g18_an_unusable_baseline_ends_the_run_with_4(trusted, tmp_path, kind):
    bad = changed(trusted, tmp_path / "bad.json", UNUSABLE[kind][0])
    done = tool(tmp_path / "run", "--baseline", bad, "--allow-partial-baseline")
    assert done.returncode == 4 and UNUSABLE[kind][1] in done.stdout
    assert "historical comparison: UNAVAILABLE" in done.stdout and "passed" not in done.stdout


# -- G05 to G07, G12: a baseline that does not have what is run
def without(*names):
    def change(body):
        body["cases"] = [c for c in body["cases"] if R.key(c) not in names]
    return change


def renamed(body):
    for case in body["cases"]:
        case["scenario"] = "elsewhere_" + case["scenario"]


@pytest.mark.parametrize("partial", [False, True], ids=["as it is", "partial allowed"])
def test_g05_not_one_case_matches(trusted, tmp_path, partial):
    """What the audit ran: a baseline of other cases. Allowing a partial comparison does not make nothing enough."""
    other = changed(trusted, tmp_path / "other.json", renamed)
    done = tool(tmp_path / "run", "--baseline", other, *(["--allow-partial-baseline"] if partial else []))
    assert done.returncode == 4, done.stdout[-1500:]
    assert "historical comparison: UNAVAILABLE, no case of this run could be judged against the baseline" in done.stdout
    assert "- exact checks: passed" in done.stdout, "the exact checks were still made, and are told apart"
    assert "RESULT 4: no comparison with the baseline was possible" in done.stdout
    told = outcome(tmp_path / "run")["historical_comparison"]
    assert told["state"] == "unavailable" and told["judged"] == 0 and told["not_in_the_baseline"] == KEYS
    assert told["in_the_baseline_and_not_planned"] == sorted("elsewhere_" + k for k in KEYS)


def test_g06_g12_one_planned_case_is_not_in_the_baseline(trusted, tmp_path):
    short = changed(trusted, tmp_path / "short.json", without(KEYS[1]))
    done = tool(tmp_path / "run", "--baseline", short)
    assert done.returncode == 3, done.stdout[-1500:]
    assert "historical comparison: INCOMPLETE, 1 of 2 cases were judged" in done.stdout
    assert "- planned and not in the baseline: 1" in done.stdout
    assert f"- {KEYS[1]}" in (tmp_path / "run" / "results.md").read_text("utf-8")
    assert outcome(tmp_path / "run")["outcome"] == {
        "exact_checks": "passed", "historical_comparison": "incomplete", "execution": "complete", "exit_code": 3}
    # G12: the same, and said to be meant. It ends well, and is not called passed anywhere.
    meant = tool(tmp_path / "meant", "--baseline", short, "--allow-partial-baseline")
    assert meant.returncode == 0
    assert "historical comparison: PARTIAL, 1 of 2 cases were judged and none of them is worse; the others were not" \
        in meant.stdout
    assert "historical comparison: passed" not in meant.stdout
    about = outcome(tmp_path / "meant")
    assert about["outcome"]["historical_comparison"] == "partial"
    assert about["historical_comparison"]["not_in_the_baseline"] == [KEYS[1]]
    assert about["historical_comparison"]["partial_allowed"] is True


def test_g07_several_planned_cases_are_not_in_the_baseline(trusted, tmp_path):
    plan = ["--scenarios", "flat_colour,hard_cut,protected,big_logo", "--engines", "opencv", "--sizes", "180p",
            "--frames", "8"]
    done = tool(tmp_path / "run", "--baseline", trusted, plan=plan)
    assert done.returncode == 3, done.stdout[-1500:]
    assert "INCOMPLETE, 2 of 4 cases were judged" in done.stdout
    assert outcome(tmp_path / "run")["historical_comparison"]["not_in_the_baseline"] == [
        "big_logo/opencv/180p", "protected/opencv/180p"]


def test_cases_of_the_baseline_that_are_not_run_are_listed_and_nothing_more(trusted, tmp_path):
    """A baseline of a whole suite, and a run of a part of it: everything that was run was judged."""
    plan = ["--scenarios", "flat_colour", "--engines", "opencv", "--sizes", "180p", "--frames", "8"]
    done = tool(tmp_path / "run", "--baseline", trusted, plan=plan)
    assert done.returncode == 0 and "passed, all 1 cases were judged" in done.stdout
    assert "- in the baseline and not planned in this run: 1" in done.stdout
    assert outcome(tmp_path / "run")["historical_comparison"]["in_the_baseline_and_not_planned"] == [KEYS[1]]


# -- G14, G16, G17: worse than before, and a run that may not become the baseline
def better_before(body):
    body["cases"][0]["psnr"] += 5.0


def test_g14_g16_g17_a_regression_is_found_and_does_not_become_the_baseline(trusted, tmp_path):
    high = changed(trusted, tmp_path / "high.json", better_before)
    before = high.read_bytes()
    done = tool(tmp_path / "run", "--baseline", high, "--write-baseline", high)
    assert done.returncode == 1, done.stdout[-1500:]
    assert f"WORSE {KEYS[0]}: psnr: " in done.stdout and "(allowed: 0.1)" in done.stdout
    assert "historical comparison: REGRESSION, 1 numbers worse than the baseline allows" in done.stdout
    assert "RESULT 1: an exact check failed or a number got worse" in done.stdout
    # G16, G17: the run asked to be saved over the baseline it failed against.
    assert f"BASELINE NOT WRITTEN to {high}: 1 numbers are worse than the baseline it was compared with allows. The " \
        "one that is there was left as it is." in done.stdout
    assert high.read_bytes() == before and not list(tmp_path.glob(".*writing"))
    assert outcome(tmp_path / "run")["outcome"]["historical_comparison"] == "regression"


def test_the_limits_are_the_ones_they_were():
    """Nothing here made a comparison easier to pass."""
    assert R.FLOOR == {"psnr": (0.1, True), "ssim": (0.005, True), "error": (0.25, False),
                       "edge_error": (0.25, False), "flicker": (0.25, False), "cut_leak_percent": (0.5, False)}
    assert R.allowed() == {k: (v[0], v[1]) for k, v in R.FLOOR.items()}
    for name in ("visual-tests-opencv.json", "visual-extended-rx9070xt.json"):
        kept = R.read_baseline(ROOT / "tests" / "baselines" / name)
        assert kept.allowed == R.allowed(), "and the two baselines that are kept are read as before"
        assert not kept.partial and len(kept.cases) in (16, 80)


@pytest.mark.parametrize("fault,why", [
    (dict(not_run=1), "1 engines could not be run"),
    (dict(broken=2), "2 cases could not be run"),
    (dict(cases=5), "5 of 6 planned cases were measured"),
    (dict(exact_failed=1), "1 exact checks failed"),
    (dict(worse=3), "3 numbers are worse than the baseline it was compared with allows")])
def test_g16_only_a_whole_run_with_nothing_wrong_may_become_a_baseline(fault, why):
    whole = dict(planned=6, cases=6, exact_failed=0, worse=0, broken=0, not_run=0)
    assert R.may_be_a_baseline(**whole) == ""
    assert R.may_be_a_baseline(**(whole | fault)) == why


@pytest.mark.parametrize("step", ["writing", "syncing", "naming"])
def test_g15_g17_a_baseline_that_is_cut_short_while_it_is_saved(trusted, tmp_path, monkeypatch, step):
    """The file that is there stays whole whichever step fails, and nothing is left beside it."""
    kept = tmp_path / "baseline.json"
    kept.write_bytes(trusted.read_bytes())
    before = kept.read_bytes()
    cases = list(R.read_baseline(kept).cases.values())

    def fail(*a, **k):
        raise OSError(28, "No space left on device")

    if step == "writing":
        monkeypatch.setattr(R.json, "dumps", lambda *a, **k: (_ for _ in ()).throw(KeyboardInterrupt()))
    else:
        monkeypatch.setattr(R.os, "fsync" if step == "syncing" else "replace", fail)
    with pytest.raises((OSError, KeyboardInterrupt)):
        R.save(kept, cases[:1], {"made": "now"})
    monkeypatch.undo()
    assert kept.read_bytes() == before and [p.name for p in tmp_path.iterdir()] == ["baseline.json"]
    assert len(R.read_baseline(kept).cases) == 2


def test_g15_the_record_of_a_run_in_progress_is_not_taken_for_a_baseline(trusted, tmp_path):
    """While it runs the tool keeps what it has measured, marked as unfinished. That file is in the place and form of
    a baseline, and is refused as one."""
    cases = list(R.read_baseline(trusted).cases.values())
    R.save(tmp_path / "results.json", cases[:1], {"unfinished": True})
    done = tool(tmp_path / "run", "--baseline", tmp_path / "results.json")
    assert done.returncode == 4 and "is the record of a run that was cut short, not a baseline" in done.stdout
    assert "--resume goes on with it" in done.stdout


# -- G11: what a measurement was made on
def measured(device="cuda", **more) -> dict:
    return {"scenario": "flat_colour", "engine": "propainter", "size": [1920, 1080], "device": device, "psnr": 30.0,
            "ssim": 0.9, "error": 4.0, "edge_error": 5.0, "flicker": 1.0, "cut_leak_percent": None,
            "model": "ProPainter abc", "scale": 1.0, "window": 8, "areas": 1} | more


def baseline_of(cases, gpu="AMD Radeon RX 9070 XT") -> "R.Baseline":
    return R.Baseline(Path("b.json"), {"gpu": gpu}, {R.key(c): c for c in cases}, R.allowed())


@pytest.mark.parametrize("here,there,device,why", [
    ("AMD Radeon RX 9070 XT", "AMD Radeon RX 9070 XT", "cuda", ""),
    ("NVIDIA GeForce RTX 4090", "AMD Radeon RX 9070 XT", "cuda",
     "made on “AMD Radeon RX 9070 XT”, this run on “NVIDIA GeForce RTX 4090”"),
    ("AMD Radeon RX 9070 XT", None, "cuda", "the graphics card is not named in the baseline, only “cuda”"),
    (None, "AMD Radeon RX 9070 XT", "cuda", "the graphics card is not named for this run, only “cuda”"),
    ("NVIDIA GeForce RTX 4090", "AMD Radeon RX 9070 XT", "cpu", ""),
    (None, None, "cpu", "")])
def test_g11_the_same_word_for_the_device_is_not_the_same_hardware(here, there, device, why):
    """Both cards call themselves "cuda". On the processor the card does not matter."""
    now = R.environment(measured(device), {"gpu": here})
    then = R.environment(measured(device), {"gpu": there})
    assert R.comparable(now, then) == why
    assert R.comparable(R.environment(measured("cpu"), {"gpu": here}), R.environment(measured("cuda"), {"gpu": here})) \
        == "made on cuda, this run on cpu"


@pytest.mark.parametrize("cross", [False, True], ids=["as it is", "cross-hardware asked for"])
def test_g11_a_baseline_from_another_card_is_not_judged_against(cross):
    """The numbers are worse, and it is not called a regression: nothing says the card is not the reason. It is not
    called passed either."""
    base = baseline_of([measured(psnr=36.0)])
    history = R.History(asked=True, cross_hardware=cross)
    lines = history.take("flat_colour/propainter/1080p", measured(), {"gpu": "NVIDIA GeForce RTX 4090"}, base)
    history.close(["flat_colour/propainter/1080p"], ["flat_colour/propainter/1080p"], base)
    assert lines == ["OTHER HARDWARE, NOT JUDGED flat_colour/propainter/1080p: psnr: 30.0 now, 36.0 before "
                     "(allowed: 0.1)"]
    assert history.judged == [] == history.worse and len(history.elsewhere) == 1
    assert history.differences == {"flat_colour/propainter/1080p": ["psnr: 30.0 now, 36.0 before (allowed: 0.1)"]}
    # Asked for or not: with not one case judged there was no comparison, and the run does not end with 0. (The
    # first form of this test let --cross-hardware end with 0 here; the review of this phase found that.)
    assert history.state == "unavailable" and R.exit_code(False, history, False) == 4
    assert "UNAVAILABLE" in history.words() and "1 were measured against one from other hardware" in history.words()
    # The same numbers from the same card are a regression.
    same = R.History(asked=True)
    same.take("flat_colour/propainter/1080p", measured(), {"gpu": "AMD Radeon RX 9070 XT"}, base)
    same.close(["flat_colour/propainter/1080p"], ["flat_colour/propainter/1080p"], base)
    assert same.state == "regression" and R.exit_code(False, same, False) == 1


def test_g11_some_cases_on_the_card_and_some_on_the_processor():
    """As in the baseline that is kept: the basic fill runs on the processor and is judged on any computer."""
    base = baseline_of([measured(), measured("cpu", engine="opencv")])
    history = R.History(asked=True)
    for case in (measured(), measured("cpu", engine="opencv")):
        history.take(R.key(case), case, {"gpu": "NVIDIA GeForce RTX 4090"}, base)
    history.close(list(base.cases), list(base.cases), base)
    assert history.judged == ["flat_colour/opencv/1080p"] and list(history.elsewhere) == [
        "flat_colour/propainter/1080p"]
    assert history.state == "incomplete" and R.exit_code(False, history, False) == 3
    history.cross_hardware = True
    assert history.state == "partial" and R.exit_code(False, history, False) == 0
    history.cross_hardware, history.allow_partial = False, True
    assert history.state == "partial"


def test_settings_that_changed_are_told_and_the_case_is_still_judged():
    base = baseline_of([measured(psnr=30.0)])
    history = R.History(asked=True)
    now = measured(scale=0.5, model="ProPainter def", psnr=29.0)
    history.take(R.key(now), now, {"gpu": "AMD Radeon RX 9070 XT"}, base)
    history.close([R.key(now)], [R.key(now)], base)
    assert history.notes == {R.key(now): ["model: ProPainter abc before, ProPainter def now",
                                          "scale: 1.0 before, 0.5 now"]}
    assert history.state == "regression" and len(history.worse) == 1


# -- G18: every way a run can end
def history(**more) -> "R.History":
    made = R.History(asked=True, planned=["a", "b"], judged=["a", "b"])
    for k, v in more.items():
        setattr(made, k, v)
    return made


@pytest.mark.parametrize("exact,told,broken,code,state", [
    (False, R.History() if NEW else None, False, 0, "not requested"),
    (True, R.History() if NEW else None, False, 1, "not requested"),
    (False, R.History() if NEW else None, True, 2, "not requested"),
    (False, history() if NEW else None, False, 0, "passed"),
    (False, history(worse=["a: psnr"]) if NEW else None, False, 1, "regression"),
    (False, history(worse=["a: psnr"]) if NEW else None, True, 1, "regression"),
    (True, history() if NEW else None, True, 1, "passed"),
    (False, history() if NEW else None, True, 2, "passed"),
    (False, history(judged=["a"], missing=["b"]) if NEW else None, False, 3, "incomplete"),
    (False, history(judged=["a"], unmeasured=["b"]) if NEW else None, False, 3, "incomplete"),
    (False, history(judged=["a"], elsewhere={"b": "x"}) if NEW else None, False, 3, "incomplete"),
    (False, history(judged=["a"], missing=["b"], allow_partial=True) if NEW else None, False, 0, "partial"),
    (False, history(judged=["a"], elsewhere={"b": "x"}, cross_hardware=True) if NEW else None, False, 0, "partial"),
    (False, history(judged=[], missing=["a", "b"]) if NEW else None, False, 4, "unavailable"),
    (False, history(judged=[], missing=["a", "b"], allow_partial=True) if NEW else None, False, 4, "unavailable"),
    (False, history(judged=[], elsewhere={"a": "x", "b": "x"}) if NEW else None, False, 4, "unavailable"),
    (False, history(judged=[], elsewhere={"a": "x"}, cross_hardware=True) if NEW else None, False, 4, "unavailable"),
    (False, history(judged=[], missing=["a", "b"]) if NEW else None, True, 2, "unavailable"),
    (True, history(judged=[], missing=["a", "b"]) if NEW else None, False, 1, "unavailable"),
])
def test_g18_how_a_run_ends(exact, told, broken, code, state):
    assert told.state == state and R.exit_code(exact, told, broken) == code
    assert ("passed" in told.words()) == (state == "passed"), "only a whole comparison is called passed"
    assert (R.OK, R.WORSE, R.NOT_RUN, R.INCOMPLETE, R.UNAVAILABLE) == (0, 1, 2, 3, 4)


# -- found by the review of this phase: ways around the comparison that the first form of it left open
def test_g19_going_on_with_a_run_does_not_pass_over_the_exact_checks(trusted, tmp_path):
    """--resume keeps what was measured. A kept case that breaks an exact check breaks the run, as a new one would."""
    from cleanframe import __version__

    cases = [dict(c) for c in R.read_baseline(trusted).cases.values()]
    cases[0]["timing_ms"] = 41.7  # A frame that is not at its time: never a matter of a threshold.
    (tmp_path / "run").mkdir()
    R.save(tmp_path / "run" / "results.json", cases[:1], {"unfinished": True, "cleanframe": __version__})
    done = tool(tmp_path / "run", "--resume", "--write-baseline", tmp_path / "new.json")
    assert "1 cases were already measured and are kept" in done.stdout
    assert f"EXACT CHECK FAILED {KEYS[0]} (kept from before): timing" in done.stdout
    assert done.returncode == 1 and not (tmp_path / "new.json").exists(), done.stdout[-1500:]
    assert outcome(tmp_path / "run")["exact_checks_failed"]


def other_frames(case):
    case["frames"] = {"source": 6, "export": 6, "compared": 6}


def not_planned(case):
    case["scenario"] = "moving_camera"


@pytest.mark.parametrize("change,version", [(other_frames, None), (not_planned, None), (None, "0.0.1"), (None, "")],
                         ids=["other frames", "not planned", "another version", "no version"])
def test_g19_going_on_keeps_only_what_this_run_would_measure(trusted, tmp_path, change, version):
    from cleanframe import __version__

    cases = [dict(c) for c in R.read_baseline(trusted).cases.values()]
    if change:
        change(cases[0])
    about = {"unfinished": True}
    if version != "":
        about["cleanframe"] = __version__ if version is None else version
    (tmp_path / "run").mkdir()
    R.save(tmp_path / "run" / "results.json", cases[:1], about)
    done = tool(tmp_path / "run", "--resume", "--baseline", trusted)
    assert "0 cases were already measured and are kept; 1 others were not" in done.stdout, done.stdout[-1500:]
    assert done.returncode == 0 and "STEP 0/2" in done.stdout, "both planned cases were measured"
    body = json.loads((tmp_path / "run" / "results.json").read_text("utf-8"))
    assert [R.key(c) for c in body["cases"]] == KEYS and all(c["frames"]["source"] == 8 for c in body["cases"])


def test_g19_going_on_with_a_good_run_keeps_it(trusted, tmp_path):
    from cleanframe import __version__

    cases = list(R.read_baseline(trusted).cases.values())
    (tmp_path / "run").mkdir()
    R.save(tmp_path / "run" / "results.json", cases[:1], {"unfinished": True, "cleanframe": __version__})
    done = tool(tmp_path / "run", "--resume", "--baseline", trusted)
    assert "1 cases were already measured and are kept" in done.stdout and "STEP 0/1" in done.stdout
    assert done.returncode == 0 and "historical comparison: passed, all 2 cases" in done.stdout, done.stdout[-1500:]


def failed_exact(body):
    body["about"]["exact_checks_failed"] = ["flat_colour/opencv/180p: timing"]


def ended_badly(body):
    body["about"]["outcome"] = {"exit_code": 1}


def loose(body):
    body["about"]["allowed"]["psnr"] = [50.0, True]


def endless(body):
    body["about"]["allowed"]["error"] = [float("inf"), False]


def not_a_number(body):
    body["cases"][0]["psnr"] = float("nan")


STILL_UNUSABLE = {
    "exact checks failed in it": (failed_exact, "did not end well"),
    "it ended with another code": (ended_badly, "did not end well"),
    "a limit that lets anything pass": (loose, "or larger ones than follow from the spread it measured"),
    "a limit without end": (endless, "or larger ones than follow from the spread it measured"),
    "a number that is none": (not_a_number, "has no number for psnr"),
}


@pytest.mark.parametrize("kind", list(STILL_UNUSABLE))
def test_g20_a_baseline_that_would_let_anything_pass(trusted, tmp_path, kind):
    change, words = STILL_UNUSABLE[kind]
    bad = changed(trusted, tmp_path / "bad.json", change)
    with pytest.raises(R.BaselineError) as caught:
        R.read_baseline(bad)
    assert words in str(caught.value), str(caught.value)
    done = tool(tmp_path / "run", "--baseline", bad)
    assert done.returncode == 4 and not (tmp_path / "run" / "sheets").exists(), "refused before anything is measured"


def test_g20_the_limits_a_baseline_may_have_are_the_ones_its_spread_gives(trusted):
    base = R.read_baseline(trusted)
    spread = json.loads(trusted.read_text("utf-8"))["about"].get("largest_spread_between_runs") or {}
    assert base.allowed == R.allowed({k: v for k, v in spread.items() if k in R.FLOOR})


def test_g21_the_same_scene_over_other_frames_is_another_measurement():
    """Eight frames of a scene and forty of it give other numbers. That is not a regression, and not a pass."""
    short = {**measured("cpu"), "frames": {"source": 8, "export": 8, "compared": 8}}
    long = {**measured("cpu", psnr=36.0), "frames": {"source": 40, "export": 40, "compared": 40}}
    assert R.comparable(R.environment(short, {}), R.environment(long, {})) == \
        "measured over 40 frames, this run over 8"
    base = baseline_of([long])
    history = R.History(asked=True)
    lines = history.take(R.key(short), short, {}, base)
    history.close([R.key(short)], [R.key(short)], base)
    assert history.judged == [] == history.worse and history.state == "unavailable", lines
    assert R.exit_code(False, history, False) == 4
