"""Films for ``packaging/acceptance.py`` and ``tools/measure.py``: generated, with beeps in two sound tracks.

    python experiments/frontend/tools/footage.py --only 4k24 1440p24 1080p24 4k60
    python tools/acceptance_films.py FOLDER

Beeps are at every whole second in the first track, together with a white square in the picture, and at every half in
the second.
"""

import sys
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests")]
import isolated  # noqa: E402

isolated.enter()
import av  # noqa: E402
import numpy as np  # noqa: E402
from clips import beeps  # noqa: E402

TRACKS = (("Whole seconds", "aac", 0.0, "eng", 220), ("Half seconds", "ac3", 0.5, "jpn", 330))
RATE = 48000


def make(source: Path, target: Path, seconds: int) -> None:
    with av.open(str(source)) as a, av.open(str(target), "w") as b:
        old = a.streams.video[0]
        video, packets = b.add_stream_from_template(old), []
        for name, codec, shift, language, hum in TRACKS:
            s = b.add_stream(codec, rate=RATE, layout="stereo")
            s.bit_rate = 320000
            s.metadata.update(language=language, title=name)
            x = beeps([k + shift for k in range(1, seconds)], seconds, RATE)
            x += 0.02 * np.sin(2 * np.pi * hum * np.arange(x.shape[1]) / RATE)
            size = s.codec_context.frame_size or 1536
            for k in range(0, x.shape[1], size):
                f = av.AudioFrame.from_ndarray(np.ascontiguousarray(x[:, k:k + size], np.float32), "fltp", "stereo")
                f.sample_rate, f.pts, f.time_base = RATE, k, Fraction(1, RATE)
                packets += s.encode(f)
            packets += s.encode(None)
        for p in a.demux(old):
            if p.size and p.pts * old.time_base < seconds:
                p.stream = video
                packets.append(p)
        for p in sorted(packets, key=lambda p: float((p.pts if p.dts is None else p.dts) * p.time_base)):
            b.mux(p)


def long_one(target: Path, minutes: int) -> None:
    """Hardly any picture and two hours of changing sound, for the waveform."""
    with av.open(str(target), "w") as b:
        v, s = b.add_stream("libx264", rate=1), b.add_stream("aac", rate=RATE, layout="stereo")
        v.width, v.height, v.pix_fmt = 64, 36, "yuv420p"
        s.bit_rate = 128000
        noise = np.random.default_rng(1).normal(0, 0.1, (2, RATE * 10)).astype(np.float32)
        at = 0
        for second in range(minutes * 60):
            picture = av.VideoFrame.from_ndarray(np.full((36, 64, 3), second % 256, np.uint8), "rgb24")
            b.mux(v.encode(picture))
            while at < (second + 1) * RATE:
                k = at % (RATE * 10 - 1024)
                f = av.AudioFrame.from_ndarray(np.ascontiguousarray(noise[:, k:k + 1024] * (second % 7 / 7)), "fltp",
                                               "stereo")
                f.sample_rate, f.pts, f.time_base = RATE, at, Fraction(1, RATE)
                b.mux(s.encode(f))
                at += 1024
        b.mux(v.encode(None))
        b.mux(s.encode(None))


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    for name, to, length in (("4k24", "film", 20), ("1080p24", "film-1080p", 4), ("1440p24", "film-1440p", 4),
                             ("4k60", "film-4k60", 10)):
        make(ROOT / f"build/p14/media/{name}.mp4", out / f"{to}.mp4", length)
        print(out / f"{to}.mp4")
    long_one(out / "two-hours.mp4", 120)
