# Benchmarks

Measured on 24 December 2026 with `tools/benchmark.py`. Ryzen 9 5950X, RX 9070 XT 16 GB, 32 GB RAM, Windows 11, driver
32.0.32029, PyTorch 2.15 for ROCm 10.2. Nothing here is estimated unless it says so.

## Quality on real footage

Two real clips of 432×240 (80 and 70 frames, moving camera) got a caption added, then removed. The result is compared
with the true picture inside the painted band only. Higher is better for PSNR and SSIM. **Flicker** and **motion error**
say how unsteady the repair is over time; lower is better. Speed is for a 384×176 crop, after the first run.

| Clip | Engine | PSNR | SSIM | Flicker | Motion error | Frames/s | Peak VRAM |
|---|---|---|---|---|---|---|---|
| bmx-trees | OpenCV | 18.8 | 0.39 | 21.6 | 11.2 | 2667 (processor) | – |
| | LaMa, frame by frame | 20.8 | 0.39 | 22.6 | 13.9 | 87 | 0.6 GB |
| | STTN | 22.4 | 0.46 | 19.1 | 7.8 | 11 | 1.8 GB |
| | **ProPainter** | **29.1** | **0.83** | **8.8** | **3.2** | 14 | 1.0 GB |
| tennis | OpenCV | 21.6 | 0.56 | 8.4 | 3.8 | 2333 (processor) | – |
| | LaMa, frame by frame | 24.9 | 0.66 | 8.4 | 5.2 | 83 | 0.6 GB |
| | STTN | 24.5 | 0.67 | 6.8 | 2.5 | 11 | 1.7 GB |
| | **ProPainter** | **26.2** | **0.76** | **5.7** | **1.7** | 14 | 0.9 GB |

ProPainter's motion error is 3.1 to 4.4 times lower than LaMa's, and its flicker 1.5 to 2.6 times lower. By eye it restores a
tree trunk and a court line that STTN blurs away. No pixel outside the painted band changed with any engine.

**Where it struggles:** in the generated clips the camera moves sideways, along the caption, so most of what is behind
the text is never shown. ProPainter then removes the text completely but invents the detail: 15.9 dB in the 1080p export
below, with soft and misplaced edges. No setting can restore what the video never shows.

## Speed by resolution

The whole reconstruction step on 90 frames with a one-line caption, as the app runs it: decoding, scene detection,
inference and saving. "Later runs" excludes the graphics library's one-time tuning per picture size.

| Video | Area processed | Engine | Later runs, frames/s | Peak VRAM used / reserved | Peak RAM |
|---|---|---|---|---|---|
| 720p | 896×192 | LaMa | 25 | 1.1 / 1.7 GB | 1.7 GB |
| | | STTN | 4.6 | 1.9 / 3.1 GB | 2.2 GB |
| | | ProPainter | 5.5 | 2.1 / 3.3 GB | 2.4 GB |
| 1080p | 1280×312 | LaMa | 10.7 | 1.1 / 1.7 GB | 2.6 GB |
| | | STTN | 5.1 | 1.9 / 2.8 GB | 4.0 GB |
| | | ProPainter | 2.7 | 4.8 / 6.3 GB | 2.8 GB |
| 1440p | 1664×384 | LaMa | 6.7 | 1.2 / 1.8 GB | 2.8 GB |
| | | STTN | 2.1 | 1.9 / 2.7 GB | 5.0 GB |
| | | ProPainter | 1.2 to 1.6 | 7.4 / 9.9 GB | 3.2 GB |
| 4K | 2432×576 | LaMa | 3.1 | 1.3 / 2.0 GB | 3.6 GB |
| | | STTN | 1.5 | 1.9 / 2.7 GB | 8.3 GB |
| | | ProPainter, at 70% resolution | 0.8 | 6.9 / 9.8 GB | 3.7 GB |

*Estimated from this:* one minute of 1080p at 30 frames per second takes roughly 11 minutes with ProPainter and 3 with
LaMa. Runs of the same job differed by up to about 30%.

**First use of a size** is slower. ProPainter's first runs took 57 s instead of 34 s at 1080p, and before any tuning
existed on this computer 136 s instead of 51 s. LaMa's took 17 s instead of 8 s.

**Loading:** 0.1 s for STTN, 0.9 s for LaMa and 0.7 s for ProPainter, after about 10 s of GPU library start-up per app
start, which happens in the background. A first load after a restart of the computer can take several seconds longer.

### Effect of the memory limit

ProPainter before and after CleanFrame stopped Windows from moving GPU memory into system RAM, with smaller motion batches:

| Video | Before | After |
|---|---|---|
| 1080p | 1.8 frames/s | 2.7 |
| 1440p | 0.3 frames/s | 1.2 to 1.6 |
| 4K | 0.45 frames/s at 85% resolution | 0.8 at 70% |

GPU memory bandwidth measured on this computer: steady up to 11 GB held, a third of that at 12 GB, an eighth at 15 GB.

## Without a GPU

24 frames, 640×160 area, on the processor: LaMa 1.9 frames/s, ProPainter 0.13, STTN 0.10. Only LaMa is practical.

## Encoding

1080p, "High quality", 60 frames of a smooth generated clip. PSNR is against the input. Real footage encodes slower.

| Encoder | 8-bit frames/s | PSNR | 10-bit frames/s |
|---|---|---|---|
| H.264, x264 | 86 | 45.7 | 67 |
| H.265, x265 | 61 | 47.0 | 17 |
| AV1, SVT | 39 | 45.4 | 27 |
| VP9 | 38 | 46.8 | not supported |
| FFV1, lossless | 222 | exact | 113 |
| H.264 on the AMD GPU | 90 | 44.6 | not supported |

Full export with blending: 47 frames/s at 1080p and 13 at 4K with x264; 51 and 19 with the AMD H.264 encoder. H.265 on
the AMD GPU works in 8 and 10 bits (tested for correctness), but its speed was not benchmarked.

## Whole app

A 3 second 1080p clip, painted and exported in the app with High quality and the AMD H.265 encoder: 47 s in total. FFmpeg
confirms 90 frames, the same duration, and an audio track identical bit for bit. The window never paused for longer than
18 ms.
