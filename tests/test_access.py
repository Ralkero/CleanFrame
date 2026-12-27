"""The new window without a mouse, without sight, and with weak eyes."""

import json
from pathlib import Path

import pytest

ASSETS = Path(__file__).parents[1] / "src/cleanframe/quick/assets"


def light(colour: str) -> float:
    parts = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in parts)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    x, y = sorted((light(a), light(b)))
    return (y + 0.05) / (x + 0.05)


def test_every_text_can_be_read_on_every_surface():
    """4.5 to 1 for text and 3 to 1 for symbols and focus marks, as the guidelines for web pages (WCAG AA) say."""
    c = json.loads((ASSETS / "tokens.json").read_text("utf-8"))["color"]
    surfaces = ("back", "panel", "raised")
    weak = {f"{ink} on {on}": round(contrast(c[ink], c[on]), 2)
            for ink in ("text", "text2", "text3", "warn", "error", "done", "busy") for on in surfaces
            if contrast(c[ink], c[on]) < 4.5}
    weak |= {f"accent on {on}": round(contrast(c["accent"], c[on]), 2) for on in (*surfaces, "accent_dim")
             if contrast(c["accent"], c[on]) < 3}
    weak |= {f"{a} on {b}": round(contrast(c[a], c[b]), 2) for a, b in (
        ("on_accent", "accent"), ("text", "accent_dim"), ("text", "hover"), ("text2", "accent_dim"),
        ("text2", "hover")) if contrast(c[a], c[b]) < 4.5}
    assert not weak


def walk(d, key: str, most: int = 200) -> list:
    """Every control that gets the keyboard, one after the other, until the first one comes again."""
    seen = []
    for _ in range(most):
        d.key(key)
        item = d.window.activeFocusItem()
        if seen and item is seen[0]:
            return seen
        assert item not in seen, f"{item.objectName()} catches the keyboard: {[i.objectName() for i in seen]}"
        seen.append(item)
    raise AssertionError("The walk does not end")


@pytest.mark.parametrize("key", ["Shift+Tab", "Tab"])
def test_every_control_can_be_reached_and_is_named_without_a_mouse(desk, clip, key):
    from PySide6.QtGui import QAccessible

    d = desk(clip)
    d.click(d.at(5, 5))  # The picture has the keyboard, as after opening a video.
    d.key("Ctrl+Z")
    if key == "Tab":  # From the picture this key hides the panels, everywhere else it goes on.
        d.key("Shift+Tab")
    seen = walk(d, key)
    names = {i.objectName() for i in seen}
    for needed in ("main menu", "export", "tool.brush", "tool.protect", "preview", "play", "queue", "time",
                   "Expansion number", "Feathering number", "zoom.in", "masks", "undo"):
        item = d.find(needed)
        assert needed in names or not item.isEnabled(), f"{needed} cannot be reached: {sorted(names)}"
    for item in seen:
        spoken = QAccessible.queryAccessibleInterface(item)
        assert spoken is not None and spoken.isValid(), item.objectName()
        assert spoken.text(QAccessible.Text.Name).strip(), \
            f"{item.objectName() or item.metaObject().className()} has no name for screen readers"


def test_the_keyboard_can_be_seen_and_works(desk, clip):
    d = desk(clip)
    d.click(d.at(5, 5))
    d.key("Ctrl+Z")

    def place(item):
        a = d.place(item, 0, 0).toPoint()
        return a.x() - 2, a.y() - 2, round(item.width()) + 4, round(item.height()) + 4

    d.key("Shift+Tab")
    first = item = d.window.activeFocusItem()
    same, compared = [], 0
    d.spin(0.12)
    now = d.window.grabWindow()
    while True:
        where, before = place(item), now
        d.key("Tab")
        d.spin(0.1)
        now = d.window.grabWindow()
        if place(item) == where and item.objectName() != "picture":  # Otherwise it scrolled away.
            compared += 1
            if before.copy(*where) == now.copy(*where):
                same.append(item.objectName() or item.metaObject().className())
        item = d.window.activeFocusItem()
        if item is first:
            break
    assert compared > 40, compared
    assert not same, f"Nothing shows that these have the keyboard: {same}"
    while d.window.activeFocusItem().objectName() != "tool.eraser":
        d.key("Tab")
    d.key("Space")
    assert d.s.tools.tool == "eraser" and not d.s.play.playing


def test_keys_go_on_working_while_the_queue_is_open(desk, clip):
    d = desk(clip)
    d.click(d.at(5, 5))
    d.key("Ctrl+Z")
    d.key("Ctrl+J")
    d.spin(0.3)
    panel = d.find("queue panel")
    d.key("E")
    d.key("Right")
    assert d.s.tools.tool == "eraser" and d.s.play.position == 1
    before = d.s.edit.document.layer.bitmap.copy()
    d.s.tools.tool = "brush"
    d.click(panel, 30, 12)  # Not a click on the picture behind it.
    d.wheel(d.place(panel, 30, 12), 3)
    assert (d.s.edit.document.layer.bitmap == before).all() and d.s.view.isFitted
    d.key("Ctrl+M")
    d.spin(0.2)
    d.key("Return")
    assert [m["frame"] for m in d.s.line.markers] == [1]
    d.key("Ctrl+J")
    d.spin(0.2)
    assert not d.there("queue panel")


def test_words_that_nothing_else_says_can_be_read_out(desk, clip):
    d = desk(clip)
    from PySide6.QtGui import QAccessible

    def told(at, out):
        for n in range(at.childCount()):
            child = at.child(n)
            if child and not child.state().invisible:
                if child.role() == QAccessible.Role.StaticText:
                    out.append(child.text(QAccessible.Text.Name))
                told(child, out)
        return out

    d.key("Ctrl+J")
    d.spin(0.2)
    found = told(QAccessible.queryAccessibleInterface(d.window), [])
    assert any("426 × 240" in x for x in found) and "of 50" in found
    assert any(x.startswith("Nothing is running") for x in found), found


def test_all_keys_are_in_the_documents(desk):
    """The table in docs/ui/USING.md. If this fails, it prints the right lines."""
    groups: dict[str, list[str]] = {}
    for c in desk().s.cmd.all.values():
        if c.keys:
            groups.setdefault(c.group, []).append(f"{c.title.rstrip('…')} {' or '.join(f'`{k}`' for k in c.keys)}")
    text = (Path(__file__).parents[1] / "docs" / "ui" / "USING.md").read_text("utf-8")
    lines = [f"| **{group}** | {'; '.join(rows)} |" for group, rows in groups.items()]
    assert not [line for line in lines if line not in text], "\n".join(lines)
