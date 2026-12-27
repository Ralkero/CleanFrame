"""Whether an export holds every frame it should, and what is said about it afterwards.

There are two ways to export. *Strict*, the usual one: every frame that was asked for has to be in the file, once, in
order and at its time, or there is no file. *Recovery*, only when the user chose it for this one export: frames that
cannot be read are left out, each is written down, and the result says so.

Each check ends in one of the states below. A check that did not run is never called passed.
"""

from __future__ import annotations

import bisect
from dataclasses import dataclass, field

from ..errors import MediaError

STRICT, RECOVER = "strict", "recover"
PASSED, FAILED, NOT_APPLICABLE, NOT_PERFORMED, INCONCLUSIVE, WARNINGS = (
    "passed", "failed", "not applicable", "not performed", "inconclusive", "completed with warnings")
CHECKS = ("frames", "order", "timing", "pictures", "size", "sound", "subtitles", "chapters")


class IntegrityError(MediaError):
    """The export would not be what was asked for. ``details`` is the report so far, for the window."""

    def __init__(self, message: str, hint: str = "", details: dict | None = None) -> None:
        super().__init__(message, hint)
        self.details = details or {}


def spans(frames: list[int]) -> list[list[int]]:
    """Sorted numbers as stretches ``[first, behind the last]``."""
    out: list[list[int]] = []
    for i in sorted(set(frames)):
        if out and out[-1][1] == i:
            out[-1][1] = i + 1
        else:
            out.append([i, i + 1])
    return out


def words(stretches: list[list[int]], limit: int = 6) -> str:
    """For people, who count from 1: "frame 51", "frames 51 to 60"."""
    parts = [f"{a + 1}" if b - a == 1 else f"{a + 1} to {b}" for a, b in stretches[:limit]]
    more = len(stretches) - limit
    one = len(stretches) == 1 and stretches[0][1] - stretches[0][0] == 1
    return ("frame " if one else "frames ") + ", ".join(parts) + (f" and {more} more places" if more > 0 else "")


@dataclass
class Frames:
    """Which frames of the source went into the file, as they were written."""

    start: int
    stop: int
    mode: str = STRICT
    written: list[int] = field(default_factory=list)  # The frame of the source behind each frame of the file.
    repeated: list[int] = field(default_factory=list)  # Came from the decoder a second time, and were left out.
    late: list[int] = field(default_factory=list)  # Came after a later one, and were left out.
    strangers: int = 0  # Pictures whose time is not one of the source's.
    damaged: int = 0  # Pieces of the file that the decoder refused.
    _seen: set = field(default_factory=set, repr=False)

    @property
    def expected(self) -> int:
        return self.stop - self.start

    def missing(self, before: int | None = None) -> list[list[int]]:
        """Frames that should be in the file and are not. ``before``: only as far as reading has come."""
        return spans(sorted(set(range(self.start, self.stop if before is None else before)) - self._seen))

    def complete(self) -> bool:
        return self.written == list(range(self.start, self.stop))

    def take(self, i: int) -> bool:
        """The decoder hands over frame ``i``. Whether to write it. In strict mode, anything unexpected ends it."""
        following = self.written[-1] + 1 if self.written else self.start
        if i > following and self.mode == STRICT:
            raise self.error([*self.missing(following), [following, i]])
        if i >= following:
            self.written.append(i)
            self._seen.add(i)
            return True
        again = i in self._seen
        (self.repeated if again else self.late).append(i)
        if self.mode == STRICT:
            what = "a second time" if again else "after later ones"
            raise IntegrityError(
                f"The video cannot be read reliably: frame {i + 1} came {what}.",
                "Nothing was saved, and an existing file was not touched. Finished AI work has been kept. "
                "You can export again and let CleanFrame leave out what it cannot read.",
                self.report(known=self.missing(following), recoverable=True))
        return False

    def end(self) -> None:
        """Nothing more comes."""
        if self.mode == STRICT and not self.complete():
            raise self.error(self.missing())

    def error(self, missing: list[list[int]]) -> IntegrityError:
        return IntegrityError(
            f"The video is damaged: {words(missing)} could not be read, so the export would not be complete.",
            "Nothing was saved, and an existing file was not touched. Finished AI work has been kept. "
            "You can export again and let CleanFrame leave out what it cannot read.",
            self.report(known=missing, recoverable=True))

    def read_to(self) -> int:
        """The frame behind the last one that came."""
        return self.written[-1] + 1 if self.written else self.start

    def report(self, checks: dict | None = None, known: list[list[int]] | None = None, **more) -> dict:
        """Everything known, as plain data. ``known``: what is missing, if reading ended early and the rest of the
        video was never looked at."""
        missing = self.missing() if known is None else known
        checks = {name: NOT_PERFORMED for name in CHECKS} | (checks or {})
        lost = bool(missing or self.repeated or self.late or self.damaged)
        state = FAILED if FAILED in checks.values() else WARNINGS if lost else \
            PASSED if all(v in (PASSED, NOT_APPLICABLE) for v in checks.values()) else INCONCLUSIVE
        return {"mode": self.mode, "state": state, "first": self.start, "expected": self.expected,
                "written": len(self.written), "missing": missing, "missing_count": sum(b - a for a, b in missing),
                "repeated": spans(self.repeated), "late": spans(self.late), "strangers": self.strangers,
                "damaged_pieces": self.damaged, "kept": spans(self.written), "read_to": self.read_to(),
                "checks": checks, **more}


