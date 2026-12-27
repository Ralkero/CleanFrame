"""Which frames a preview covers, and what is said about it afterwards. No Qt."""

from __future__ import annotations

from ..media import FrameIndex
from ..pipeline.integrity import stood

Range = tuple[int, int]


def around(index: FrameIndex, position: int, seconds: float, layers: list) -> Range:
    """The range a clip preview covers: around the playhead, at its full length even near either end."""
    half = seconds / 2
    low, high = (index.time(f) for f in (min(x.start for x in layers), max(x.stop for x in layers)))
    middle = min(max(index.time(position), low + half), max(low + half, high - half))
    return index.at_time(max(0.0, middle - half)), index.at_time(middle + half) + 1


def under(previews: list[Range], position: int) -> Range | None:
    """The newest preview under the playhead."""
    return next((r for r in reversed(previews) if r[0] <= position < r[1]), None)


def clip(index: FrameIndex, position: int, seconds: float, layers: list, previews: list[Range]) -> Range:
    again, new = under(previews, position), around(index, position, seconds, layers)
    # Inside an earlier preview of this length, stay with it: the point is usually to see it with a change.
    return again if again and abs((again[1] - again[0]) - (new[1] - new[0])) <= 2 else new


def limited(ranges: list[Range], layers: list) -> list[Range]:
    """Only where these areas are active."""
    low, high = min(x.start for x in layers), max(x.stop for x in layers)
    return [(max(a, low), min(b, high)) for a, b in ranges if max(a, low) < min(b, high)]


def added(previews: list[Range], ranges: list[Range]) -> list[Range]:
    """With new ones. One that covers earlier ones takes their place."""
    for r in ranges:
        previews = [p for p in previews if not (r[0] <= p[0] and p[1] <= r[1])] + [r]
    return previews


def neighbour(previews: list[Range], position: int, way: int) -> int | None:
    """Where the previous (-1) or next (1) preview begins."""
    starts = sorted({a for a, _ in previews if (a > position if way > 0 else a < position)})
    return (starts[0] if way > 0 else starts[-1]) if starts else None


def report(reply: dict, quick: bool, loops: bool = True) -> str:
    s = reply["summary"]
    repeats = " It repeats so you can judge how steady it looks." if loops else ""
    took = f"Done in {max(1, reply['seconds']):.0f} s{' on the processor' if reply['device'] == 'cpu' else ''}. "
    if quick:
        text = took + ("This is one frame only, and not kept for the export. Preview a clip to see how steady it "
                       "looks in motion.")
    elif not s["runs_rendered"]:
        text = f"{s['message']}{repeats}"
    else:
        text = took
        if s["frames_reused"]:
            text += f"{s['frames_reused']} finished frames were reused and {s['frames_rendered']} rendered."
        text = f"{text.rstrip()}{repeats} Press C to compare with the original."
    if told := stood(s.get("stand_ins") or []):
        text += f" ⚠ {told}"
    if s["scale"] < 1:
        text += (f" The area is large, so it was rebuilt at {s['scale']:.0%} resolution to fit in memory "
                 "and may look softer. If other programs were using the graphics card, close them, clear this "
                 "area's results and preview again.")
    return text


def unfinished(found, preview: Range | None) -> str:
    """What the last preview leaves out, in words."""
    if not preview or not found.areas:
        return ""
    names = [f"“{n}”" for n in found.missing(*preview)]
    if not names:
        return ""
    have = found.overall[preview[0] : preview[1]].max(initial=0) > 1
    text = f"{' and '.join(names)} {'is' if len(names) == 1 else 'are'} not finished in the last preview."
    return text + (" Preview again to add the missing part; the rest is kept." if have else
                   " Preview again to see the new result.")


def incomplete(reply: dict) -> bool:
    """Whether an export was saved although frames of the source are not in it."""
    return bool((reply.get("integrity") or {}).get("missing_count"))


def qualified(reply: dict) -> str:
    """What has to be said of a saved export besides "saved", as its own record has it: frames missing, other
    warnings, or checks that could not tell. Empty if every check passed."""
    from ..pipeline.integrity import headline

    return headline(reply.get("integrity"))


def exported(reply: dict, clock) -> str:
    detail = f"{reply['size'] / 1e6:,.1f} MB, {reply['frames']} frames, finished in {clock(reply['seconds'])}."
    summary = reply.get("summary") or {}
    if summary.get("frames_reused"):
        detail += (f"\n{summary['frames_reused']:,} repaired frames were already finished and "
                   f"{summary['frames_rendered']:,} were rendered.")
    if "again" in (sound := reply.get("sound", "")):  # Everything else is as it should be, so no need to say it.
        detail += f"\n{sound}"
    if told := stood(summary.get("stand_ins") or []):
        detail += f"\n⚠ {told}"
    return detail + ("\n\n" + "\n".join(reply["notes"]) if reply["notes"] else "")
