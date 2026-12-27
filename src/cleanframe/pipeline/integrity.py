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
# What is looked at, in this order. Each is a statement of its own; none follows from another.
#   source       Every frame that was asked for is in the file.
#   decoding     Reading the video brought nothing unusual (damaged pieces, frames twice or late, unknown times).
#   frames       Every frame that was given to the encoder is in the file.
#   order        The frames of the file are in order.
#   timing       The frames that are there are at their times.
#   pictures     Pictures of the file are the ones that were given to the encoder.
#   size         Size and orientation of the picture.
#   sound, subtitles, chapters
#   publication  The file was saved under its name.
CHECKS = ("source", "decoding", "frames", "order", "timing", "pictures", "size", "sound", "subtitles", "chapters",
          "publication")
FORMAT = 2  # Of the report below. 1 (up to 0.4.0-preview.3) had no "source", "decoding" and "publication".
WORST_FIRST = (FAILED, WARNINGS, INCONCLUSIVE, PASSED)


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
    untimed: int = 0  # Pictures that came without a time.
    damaged: int = 0  # Pieces of the file that the decoder refused.
    copied: bool = False  # The pictures are copied as they are stored. Nothing is decoded, so nothing is known of it.
    ended: bool = False  # Whether the source was read to the end of what was asked for.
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
        self.ended = True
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

    def odd(self) -> bool:
        """Whether the decoder gave anything but each frame once, in order, at a known time."""
        return bool(self.repeated or self.late or self.strangers or self.untimed or self.damaged)

    def measures(self) -> list[str]:
        """What was done so that there is a file at all, and would not have been done in strict mode."""
        return [key for key, used in (("missing", bool(self.missing())), ("repeated", bool(self.repeated)),
                                      ("late", bool(self.late)), ("damaged", bool(self.damaged)),
                                      ("strangers", bool(self.strangers or self.untimed))) if used]

    def report(self, checks: dict | None = None, known: list[list[int]] | None = None, **more) -> dict:
        """Everything known, as plain data: the one record of how an export went, which the engine, the queue and
        every form of the report read and none of them adds to. ``known``: what is missing, if reading ended early
        and the rest of the video was never looked at. ``more`` may bring ``evidence``: for each check, what its
        state rests on.

        What reading the source showed is decided here, from what was counted, and cannot be given from outside."""
        # Frames that reading has not come to are not missing; they are not known yet.
        missing = (self.missing() if self.ended else self.missing(self.read_to())) if known is None else known
        states = {name: NOT_PERFORMED for name in CHECKS} | (checks or {})
        strict = self.mode == STRICT
        if missing:  # In strict mode that is the end of the export; otherwise the file is made without them.
            states["source"] = FAILED if strict else WARNINGS
        elif self.ended:
            states["source"] = PASSED
        if self.odd():
            states["decoding"] = FAILED if strict and not self.ended else WARNINGS
        elif self.ended:
            states["decoding"] = NOT_APPLICABLE if self.copied else PASSED
        return {"format": FORMAT, "mode": self.mode, "state": overall(states), "first": self.start,
                "expected": self.expected,
                "written": len(self.written), "missing": missing, "missing_count": sum(b - a for a, b in missing),
                "repeated": spans(self.repeated), "late": spans(self.late), "strangers": self.strangers,
                "untimed": self.untimed, "damaged_pieces": self.damaged, "kept": spans(self.written),
                "read_to": self.read_to(), "read_to_the_end": self.ended,
                # Counted at each step. They are equal only when nothing went wrong on the way.
                "counts": {"asked_for": self.expected,
                           "decoded": len(self.written) + len(self.repeated) + len(self.late),
                           "given_to_encoder": len(self.written)},
                "recovery": {"chosen": not strict, "used": [] if strict else self.measures()},
                "copied": self.copied, "checks": states, **more}


def overall(states: dict) -> str:
    """One word for all checks: as bad as the worst of them. Passed only if each one passed or does not apply; a check
    that did not run or could not tell makes it inconclusive."""
    found = set(states.values())
    return next((s for s in (FAILED, WARNINGS) if s in found), None) or (
        PASSED if found <= {PASSED, NOT_APPLICABLE} else INCONCLUSIVE)


