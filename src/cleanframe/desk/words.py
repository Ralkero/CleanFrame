"""Times, places and states in words. No Qt."""

from __future__ import annotations

from ..media import FrameIndex
from ..pipeline.resolve import AreaState, runs_of


def clock(seconds: float) -> str:
    whole = int(seconds)
    h, m, s = whole // 3600, whole // 60 % 60, whole % 60
    tail = f"{s:02d}.{int((seconds - whole) * 100):02d}"
    return f"{h}:{m:02d}:{tail}" if h else f"{m}:{tail}"


def read_time(text: str) -> float | None:
    """Seconds from ``1:02:03.5``, ``2:03``, ``12.5`` or ``12.5s``. None if it is none of these."""
    parts = text.strip().lower().removesuffix("s").strip().replace(",", ".").split(":")
    try:
        values = [float(p) for p in parts]
    except ValueError:
        return None
    if not 1 <= len(values) <= 3 or any(v < 0 for v in values) or any(v != v or v > 1e7 for v in values):
        return None
    return sum(v * 60 ** n for n, v in enumerate(reversed(values)))


def where(index: FrameIndex, spans: list[tuple[int, int]]) -> str:
    t = index.time
    shown = [f"{clock(t(a)).split('.')[0]}–{clock(t(b)).split('.')[0]}" if b - a > 1 else f"frame {a + 1}"
             for a, b in spans[:6]]
    return ", ".join(shown) + (f" and {len(spans) - 6} more" if len(spans) > 6 else "")


def area_state(layer, state: AreaState | None, index: FrameIndex, working=(), failed=()) -> tuple[str, str]:
    """An area's state and an explanation in words. States: off, empty, none, changed, part, busy, done, damaged,
    error."""
    if layer.is_empty():
        return "empty", f"{layer.name}\nNothing is painted in this area yet."
    lines = [layer.name]
    if state:
        whole = index.time(layer.stop) - index.time(layer.start)
        if state.done:
            lines.append(f"Finished: {where(index, runs_of(state.ready))} "
                         f"({whole * state.done / max(1, state.needed):.1f} of {whole:.1f} s)")
        if (half := state.some & ~state.ready).any():
            lines.append(f"Partly finished: {where(index, runs_of(half))}. The paint is in places far from each other, "
                         "and each is made on its own.")
        changed = state.changed if not state.done else ""  # An earlier version that is still here counts as done.
        if changed:
            lines.append(f"Not finished, because {changed} since its last preview. Undo brings it back.")
        for name in state.blocked:
            lines.append(f"“{name}” now touches it, so where both are active the two have to be made again "
                         "together. Lock this area to keep it as it is.")
        if state.damaged:
            lines.append(f"Damaged files: {where(index, state.damaged)}. Preview again to repair.")
    if (kept := protected_paint(layer)):
        lines.append(f"{kept:,} painted pixels are protected, so they stay as they are.")
    if layer.settings is not None:
        lines.append("Has its own settings.")
    if layer.locked:
        lines.append("Locked.")
    if not layer.enabled:
        kind = "off"
        lines.append("Switched off: left alone in previews and exports.")
    elif layer.id in working:
        kind = "busy"
    elif layer.id in failed:
        kind = "error"
        lines.append("The last attempt failed. Preview again to continue.")
    elif state is None:
        kind = "none"
    elif state.damaged:
        kind = "damaged"
    elif state.done == state.needed:
        kind = "done"
    elif (state.changed and not state.done) or state.blocked:
        kind = "changed"
    else:
        kind = "part" if state.some.any() else "none"
    return kind, "\n".join(lines)


_kept: dict[int, int] = {}  # Counting a 4K picture takes a few milliseconds, so once for each version.


def protected_paint(layer) -> int:
    """How many painted pixels the protection keeps from being removed."""
    if layer.protect is None:
        return 0
    if layer.stamp not in _kept:
        if len(_kept) > 50:
            _kept.clear()
        _kept[layer.stamp] = int(((layer.bitmap > 127) & (layer.protect > 127)).sum())
    return _kept[layer.stamp]


def scope(document) -> str:
    """Which areas the settings of the selected one belong to."""
    layer = document.layer
    sharing = sum(x.settings is None for x in document.layers)
    if layer.locked:
        return f"“{layer.name}” is locked, so its settings are fixed."
    if layer.settings is not None:
        return f"These are used for “{layer.name}” only."
    if sharing > 1:
        return f"Project defaults, shared by {sharing} areas. Areas that are already rendered keep theirs."
    return "Project defaults, also used for new areas."
