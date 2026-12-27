"""Run a made-up video through CleanFrame as the app would, and measure what came out against the known answer.

One *case* is a scenario from ``scenarios.py``, an engine and a size. For it this file

1. writes the video with the overlay and the video without it, both without loss, so that what CleanFrame reads is
   exactly what is compared;
2. paints the areas, reconstructs with the real ``Job`` and exports with the real exporter, without loss;
3. reads the export back and measures it: inside the removed part against the true picture, and everywhere else
   against the source, sample for sample.

Nothing here decides what is good enough. ``compare`` sets two measurements side by side and says which numbers
moved by more than the amount given to it; where those amounts come from is written in docs/VISUAL_REGRESSION.md.
"""

from __future__ import annotations

import json
import math
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import av
import cv2
import numpy as np

from ..masks import MaskDocument, RefineSettings
from ..media import probe
from ..pipeline.composite import Compositor
from ..pipeline.export import export
from ..pipeline.reconstruct import Engines, Job
from ..project import ExportSettings, ProcessSettings, Project
from . import metrics, synth
from .scenarios import Scenario

FORMAT = 1
SIZES = {"180p": (180, 320), "270p": (270, 480), "540p": (540, 960), "720p": (720, 1280), "1080p": (1080, 1920),
         "2160p": (2160, 3840)}
ENGINES = ("opencv", "lama", "sttn", "propainter")
LOSSLESS = {"qp": "0", "g": "12", "preset": "fast"}
FPS = 24
GB = 1 << 30


def quiet(*_args, **_more) -> None:
    pass


class Peak:
    """Highest memory use while a block runs, and how long it took. GPU memory only if PyTorch is there."""

    def __enter__(self) -> Peak:
        import psutil
        self._me, self.ram, self._stop = psutil.Process(), 0, threading.Event()
        try:
            import torch
            self._torch = torch if torch.cuda.is_available() else None
        except ImportError:
            self._torch = None
        if self._torch:
            self._torch.cuda.empty_cache()
            self._torch.cuda.reset_peak_memory_stats()
        self._thread = threading.Thread(target=self._watch, daemon=True)
        self._thread.start()
        self.started = time.perf_counter()
        return self

    def _watch(self) -> None:
        while not self._stop.wait(0.05):
            self.ram = max(self.ram, self._me.memory_info().rss)

    def __exit__(self, *_exc) -> None:
        self.seconds = time.perf_counter() - self.started
        self._stop.set()
        self._thread.join()
        self.ram = max(self.ram, self._me.memory_info().rss)
        self.vram = self._torch.cuda.max_memory_allocated() / GB if self._torch else None
        self.reserved = self._torch.cuda.max_memory_reserved() / GB if self._torch else None


@dataclass
class Made:
    """The files of one scenario, and how CleanFrame reads them."""

    scenario: Scenario
    source: Path
    truth: Path
    info: object
    index: object


def write(scenario: Scenario, folder: Path) -> Made:
    """Both videos, without loss. They go through the same conversion to YUV, so away from the overlay they hold
    the same samples."""
    folder.mkdir(parents=True, exist_ok=True)
    source = synth.write_video(folder / "with overlay.mp4", scenario.source, fps=FPS, options=LOSSLESS)
    truth = synth.write_video(folder / "true picture.mp4", scenario.truth, fps=FPS, options=LOSSLESS, audio=False)
    info, index = probe(source)
    return Made(scenario, source, truth, info, index)


def project_for(made: Made, engine: str, device: str = "auto") -> Project:
    info, s = made.info, made.scenario
    doc = MaskDocument(info.width, info.height, len(made.index))
    for k, layer in enumerate(s.layers):
        if k:
            doc.add_layer(record=False)
        doc.layer.name = layer.name
        doc.layer.bitmap = np.where(layer.paint, 255, 0).astype(np.uint8)
        if layer.protect is not None:
            doc.layer.protect = np.where(layer.protect, 255, 0).astype(np.uint8)
        doc.layer.touch()
        doc.set_range(layer.start, layer.stop)
    return Project(info.identity(), (info.width, info.height), doc, RefineSettings.for_height(info.height),
                   ProcessSettings(backend=engine, device=device), ExportSettings("libx264", "lossless"))


