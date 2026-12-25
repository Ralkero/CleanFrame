"""Changing the settings of areas without spoiling what is finished. No Qt."""

from __future__ import annotations

from ..masks import AreaSettings, MaskDocument, RefineSettings

PRECISION = {"expand": 1, "feather": 1, "context": 1.0, "window": 0}  # Keeps hair and line art close to the paint.


def usual(height: int) -> dict:
    r = RefineSettings.for_height(height)
    return {"expand": r.expand, "feather": r.feather, "context": 1.0, "window": 0}


def change_settings(document: MaskDocument, now: AreaSettings, finished) -> list[str]:
    """Give the selected area these settings. ``finished(area_id)`` says whether an area has results.

    Without settings of its own, the defaults change for it and for new areas. Other areas with finished results keep
    what they had: adjusting the second watermark must not undo the first. Returns their names.
    """
    document.checkpoint()
    layer, kept = document.layer, []
    if layer.settings is not None:
        layer.settings = now
        return []
    for other in document.layers:
        if other is not layer and other.settings is None and finished(other.id):
            other.settings = document.defaults
            kept.append(other.name)
    document.defaults = now
    return kept


def kept_text(names: list[str]) -> str:
    quoted = " and ".join(f"“{n}”" for n in names)
    return (f"{quoted} {'keeps its' if len(names) == 1 else 'keep their'} settings, because finished results use them."
            if names else "")


def share_settings(document: MaskDocument) -> None:
    """The selected area's settings for all that are not locked."""
    now = document.settings_of(document.layer)
    document.checkpoint()
    document.defaults = now
    for layer in document.layers:
        if not layer.locked:
            layer.settings = None


def lock(document: MaskDocument, i: int, on: bool) -> None:
    """A lock also fixes the settings, so that changing the project's defaults cannot reach a finished area."""
    layer = document.layers[i]
    if on and layer.settings is None:
        layer.settings = document.defaults
    layer.locked = on