def published(report: dict, name: str, asked: str = "", later: bool = False) -> dict:
    """The record of an export whose file has its name now."""
    states = {**report.get("checks", {}), "publication": PASSED}
    return {**report, "checks": states, "state": overall(states),
            "publication": {"state": "published", "name": name, "asked": asked or name, "later": later}}


def unpublished(report: dict, kept: str, reason: str) -> dict:
    """The record of an export that is finished and checked and could not be given its name."""
    states = {**report.get("checks", {}), "publication": FAILED}
    return {**report, "checks": states, "state": overall(states),
            "publication": {"state": "kept", "kept_name": kept, "reason": reason}}


def _n(n: int, one: str, many: str = "") -> str:
    return f"{n:,} {one if n == 1 else many or one + 's'}"


TITLES = {"source": "Every frame asked for is in the file", "decoding": "Reading the video",
          "frames": "Every frame given to the encoder is in the file", "order": "Frames are in order",
          "timing": "Frames that are there are at their times", "pictures": "Pictures compared with what was encoded",
          "size": "Picture size and orientation", "sound": "Sound", "subtitles": "Subtitles", "chapters": "Chapters",
          "publication": "Saving the file under its name", "recovery": "Leaving out what cannot be read"}
MEASURES = {"missing": "frames that could not be read were left out",
            "repeated": "frames that came a second time were written once",
            "late": "frames that came after later ones were left out",
            "damaged": "damaged pieces of the file were passed over",
            "strangers": "pictures without a time of the video were left out"}
OLD = "This export was made by a version of CleanFrame that did not record it."


def current(report: dict, done: bool = False) -> dict:
    """A report in today's form. One written before 0.4.0-preview.4 is read for what it does say: the frames that
    are missing and what the decoder did are in it, and decide the checks it did not have; what it cannot say is
    inconclusive, and is not made up. ``done``: the job ended with its file saved, which an old report did not say
    itself. The overall state never gets better by this."""
    if report.get("format", 1) >= FORMAT:
        return report
    old = report.get("checks", {})
    states = {name: old.get(name, NOT_PERFORMED) for name in CHECKS}
    read = old.get("frames") == PASSED  # It was only looked at after the source had been read to the end.
    strict, missing = report.get("mode") != RECOVER, report.get("missing_count", 0)
    odd = bool(report.get("repeated") or report.get("late") or report.get("strangers") or report.get("damaged_pieces"))
    states["source"] = (FAILED if strict else WARNINGS) if missing else PASSED if read else NOT_PERFORMED
    states["decoding"] = (WARNINGS if read or not strict else FAILED) if odd else PASSED if read else NOT_PERFORMED
    evidence = {"old": True}
    if old.get("sound") == PASSED and report.get("sound_compared") == "with the source":
        # That version called it passed also when the sound was too quiet to measure, and did not say which.
        states["sound"] = INCONCLUSIVE
    if read:
        states["publication"] = PASSED if done else INCONCLUSIVE
    state = overall(states)
    worse = min(state, report.get("state", state), key=lambda s: WORST_FIRST.index(s) if s in WORST_FIRST else 9)
    used = [k for k, there in (("missing", missing), ("repeated", report.get("repeated")), ("late", report.get("late")),
                               ("damaged", report.get("damaged_pieces")), ("strangers", report.get("strangers")))
            if there and not strict]
    return {**report, "format": FORMAT, "from_format": report.get("format", 1), "state": worse, "checks": states,
            "untimed": 0, "read_to_the_end": read, "evidence": evidence,
            "counts": {"asked_for": report.get("expected", 0), "given_to_encoder": report.get("written", 0)},
            "recovery": {"chosen": not strict, "used": used}}


