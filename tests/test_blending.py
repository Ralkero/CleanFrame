"""Results are blended in on several threads. That must never change a single sample."""

from types import SimpleNamespace

import numpy as np
import pytest

from cleanframe.media.color import YuvCodec
from cleanframe.pipeline import composite
from cleanframe.pipeline.plan import Rect


def plainly(codec, yuv, t, used, alpha, keep, pixels):
    """What 0.3 did, in one go and only for the pixels that change."""
    rgb = codec.crop_rgb(yuv, t.x, t.y, t.w, t.h)
    rgb[used] = pixels.astype(np.float32) / 255
    codec.blend(yuv, t.x, t.y, rgb, alpha, keep)


@pytest.mark.parametrize(("bits", "sub"), [(8, (2, 2)), (10, (2, 2)), (8, (2, 1)), (8, (1, 1)), (12, (2, 1))])
@pytest.mark.parametrize(("size", "protected"), [
    ((512, 300), False), ((130, 66), True), ((64, 20), False), ((1200, 1000), True)])
def test_strips_give_the_same_samples(bits, sub, size, protected):
    rng = np.random.default_rng(bits + size[0])
    codec, kind = YuvCodec(0.2126, 0.0722, False, bits, *sub), np.uint8 if bits == 8 else np.uint16
    h, w = 1080, 1920
    yuv = [rng.integers(0, 1 << bits, s, kind) for s in ((h, w), *[(h // sub[1], w // sub[0])] * 2)]
    t = Rect(40, 60, *size)
    used = rng.random((t.h, t.w)) < 0.7
    used[t.h // 3 : t.h // 2] = False  # A strip without anything.
    alpha = np.where(used, rng.random(used.shape), 0).astype(np.float32)
    alpha[rng.random(used.shape) < 0.3] = 0
    keep = ~used & (rng.random(used.shape) < 0.05) if protected else None
    pixels = rng.integers(0, 256, (np.count_nonzero(used), 3), np.uint8)
    before, one, many = yuv, [p.copy() for p in yuv], [p.copy() for p in yuv]
    plainly(codec, one, t, used, alpha, keep, pixels)
    composite._put(codec, many, SimpleNamespace(tight=t, used=used, alpha=alpha, keep=keep), pixels)
    for a, b, c in zip(one, many, before, strict=True):
        assert np.array_equal(a, b)
        assert not np.array_equal(a, c)
        assert np.array_equal(a[: 60 // sub[1]], c[: 60 // sub[1]])


def test_the_old_way_gives_the_same_samples():
    """Mixing whole rectangles instead of picked pixels."""
    rng = np.random.default_rng(1)
    codec = YuvCodec(0.2126, 0.0722, False, 8, 1, 1)
    plane = rng.integers(0, 256, (200, 300), np.uint8)
    alpha = np.where(rng.random(plane.shape) < 0.5, rng.random(plane.shape), 0).astype(np.float32)
    grey = np.repeat(rng.random((*plane.shape, 1)).astype(np.float32), 3, axis=2)
    yuv = [plane.copy(), np.full_like(plane, 128), np.full_like(plane, 128)]
    codec.blend(yuv, 0, 0, grey, alpha)
    luma = codec.kr * grey[..., 0] + (1 - codec.kr - codec.kb) * grey[..., 1] + codec.kb * grey[..., 2]
    on, want = alpha > 0, plane.copy()
    want[on] = np.clip(np.rint(plane[on] * (1 - alpha[on]) + (luma * 219 + 16)[on] * alpha[on]), 0, 255)
    assert np.array_equal(yuv[0], want)


def test_masks_drawn_in_parts_equal_masks_drawn_at_once():
    """Only what a change can affect is drawn again. After any order of changes, the picture must be complete."""
    from dataclasses import replace

    from cleanframe.desk.marks import Marks
    from cleanframe.masks import MaskDocument

    rng = np.random.default_rng(3)
    doc, marks = MaskDocument(640, 360, 10), Marks()
    screen = np.zeros((360, 640, 4), np.uint8)
    for n in range(120):
        area = None
        what = int(rng.integers(0, 9))
        x, y = int(rng.integers(0, 560)), int(rng.integers(0, 320))
        if what <= 2:
            area = doc.stroke([(x, y), (x + 60, y + 20)], 14, erase=what == 1, protect=what == 2)
        elif what == 3 and len(doc.layers) < 5:
            doc.add_layer()
        elif what == 4:
            doc.defaults = replace(doc.defaults, expand=int(rng.integers(-3, 9)), feather=int(rng.integers(0, 6)))
        elif what == 5:
            doc.current = int(rng.integers(0, len(doc.layers)))
        elif what == 6:
            doc.layers[int(rng.integers(0, len(doc.layers)))].visible ^= True
        elif what == 7:
            doc.checkpoint()
            doc.rectangle(x, y, x + 50, y + 30)
            doc.undo()
        elif what == 8:
            doc.clear()
        bx, by, bw, bh = marks.update(doc, area)
        part = np.s_[by : by + bh, bx : bx + bw]
        screen[part] = marks.data[part]  # What the graphics card gets.
        whole = Marks()
        whole.update(doc)
        assert np.array_equal(marks.data, whole.data), (n, what)
        assert np.array_equal(screen, whole.data), (n, what)


def test_whether_something_is_painted_follows_every_change():
    from cleanframe.masks import MaskDocument

    doc = MaskDocument(200, 100, 10)
    assert doc.layer.is_empty() and not doc.layer.shielded()
    doc.checkpoint()
    doc.rectangle(10, 10, 20, 20)
    assert not doc.layer.is_empty()
    doc.undo()
    assert doc.layer.is_empty()
    doc.redo()
    assert not doc.layer.is_empty()
    doc.checkpoint()
    doc.stroke([(50, 50)], 9, protect=True)
    assert doc.layer.shielded() and doc.layer.protected().any()
    doc.clear_protection()
    assert not doc.layer.shielded() and doc.layer.protected() is None
    doc.clear()
    assert doc.layer.is_empty()


def test_a_frame_prepared_ahead_is_dropped_when_the_results_change(clip):
    import time

    from PySide6.QtCore import QCoreApplication, Qt

    from cleanframe.desk.playback import Player
    from cleanframe.media import probe

    _app = QCoreApplication.instance() or QCoreApplication([])
    made, seen = [], []

    class Eager(Player):
        GUESS = True

        def prepare(self, i, frame, compositor, moving):
            made.append((i, compositor))
            return i, compositor

    def until(done):
        end = time.monotonic() + 10
        while not done():
            assert time.monotonic() < end
            time.sleep(0.005)

    player = Eager()
    player.shown.connect(seen.append, Qt.ConnectionType.DirectConnection)
    try:
        player.open(*probe(clip))
        until(lambda: (0, None) in seen)
        player.show_frame(1)
        until(lambda: (2, None) in made)
        player.show_frame(2)
        until(lambda: (2, None) in seen and (3, None) in made)
        assert made.count((2, None)) == 1, "the prepared frame was not used"
        player.set_compositor("new")
        player.show_frame(3)
        until(lambda: any(i == 3 for i, _ in seen))
        assert seen[-1] == (3, "new")
        until(lambda: (4, "new") in made)
        player.show_frame(2)
        until(lambda: seen[-1] == (2, "new"))
    finally:
        player.close()
