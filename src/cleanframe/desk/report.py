"""The report of one job: what was asked for, what really happened, and which checks say so.

It is put together from what the job recorded (``pipeline/diagnostics.py``) and what the queue knows about it. Every
check has one of six states, and the difference between them is kept: *passed* only if the check ran and found nothing,
*not performed* if it is known not to have run, *inconclusive* if nobody wrote down what would be needed to say.
Nothing is sent anywhere; the report exists in the window, on the clipboard or in a file the user saves.
"""

from __future__ import annotations

import json
import time

from .. import __version__
from ..backends.registry import BACKENDS, PRESETS
from ..pipeline.integrity import (
    CHECKS,
    FAILED,
    INCONCLUSIVE,
    KEPT_OUT,
    NOT_APPLICABLE,
    NOT_PERFORMED,
    PASSED,
    RECOVER,
    WARNINGS,
    words,
)

FORMAT = 1
LABEL = {PASSED: "Passed", FAILED: "Failed", NOT_APPLICABLE: "Not applicable", NOT_PERFORMED: "Not performed",
         INCONCLUSIVE: "Inconclusive", WARNINGS: "Completed with warnings"}
WORST_FIRST = (FAILED, WARNINGS, INCONCLUSIVE, PASSED)
KIND = {"preview": "Preview", "frame": "Frame check", "again": "Render again", "rest": "Clean the whole video",
        "export": "Export"}
EXPORT_CHECKS = {"frames": "Every frame is in the file", "order": "Frames are in order",
                 "timing": "Frames are at their times", "size": "Picture size and orientation",
                 "pictures": "Pictures are the ones that were meant", "sound": "Sound", "subtitles": "Subtitles",
                 "chapters": "Chapters"}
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
    recorded = task.reply.get("diagnostics") or {}
    usable = bool(recorded) and "error" not in recorded
    d = recorded if usable else {}
    checks = _checks(task, d)
    states = {c["state"] for c in checks}
    if task.state == "failed":
        state = FAILED
    elif task.state != "done":
        state = NOT_PERFORMED
    else:
        state = next((s for s in WORST_FIRST if s in states), INCONCLUSIVE)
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
            "The job did not finish, so only what is known about its end is here." if task.state != "done" else
            "This job was done by a version of CleanFrame that kept no report."),
        "source": d.get("source", {}), "hardware": d.get("hardware", {}),
        "reconstruction": d.get("reconstruction"), "export": d.get("export"),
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
        add("reconstruction", "Frame check", PASSED,
            f"Single frames, made from little context at {_percent(counted.get('scale', 1.0))} of their size. They "
            "are for looking only and are never exported.")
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


def _export_checks(task, export: dict | None, add) -> None:
    done = task.state == "done"
    # A failed export sends what its checks had found so far.
    integrity = (export or {}).get("integrity") or (task.details if "checks" in task.details else {})
    if not integrity:
        for key, title in EXPORT_CHECKS.items():
            add(key, title, INCONCLUSIVE if done else NOT_PERFORMED,
                "This export was made by a version that did not record its checks." if done else
                "The export ended before the file was checked.")
        return
    states = integrity.get("checks", {})
    detail = {
        "frames": f"{integrity.get('written', 0):,} of {integrity.get('expected', 0):,} frames.",
        "timing": f"The largest difference from the source is {integrity['timing_ms']} ms."
        if "timing_ms" in integrity else "",
        "pictures": f"{integrity['pictures_compared']} pictures were compared, the first and the last among them."
        if integrity.get("pictures_compared") else "",
        "sound": f"Compared {integrity['sound_compared']}." if integrity.get("sound_compared") else ""}
    for key in CHECKS:
        state = states.get(key, NOT_PERFORMED)
        words_ = detail.get(key, "") if state in (PASSED, FAILED) else \
            "There is none in this video, or it was not asked for." if state == NOT_APPLICABLE else \
            "The export ended before this was looked at." if state == NOT_PERFORMED else ""
        if state == FAILED and task.error:
            words_ = f"{words_} {task.hint or task.error}".strip()
        add(key, EXPORT_CHECKS[key], state, words_)
    missing = integrity.get("missing_count", 0)
    if integrity.get("mode") != RECOVER:
        add("recovery", "Leaving out unreadable frames", NOT_APPLICABLE,
            "Not chosen for this export: every frame had to be there.")
    elif missing:
        add("recovery", "Leaving out unreadable frames", WARNINGS,
            f"{_several(missing, 'frame')} of the source could not be read and "
            f"{'is' if missing == 1 else 'are'} not in the file: {words(integrity.get('missing', []), 12)}.")
    else:
        add("recovery", "Leaving out unreadable frames", PASSED, "Chosen, and not needed: every frame could be read.")
    for key, what in (("repeated", "came from the decoder twice and were written once"),
                      ("late", "came out of order and were left out")):
        if integrity.get(key):
            add(key, "Frames the decoder gave oddly", WARNINGS, f"{words(integrity[key]).capitalize()} {what}.")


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


def text(report: dict) -> str:
    """The whole report for reading, copying and keeping."""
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
        out += ["", "THE FILE", f"  {export.get('file', '')}: {export.get('size', 0) / 1e6:,.1f} MB, codec "
                                f"{export.get('encoder', NOT_RECORDED)}",
                f"  Frames: {export.get('frames', 0):,} written" + (
                    f", {i['expected']:,} expected, beginning with frame {i['first'] + 1} of the video"
                    if "expected" in i else ""),
                f"  Missing: {_spans(i.get('missing', []))}" if i else f"  Missing: {NOT_RECORDED}",
                f"  Sound: {export.get('sound') or 'none, or copied unchanged'}",
                f"  Seconds: blending {export.get('blend_seconds', 0)}, encoding {export.get('encode_seconds', 0)}"]
        out += [f"  Note: {n}" for n in export.get("notes", ())]
    if report["hardware"]:
        h = report["hardware"]
        out += ["", "THIS COMPUTER", f"  {h.get('gpu') or 'no graphics card for AI'}; {h.get('cpu', '')}; "
                                     f"{h.get('ram_gb', '?')} GB; {h.get('system', '')}; PyTorch {h.get('torch', '')}"]
    out += ["", f"Job {job['id']}, added {stamp(job['added'])}, ended {stamp(job['ended'])}. Report written by "
                f"{report['written_by']} on {stamp(report['written_at'])}. It stays on this computer."]
    return "\n".join(out)


def as_json(report: dict) -> str:
    return json.dumps(report, indent=2, ensure_ascii=False, default=str)
