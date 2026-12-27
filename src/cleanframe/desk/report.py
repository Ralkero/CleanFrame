"""The report of one job: what was asked for, what really happened, and which checks say so.

It is put together from what the job recorded (``pipeline/diagnostics.py``) and what the queue knows about it. Every
check has one of six states, and the difference between them is kept: *passed* only if the check ran and found nothing,
*not performed* if it is known not to have run, *inconclusive* if nobody wrote down what would be needed to say.
Nothing is sent anywhere; the report exists in the window, on the clipboard or in a file the user saves.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from .. import __version__
from ..backends.registry import BACKENDS, PRESETS
from ..pipeline.diagnostics import MOST, read_whole
from ..pipeline.integrity import (
    CHECKS,
    FAILED,
    INCONCLUSIVE,
    KEPT_OUT,
    NOT_APPLICABLE,
    NOT_PERFORMED,
    PASSED,
    TITLES,
    WARNINGS,
    WORST_FIRST,
    current,
    findings,
    words,
)

FORMAT = 1
LABEL = {PASSED: "Passed", FAILED: "Failed", NOT_APPLICABLE: "Not applicable", NOT_PERFORMED: "Not performed",
         INCONCLUSIVE: "Inconclusive", WARNINGS: "Completed with warnings"}
KIND = {"preview": "Preview", "frame": "Frame check", "again": "Render again", "rest": "Clean the whole video",
        "export": "Export"}
NOT_RECORDED = "not recorded"


def _engine(backend_id: str) -> str:
    return BACKENDS[backend_id].name if backend_id in BACKENDS else backend_id or NOT_RECORDED


def _preset(backend_id: str) -> str:
    """The quality setting as the window names it, with the engine it stands for."""
    label = next((p.label for p in PRESETS if p.backend == backend_id), None)
    return f"{label} ({_engine(backend_id)})" if label else _engine(backend_id)


def _span(seconds: float) -> str:
    seconds = round(seconds)
    if seconds < 60:
        return f"{seconds} s"
    if seconds < 3600:
        return f"{seconds // 60} min {seconds % 60} s"
    return f"{seconds // 3600} h {seconds % 3600 // 60} min"


def _percent(scale: float) -> str:
    return f"{scale * 100:.0f} %"


def _several(n: int, one: str, many: str = "") -> str:
    return f"{n:,} {one if n == 1 else many or one + 's'}"


def make(task) -> dict:
    """The whole report of a job of the queue, as plain data."""
    # An export whose file is finished and could not be named has its record with the file that was kept.
    recorded = task.reply.get("diagnostics") or getattr(task, "finished", {}).get("diagnostics") or {}
    usable = bool(recorded) and "error" not in recorded
    d = recorded if usable else {}
    if task.kind == "export" and not d.get("export") and (kept := _export_itself(task)):
        # The full report of the job was not kept (CleanFrame ended right after the video was saved, or the
        # report could not be put together), but the export's own record of its checks was. That is what the row
        # in the queue reads, so it is what this reads too.
        d = {**d, "export": kept}
    checks = _checks(task, d)
    states = {c["state"] for c in checks}
    if task.state == "failed":
        state = FAILED
    elif task.state != "done":
        state = NOT_PERFORMED
    else:
        state = next((s for s in WORST_FIRST if s in states), INCONCLUSIVE)
        # Never better than the export's own record says, whatever the list of checks holds.
        record = _integrity(task, d.get("export"))
        said = current(record, done=True).get("state") if record else None
        if said in WORST_FIRST and WORST_FIRST.index(said) < WORST_FIRST.index(state):
            state = said
    report = {
        "format": FORMAT, "written_by": f"CleanFrame {__version__}", "written_at": int(time.time()),
        "state": state,
        "job": {"id": task.id, "kind": task.kind, "title": task.title, "state": task.state, "video": task.video,
                "areas": list(task.names), "engines_asked": list(task.engines),
                "ranges": [list(r) for r in task.ranges], "render_again": task.force, "target": task.target,
                "with_areas_removed": task.clean, "replace_agreed": task.replace, "recovery_mode": task.recover,
                "export_settings": dict(task.settings), "added": int(task.created), "ended": int(task.updated),
                "seconds_worked": round(task.worked(), 1), "error": task.error, "hint": task.hint,
                "failure_details": task.details, "outdated": task.outdated},
        "recorded": usable,
        "why_not_recorded": "" if usable else recorded.get("error") or (
            "Only the export's own record of its checks was kept, not the rest of the job's report."
            if d.get("export") else
            "The job did not finish, so only what is known about its end is here." if task.state != "done" else
            "This job was done by a version of CleanFrame that kept no report."),
        "source": d.get("source", {}), "hardware": d.get("hardware", {}),
        "reconstruction": d.get("reconstruction"), "export": d.get("export"),
        # Lists that can be as long as the video are cut off above. Where the whole of them is, if it was kept.
        "complete_records": d.get("complete") or {},
        "checks": checks}
    report["warnings"] = [f"{c['title']}: {c['detail']}" for c in checks if c["state"] in (WARNINGS, INCONCLUSIVE)]
    report["warnings"] += list(report["source"].get("warnings", ())) + ([task.outdated] if task.outdated else [])
    report["errors"] = [f"{c['title']}: {c['detail']}" for c in checks if c["state"] == FAILED]
    return report


# -- the checks
def _checks(task, d: dict) -> list[dict]:
    out: list[dict] = []

    def add(key: str, title: str, state: str, detail: str = "") -> None:
        out.append({"key": key, "title": title, "state": state, "detail": detail})

    done = task.state == "done"
    if done:
        add("job", "The job", PASSED, "It ran to its end.")
    elif task.state == "failed":
        add("job", "The job", FAILED, f"{task.error} {task.hint}".strip())
    else:
        add("job", "The job", NOT_PERFORMED, {"waiting": "It has not started yet.", "stopped": "It was stopped.",
                                              "interrupted": "It was interrupted."}.get(task.state, "It is running."))
    rec, export = d.get("reconstruction"), d.get("export")
    if rec:
        _reconstruction_checks(rec, add)
    elif task.kind == "export" and not task.clean:
        add("reconstruction", "Removing areas", NOT_APPLICABLE, "This export was asked for without it.")
    elif done and d:
        add("reconstruction", "Removing areas", NOT_APPLICABLE, "No area is in these frames.")
    else:
        add("reconstruction", "Removing areas", NOT_PERFORMED if not done else INCONCLUSIVE,
            "The job ended before it had anything to record." if not done else "Nothing about it was recorded.")
    if task.kind == "export":
        _export_checks(task, export, add)
    return out


def _reconstruction_checks(rec: dict, add) -> None:
    areas, counted = rec["areas"], rec["counted"]
    if rec["quick"]:
        made = (f"Single frames, made from little context at {_percent(counted.get('scale', 1.0))} of their size. They "
                "are for looking only and are never exported.")
        stood = rec["stand_ins"]
        if stood["count"]:
            # Told for a quick look as for anything else, whether the picture was made now or is one from before.
            some = "; ".join(f"{s['area']}: frame {s['requested'] + 1} was given frame {s['actual'] + 1}"
                             + ("" if s.get("made") == "now" else " (in a result made earlier)")
                             for s in stood["listed"][:6])
            more = stood["count"] - min(6, len(stood["listed"]))
            add("reconstruction", "Frame check", WARNINGS,
                f"{made} {_several(stood['count'], 'frame')} around it could not be read, and a neighbouring frame "
                f"stood in for each: {some}" + (f" and {more:,} more" if more > 0 else "") + ".")
        else:
            add("reconstruction", "Frame check", PASSED, made)
        return
    runs = sum(a["runs"] for a in areas)
    unrecorded = sum(a["runs_without_record"] for a in areas)
    older = (f"{_several(unrecorded, 'result')} of {runs:,} in use {'was' if unrecorded == 1 else 'were'} made by an "
             "earlier version of CleanFrame, which did not write this down.")
    # Frames that the engines needed.
    stood = sum(a["frames_stood_in"] for a in areas)
    if stood:
        where = "; ".join(f"{a['name']}: {words(a['stood_in_frames'])}" for a in areas if a["frames_stood_in"])
        add("input", "Frames of the video for the engines", WARNINGS,
            f"{_several(stood, 'frame')} could not be read, and a neighbouring frame of the same scene stood in for "
            f"each ({where})." + (f" {older}" if unrecorded else ""))
    elif unrecorded:
        add("input", "Frames of the video for the engines", INCONCLUSIVE, older)
    elif not runs:
        add("input", "Frames of the video for the engines", INCONCLUSIVE, "There are no finished results to ask.")
    else:
        add("input", "Frames of the video for the engines", PASSED,
            "Every frame the engines were given is that frame of the video.")
    # The engine.
    other = [a["name"] for a in areas if set(a["engines_recorded"]) - {a["engine_asked"]}
             or a["engine_of_results"] not in ("", a["engine_asked"])]
    asked = ", ".join(dict.fromkeys(_engine(a["engine_asked"]) for a in areas))
    if other:
        add("engine", "Engine", FAILED, f"Results of another engine than the one asked for are in use: "
                                         f"{', '.join(other)}.")
    elif not runs:
        add("engine", "Engine", INCONCLUSIVE, f"Asked for: {asked}. There are no finished results to ask.")
    else:
        add("engine", "Engine", PASSED, f"{asked}, as asked. CleanFrame never puts another engine in its place.")
    models = sorted({m for a in areas for m in a["models_recorded"]})
    need_model = [a for a in areas if BACKENDS.get(a["engine_asked"]) and BACKENDS[a["engine_asked"]].model_id]
    if not need_model:
        add("model", "Model", NOT_APPLICABLE, "These engines work without a model.")
    elif unrecorded or not models:
        add("model", "Model", INCONCLUSIVE, (f"Recorded: {', '.join(models)}. " if models else "") + (
            older if unrecorded else "There are no finished results to ask."))
    else:
        add("model", "Model", PASSED if len(models) <= len({a["engine_asked"] for a in need_model}) else WARNINGS,
            ", ".join(models) + ("" if len(models) <= len({a["engine_asked"] for a in need_model}) else
                                 ". Results made with different versions of a model are in use together."))
    # Where it ran.
    devices = sorted({x for a in areas for x in a["devices"]})
    wanted = areas[0]["device_asked"] if areas else "auto"
    names = {"cuda": "the graphics card", "cpu": "the processor", "auto": "chosen automatically"}
    said = " and ".join(names.get(x, x) for x in devices)
    if not devices:
        add("device", "Graphics card or processor", INCONCLUSIVE, "No finished result says where it was made.")
    elif wanted == "cuda" and "cpu" in devices:
        add("device", "Graphics card or processor", WARNINGS,
            f"The graphics card was asked for, and results in use were made on {said}.")
    else:
        add("device", "Graphics card or processor", PASSED,
            f"Made on {said}" + (" (the choice was left to CleanFrame)." if wanted == "auto" else ", as asked."))
    # Size and memory.
    small = [a for a in areas if a["lowest_scale"] is not None and a["lowest_scale"] < 0.999]
    if small:
        add("scale", "Size the engines worked at", WARNINGS, "; ".join(
            f"{a['name']} at {_percent(a['lowest_scale'])} of its size ({a['inference_size'][0]} × "
            f"{a['inference_size'][1]} instead of {a['crop'][0]} × {a['crop'][1]}), which CleanFrame chose to fit the "
            "memory" for a in small) + ".")
    elif not runs:
        add("scale", "Size the engines worked at", INCONCLUSIVE, "There are no finished results to ask.")
    else:
        add("scale", "Size the engines worked at", PASSED, "Full size for every area.")
    events = rec["events"]
    retries = sum(a["retries"] for a in areas)
    # What was lowered since the area was first rendered, in this job or in one long ago.
    shorter = [(a["name"], a["planned_first"]["window"], a["planned"]["window"]) for a in areas
               if a["temporal"] and a["planned_first"] and a["planned_first"]["window"] > a["planned"]["window"]]
    smaller = [(a["name"], a["planned_first"]["scale"], a["planned"]["scale"]) for a in areas
               if a["planned_first"] and a["planned_first"]["scale"] > a["planned"]["scale"]]
    if events or retries or shorter or smaller:
        times = max(retries, counted.get("failed_calls", 0))
        parts = [f"an engine ran out of memory {_several(times, 'time')}"] if times else []
        parts += [f"{name}: runs shortened from {was} to {now} frames to fit the memory" for name, was, now in shorter]
        parts += [f"{name}: size lowered from {_percent(was)} to {_percent(now)} to fit the memory"
                  for name, was, now in smaller]
        cut = sum(1 for e in events if e.get("then") == "run cut in two")
        if cut:
            parts.append(f"{_several(cut, 'run')} {'was' if cut == 1 else 'were'} made in two halves and joined")
        add("memory", "Memory", WARNINGS, "; ".join(parts).capitalize() + "." + (f" {older}" if unrecorded else ""))
    elif unrecorded:
        add("memory", "Memory", INCONCLUSIVE, older)
    else:
        add("memory", "Memory", PASSED if runs else INCONCLUSIVE,
            "No engine ran out of memory." if runs else "There are no finished results to ask.")
    # Scenes.
    scenes = rec["scenes"]
    cuts = scenes["cuts"]
    if not scenes["needed"]:
        add("scenes", "Scene cuts", NOT_APPLICABLE, "Only engines that look at several frames need them.")
    elif scenes["frames_not_examined"]:
        add("scenes", "Scene cuts", INCONCLUSIVE,
            f"{_several(scenes['frames_not_examined'], 'frame')} around this part were not examined.")
    else:
        add("scenes", "Scene cuts", PASSED,
            f"{_several(cuts['count'], 'cut')} found" + (
                f", before frame {', '.join(str(c + 1) for c in cuts['listed'][:12])}"
                + (" and more" if cuts["count"] > 12 else "") if cuts["count"] else "")
            + ". No run of frames reaches across one.")
    # All of it there.
    want, ready = sum(a["frames_wanted"] for a in areas), sum(a["frames_ready"] for a in areas)
    made = f"{counted.get('frames_rendered', 0):,} made now, {counted.get('frames_reused', 0):,} used again"
    if ready == want:
        add("complete", "Every frame is repaired", PASSED, f"{want:,} frames, counted per area: {made}.")
    else:
        add("complete", "Every frame is repaired", WARNINGS, f"{ready:,} of {want:,} frames are finished: {made}.")
    repaired = counted.get("repaired_files", 0)
    if repaired:
        add("stored", "Finished results on disk", WARNINGS,
            f"{_several(repaired, 'damaged result file')} {'was' if repaired == 1 else 'were'} set aside and made "
            "again.")
    elif counted.get("runs_reused"):
        add("stored", "Finished results on disk", PASSED,
            f"{_several(counted['runs_reused'], 'result')} used again; each was compared with its checksum first.")
    else:
        add("stored", "Finished results on disk", NOT_APPLICABLE, "Nothing was used again.")


def _export_itself(task) -> dict | None:
    """What the export said of itself when it ended, where the job has that apart from its report: in its answer,
    or with a finished video that waits for a name."""
    result = task.reply if task.state == "done" else (getattr(task, "finished", {}).get("result") or {})
    if not isinstance(result.get("integrity"), dict):
        return None
    return {k: result[k] for k in ("encoder", "frames", "size", "integrity", "checked", "notes", "sound")
            if k in result} | {"file": Path(result.get("path") or task.target or "").name}


def _integrity(task, export: dict | None) -> dict:
    """The record of how the export went, from wherever this job has it: with its report, in its answer, with a
    finished video that has no name yet, or, for a failed export, what its checks had found so far."""
    return ((export or {}).get("integrity") or (_export_itself(task) or {}).get("integrity")
            or (task.details if "checks" in task.details else {}) or {})


def _export_checks(task, export: dict | None, add) -> None:
    """Nothing is decided here. The record says what each check found, and ``integrity.findings`` is the one place
    that puts it into words; this only passes them on."""
    done = task.state == "done"
    record = _integrity(task, export)
    if not record:
        for key in CHECKS:
            add(key, TITLES[key], INCONCLUSIVE if done else NOT_PERFORMED,
                "No record of its checks was kept: the export was made by a version that did not record its checks, "
                "or CleanFrame ended before the record was saved." if done else
                "The export ended before the file was checked.")
        return
    failure = (task.hint or task.error) if task.state == "failed" and not task.details.get("publication") else ""
    for found in findings(record, done=done, failure=failure):
        add(found["key"], found["title"], found["state"], found["detail"])


# -- words
def brief(report: dict) -> list[str]:
    """What a person wants to know first, in a few lines."""
    job, lines = report["job"], []
    took = f" It took {_span(job['seconds_worked'])}." if job["seconds_worked"] >= 1 else \
        " It took under a second." if job["seconds_worked"] > 0 else ""
    lines.append({"done": "Finished.", "failed": "Failed.", "stopped": "Stopped before it was finished.",
                  "interrupted": "Interrupted before it was finished.", "waiting": "Not started yet."}.get(
        job["state"], "Running.") + took)
    if job["error"]:
        lines.append(f"{job['error']} {job['hint']}".strip())
    rec, export = report["reconstruction"], report["export"]
    if rec and rec["areas"] and not rec["quick"]:
        counted = rec["counted"]
        engines = ", ".join(dict.fromkeys(_engine(a["engine_asked"]) for a in rec["areas"]))
        where = {"cuda": "the graphics card", "cpu": "the processor"}
        devices = " and ".join(where.get(x, x) for x in sorted({x for a in rec["areas"] for x in a["devices"]}))
        lines.append(f"{_several(len(rec['areas']), 'area')} with {engines}" + (f" on {devices}" if devices else "")
                     + f": {counted.get('frames_rendered', 0):,} frames made now, "
                       f"{counted.get('frames_reused', 0):,} used again.")
    if export:
        integrity = export.get("integrity") or {}
        lines.append(f"“{export.get('file', '')}”: {export.get('frames', 0):,} frames"
                     + (f" of {integrity['expected']:,}" if "expected" in integrity else "")
                     + (f", checked: {', '.join(export['checked'])}." if export.get("checked") else "."))
    counts = {s: sum(1 for c in report["checks"] if c["state"] == s) for s in LABEL}
    lines.append("Checks: " + ", ".join(f"{n} {LABEL[s].lower()}" for s, n in counts.items() if n) + ".")
    if not report["recorded"]:
        lines.append(report["why_not_recorded"])
    return lines


def problems(report: dict) -> list[dict]:
    """The checks that are not simply fine, worst first."""
    order = {FAILED: 0, WARNINGS: 1, INCONCLUSIVE: 2, NOT_PERFORMED: 3}
    return sorted((c for c in report["checks"] if c["state"] in order), key=lambda c: order[c["state"]])


def _spans(stretches: list) -> str:
    return words([list(s) for s in stretches], 12) if stretches else "none"


def _whole_lines(report: dict, everything: bool) -> list[str]:
    """What became of the lists that are cut off above: where the whole of them is, or the whole of them."""
    cut = cut_lists(report)
    if not cut:
        return []
    out = ["", "LISTS THAT ARE CUT OFF ABOVE", f"  {'; '.join(cut)}."]
    found = whole(report)
    if not found.get("available"):
        return [*out, f"  The whole lists are not to be had. {found.get('why_not', '')}".rstrip()]
    if not everything:
        return [*out, "  The whole lists were kept. A report saved as a file has them, as text or as JSON."]
    out.append("  In full:")
    for s in found.get("stand_ins", ()):
        out.append(f"  Stand-in: {s['area']}, frame {s['requested'] + 1} was given frame {s['actual'] + 1} "
                   f"({s['distance']} away; made {s.get('made', NOT_RECORDED)}): {s['reason']}")
    for a in (found.get("areas") or {}).values():
        if a.get("stood_in_frames"):
            out.append(f"  {a['name']}, frames another frame stood in for: "
                       f"{words(a['stood_in_frames'], len(a['stood_in_frames']))}")
        if a.get("stood_in"):
            out.append(f"  {a['name']}, each frame and the one it was given: "
                       + ", ".join(f"{i + 1} ← {k + 1}" for i, k in a["stood_in"]))
        for why, frames in (a.get("refused") or {}).items():
            out.append(f"  {a['name']}, results not used because {KEPT_OUT.get(why, why)}: "
                       f"{words(frames, len(frames))}")
    if found.get("scene_cuts"):
        out.append("  Scene cuts before frame: " + ", ".join(str(c + 1) for c in found["scene_cuts"]))
    return out


def text(report: dict, everything: bool = False) -> str:
    """The whole report for reading, copying and keeping. ``everything``: with the lists that are too long for the
    window in full, as a saved file has them."""
    job, src, rec, export = report["job"], report["source"], report["reconstruction"], report["export"]
    stamp = lambda t: time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t)) if t else NOT_RECORDED  # noqa: E731
    out = [f"CleanFrame report: {KIND.get(job['kind'], job['kind'])}: {job['title']}",
           f"Result: {LABEL[report['state']]}", ""]
    out += brief(report) + [""]
    out.append("CHECKS")
    for c in report["checks"]:
        out.append(f"  {c['title']}: {LABEL[c['state']]}" + (f". {c['detail']}" if c["detail"] else ""))
    out += ["", "WHAT WAS ASKED FOR", f"  Video: {job['video'] or src.get('name', NOT_RECORDED)}",
            f"  Frames: {_spans(job['ranges'])}" if job["ranges"] else "  Frames: the whole video",
            f"  Areas: {', '.join(job['areas']) or 'none'}",
            f"  Quality setting: {', '.join(_preset(e) for e in job['engines_asked']) or 'none'}"]
    if job["render_again"]:
        out.append("  Finished results were to be made again.")
    if job["kind"] == "export":
        s = job["export_settings"]
        out += [f"  File: {job['target']}",
                f"  Codec: {s.get('encoder') or 'as in the video'}, quality: {s.get('quality', NOT_RECORDED)}",
                f"  Replace a file with that name: {'yes' if job['replace_agreed'] else 'no'}",
                f"  Leave out frames that cannot be read: {'yes' if job['recovery_mode'] else 'no'}"]
    out += ["", "THE VIDEO"]
    if src:
        t = src.get("frame_seconds") or {}
        out += [f"  {src['width']} × {src['height']}" + (f", turned by {src['rotation']}°" if src["rotation"] else "")
                + f", {src['codec']}, {src['bit_depth']}-bit {src['pix_fmt']}, {src['container']}",
                f"  {src['frames']:,} frames in {src['seconds']} s, {src['frame_rate']} frames per second",
                "  Time between frames: " + (f"{t['usual']} s" + (
                    "" if src["steady"] else f" usually, from {t['shortest']} s to {t['longest']} s (not steady)")
                    if t else NOT_RECORDED) + f", counted in units of {src['time_base']} s",
                f"  Sound tracks: {src['sound_tracks']}, subtitle tracks: {src['subtitle_tracks']}, chapters: "
                f"{src['chapters']}"]
    else:
        out.append(f"  {NOT_RECORDED.capitalize()}.")
    if rec:
        out += ["", "REMOVING AREAS"]
        for a in rec["areas"]:
            out.append(f"  {a['name']}: {a['crop'][0]} × {a['crop'][1]} pixels, engine asked for: "
                       f"{_engine(a['engine_asked'])}")
            if rec["quick"]:
                continue
            p = a["planned"]
            out += [f"    Engine of the results: {', '.join(map(_engine, a['engines_recorded'])) or NOT_RECORDED}"
                    + (f"; model: {', '.join(a['models_recorded'])}" if a["models_recorded"] else ""),
                    f"    Made on: {', '.join(a['devices']) or NOT_RECORDED} (asked for: {a['device_asked']})",
                    "    Size: " + (", ".join(_percent(s) for s in a["scales"]) or NOT_RECORDED)
                    + (f" (planned: {_percent(p['scale'])})" if p else "")
                    + (f", so {a['inference_size'][0]} × {a['inference_size'][1]} at the least"
                       if a["inference_size"] else ""),
                    ("    Frames in one run: " + (", ".join(map(str, a["windows_recorded"])) or NOT_RECORDED)
                     + (f" (now: {p['window']}, sharing {p['overlap']} with the next; asked for: "
                        f"{a['window_asked'] or 'automatic'})" if p else "")) if a["temporal"] else
                    "    Each frame is repaired by itself.",
                    "    Results were written: " + (" to ".join(dict.fromkeys(map(stamp, a["made"]))) or NOT_RECORDED),
                    f"    Results in use: {a['runs']:,}, of them made now: {a['runs_made_now']:,}, used again: "
                    f"{a['runs_used_again']:,}, without a record of how they were made: {a['runs_without_record']:,}",
                    f"    Frames: {a['frames_ready']:,} of {a['frames_wanted']:,} finished; times out of memory: "
                    f"{a['retries']}; frames another frame stood in for: "
                    f"{_spans(a['stood_in_frames']) if a['frames_stood_in'] else 'none'}"]
            if a.get("refused"):  # Since 0.4.0-preview.4: by the rule that kept them out.
                out += [f"    Results not used ({r['count']:,} frame{'s' * (r['count'] != 1)}: "
                        f"{_spans(r['frames'])}), because {KEPT_OUT.get(why, why)}. They are kept."
                        for why, r in a["refused"].items()]
            elif a["frames_refused"]:
                out.append(f"    Not used, because another frame stood in and that is switched off: "
                           f"{_spans(a['frames_refused'])}")
        c = rec["counted"]
        out += [f"  Runs of frames given to engines: {c.get('calls', 0):,} ({c.get('frames_inferred', 0):,} frames, "
                f"context included); out of memory: {c.get('failed_calls', 0)}",
                f"  Another frame may stand in for an unreadable one: "
                f"{'no' if rec['strict_input'] else f'yes, up to {rec['stand_in_limit']} frames away'}"]
        for e in rec["events"]:
            out.append("  Memory: " + (
                f"{e['area']}, frames {e['window'][0] + 1} to {e['window'][1]}: {e['frames']} frames at "
                f"{_percent(e['scale'])} did not fit; then: {e['then']}" if e["what"] == "memory" else
                f"{e['area']}: {'frames in one run' if e['what'] == 'window' else 'size'} lowered from "
                f"{e['was']} to {e['now']}"))
        if c.get("events_dropped"):
            out.append(f"  and {c['events_dropped']} more such events.")
        for s in rec["stand_ins"]["listed"]:
            out.append(f"  Stand-in: {s['area']}, frame {s['requested'] + 1} was given frame {s['actual'] + 1} "
                       f"({s['distance']} away; made {s.get('made', NOT_RECORDED)}): {s['reason']}")
        if rec["stand_ins"]["count"] > len(rec["stand_ins"]["listed"]):
            out.append(f"  and {rec['stand_ins']['count'] - len(rec['stand_ins']['listed'])} more stand-ins.")
        cuts = rec["scenes"]["cuts"]
        out.append("  Scene cuts before frame: " + (", ".join(str(x + 1) for x in cuts["listed"]) or "none")
                   + (f" and {cuts['count'] - len(cuts['listed'])} more" if cuts["count"] > len(cuts["listed"]) else "")
                   if rec["scenes"]["needed"] else "  Scene cuts: not looked for, no engine here needs them.")
        out.append("  Seconds: " + ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in rec["seconds"].items() if v))
    if export:
        i = export.get("integrity") or {}
        n = i.get("counts") or {}
        gone = i.get("missing") or []
        out += ["", "THE FILE", f"  {export.get('file', '')}: {export.get('size', 0) / 1e6:,.1f} MB, codec "
                                f"{export.get('encoder', NOT_RECORDED)}",
                f"  Frames: {export.get('frames', 0):,} written" + (
                    f", {i['expected']:,} expected, beginning with frame {i['first'] + 1} of the video"
                    if "expected" in i else ""),
                # Each number was counted at its own step. This is every place, not the first few.
                "  Counted: " + (", ".join(f"{what} {n[key]:,}" for key, what in (
                    ("asked_for", "asked for"), ("decoded", "decoded"), ("given_to_encoder", "given to the encoder"),
                    ("in_file", "in the file")) if key in n) or NOT_RECORDED),
                (f"  Missing: {words([list(s) for s in gone], len(gone)) if gone else 'none'}" if i
                 else f"  Missing: {NOT_RECORDED}"),
                f"  Damaged pieces of the video: {i.get('damaged_pieces', NOT_RECORDED)}; pictures without a time of "
                f"the video: {i.get('strangers', 0) + i.get('untimed', 0) if i else NOT_RECORDED}",
                f"  Sound: {export.get('sound') or 'none, or copied unchanged'}",
                f"  Seconds: blending {export.get('blend_seconds', 0)}, encoding {export.get('encode_seconds', 0)}"]
        out += [f"  Note: {n}" for n in export.get("notes", ())]
    out += _whole_lines(report, everything)
    if report["hardware"]:
        h = report["hardware"]
        out += ["", "THIS COMPUTER", f"  {h.get('gpu') or 'no graphics card for AI'}; {h.get('cpu', '')}; "
                                     f"{h.get('ram_gb', '?')} GB; {h.get('system', '')}; PyTorch {h.get('torch', '')}"]
    out += ["", f"Job {job['id']}, added {stamp(job['added'])}, ended {stamp(job['ended'])}. Report written by "
                f"{report['written_by']} on {stamp(report['written_at'])}. It stays on this computer."]
    return "\n".join(out)


def cut_lists(report: dict) -> list[str]:
    """The lists of this report that do not show everything they count."""
    rec, out = report.get("reconstruction") or {}, []
    if (rec.get("stand_ins") or {}).get("count", 0) > len((rec.get("stand_ins") or {}).get("listed", ())):
        out.append("stand-ins")
    cuts = (rec.get("scenes") or {}).get("cuts") or {}
    if cuts.get("count", 0) > len(cuts.get("listed", ())):
        out.append("scene cuts")
    for a in rec.get("areas") or ():
        if (a.get("stood_in") or {}).get("count", 0) > len((a.get("stood_in") or {}).get("listed", ())) or \
                a.get("stood_in_places", 0) > len(a.get("stood_in_frames", ())) or \
                a.get("refused_places", 0) > len(a.get("frames_refused", ())) or \
                any(r.get("places", 0) > len(r.get("frames", ())) for r in (a.get("refused") or {}).values()):
            out.append(f"{a['name']}: frames another frame stood in for, or whose results are not used")
        elif "stood_in_places" not in a and (len(a.get("stood_in_frames", ())) >= MOST
                                             or len(a.get("frames_refused", ())) >= MOST):
            out.append(f"{a['name']}: frames another frame stood in for, or whose results are not used (the version "
                       "that made this did not say how many places there are)")
    return out


def whole(report: dict) -> dict:
    """Every list that the report shows cut off, uncut: read from the file the job wrote beside the queue.
    ``available`` False and the reason if there is none, which is so for every job done before 0.4.0-preview.4."""
    cut = cut_lists(report)
    if not cut:
        return {"available": True, "nothing_was_cut_off": True}
    return {"cut_off_in_the_report": cut, **read_whole(report.get("complete_records") or {})}


def as_json(report: dict) -> str:
    """The report as data, with the uncut lists in it: this is the form that has everything."""
    return json.dumps({**report, "complete_records": {**(report.get("complete_records") or {}), **whole(report)}},
                      indent=2, ensure_ascii=False, default=str)