def _pictures(path: Path):
    """Each frame as its stored samples and as RGB."""
    with av.open(str(path)) as c:
        for frame in c.decode(video=0):
            yield frame.to_ndarray(format="yuv420p"), frame.to_ndarray(format="rgb24")


def masks_of(pieces: list, n: int, h: int, w: int) -> tuple[np.ndarray, np.ndarray]:
    """Per frame: the pixels CleanFrame replaces or blends, and those it was told to keep. From what the job itself
    worked with, not from the scenario: this is the *effective* mask, after widening and softening."""
    changed, kept = np.zeros((n, h, w), bool), np.zeros((n, h, w), bool)
    for piece in pieces:
        t = piece.region.tight
        here = np.s_[t.y : t.y + t.h, t.x : t.x + t.w]
        keep = piece.region.keep if piece.region.keep is not None else np.zeros_like(piece.region.used)
        for i in range(n):
            if piece.active(i):
                changed[i][here] |= piece.region.used & ~keep
                kept[i][here] |= keep
    return changed, kept


def _blocks(mask: np.ndarray) -> np.ndarray:
    """Which colour samples have a pixel of the mask among the four they belong to."""
    h, w = mask.shape
    return mask.reshape(h // 2, 2, w // 2, 2).any((1, 3))


def _outside(result: np.ndarray, source: np.ndarray, changed: np.ndarray) -> tuple[int, int]:
    """Largest difference of any stored sample away from the changed pixels: brightness, then colour."""
    h, w = changed.shape
    diff = np.abs(result.astype(np.int16) - source)
    colour, rest, each = ~_blocks(changed), diff[h:].reshape(-1), (h // 2) * (w // 2)
    return (int(diff[:h][~changed].max(initial=0)),
            max(int(rest[:each].reshape(h // 2, w // 2)[colour].max(initial=0)),
                int(rest[each:].reshape(h // 2, w // 2)[colour].max(initial=0))))


def _round(value: float | None, digits: int = 3):
    return None if value is None or (isinstance(value, float) and not math.isfinite(value)) else round(value, digits)


def measure(made: Made, exported: Path, pieces: list) -> tuple[dict, dict]:
    """Numbers, and the pictures for the evidence sheet."""
    s = made.scenario
    n, h, w = s.truth.shape[:3]
    changed, kept = masks_of(pieces, n, h, w)
    out_info, out_index = probe(exported)
    rows = np.nonzero(changed.any((0, 2)))[0]
    cols = np.nonzero(changed.any((0, 1)))[0]
    m = max(16, h // 20)
    box = np.s_[max(0, rows[0] - m) : rows[-1] + m + 1, max(0, cols[0] - m) : cols[-1] + m + 1]
    crop = {k: [] for k in ("truth", "source", "result")}
    luma = colour = keep_luma = 0
    frames = 0
    for (res_yuv, res), (src_yuv, src), (_, tru) in zip(_pictures(exported), _pictures(made.source),
                                                        _pictures(made.truth), strict=False):
        i = frames
        a, b = _outside(res_yuv, src_yuv, changed[i])
        luma, colour = max(luma, a), max(colour, b)
        if kept[i].any():
            keep_luma = max(keep_luma, int(np.abs(res_yuv[:h].astype(np.int16) - src_yuv[:h])[kept[i]].max()))
        for name, picture in (("truth", tru), ("source", src), ("result", res)):
            crop[name].append(picture[box])
        frames += 1
    truth, source, result = (np.stack(crop[k]) for k in ("truth", "source", "result"))
    mask = changed[:frames][(slice(None), *box)]
    ring = max(2, round(h / 270))
    kernel = np.ones((2 * ring + 1, 2 * ring + 1), np.uint8)
    edge = np.stack([x & ~(cv2.erode(x.astype(np.uint8), kernel) > 0) for x in mask])
    error = np.abs(result.astype(np.int16) - truth).mean(-1)
    per_frame = [float(error[i][mask[i]].mean()) if mask[i].any() else None for i in range(frames)]
    numbers = {
        "frames": {"source": len(made.index), "export": len(out_index), "compared": frames},
        "timing_ms": _round(max((abs(out_index.time(i) - made.index.time(i)) for i in
                                 range(min(len(out_index), len(made.index)))), default=0.0) * 1000, 4),
        "picture": [out_info.width, out_info.height],
        "changed_percent": _round(float(changed.mean()) * 100, 3),
        "outside_luma": luma, "outside_colour": colour,
        "protected_pixels": int(kept.any(0).sum()), "protected_luma": keep_luma if kept.any() else None,
        "psnr": _round(metrics.psnr(result, truth, mask), 2),
        "ssim": _round(metrics.ssim(result, truth, mask), 4),
        "untouched_psnr": _round(metrics.psnr(source, truth, mask), 2),  # What doing nothing would score.
        "untouched_ssim": _round(metrics.ssim(source, truth, mask), 4),
        "error": _round(float(error[mask].mean()), 3),
        "edge_error": _round(float(error[edge].mean()), 3),
        "flicker": _round(metrics.flicker(result, truth, mask), 3) if frames > 1 else None,
        "warp_error": _round(metrics.warp_error(result, truth, mask), 3) if frames > 1 else None,
    }
    if s.cuts:
        numbers.update(_at_cuts(s.cuts, truth, result, mask, per_frame))
    numbers["error_by_frame"] = [_round(x, 2) for x in per_frame]
    return numbers, {"truth": truth, "source": source, "result": result, "mask": mask}


def _at_cuts(cuts: list[int], truth: np.ndarray, result: np.ndarray, mask: np.ndarray, per_frame: list) -> dict:
    """Around each cut: is the error higher there, and do pixels look like the *other* shot? Only pixels where the
    two shots differ clearly can say, so only those are asked."""
    near, votes, leaked = set(), 0, 0
    for c in cuts:
        for i, other in ((c - 2, c), (c - 1, c), (c, c - 1), (c + 1, c - 1)):
            if not (0 <= i < len(truth) and 0 <= other < len(truth) and mask[i].any()):
                continue
            near.add(i)
            own, far = truth[i].astype(np.int16), truth[other].astype(np.int16)
            ask = mask[i] & (np.abs(own - far).mean(-1) > 48)
            mine = np.abs(result[i] - own).mean(-1)[ask]
            theirs = np.abs(result[i] - far).mean(-1)[ask]
            votes += int(ask.sum())
            leaked += int((theirs + 16 < mine).sum())
    at = [per_frame[i] for i in sorted(near) if per_frame[i] is not None]
    away = [x for i, x in enumerate(per_frame) if i not in near and x is not None]
    return {"cut_error": _round(float(np.mean(at)), 3) if at else None,
            "shot_error": _round(float(np.mean(away)), 3) if away else None,
            "cut_pixels_asked": votes, "cut_leak_percent": _round(100 * leaked / votes, 3) if votes else None}


def run_case(scenario: Scenario, engine: str, folder: Path, *, device: str = "auto", engines: Engines | None = None,
             made: Made | None = None, keep_export: bool = False) -> tuple[dict, dict]:
    """Reconstruct and export as the app does, then measure. ``folder`` gets the files."""
    made = made or write(scenario, folder)
    project = project_for(made, engine, device)
    mine = engines or Engines()
    try:
        with Peak() as rebuilt:
            job = Job(project, made.info, made.index, mine, quiet)
            job.run([(0, len(made.index))])
        used = mine.device(mine.get(engine))
        target = folder / f"result {engine}.mp4"
        target.unlink(missing_ok=True)
        with Peak() as saved:
            done = export(made.info, made.index, Compositor(job.found.pieces, strict=True), target, project.export,
                          quiet)
    finally:
        if engines is None:
            mine.unload()
    numbers, pictures = measure(made, Path(done.path), job.found.pieces)
    pieces = job.found.pieces
    numbers.update({
        "format": FORMAT, "scenario": scenario.id, "engine": engine, "device": used,
        "size": [made.info.width, made.info.height], "areas": len(scenario.layers), "pieces": len(pieces),
        "scale": min((p.sizing or {}).get("scale", 1.0) for p in pieces),
        "window": min((p.sizing or {}).get("window", 0) for p in pieces),
        "stand_ins": len(list(job.found.stood_in(0, len(made.index)))),
        "memory_events": len(getattr(job.summary, "events", [])),
        "seconds": _round(rebuilt.seconds, 2), "export_seconds": _round(saved.seconds, 2),
        "frames_per_second": _round(len(made.index) / rebuilt.seconds, 2),
        "ram_gb": _round(max(rebuilt.ram, saved.ram) / GB, 2), "vram_gb": _round(rebuilt.vram, 2),
        "integrity": dict(done.integrity.get("checks", {})) if isinstance(done.integrity, dict) else {},
    })
    if not keep_export:
        Path(done.path).unlink(missing_ok=True)
    return numbers, pictures


# -- evidence
def _label(picture: np.ndarray, text: str) -> np.ndarray:
    bar = np.full((22, picture.shape[1], 3), 24, np.uint8)
    cv2.putText(bar, text, (6, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (235, 235, 235), 1, cv2.LINE_AA)
    return np.concatenate([bar, picture])


def panels(pictures: dict, i: int, gain: int = 8) -> list[tuple[str, np.ndarray]]:
    """The five pictures an auditor asks for, of frame ``i``."""
    truth, source, result, mask = (pictures[k][i] for k in ("truth", "source", "result", "mask"))
    shown = (source * 0.35).astype(np.uint8)
    shown[mask] = (255, 255, 255)
    diff = np.clip(np.abs(result.astype(np.int16) - truth) * gain, 0, 255).astype(np.uint8)
    return [("true picture", truth), ("with overlay", source), ("effective mask", shown), ("CleanFrame", result),
            (f"difference x{gain}", diff)]


def sheet(path: Path, pictures: dict, frames: list[int], title: str, width: int = 420) -> Path:
    """One PNG: a row of the five pictures for each frame asked for."""
    rows = []
    for i in frames:
        row = []
        for name, picture in panels(pictures, i):
            scale = width / picture.shape[1]
            big = cv2.resize(picture, (width, max(1, round(picture.shape[0] * scale))),
                             interpolation=cv2.INTER_NEAREST if scale > 1 else cv2.INTER_AREA)
            row.append(_label(big, f"{name}, frame {i + 1}"))
        rows.append(np.concatenate(row, 1))
    body = np.concatenate(rows)
    head = np.full((26, body.shape[1], 3), 0, np.uint8)
    cv2.putText(head, title, (6, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(path), np.concatenate([head, body])[..., ::-1])
    return path


def clip(path: Path, pictures: dict) -> Path:
    """True picture, overlay and result next to each other and moving, for judging shimmer."""
    tiles = []
    ys, xs = np.nonzero(pictures["mask"].any(0))
    h, w = pictures["mask"].shape[1:]
    # At most 960 × 540 of each, around the middle of what was removed and at full size: scaling down would hide
    # exactly the shimmer this is for.
    top = min(max(0, int(ys.mean()) - 270), max(0, h - 540))
    left = min(max(0, int(xs.mean()) - 480), max(0, w - 960))
    for name in ("truth", "source", "result"):
        frames = pictures[name][:, top : top + 540, left : left + 960]
        tiles.append(frames[:, : frames.shape[1] // 2 * 2, : frames.shape[2] // 2 * 2])
    path.parent.mkdir(parents=True, exist_ok=True)
    return synth.write_video(path, np.concatenate(tiles, 2), fps=FPS, audio=False, options={"crf": "14"})


def frames_to_show(scenario: Scenario) -> list[int]:
    first = scenario.layers[0]
    picks = [(first.start + first.stop) // 2]
    picks += [c for c in scenario.cuts[:1] if first.start <= c < first.stop]
    return sorted(set(picks))


# -- comparing with an earlier measurement
# Left out of a baseline: they differ from run to run and are never compared.
NOT_KEPT = ("error_by_frame", "seconds", "export_seconds", "frames_per_second", "ram_gb", "vram_gb")


def key(numbers: dict) -> str:
    return f"{numbers['scenario']}/{numbers['engine']}/{numbers['size'][1]}p"


def invariants(numbers: dict) -> list[str]:
    """What has to hold whatever the engine made up. These are not thresholds: each is exact."""
    f, out = numbers["frames"], []
    if not f["source"] == f["export"] == f["compared"]:
        out.append(f"frames: the source has {f['source']}, the export {f['export']}, {f['compared']} were compared")
    if numbers["timing_ms"] != 0:
        out.append(f"timing: a frame is {numbers['timing_ms']} ms from its time in the source")
    if numbers["picture"] != numbers["size"]:
        out.append(f"size: the export is {numbers['picture']}, the source {numbers['size']}")
    if numbers["outside_luma"] or numbers["outside_colour"]:
        out.append(f"outside the mask: brightness differs by up to {numbers['outside_luma']}, colour by up to "
                   f"{numbers['outside_colour']}")
    if numbers["protected_luma"]:
        out.append(f"protected pixels: brightness differs by up to {numbers['protected_luma']}")
    return out


def compare(now: dict, then: dict, allowed: dict) -> list[str]:
    """Which quality numbers got worse by more than allowed. ``allowed`` maps a name to ``(amount, higher_is_better)``;
    numbers that are missing on either side are said so and not counted as fine."""
    out = []
    for name, (amount, better_high) in allowed.items():
        a, b = now.get(name), then.get(name)
        if a is None and b is None:
            continue
        if a is None or b is None:
            out.append(f"{name}: {'missing now' if a is None else 'not in the earlier measurement'}")
        elif (b - a if better_high else a - b) > amount:
            out.append(f"{name}: {a} now, {b} before (allowed: {amount})")
    return out


def load(path: Path) -> dict[str, dict]:
    """The cases of a results file of this program's own, for going on with a run. Not for a baseline: see
    ``read_baseline``, which looks at what it is given."""
    return {key(x): x for x in json.loads(path.read_text(encoding="utf-8"))["cases"]} if path.exists() else {}


def save(path: Path, cases: list[dict], about: dict) -> None:
    """All of it or nothing: the file is written beside its place and then put there, so that a run that is cut
    short while saving leaves what was there before."""
    path.parent.mkdir(parents=True, exist_ok=True)
    body = {"format": FORMAT, "about": about, "cases": sorted(cases, key=key)}
    text = json.dumps(body, indent=1) + "\n"
    beside = path.with_name(f".{path.name}.{os.getpid()}.writing")
    try:
        with open(beside, "w", encoding="utf-8", newline="\n") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        os.replace(beside, path)
    finally:
        beside.unlink(missing_ok=True)


# -- a baseline that was asked for is either used, or the run says that it was not
# What a run ends with. More than one can be true; the first in this order that is true is the exit code.
OK, WORSE, NOT_RUN, UNAVAILABLE, INCOMPLETE = 0, 1, 2, 4, 3
REQUIRED = ("psnr", "ssim", "error")  # Every case of every scene has these. The others depend on the scene.


class BaselineError(Exception):
    """A baseline that cannot be compared with at all. The message says what to do about it."""


@dataclass
class Baseline:
    path: Path
    about: dict
    cases: dict[str, dict]
    allowed: dict[str, tuple[float, bool]]
    partial: bool = False  # Said so by whoever made it.

    def environment(self, case: dict) -> dict:
        return environment(case, self.about)


def environment(case: dict, about: dict) -> dict:
    """What a measurement was made on, as far as it decides whether two of them can be judged against each other.
    ``cuda`` alone does not say that: the AMD runtime CleanFrame uses on Radeon cards calls itself that as well, and so
    does every NVIDIA card. For the processor nothing more is asked: the engines give the same numbers on any."""
    device = str(case.get("device", ""))
    frames = case.get("frames")
    return {"device": device, "gpu": (about.get("gpu") or "") if device.startswith("cuda") else "",
            # How many frames the scene had. The same scene over other frames is another measurement.
            "frames": frames.get("source") if isinstance(frames, dict) else None}


def comparable(now: dict, then: dict) -> str:
    """Empty if a measurement can be judged against the other one, otherwise why not."""
    if now.get("frames") != then.get("frames"):
        return f"measured over {then.get('frames')} frames, this run over {now.get('frames')}"
    if now["device"] != then["device"]:
        return f"made on {then['device'] or 'an unnamed device'}, this run on {now['device']}"
    if now["device"].startswith("cuda"):
        if not now["gpu"] or not then["gpu"]:
            return ("the graphics card is not named " + ("in the baseline" if not then["gpu"] else "for this run")
                    + f", only “{now['device']}”")
        if now["gpu"] != then["gpu"]:
            return f"made on “{then['gpu']}”, this run on “{now['gpu']}”"
    return ""


def settings_differ(now: dict, then: dict) -> list[str]:
    """What else is not the same between two measurements of a case. They are still judged: a model or a working
    size that changed is what a worse number would be put down to."""
    return [f"{name}: {then.get(name)} before, {now.get(name)} now" for name in ("model", "scale", "window", "areas")
            if name in then and then.get(name) != now.get(name)]


def read_baseline(path: Path) -> Baseline:
    """Read a baseline and look at all of it before any of it is used. Raises ``BaselineError``."""
    path = Path(path)
    make = "Make one with --write-baseline, or give the path of an existing one (see docs/VISUAL_REGRESSION.md)."
    if not path.is_file():
        raise BaselineError(f"There is no baseline at {path}. {make}")
    try:
        body = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BaselineError(f"The baseline {path} cannot be read: {exc}. It may have been cut short while it was "
                            f"written. {make}") from exc
    if not isinstance(body, dict) or not isinstance(body.get("cases"), list) or not isinstance(body.get("about"),
                                                                                             dict):
        raise BaselineError(f"{path} is not a baseline: it has no list of cases with a description of the run.")
    about = body["about"]
    if body.get("format") != FORMAT:
        raise BaselineError(f"The baseline {path} has format {body.get('format')!r}; this version measures in format "
                            f"{FORMAT}, and the numbers of the two are not the same things. Measure a new baseline.")
    if about.get("unfinished"):
        raise BaselineError(f"{path} is the record of a run that was cut short, not a baseline. Let the run finish "
                            "(--resume goes on with it) and save it with --write-baseline.")
    if about.get("engines_not_run") or about.get("cases_that_could_not_run"):
        if not about.get("partial"):
            what = ", ".join([*about.get("engines_not_run", {}), *about.get("cases_that_could_not_run", [])])[:200]
            raise BaselineError(f"The baseline {path} is from a run in which something could not be run ({what}), "
                                "and it does not say that this is meant. Measure it again.")
    wrong = about.get("exact_checks_failed") or (about.get("outcome") or {}).get("exit_code")
    if wrong:
        raise BaselineError(f"The baseline {path} is the record of a run that did not end well (exact checks failed, "
                            "or it ended with another code than 0). Such a run is not a reference. Measure it again.")
    if not body["cases"]:
        raise BaselineError(f"The baseline {path} has no cases in it. {make}")
    allowed_ = about.get("allowed")
    if allowed_ is None:
        limits = allowed()
    else:
        try:
            limits = {str(k): (float(v[0]), bool(v[1])) for k, v in allowed_.items()}
            # Its own rule has to be the one that follows from what it measured: three times the spread between
            # its repeated runs and never less than the floor (``allowed``). A larger one would let anything pass.
            spread = about.get("largest_spread_between_runs") or {}
            most = allowed({k: float(v) for k, v in spread.items() if k in FLOOR})
            fine = set(limits) == set(FLOOR) and all(
                math.isfinite(a) and 0 <= a <= most[k][0] + 1e-9 and high == FLOOR[k][1]
                for k, (a, high) in limits.items())
        except (AttributeError, TypeError, ValueError, IndexError, KeyError):
            fine = False
        if not fine:
            raise BaselineError(f"The baseline {path} allows differences for other numbers than this version "
                                f"compares ({', '.join(sorted(FLOOR))}), or not in the form (amount, higher is "
                                "better), or larger ones than follow from the spread it measured. Measure a new "
                                "baseline.")
    cases: dict[str, dict] = {}
    for n, case in enumerate(body["cases"]):
        where = f"case {n + 1} of the baseline {path}"
        try:
            name = key(case)
            fine = (isinstance(case["scenario"], str) and isinstance(case["engine"], str)
                    and isinstance(case["device"], str) and len(case["size"]) == 2)
        except (KeyError, TypeError, IndexError):
            fine, name = False, ""
        if not fine:
            raise BaselineError(f"{where} does not say what it is (scenario, engine, size and device). The file is "
                                "damaged or was not made by this program.")
        if name in cases:
            raise BaselineError(f"The baseline {path} has {name} more than once, with nothing to say which of them "
                                "counts. Measure it again.")
        if case.get("format", FORMAT) != FORMAT:
            raise BaselineError(f"{where} ({name}) is in format {case.get('format')!r}, not {FORMAT}.")
        lacking = [m for m in REQUIRED if isinstance(case.get(m), bool) or not isinstance(case.get(m), int | float)
                   or not math.isfinite(case[m])]
        if lacking:
            raise BaselineError(f"{where} ({name}) has no number for {', '.join(lacking)}, so nothing can be compared "
                                "with it. Measure it again.")
        odd = [m for m in FLOOR if case.get(m) is not None and (
            isinstance(case[m], bool) or not isinstance(case[m], int | float) or not math.isfinite(case[m]))]
        if odd:
            raise BaselineError(f"{where} ({name}) has something else than a number for {', '.join(odd)}.")
        cases[name] = case
    return Baseline(path, about, cases, limits, bool(about.get("partial")))


@dataclass
class History:
    """How the cases of a run stand to a baseline that was asked for."""

    asked: bool = False
    planned: list[str] = field(default_factory=list)
    judged: list[str] = field(default_factory=list)  # Compared, on what the baseline was made on.
    worse: list[str] = field(default_factory=list)  # Lines to print.
    missing: list[str] = field(default_factory=list)  # Planned, and not in the baseline.
    unmeasured: list[str] = field(default_factory=list)  # Planned and in the baseline, and not measured in this run.
    elsewhere: dict[str, str] = field(default_factory=dict)  # Made on something else: case to why.
    differences: dict[str, list[str]] = field(default_factory=dict)  # Of those: what was measured, not judged.
    notes: dict[str, list[str]] = field(default_factory=dict)  # Settings that are not the same; judged all the same.
    extra: list[str] = field(default_factory=list)  # In the baseline, and not planned.
    allow_partial: bool = False
    cross_hardware: bool = False

    def take(self, name: str, now: dict, about_now: dict, baseline: Baseline) -> list[str]:
        """Compare one measured case. Returns the lines to print about it."""
        then = baseline.cases.get(name)
        if then is None:
            return []
        found = compare(now, then, baseline.allowed)
        why = comparable(environment(now, about_now), baseline.environment(then))
        if why:
            self.elsewhere[name] = why
            self.differences[name] = found
            return [f"OTHER HARDWARE, NOT JUDGED {name}: {line}" for line in found]
        self.judged.append(name)
        if differ := settings_differ(now, then):
            self.notes[name] = differ
        self.worse += [f"{name}: {line}" for line in found]
        return [f"WORSE {name}: {line}" for line in found]

    def close(self, planned: list[str], measured: list[str], baseline: Baseline) -> None:
        self.planned = sorted(planned)
        self.missing = sorted(set(planned) - set(baseline.cases))
        self.unmeasured = sorted((set(planned) & set(baseline.cases)) - set(measured))
        self.extra = sorted(set(baseline.cases) - set(planned))

    @property
    def state(self) -> str:
        """One of: not requested, regression, unavailable, incomplete, partial, passed."""
        if not self.asked:
            return "not requested"
        if self.worse:
            return "regression"
        if not self.judged:
            # Not one case was judged against a measurement from the same hardware. Differences to a baseline from
            # other hardware may have been measured and are listed; they are not a comparison that can pass.
            return "unavailable"
        short = bool(self.missing or self.unmeasured or (self.elsewhere and not self.cross_hardware))
        if short:
            return "partial" if self.allow_partial else "incomplete"
        # Everything planned was compared. If none of it could be judged, nothing has been shown about regressions.
        return "passed" if self.judged and not self.elsewhere else "partial"

    def words(self) -> str:
        n = len(self.planned)
        return {
            "not requested": "historical comparison: not requested (no baseline was given)",
            "regression": f"historical comparison: REGRESSION, {len(self.worse)} numbers worse than the baseline "
                          "allows",
            "unavailable": "historical comparison: UNAVAILABLE, no case of this run could be judged against the "
                           "baseline" + (f" ({len(self.elsewhere)} were measured against one from other hardware, "
                                         "which is not judged)" if self.elsewhere else ""),
            "incomplete": f"historical comparison: INCOMPLETE, {len(self.judged)} of {n} cases were judged",
            "partial": f"historical comparison: PARTIAL, {len(self.judged)} of {n} cases were judged and none of "
                       "them is worse; the others were not",
            "passed": f"historical comparison: passed, all {n} cases were judged against the baseline",
        }[self.state]

    def as_dict(self) -> dict:
        return {"state": self.state, "planned": len(self.planned), "judged": len(self.judged),
                "worse": self.worse, "not_in_the_baseline": self.missing, "not_measured": self.unmeasured,
                "made_on_other_hardware": self.elsewhere, "differences_not_judged": self.differences,
                "settings_that_differ": self.notes, "in_the_baseline_and_not_planned": self.extra,
                "partial_allowed": self.allow_partial, "cross_hardware_allowed": self.cross_hardware}


def exit_code(exact_failed: bool, history: History, could_not_run: bool) -> int:
    """0 only if every exact check held, everything asked for ran, and a baseline that was asked for was really
    compared with: all of it, or as much as was allowed in so many words."""
    if exact_failed or history.state == "regression":
        return WORSE
    if could_not_run:
        return NOT_RUN
    return {"unavailable": UNAVAILABLE, "incomplete": INCOMPLETE}.get(history.state, OK)


def may_be_a_baseline(planned: int, cases: int, exact_failed: int, worse: int, broken: int, not_run: int) -> str:
    """Empty if a run may be saved as a baseline, otherwise why not."""
    reasons = []
    if not_run:
        reasons.append(f"{not_run} engines could not be run")
    if broken:
        reasons.append(f"{broken} cases could not be run")
    if cases != planned:
        reasons.append(f"{cases} of {planned} planned cases were measured")
    if exact_failed:
        reasons.append(f"{exact_failed} exact checks failed")
    if worse:
        reasons.append(f"{worse} numbers are worse than the baseline it was compared with allows")
    return "; ".join(reasons)


# -- the suites
ROUTINE_FRAMES = 24
# Scenes that say something new at 4K: fine detail, a large hole, a cut, protection, several areas.
AT_4K = ("flat_colour", "hair_strands", "live_texture", "big_logo", "hard_cut", "several_areas", "protected")
SUITES = {
    # Every scene with every engine, small. Minutes on a GPU; the basic fill alone needs none and takes seconds.
    "routine": [("270p", ROUTINE_FRAMES, None, ENGINES)],
    # What the automatic tests run everywhere, Linux included.
    "tests": [("180p", ROUTINE_FRAMES, None, ("opencv",))],
    # Full size. At 4K fewer frames, the engine CleanFrame uses unless told otherwise on the scenes above, and the
    # other three on three of them: every engine at every size, without every combination.
    "extended": [("1080p", 48, None, ENGINES), ("2160p", 24, AT_4K, ("propainter",)),
                 ("2160p", 24, AT_4K[1:4], ("opencv", "lama", "sttn"))],
}
# How much worse a number may be than the baseline before it is reported, per engine kind. Where these come from
# is in docs/VISUAL_REGRESSION.md: the spread measured between repeated runs, times three, and never less than the
# floor here, which is what the last digit kept and a different build of the libraries can move.
FLOOR = {"psnr": (0.1, True), "ssim": (0.005, True), "error": (0.25, False), "edge_error": (0.25, False),
         "flicker": (0.25, False), "cut_leak_percent": (0.5, False)}


def allowed(spread: dict | None = None) -> dict:
    spread = spread or {}
    return {name: (round(max(floor, 3 * spread.get(name, 0.0)), 4), high) for name, (floor, high) in FLOOR.items()}
