"""Moving a small area between a video's own YUV planes and RGB.

Only the pixels under the mask are ever rewritten. Everything else in the decoded planes is left exactly as
decoded, at the original bit depth, so the only change outside the mask comes from the video encoder.
"""

from __future__ import annotations

from dataclasses import dataclass

import av
import cv2
import numpy as np

# Luma weights (Kr, Kb) by the ITU-T H.273 matrix code that FFmpeg reports.
_MATRICES = {1: (0.2126, 0.0722), 4: (0.30, 0.11), 5: (0.299, 0.114), 6: (0.299, 0.114),
             7: (0.212, 0.087), 9: (0.2627, 0.0593), 10: (0.2627, 0.0593)}

_DIRECT = {f"yuv{s}p{d}" for s in ("420", "422", "444") for d in ("", "10le", "12le")}


def planar_format(pix_fmt: str) -> str:
    """The planar YUV format used to edit and encode this pixel format, equal to it whenever possible."""
    if pix_fmt.startswith("yuvj"):
        pix_fmt = "yuv" + pix_fmt[4:]
    if pix_fmt in _DIRECT:
        return pix_fmt
    fmt = av.VideoFormat(pix_fmt)
    depth = max(c.bits for c in fmt.components)
    suffix = "" if depth <= 8 else "10le" if depth <= 10 else "12le"
    if fmt.is_rgb or not fmt.chroma_width(16) or pix_fmt.startswith("gray"):
        return ("yuv420p" if pix_fmt.startswith("gray") else "yuv444p") + suffix
    wide, tall = fmt.chroma_width(16) == 16, fmt.chroma_height(16) == 16
    return ("yuv444p" if wide else "yuv422p" if tall else "yuv420p") + suffix


def to_planar(frame: av.VideoFrame) -> av.VideoFrame:
    target = planar_format(frame.format.name)
    if frame.format.name == target or frame.format.name == target.replace("yuv", "yuvj"):
        return frame
    out = frame.reformat(format=target)
    out.pts, out.time_base = frame.pts, frame.time_base
    out.colorspace, out.color_range = frame.colorspace, frame.color_range
    return out


