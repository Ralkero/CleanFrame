"""Compares what the new window really shows, pixel by pixel, with what NumPy says it should show.

    python tools/hidden_desktop.py python tools/check_pixels.py [--software] [--stale]

State can be right while the screen is wrong: a prototype once showed the last frame after a step, with the right frame
number beside it. So this reads the drawn window back. ``--software`` uses Windows' own renderer (WARP), for computers
without a graphics card. ``--stale`` leaves the last picture on screen once, to see that this is noticed. The last line
is JSON with every check that ran, so a run that ended early cannot pass.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import traceback
from pathlib import Path

if "--software" in sys.argv:
    os.environ["QSG_RHI_PREFER_SOFTWARE_RENDERER"] = "1"
HOME = tempfile.TemporaryDirectory(prefix="cleanframe-pixels-", ignore_cleanup_errors=True)
os.environ.update(CLEANFRAME_HOME=HOME.name, HIP_VISIBLE_DEVICES="-1", CUDA_VISIBLE_DEVICES="-1")
sys.path.insert(0, str(Path(__file__).parent))

import av  # noqa: E402
import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PySide6.QtCore import QPointF, QRectF  # noqa: E402
from PySide6.QtGui import QColor, QImage  # noqa: E402
from quick_driver import Driver  # noqa: E402

from cleanframe.masks import refined  # noqa: E402
from cleanframe.media import FrameReader, probe  # noqa: E402
from cleanframe.media.color import YuvCodec, planes, to_planar  # noqa: E402

W, H, FRAMES = 320, 180, 12
AROUND = np.array([0.039, 0.047, 0.063])
BOX = (104, 62, 216, 112)  # What gets painted.


def make(path: Path, form: str, seed: int) -> Path:
    """Every frame looks different everywhere, so that a wrong or old one cannot pass."""
    ys, xs = np.mgrid[0:H, 0:W].astype(np.float32)
    with av.open(str(path), "w") as out:
        s = out.add_stream("ffv1", rate=24)
        s.width, s.height, s.pix_fmt = W, H, form
        for n in range(FRAMES):
            t = seed * 1.7 + n * 0.9
            rgb = np.stack([127 + 110 * np.sin(xs / 17 + t), 127 + 110 * np.sin(ys / 13 - t),
                            127 + 110 * np.sin((xs + ys) / 23 + 2 * t)], -1).astype(np.uint8)
            cv2.putText(rgb, f"CAPTION {n}", (112, 96), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
            out.mux(s.encode(av.VideoFrame.from_ndarray(rgb, "rgb24").reformat(format=form)))
        out.mux(s.encode())
    return path


def colours(frame) -> np.ndarray:
    frame = to_planar(frame)
    return YuvCodec.for_frame(frame).crop_rgb(planes(frame), 0, 0, W, H)


class Check:
    def __init__(self) -> None:
        self.done: list[str] = []
        self.wrong: list[str] = []
        self.d = d = Driver((1280, 860))
        self.s = d.s
        self.api = d.window.rendererInterface().graphicsApi().name

    def screen(self) -> np.ndarray:
        """The video's part of the window as it is now, without waiting for anything that might repair it."""
        image = self.d.window.grabWindow().convertToFormat(QImage.Format.Format_RGB888)
        full = np.frombuffer(image.constBits(), np.uint8).reshape(image.height(), image.bytesPerLine())
        full = full[:, : image.width() * 3].reshape(image.height(), image.width(), 3)
        v, item = self.s.view, self.d.find("picture")
        at = item.mapToScene(QPointF(0, 0))
        x, y = round(at.x() * v.ratio), round(at.y() * v.ratio)
        return full[y : y + round(v.h * v.ratio), x : x + round(v.w * v.ratio)] / 255

    def grid(self, shape, pane: int | None = None):
        """For each pixel of the screen: which pixel of the video is there, and whether there is one."""
        v, o = self.s.view, self.s.view.origin()
        step = 1 / (v.zoom * v.ratio)
        ys, xs = np.mgrid[0 : shape[0], 0 : shape[1]] + 0.5
        if pane:
            xs = np.where(xs >= pane, xs - pane, xs)
        x, y = np.floor(o.x() + xs * step).astype(int), np.floor(o.y() + ys * step).astype(int)
        inside = (x >= 0) & (y >= 0) & (x < W) & (y < H)
        return np.clip(x, 0, W - 1), np.clip(y, 0, H - 1), inside

    def compare(self, name: str, got: np.ndarray, want: np.ndarray, where: np.ndarray | None = None,
                allowed: float = 2.6 / 255) -> None:
        self.done.append(name)
        off = np.abs(got - want).max(-1)
        if where is not None:
            off = np.where(where, off, 0)
        assert (where is None or np.count_nonzero(where) > 20000), f"{name}: nearly nothing was compared"
        if (n := np.count_nonzero(off > allowed)):
            y, x = np.unravel_index(off.argmax(), off.shape)
            self.wrong.append(f"{name}: {n} of {off.size} pixels differ, most by {off.max() * 255:.0f} at {x},{y}")
            for kind, a in (("got", got), ("want", want)):
                Path("build/pixels").mkdir(parents=True, exist_ok=True)
                cv2.imwrite(f"build/pixels/{name.replace(' ', '-').replace(':', '')}-{kind}.png",
                            (np.clip(a, 0, 1)[..., ::-1] * 255).astype(np.uint8))

    def picture(self, name: str, want: np.ndarray, **more) -> None:
        """The whole visible part shows this picture of the video."""
        got = self.screen()
        x, y, inside = self.grid(got.shape)
        full = np.where(inside[..., None], want[y, x], AROUND)
        self.compare(name, got, full, self.free(got.shape), **more)

    def free(self, shape) -> np.ndarray:
        """Without the notes, lines and handles that the window puts on top of the picture."""
        out = np.ones(shape[:2], bool)
        r, picture = self.s.view.ratio, self.d.find("picture")
        for top in picture.parentItem().childItems():
            if top.objectName() in ("picture", "video") or not top.isVisible():
                continue
            for item in self.d.items(top):
                if item.width() * item.height() > 40000:  # Frames around something. Their edges are not compared.
                    continue
                box = item.mapRectToItem(picture, QRectF(0, 0, item.width(), item.height()))
                a, b = max(0, int((box.x() - 3) * r)), max(0, int((box.y() - 3) * r))
                out[b : int((box.bottom() + 3) * r) + 1, a : int((box.right() + 3) * r) + 1] = False
        return out

    # -- the checks
    def run(self) -> None:
        d, s = self.d, self.s
        folder = Path(HOME.name)
        first = make(folder / "a.mkv", "yuv420p", 1)
        d.open(first)
        d.move(QPointF(2, 2))
        s.prefs.set("mask_opacity", 0.5)
        reader = FrameReader(*probe(first), 1)
        frames = [reader.frame(i) for i in range(FRAMES)]
        raw = [colours(f) for f in frames]
        s.view.setPercent(400)
        d.spin(0.2)
        for i in (0, 1, 2, 3, 7, 6, 5, 11, 0):  # Steps, jumps and back: each must be on screen, not only in the state.
            s.play.seek(i)
            d.until(lambda i=i: s.shown.index == i and s.play.position == i, 10, f"frame {i}")
            d.app.processEvents()
            self.picture(f"frame {i}", raw[i])

        # Results of a real reconstruction, of the frames 2 to 5.
        s.play.seek(3)
        s.edit.document.rectangle(*BOX)
        s.edit.edited()
        s.edit.setValue("expand", 3)
        s.edit.setValue("feather", 4)
        s.edit.setValue("backend", "opencv")
        s.prefs.set("autoplay", False)
        d.settle()
        s.cmd.run("preview.frame")
        d.until(lambda: s.shown.done and s.shown.index == 3, 60, "a repaired frame")
        d.settle()
        s.view.masks = "none"
        clean = colours(s.work.found.compositor.apply(reader.frame(3), 3).frame)
        assert np.abs(clean - raw[3]).max() > 0.3
        for mode, want in (("cleaned", clean), ("original", raw[3])):
            s.view.compare = mode
            d.spin(0.1)
            self.picture(mode, want)
        s.view.compare = "cleaned"
        s.view.hold(True)
        d.spin(0.1)
        self.picture("held original", raw[3])
        s.view.hold(False)
        for gain in (1, 4):
            s.view.compare = "difference"
            s.view.setGain(gain)
            d.spin(0.1)
            self.picture(f"difference x{gain}", np.clip(np.abs(clean - raw[3]) * gain, 0, 1),
                         allowed=(1.5 + 1.5 * gain) / 255)
        self.compared(raw[3], clean)
        self.masks(raw[3])
        self.lens(raw[3])

        # A stroke is sent to the graphics card in part, and so is its undoing.
        s.view.masks = "effective"
        doc = s.edit.document
        s.tools.tool = "brush"
        doc_before = doc.layer.bitmap.copy()
        d.drag([d.at(120, 130), d.at(200, 140)])
        d.move(QPointF(2, 2))
        d.spin(0.2)
        assert (doc.layer.bitmap != doc_before).any(), "the stroke painted nothing"
        self.mask_view("effective after a stroke", "effective", raw[3])
        d.key("Ctrl+Z")
        d.move(QPointF(2, 2))
        d.spin(0.2)
        assert (doc.layer.bitmap == doc_before).all(), "the stroke is still there"
        self.mask_view("effective after undo", "effective", raw[3])

        # Other kinds of video in the same window need other textures.
        s._dirty = False
        for n, form in enumerate(("yuv420p10le", "yuv444p", "yuv422p10le", "yuv420p")):
            path = make(folder / f"{form}.mkv", form, n + 5)
            d.open(path)
            s.view.setPercent(400)
            s.view.compare, s.view.masks = "cleaned", "all"
            d.move(QPointF(2, 2))
            d.spin(0.2)
            r = FrameReader(*probe(path), 1)
            self.picture(f"{form}: first", colours(r.frame(0)))
            s.play.seek(4)
            d.until(lambda: s.shown.index == 4, 10, "frame 4")
            d.app.processEvents()
            self.picture(f"{form}: fifth", colours(r.frame(4)))
            r.close()
            s._dirty = False
        reader.close()

    def compared(self, raw: np.ndarray, clean: np.ndarray) -> None:
        d, v = self.d, self.s.view
        for mode in ("split", "stack", "side"):
            v.compare = mode
            v.split = 0.4
            v.setPercent(400)
            d.spin(0.15)
            got = self.screen()
            h, w = got.shape[:2]
            ys, xs = np.mgrid[0:h, 0:w] + 0.5
            half = w // 2 if mode == "side" else None
            x, y, inside = self.grid(got.shape, half)
            line = v.split * (h if mode == "stack" else w)
            second = xs >= half if half else (ys if mode == "stack" else xs) >= line
            want = np.where(inside[..., None], np.where(second[..., None], clean[y, x], raw[y, x]), AROUND)
            where = self.free(got.shape)
            edge = np.abs((ys if mode == "stack" else xs) - (half or line)) > 4  # The line and its handle.
            self.compare(mode, got, want, where & edge)
        v.compare = "cleaned"

    def expected_masks(self, view: str, raw: np.ndarray) -> np.ndarray:
        """Written from the description of the views, not from the shader."""
        s, doc = self.s, self.s.edit.document
        paint = doc.layer.bitmap > 127
        kept = doc.layer.protected()
        made = refined(paint, doc.settings_of(doc.layer).refine, kept)
        others = np.zeros(paint.shape, bool)
        for layer in doc.layers:
            if layer is not doc.layer:
                others |= layer.bitmap > 127
        others &= (made.alpha == 0) & ~(kept if kept is not None else np.zeros(paint.shape, bool))
        c = QColor(s.prefs.get("color_other"))
        other = np.array([c.redF(), c.greenF(), c.blueF()])
        if view == "blend":
            return np.where(others[..., None], other, np.ceil(made.alpha * 255)[..., None] / 255)
        colour = {}
        for name in ("paint", "expand", "feather", "protect"):
            c = QColor(s.prefs.get(f"color_{name}"))
            colour[name] = np.array([c.redF(), c.greenF(), c.blueF()])
        opacity, shield = s.prefs.get("mask_opacity"), s.prefs.get("shield_opacity")
        core, alpha = made.core, np.ceil(made.alpha * 255) / 255
        soft = (alpha > 0) & ~core
        none = np.zeros(paint.shape)
        kept = np.zeros(paint.shape, bool) if kept is None else kept
        a = {"paint": none, "expand": none, "feather": none, "protect": none}
        if view == "all":
            a = {"protect": np.where(kept, shield, 0), "paint": np.where(paint & ~kept, opacity, 0),
                 "expand": np.where(core & ~paint, opacity, 0),
                 "feather": np.where(soft & ~kept & ~paint, opacity * (0.35 + 0.65 * alpha), 0)}
        elif view == "paint":
            a["paint"] = np.where(paint, opacity, 0)
        elif view == "expanded":
            a["expand"] = np.where(core, opacity, 0)
        elif view == "feather":
            a["feather"] = np.where(soft, opacity * (0.4 + 0.6 * alpha), 0)
        elif view == "effective":
            a["paint"] = np.where(alpha > 0, opacity, 0)
        if view in ("all", "effective"):
            a["other"], colour["other"] = np.where(others, 0.7 * opacity, 0), other
        elif view == "protected":
            a["protect"] = np.where(kept, shield, 0)
        out = np.clip(raw, 0, 1)
        for name, strength in a.items():
            out = out * (1 - strength[..., None]) + colour[name] * strength[..., None]
        return out

    def mask_view(self, name: str, view: str, raw: np.ndarray) -> None:
        self.s.view.masks = view
        self.s.view.compare = "original"
        self.d.spin(0.15)
        self.picture(name, self.expected_masks(view, raw))

    def masks(self, raw: np.ndarray) -> None:
        s = self.s
        s.edit.document.stroke([(150, 70), (170, 104)], 13, protect=True)
        s.edit.edited()
        self.d.settle()
        for view in ("all", "paint", "expanded", "feather", "effective", "blend", "protected"):
            self.mask_view(f"mask view: {view}", view, raw)
        s.prefs.set("color_paint", "#3366FF")
        self.mask_view("another colour", "effective", raw)
        # A second area, partly over the first one. Its paint is shown in the colour of the others.
        s.cmd.run("area.add")
        s.edit.document.rectangle(120, 60, 180, 90)
        s.edit.edited()
        self.d.settle()
        for view in ("all", "effective", "blend", "paint"):
            self.mask_view(f"two areas: {view}", view, raw)

    def lens(self, raw: np.ndarray) -> None:
        d, v = self.d, self.s.view
        v.masks, v.compare = "none", "original"
        d.move(d.at(160.5, 90.5))
        v.set_lens(True, zoom=8, grid=False)
        d.spin(0.2)
        box, r = v.lens_box(), v.ratio
        got = self.screen()
        cx, cy, half = box.center().x() * r, box.center().y() * r, box.width() / 2 * r
        ys, xs = np.mgrid[0 : got.shape[0], 0 : got.shape[1]] + 0.5
        inside = (np.abs(xs - cx) < half - 3) & (np.abs(ys - cy) < half - 3)
        there = v.shown_at(v.pointer.x(), v.pointer.y())
        fx, fy = there.x() + (xs - cx) / v.lens_zoom, there.y() + (ys - cy) / v.lens_zoom
        # Where a place falls exactly between two pixels, rounding decides.
        sure = (np.abs(fx - np.round(fx)) > 1e-3) & (np.abs(fy - np.round(fy)) > 1e-3)
        x, y = np.clip(np.floor(fx), 0, W - 1).astype(int), np.clip(np.floor(fy), 0, H - 1).astype(int)
        self.compare("magnifier", got, raw[y, x], inside & sure & self.free(got.shape))
        v.set_lens(False)
        d.move(QPointF(2, 2))


def stale() -> None:
    """Break the drawing on purpose: frame 2 is never sent to the graphics card."""
    from cleanframe.quick.video import Renderer

    draw = Renderer.render

    def broken(self, cb):
        if self.item.shown is not None and self.item.shown.index == 2 and self.uploaded >= 0:
            self.uploaded = self.item.shown.serial
        draw(self, cb)

    Renderer.render = broken


def main() -> int:
    if "--stale" in sys.argv:
        stale()
    check, error = Check(), ""
    try:
        check.run()
    except Exception:
        error = traceback.format_exc()
    warnings = check.d.shell.warnings
    print(json.dumps({"api": check.api, "done": check.done, "wrong": check.wrong, "error": error,
                      "warnings": warnings}), flush=True)
    check.d.close()
    return 1 if error or check.wrong or warnings else 0


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    os._exit(code)
