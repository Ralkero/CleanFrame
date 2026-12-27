"""What a job really did, gathered right after it, as plain data.

Nothing here is worked out from what should have happened. Numbers are counted by the job, and how each finished
result was made is read from the result itself, where the job that made it wrote it down. A result from a version that
wrote less down says less, and the report then says "not recorded" instead of a guess. ``desk/report.py`` turns this
into words.

It is small: a few hundred bytes for the video and each area, and lists that can grow with the length of the video
are cut off at ``MOST`` entries with the true count beside them. Reading it costs one small read per result in the
range of the job, which the job has done before in any case.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import asdict
from pathlib import Path

import numpy as np

from .. import __version__
from ..backends.registry import BACKENDS
from .integrity import spans
from .store import Damaged

FORMAT = 1
MOST = 60  # Entries of a list that can be as long as the video.


def cut_off(entries: list) -> dict:
    """A list that may be long: its beginning, and how many there are in all."""
    return {"count": len(entries), "listed": list(entries[:MOST])}


def source(info, index) -> dict:
    """The video as it was read."""
    steps = np.diff(np.asarray(index.pts, np.int64)) if len(index) > 1 else np.zeros(0, np.int64)
    base = float(index.time_base)
    return {
        "name": Path(info.path).name, "width": info.width, "height": info.height, "rotation": info.rotation,
        "codec": info.codec, "container": info.container, "pix_fmt": info.pix_fmt, "bit_depth": info.bit_depth,
        "frames": len(index), "frame_rate": round(float(info.frame_rate), 4), "time_base": str(index.time_base),
        # Measured from the times of the frames themselves, not taken from what the file claims.
        "frame_seconds": {"shortest": round(float(steps.min()) * base, 6),
                          "longest": round(float(steps.max()) * base, 6),
                          "usual": round(float(np.median(steps)) * base, 6)} if len(steps) else {},
        "steady": bool(len(steps) == 0 or int(steps.max()) - int(steps.min()) <= 1),
        "seconds": round(float((int(index.pts[-1]) - int(index.pts[0])) * base), 3) if len(index) else 0.0,
        "interlaced": info.interlaced, "hdr": info.hdr, "sound_tracks": len(info.audio),
        "subtitle_tracks": len(info.subtitles), "chapters": info.chapters, "warnings": list(info.warnings),
        # How the times of the pictures were read, and what was odd about them before they were put in order.
        "timing": dict(getattr(index, "audit", {}))}


def area(piece, ranges: list[tuple[int, int]], made_now: set[tuple[int, int]], process,
         whole: dict | None = None) -> dict:
    """One area in the frames of the job: what was asked for, and what the results in use say about themselves.
    ``whole`` gets every list that is cut off here, uncut."""
    wanted = np.zeros(piece.total, bool)
    for a, b in ranges:
        wanted[max(a, piece.area.start) : min(b, piece.area.stop)] = True
    runs = sorted((w, e) for w, e in piece.runs.items() if wanted[w.start : w.stop].any())
    heads, unreadable, dates = [], 0, []
    for window, entry in runs:
        try:
            heads.append((window, piece.store.head(entry)))
            dates.append(int(entry.path.stat().st_mtime))
        except (Damaged, OSError):
            unreadable += 1
    recorded = [(w, h) for w, h in heads if "app" in h]  # Written since version 0.4.0-preview.3.
    r, kind = piece.region.rect, BACKENDS[piece.settings.backend]
    recipe = piece.store.recipe() or {}
    scales = sorted({round(float(h.get("scale", 1.0)), 3) for _, h in heads})
    stood = [[i, k] for _, h in heads for i, k in h.get("stood_in", ())]
    new = [w for w, _ in heads if (w.start, w.stop) in made_now]
    stood_frames = spans([i for i, _ in stood])
    refused = {why: found for why, found in (
        (why, sorted({i for a, b in where for i in range(max(a, 0), min(b, piece.total)) if wanted[i]}))
        for why, where in sorted(piece.reasons.items())) if found}
    refused_frames = spans([i for a, b in piece.refused for i in range(max(a, 0), min(b, piece.total)) if wanted[i]])
    if whole is not None and (len(stood) > MOST or len(stood_frames) > MOST or len(refused_frames) > MOST
                              or any(len(spans(found)) > MOST for found in refused.values())):
        whole.setdefault("areas", {})[piece.area.id] = {
            "name": piece.area.name, "stood_in": sorted(stood), "stood_in_frames": stood_frames,
            "frames_refused": refused_frames, "refused": {why: spans(found) for why, found in refused.items()}}
    return {
        "name": piece.area.name, "id": piece.area.id, "frames": [piece.area.start, piece.area.stop],
        "crop": [r.w, r.h], "engine_asked": piece.settings.backend, "temporal": kind.temporal,
        # The results are kept under a name made from the engine and its settings, so another engine's results cannot
        # be found here. What the results say is listed all the same.
        "engines_recorded": sorted({h["engine"] for _, h in recorded if h.get("engine")}),
        "engine_of_results": recipe.get("engine", ""),
        "models_recorded": sorted({h["model"] for _, h in recorded if h.get("model")}),
        "device_asked": process.device, "devices": sorted({h["device"] for _, h in heads if h.get("device")}),
        "planned": {k: piece.sizing[k] for k in ("scale", "window", "overlap") if k in piece.sizing}
        if piece.sizing else {},
        # What was planned when the area was first rendered, before anything was lowered to fit the memory.
        "planned_first": {k: piece.planned[k] for k in ("scale", "window", "overlap") if k in piece.planned}
        if piece.planned else None,
        "window_asked": piece.settings.window, "windows_recorded": sorted({h["window"] for _, h in recorded}),
        "scales": scales, "lowest_scale": scales[0] if scales else None,
        "inference_size": [max(64, round(r.w * scales[0] / 8) * 8), max(64, round(r.h * scales[0] / 8) * 8)]
        if scales and scales[0] < 0.999 else [r.w, r.h] if scales else None,
        "runs": len(runs), "runs_made_now": len(new), "runs_used_again": len(heads) - len(new),
        "runs_without_record": len(heads) - len(recorded), "runs_unreadable": unreadable,
        "retries": sum(int(h.get("retries", 0)) for _, h in recorded),
        # Runs overlap, so one frame can be in two of them. ``frames_stood_in`` counts each frame once.
        "stood_in": cut_off(sorted(stood)), "stood_in_frames": stood_frames[:MOST],
        "stood_in_places": len(stood_frames),
        "frames_stood_in": len({i for i, _ in stood}),
        "made": [min(dates), max(dates)] if dates else [],  # The dates of the files, oldest and newest.
        "versions": sorted({h["app"] for _, h in recorded}),
        "frames_wanted": int(np.count_nonzero(wanted)),
        "frames_ready": int(np.count_nonzero(wanted & piece.ready)) if piece.ready is not None else 0,
        "frames_refused": refused_frames[:MOST], "refused_places": len(refused_frames),
        # The same by the rule that kept them out, see ``Piece.admits``. With the number of frames, since the list
        # of spans is cut off.
        "refused": {why: {"frames": spans(found)[:MOST], "count": len(found), "places": len(spans(found))}
                    for why, found in refused.items()},
        "damaged_files_set_aside": len(piece.damaged)}


def scenes(found, ranges: list[tuple[int, int]], pieces: list) -> dict:
    """Scene cuts in the frames of the job. Only engines that look at several frames need them, so without such an
    engine the video may never have been examined, and that is what this says then."""
    examined = any(p.temporal for p in pieces)
    unknown = sum(b - a for start, stop in ranges for a, b in found.scenes.unknown(start, stop)) if examined else None
    cuts = [c for c in found.scenes.cuts() if any(a < c < b for a, b in ranges)]
    return {"needed": examined, "frames_not_examined": unknown, "cuts": cut_off(cuts)}


def reconstruction(job, ranges: list[tuple[int, int]], summary, areas: list[str] | None = None,
                   quick: bool = False, whole: dict | None = None) -> dict:
    found = job.found
    pieces = [p for p in found.active() if (areas is None or p.area.id in areas)
              and any(p.area.start < b and a < p.area.stop for a, b in ranges)]
    made_now: dict[str, set] = {}
    for area_id, a, b in summary.log:
        made_now.setdefault(area_id, set()).add((a, b))
    loaded = job.engines.loaded()
    counted = {k: v for k, v in asdict(summary).items() if k not in ("log", "stand_ins", "events", "seconds")}
    if quick:  # Its pictures are disposable and are not among the finished results, so those say nothing about it.
        described = [{"name": p.area.name, "id": p.area.id, "crop": [p.region.rect.w, p.region.rect.h],
                      "engine_asked": p.settings.backend, "device_asked": job.project.process.device} for p in pieces]
    else:
        described = [area(p, ranges, made_now.get(p.area.id, set()), job.project.process, whole) for p in pieces]
    told = scenes(found, ranges, pieces)
    if whole is not None:
        if len(summary.stand_ins) > MOST:
            whole["stand_ins"] = list(summary.stand_ins)
        if told["cuts"]["count"] > MOST:
            whole["scene_cuts"] = [c for c in found.scenes.cuts() if any(a < c < b for a, b in ranges)]
    return {
        "quick": quick,  # A check of single frames from little context. It is never exported.
        "areas": described,
        "scenes": told,
        "counted": counted, "seconds": {k: round(v, 2) for k, v in summary.seconds.items()},
        "events": list(summary.events), "stand_ins": cut_off(list(summary.stand_ins)),
        "engine_loaded": loaded, "device_loaded": job.engines.get(loaded).device if loaded else "",
        "strict_input": job.project.process.strict_input, "stand_in_limit": job.project.process.stand_in_limit,
        "memory_limits_gb": {"graphics": job.project.process.vram_limit_gb, "main": job.project.process.ram_limit_gb}}


def collect(kind: str, info, index, ranges: list[tuple[int, int]], *, job=None, summary=None,
            areas: list[str] | None = None, quick: bool = False, export: dict | None = None,
            hardware: dict | None = None, records: str | Path | None = None) -> dict:
    """Everything, for one finished job. ``export``: the result of ``pipeline.export.export`` as plain data.

    Lists that can be as long as the video are cut off after ``MOST`` entries, so that the list of jobs stays small.
    Nothing is lost by that if ``records`` names a file: every list that was cut is written there whole, and
    ``complete`` in the result says so, or says why not."""
    whole: dict = {}
    out = {"format": FORMAT, "app": __version__, "at": int(time.time()), "kind": kind, "source": source(info, index),
           "ranges": [list(r) for r in ranges], "areas_asked": areas,
           "hardware": {k: hardware[k] for k in ("gpu", "cpu", "system", "ram_gb", "torch") if k in hardware}
           if hardware else {}}
    if job is not None and summary is not None:
        out["reconstruction"] = reconstruction(job, ranges, summary, areas, quick, whole)
    if export is not None:
        kept = ("encoder", "frames", "size", "first", "sound", "checked", "integrity", "notes", "blend_seconds",
                "encode_seconds")
        out["export"] = {k: export[k] for k in kept if k in export} | {"file": Path(export.get("path", "")).name}
    if whole:
        out["complete"] = keep_whole(whole, records, kind)
    return out


RECORDS = 1


def keep_whole(whole: dict, records: str | Path | None, kind: str = "") -> dict:
    """Write the uncut lists where the report can find them. Returns what the report says about it."""
    lists = sorted(k for k in whole if k != "areas") + sorted(
        f"{a['name']}: {k}" for a in whole.get("areas", {}).values() for k in a if k != "name")
    if not records:
        return {"file": "", "lists": lists, "why_not": "Nothing was asked to keep them."}
    path = Path(records)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(path.name + ".part")
        part.write_text(json.dumps({"format": RECORDS, "app": __version__, "kind": kind, **whole},
                                   separators=(",", ":")), "utf-8")
        os.replace(part, path)
    except OSError as exc:
        return {"file": "", "lists": lists, "why_not": f"They could not be written: {exc.strerror or exc}."}
    return {"file": str(path), "lists": lists, "why_not": ""}


def read_whole(complete: dict) -> dict:
    """The uncut lists of a job. ``available`` False, and why, if they are not to be had."""
    if not complete or not complete.get("file"):
        return {"available": False, "why_not": (complete or {}).get("why_not") or "They were not kept."}
    try:
        data = json.loads(Path(complete["file"]).read_text("utf-8"))
        if not isinstance(data, dict) or data.get("format") != RECORDS:
            raise ValueError("not a file of records")
    except (OSError, ValueError) as exc:
        return {"available": False, "why_not": f"The file with them cannot be read any more: {exc}."}
    return {"available": True, **data}