def findings(report: dict, done: bool = False, failure: str = "") -> list[dict]:
    """Each check of an export as a person reads it: ``key``, ``title``, ``state`` and ``detail``. This is the only
    place where the record is put into words, so the window, the text and the queue cannot say different things, and
    a detail never claims more than ``evidence`` holds. ``failure``: what the export said when it failed."""
    r = current(report, done)
    states, proof, counts = r["checks"], r.get("evidence") or {}, r.get("counts") or {}
    old = bool(proof.get("old"))
    asked, given, missing = r.get("expected", 0), r.get("written", 0), r.get("missing_count", 0)
    out = []

    def add(key: str, detail: str) -> None:
        state = states.get(key, NOT_PERFORMED)
        if state == NOT_PERFORMED:
            detail = "The export ended before this was looked at."
        elif state == FAILED and failure and key == "decoding":
            detail = f"{detail} {failure}".strip()  # What was counted while reading, and what came of it.
        elif state == FAILED and failure and key != "source":
            detail = failure  # What it found. The words for a check that held would only contradict it.
        out.append({"key": key, "title": TITLES[key], "state": state, "detail": detail})

    # -- what reading the source showed
    if missing:
        ended = "" if r.get("read_to_the_end") else " The rest of the video was not read."
        add("source", f"{asked - missing:,} of {_n(asked, 'frame')} asked for. {words(r['missing'], 12).capitalize()} "
                      f"could not be read and {'is' if missing == 1 else 'are'} not in the file.{ended}")
    else:
        add("source", f"All {_n(asked, 'frame')} asked for, counted as the video was read.")
    odd = []
    if r.get("damaged_pieces"):
        n = r["damaged_pieces"]
        odd.append(f"{_n(n, 'damaged piece')} of the file {'was' if n == 1 else 'were'} refused by the decoder"
                   + ("" if missing else "; every frame asked for came all the same"))
    for key, what in (("repeated", "came a second time"), ("late", "came after later ones")):
        if r.get(key):
            odd.append(f"{words(r[key])} {what}")
    for key, what in (("strangers", "with a time that is none of the video's"), ("untimed", "without a time")):
        if r.get(key):
            odd.append(f"{_n(r[key], 'picture')} came {what}")
    add("decoding", ("; ".join(odd).capitalize() + ".") if odd else
        "The pictures were copied as they are stored, without decoding them, so nothing is known of how they decode. "
        "The file's own list of pictures names each frame once." if r.get("copied") else
        "Each frame came once, in order, at a time of the video, and no piece of the file was refused.")
    # -- what looking at the finished file showed
    in_file = counts.get("in_file")
    how = {"packets": " The file's list of pictures was read whole. Its codec stores them in the order they are "
                      "shown in, so nothing had to be decoded for this.",
           "decoded": " Every picture of the file was decoded for this, and they came in that order."}.get(
        (proof.get("order") or {}).get("method"), "")
    if old:
        # What those versions looked at: a list with each time once and in order. A picture that was in the file
        # twice would not have shown in it, so no more is said than that.
        add("frames", f"{_n(given, 'frame')} given to the encoder; the list of frames of the file had as many, as the "
                      "version that made it counted them.")
        add("order", "As the version that made it recorded: the times in the list of frames of the file go up. That "
                     "list could not show a picture that is stored twice.")
    else:
        add("frames", f"{_n(given, 'frame')} given to the encoder" + (
            f", {in_file:,} counted in the file." if in_file is not None else "; the file has as many."))
        add("order", "The time of every frame of the file was looked at: each has one of its own." + how)
    add("timing", (f"The time of every frame was compared with the source: the largest difference is "
                   f"{r['timing_ms']} ms." if "timing_ms" in r else "")
        + (" Frames that are missing leave a gap; nothing moved up." if missing else ""))
    looked = r.get("pictures_compared", 0)
    if states.get("pictures") == NOT_APPLICABLE:
        add("pictures", "The pictures were copied as they are in the video, not made again, so there is nothing to "
                        "compare.")
    else:
        add("pictures", (f"A sample: {looked:,} of {_n(given, 'picture')} "
                         f"{'was' if looked == 1 else 'were'} compared, the first and the last among them"
                         + ("." if looked >= given else f". The other {given - looked:,} were not looked at."))
            if looked else "")
    add("size", "Read from the finished file.")
    # -- the other tracks
    sound = proof.get("sound") or {}
    if states.get("sound") == NOT_APPLICABLE:
        add("sound", "There is none in this video.")
    elif old and states.get("sound") == INCONCLUSIVE:
        add("sound", "This export was made by a version of CleanFrame that did not record whether the sound could "
                     "be measured against the source.")
    elif sound.get("kind") == "measured":
        quiet = sound.get("unmeasured", 0)
        add("sound", f"Listened to at {_n(sound.get('places', 0), 'place')} and compared with the source: at most "
                     f"{sound.get('worst_ms', 0):.0f} ms apart." + (
            f" {_n(quiet, 'track')} could not be measured: {'it is' if quiet == 1 else 'they are'} silent where "
            "CleanFrame listened, in the video too." if quiet else "") + " No piece reaches out of the range.")
    elif sound.get("kind") == "silent":
        add("sound", "Its timing could not be measured: it is silent where CleanFrame listened, in the video too. "
                     "Its pieces lie within the range.")
    else:
        add("sound", f"Copied piece by piece. The pieces were counted in the file ({sound.get('pieces', 'as many')}); "
                     "it was not listened to." if sound or not old else
            f"Compared {r.get('sound_compared') or 'by counting its pieces'}.")
    subtitles = proof.get("subtitles") or {}
    if states.get("subtitles") == NOT_APPLICABLE:
        add("subtitles", "There are none in this video, or they were not asked for.")
    else:
        add("subtitles", "The tracks are there, with at least as many pieces as were copied"
            + (f" ({subtitles['pieces']})" if subtitles.get("pieces") else "") + ". That was counted; what they say "
            "was not compared." + (" No subtitle reaches out of the range." if subtitles.get("range") else ""))
    if states.get("chapters") == NOT_APPLICABLE:
        add("chapters", "There are none in this video.")
    else:
        add("chapters", f"{_n(proof.get('chapters', 0), 'chapter')}, counted in the file." if "chapters" in proof
            else "Counted in the file.")
    # -- its name
    saved = r.get("publication") or {}
    if saved.get("state") == "kept":
        add("publication", f"The file is finished and checked, and could not be given its name: "
                           f"{saved.get('reason') or 'the reason was not recorded'}. It was kept as "
                           f"“{saved.get('kept_name', '')}”.")
    elif states.get("publication") == PASSED:
        add("publication", ("Saved later, without making anything again. " if saved.get("later") else "") + (
            f"Saved as “{saved['name']}”" + (f", because there already was a “{saved['asked']}”."
                                              if saved.get("asked") and saved["asked"] != saved["name"] else ".")
            if saved.get("name") else "The job ended with the file saved."))
    else:
        add("publication", OLD if old else "")
    # -- and what it took
    recovery = r.get("recovery") or {}
    if not recovery.get("chosen"):
        out.append({"key": "recovery", "title": TITLES["recovery"], "state": NOT_APPLICABLE,
                    "detail": "Not chosen for this export: every frame had to be there."})
    elif recovery.get("used"):
        out.append({"key": "recovery", "title": TITLES["recovery"], "state": WARNINGS,
                    "detail": "Chosen, and used: " + "; ".join(
                        (f"{_n(missing, 'frame')} of the source could not be read and "
                         f"{'is' if missing == 1 else 'are'} not in the file: {words(r['missing'], 12)}")
                        if m == "missing" else MEASURES[m] for m in recovery["used"]) + "."})
    else:
        out.append({"key": "recovery", "title": TITLES["recovery"], "state": PASSED, "detail":
                    "Chosen, and not needed: the file's own list of pictures names every frame once. The pictures "
                    "were copied without decoding them." if r.get("copied") else
                    "Chosen, and not needed: every frame came once, in order, and nothing was refused."})
    return out


def headline(report: dict | None, done: bool = True) -> str:
    """One line for a finished export, in the list of jobs. Empty if every check passed."""
    if not report:
        return ""
    r = current(report, done)
    if r.get("missing_count"):
        return "Saved with frames missing"
    return {WARNINGS: "Saved, with warnings", INCONCLUSIVE: "Saved; not everything could be checked",
            FAILED: "Not as it should be"}.get(r.get("state"), "")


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
    if report.get("damaged_pieces"):
        n = report["damaged_pieces"]
        out.append(f"{_n(n, 'damaged piece')} of the video {'was' if n == 1 else 'were'} refused by the decoder"
                   + ("." if report.get("missing_count") else "; every frame still came."))
    odd = report.get("strangers", 0) + report.get("untimed", 0)
    if odd:
        out.append(f"{_n(odd, 'picture')} came without a time of the video and {'was' if odd == 1 else 'were'} left "
                   "out.")
    unsure = [TITLES[k].lower() for k, v in (report.get("checks") or {}).items() if v == INCONCLUSIVE and k in TITLES]
    if unsure and report.get("format", 1) >= FORMAT:
        out.append(f"Could not be checked: {', '.join(unsure)}.")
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
