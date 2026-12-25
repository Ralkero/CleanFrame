"""Makes the reference data for the Rust tests with the production code: masks, blending, frame times, strokes.

    python experiments/frontend/rust/tests/reference.py FOLDER
"""

import json
import struct
import sys
from fractions import Fraction
from pathlib import Path

import av
import numpy as np

from cleanframe.evaluation import synth
from cleanframe.masks import MaskDocument, RefineSettings, blend_alpha, removal_mask
from cleanframe.masks.refine import _grow
from cleanframe.media import FrameReader, probe
from cleanframe.media.color import YuvCodec, planes, to_planar

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)


def save(name: str, *arrays) -> None:
    """Each array as: type, dimensions, shape, data."""
    with (out / name).open("wb") as f:
        for a in arrays:
            a = np.ascontiguousarray(a)
            f.write(struct.pack("<cI", {"|u1": b"b", "<u2": b"h", "<f4": b"f"}[a.dtype.str], a.ndim))
            f.write(struct.pack(f"<{a.ndim}I", *a.shape))
            f.write(a.tobytes())


rng = np.random.default_rng(5)
h, w = 240, 320
_, alpha = synth.caption(h, w, "Fine text, iIl.")
paint = (alpha > 0.3).astype(np.uint8) * 255
paint[0:6, 0:9] = 255  # Touches the border.
paint[-3:, -40:] = 255
paint[rng.random((h, w)) > 0.9993] = 255  # Single pixels.
cases = [(e, f) for e in (-6, -2, -1, 0, 1, 2, 3, 4, 8, 17, 40, 80) for f in (0, 1, 2, 3, 6, 15, 60)]
arrays = [paint]
for e, f in cases:
    s = RefineSettings(e, f)
    core = _grow((paint > 127).astype(np.uint8), e)
    arrays += [core, removal_mask(paint > 127, s).astype(np.uint8), blend_alpha(paint > 127, s)]
save("masks.bin", *arrays)

blends = []
for name in ("yuv420p", "yuv420p10le", "yuv422p", "yuv444p", "yuv422p10le"):
    size = 98, 130
    clip = out / f"{name}.mkv"
    synth.write_video(clip, synth.moving_camera(6, *size), pix_fmt=name, codec="libx265" if "10" in name else "libx264",
                      options={"crf": "10"}, audio=False)
    info, index = probe(clip)
    x, y, rw, rh = 20, 30, 64, 40
    a = blend_alpha(np.pad(np.ones((20, 40), bool), ((10, 10), (12, 12))), RefineSettings(2, 5))
    used = a > 0
    pixels = rng.integers(0, 256, (int(used.sum()), 3), np.uint8)
    with FrameReader(info, index) as reader:
        frame = to_planar(reader.frame(4))
        frame.make_writable()
        codec, yuv = YuvCodec.for_frame(frame), planes(frame)
        before = [p.copy() for p in yuv]
        rgb = codec.crop_rgb(yuv, x, y, rw, rh)
        rgb[used] = pixels.astype(np.float32) / 255
        codec.blend(yuv, x, y, rgb, a)
        save(f"{name}.bin", *before, *[p.copy() for p in yuv], a, used.astype(np.uint8), pixels)
    blends.append(name)

# Awkward files: variable timing, B frames with late starts, rotation, odd pixel shapes.
files = {}
pts = [0, 33, 66, 100, 183, 267, 300, 317, 400, 517, 600, 633]
clips = {"vfr.mp4": {"pts": pts, "time_base": Fraction(1, 1000)}, "rotated.mp4": {"rotation": 90},
         "wide.mkv": {"sar": Fraction(4, 3)}, "gop.mp4": {"options": {"crf": "20", "g": "250", "bf": "3"}}}
for name, options in clips.items():
    n = 12 if name == "vfr.mp4" else 90
    synth.write_video(out / name, synth.moving_camera(n, 96, 128), **options)
    info, index = probe(out / name)
    with av.open(str(out / name)) as box:
        # The luma of every frame, added up, says whether the right frame was found.
        sums = [int(planes(to_planar(f))[0].astype(np.int64).sum()) for f in box.decode(video=0)]
    files[name] = {"times": [index.time(i) for i in range(len(index) + 1)], "sums": sums, "display": info.display_size,
                   "rotation": info.rotation, "variable": index.is_variable}
(out / "files.json").write_text(json.dumps({"cases": cases, "blends": blends, "files": files}))

# How far the current brush is from the pointer: a round stroke around the middle of pixel 50.
doc = MaskDocument(101, 101, 1)
for size in (2, 3, 5, 8, 20):
    doc.clear()
    doc.stroke([(50.5, 50.5)], size)
    ys, xs = np.nonzero(doc.layer.bitmap)
    print(f"brush {size:>2}: {xs.max() - xs.min() + 1} x {ys.max() - ys.min() + 1} pixels, "
          f"middle {xs.mean() + 0.5 - 50.5:+.2f}, {ys.mean() + 0.5 - 50.5:+.2f} from the pointer")