def planes(frame: av.VideoFrame) -> list[np.ndarray]:
    """Writable views of a planar frame's Y, U and V samples, without row padding."""
    dtype = np.uint8 if frame.format.components[0].bits <= 8 else np.uint16
    out = []
    for plane in frame.planes[:3]:
        a = np.frombuffer(plane, dtype=dtype)
        out.append(a.reshape(plane.height, plane.line_size // dtype().itemsize)[:, : plane.width])
    return out


@dataclass(frozen=True)
class YuvCodec:
    """Converts between YUV samples and RGB for one kind of frame."""

    kr: float
    kb: float
    full_range: bool
    bits: int
    sub_x: int
    sub_y: int

    @classmethod
    def for_frame(cls, frame: av.VideoFrame) -> YuvCodec:
        matrix = int(frame.colorspace)
        if matrix not in _MATRICES:
            matrix = 1 if frame.height >= 720 else 6
        name = frame.format.name
        full = int(frame.color_range) == 2 or name.startswith("yuvj")
        return cls(*_MATRICES[matrix], full, frame.format.components[0].bits,
                   1 if "444" in name else 2, 2 if "420" in name else 1)

    def _scales(self) -> tuple[float, float, float, float]:
        unit = float(1 << (self.bits - 8))
        if self.full_range:
            peak = float((1 << self.bits) - 1)
            return 0.0, peak, 128 * unit, peak
        return 16 * unit, 219 * unit, 128 * unit, 224 * unit

    def crop_rgb(self, yuv: list[np.ndarray], x: int, y: int, w: int, h: int) -> np.ndarray:
        """RGB float32 in 0..1 for an area whose edges fall on whole chroma samples."""
        y0, ys, c0, cs = self._scales()
        luma = (yuv[0][y : y + h, x : x + w].astype(np.float32) - y0) / ys
        sx, sy = self.sub_x, self.sub_y
        chroma = []
        for p in yuv[1:]:
            c = (p[y // sy : (y + h + sy - 1) // sy, x // sx : (x + w + sx - 1) // sx].astype(np.float32) - c0) / cs
            if (sx, sy) != (1, 1):
                c = cv2.resize(c, (w, h), interpolation=cv2.INTER_LINEAR)
            chroma.append(c)
        cb, cr = chroma
        kg = 1 - self.kr - self.kb
        r = luma + 2 * (1 - self.kr) * cr
        b = luma + 2 * (1 - self.kb) * cb
        g = (luma - self.kr * r - self.kb * b) / kg
        return np.clip(np.stack([r, g, b], axis=-1), 0, 1)

    def blend(self, yuv: list[np.ndarray], x: int, y: int, rgb: np.ndarray, alpha: np.ndarray,
              keep: np.ndarray | None = None) -> None:
        """Write RGB (float 0..1) into the planes in place, weighted by alpha. Alpha 0 leaves samples untouched.

        Most video stores one colour sample for four pixels. One that any pixel of ``keep`` uses is left alone too, so
        protected pixels keep exactly their samples; their neighbours then get new brightness with the old colour.
        """
        h, w = alpha.shape
        y0, ys, c0, cs = self._scales()
        peak = (1 << self.bits) - 1
        r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
        luma = self.kr * r + (1 - self.kr - self.kb) * g + self.kb * b
        parts = [(luma * ys + y0, alpha, yuv[0], x, y)]
        sx, sy = self.sub_x, self.sub_y
        cw, ch = (w + sx - 1) // sx, (h + sy - 1) // sy
        small = alpha if (sx, sy) == (1, 1) else cv2.resize(alpha, (cw, ch), interpolation=cv2.INTER_AREA)
        if keep is not None and (sx, sy) != (1, 1):
            whole = np.pad(keep, ((0, ch * sy - h), (0, cw * sx - w)))
            small[whole.reshape(ch, sy, cw, sx).any((1, 3))] = 0
        for diff, scale, plane in ((b - luma, 2 * (1 - self.kb), yuv[1]), (r - luma, 2 * (1 - self.kr), yuv[2])):
            c = diff / scale * cs + c0
            if (sx, sy) != (1, 1):
                c = cv2.resize(c, (cw, ch), interpolation=cv2.INTER_AREA)
            parts.append((c, small, plane, x // sx, y // sy))
        for value, a, plane, px, py in parts:
            area = plane[py : py + a.shape[0], px : px + a.shape[1]]
            on = a > 0
            mixed = area[on] * (1 - a[on]) + value[on] * a[on]
            area[on] = np.clip(np.rint(mixed), 0, peak).astype(area.dtype)


def shrunk_rgb(frame: av.VideoFrame, width: int, height: int) -> np.ndarray:
    """The same as ``to_display_rgb``, but small. Much faster than shrinking the whole picture afterwards."""
    frame = to_planar(frame)
    return to_display_rgb(frame.reformat(width=width, height=height, interpolation="AREA"), YuvCodec.for_frame(frame))


def to_display_rgb(frame: av.VideoFrame, codec: YuvCodec | None = None) -> np.ndarray:
    """Whole frame as 8-bit RGB for the screen, using the same matrix and range as reconstruction does."""
    frame = to_planar(frame)
    codec = codec or YuvCodec.for_frame(frame)
    yuv = planes(frame)
    if codec.bits > 8:
        yuv = [cv2.convertScaleAbs(p, alpha=1 / (1 << (codec.bits - 8))) for p in yuv]
    h, w = yuv[0].shape
    if codec.sub_x * codec.sub_y > 1:
        yuv[1:] = [cv2.resize(p, (w, h), interpolation=cv2.INTER_LINEAR) for p in yuv[1:]]
    y0, ys, c0, cs = (0.0, 255.0, 128.0, 255.0) if codec.full_range else (16.0, 219.0, 128.0, 224.0)
    kr, kb = codec.kr, codec.kb
    kg = 1 - kr - kb
    a, r, b = 255 / ys, 255 * 2 * (1 - kr) / cs, 255 * 2 * (1 - kb) / cs
    rows = np.array([[a, 0, r], [a, -b * kb / kg, -r * kr / kg], [a, b, 0]])
    offset = -rows @ np.array([y0, c0, c0])
    return cv2.transform(cv2.merge(yuv), np.column_stack([rows, offset]))