def summary(report: dict) -> list[str]:
    """What a person has to know about a finished export, most important first. Empty if nothing is unusual."""
    out = []
    if report.get("missing_count"):
        n = report["missing_count"]
        out.append(f"{n} frame{'s' * (n != 1)} of the source could not be read and "
                   f"{'is' if n == 1 else 'are'} not in the file: {words(report['missing'])}.")
    for key, what in (("repeated", "came from the decoder twice"), ("late", "came out of order")):
        if report.get(key):
            out.append(f"{words(report[key]).capitalize()} {what} and were written once, in the right place."
                       if key == "repeated" else f"{words(report[key]).capitalize()} {what} and were left out.")
    if report.get("shift_ms"):
        out.append(f"The pictures begin {report['shift_ms']:.0f} ms after the sound, because the first frames are "
                   "missing.")
    if report.get("mode") == RECOVER and out:
        out.append("The frames that are there were checked against the source: they are in order and at their times.")
    return out


# -- frames that an engine needs and the video does not give
# The engines that look at several frames fill each one from the five before and the five after it, and from a few
# far ones (NEIGHBOURS in backends/propainter.py and sttn.py). A stand-in that is at most five frames away is
# therefore a picture the engine looks at closely for that frame in any case. One from farther away would be shown to
# it as a close neighbour although it is not one, with nothing moving in between.
STAND_IN_LIMIT = 5
UNREAD = "the video gave no picture for this frame"


class InputError(MediaError):
    """Frames that a reconstruction needs cannot be read. ``details`` says which."""

    def __init__(self, message: str, hint: str = "", details: dict | None = None) -> None:
        super().__init__(message, hint)
        self.details = details or {}


def stand_ins(gone: list[int], have: list[int], cuts: list[int], limit: int) -> tuple[dict[int, int], list[int]]:
    """For each frame that is not there, the nearest one that is: in the same scene and at most ``limit`` away.
    Of two that are equally near, the earlier one. Returns them, and the frames for which there is none.

    ``cuts``: the first frame of every scene that is known. A cut that was not found cannot be respected."""
    have, found, lost = sorted(have), {}, []
    for i in gone:
        at = bisect.bisect_right(cuts, i)
        low, high = (cuts[at - 1] if at else 0), (cuts[at] if at < len(cuts) else i + limit + 1)
        close = have[bisect.bisect_left(have, i - limit) : bisect.bisect_right(have, i + limit)]
        near = [k for k in close if low <= k < high]
        if near:
            found[i] = min(near, key=lambda k: (abs(k - i), k))
        else:
            lost.append(i)
    return found, lost


def stood(entries: list[dict]) -> str:
    """Stand-ins in a sentence, or nothing."""
    if not entries:
        return ""
    by: dict[str, set[int]] = {}
    for e in entries:
        by.setdefault(e["area"], set()).add(e["requested"])
    n = len({(e["area"], e["requested"]) for e in entries})
    where = "; ".join(f"{words(spans(sorted(frames)))} for “{area}”" for area, frames in by.items())
    far = max(e["distance"] for e in entries)
    return (f"{n} frame{'s' * (n != 1)} of the video could not be read, so the nearest readable frame stood in "
            f"while reconstructing ({where}; at most {far} frame{'s' * (far != 1)} away). The result there may be "
            "less steady.")


KEPT_OUT = {  # Why results are not used, for people. The results stay where they are.
    "stand_in": "another frame stood in for one that could not be read, and “Only from frames that can be read” is on",
    "unverified": "they were made by a version before 0.4.0-preview.3, which did not write down whether another frame "
                  "stood in, and “Only from frames that can be read” is on",
    "distance": "a frame stood in from farther away than “Bridge unreadable frames” allows now",
    "scene": "a frame of another scene stood in, across a cut that was found since",
    "record": "they say that frames stood in, and what they say about it cannot be read",
}


def kept_out_text(frames: dict[str, list[int]]) -> str:
    """``resolve.Resolution.kept_out`` in sentences, or nothing."""
    return " ".join(f"Finished results for {words(spans(found))} are not used: {KEPT_OUT.get(why, why)}."
                    for why, found in frames.items())


__all__ = ["CHECKS", "FAILED", "INCONCLUSIVE", "KEPT_OUT", "NOT_APPLICABLE", "NOT_PERFORMED", "PASSED", "RECOVER",
           "STRICT", "WARNINGS", "Frames", "InputError", "IntegrityError", "STAND_IN_LIMIT", "UNREAD", "kept_out_text",
           "spans", "stand_ins", "stood", "summary", "words"]
