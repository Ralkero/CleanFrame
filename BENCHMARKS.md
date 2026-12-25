# Benchmarks

How fast the **windows** are, classic and new, is in [docs/ui/FRONTEND_BENCHMARKS.md](docs/ui/FRONTEND_BENCHMARKS.md). This page is about the
AI engines, their quality, and the packaged app.

Measured on 24 December 2026 with `tools/benchmark.py`, except where noted. Ryzen 9 5950X, RX 9070 XT 16 GB, 32 GB RAM, Windows 11, driver
32.0.32029, PyTorch 2.15 for ROCm 10.2. Nothing here is estimated unless it says so.

## Working on several areas: 0.1 against 0.2

A generated 3840×2160 clip of 21 s at 24 frames per second, with hair-like lines, a scene cut and three overlays. High
quality (ProPainter), expansion 1, feather 1. The same steps, in this order, on both versions, with their own scripts.
"Calls" are the times the engine was started on a run of frames, counted by a wrapper around it.

| Step | 0.1 | Calls | 0.2 | Calls | Frames reused / rendered |
|---|---|---|---|---|---|
| First area, 10 s preview (after a 40 frame warm-up) | 247 s | 17 | 133 s | 12 | 51 / 189 |
| Add a second area | 596 s | 52 | 95 s | 4 | 240 / 240 |
| Add a third area | 464 s | 21 | 149 s | 5 | 480 / 240 |
| Change the second area | 679 s | 53 | 92 s | 4 | 480 / 240 |
| Same preview again | 0.1 s | 0 | 0.2 s | 0 | 720 / 0 |
| Preview 5 to 15 s | 793 s | 58 | 428 s | 12 | 430 / 290 |
| Reopen the project, preview again | not measured | | 0.1 s, no model loaded | 0 | 720 / 0 |
| Render the rest of the video | not measured | | 311 s | 15 | 1174 / 338 |
| Export, H.264 on the AMD GPU | not measured | | 15 s | 0 | 1512 / 0 |
| Second export, H.265 on the processor | not measured | | 26 s | 0 | 1512 / 0 |

Read this with care:

- The 0.2 column was measured before two late changes: settling a run length that does not fit early, and preparing
  playback ahead. The results through the app, the comparison of pixels and the playback below are from after them.
- **A first render is not faster by design.** Its line looks better because 0.2 could reuse the warm-up, and did not
  repeat a run length that does not fit in memory. 0.1 failed that way in 48 of its 201 further calls.
- The first area worked at 90% resolution in 0.2 and at 90 to 95% in 0.1. Both choose it from the memory that is free.
- The average time per call varied from 10 to 34 s between steps, so trust the calls more than the seconds.

In 0.2, matching the project with its results took 0.02 to 0.05 s per job, checking the files 0.17 s at most, reading
video 3 to 8 s and saving 0.6 to 3 s; the rest was inference. Of the 15 s export, 11.6 s was blending and 1.8 s waiting
for the encoder. Peak VRAM reserved was 9.2 GB (0.1: 9.2), peak RAM 4.9 GB (0.1: 4.9). All results together took 225 MB,
versions no longer in use included; 0.1 used 74 MB for half the video.

**Through the app**, with the real window (drawn off screen), worker and GPU: adding a second area took 116 s, and each of
three changes to it 117 s, while all files of the first area stayed identical byte for byte. After a full restart the
project showed everything within 0.8 s, and two exports rendered nothing.

**Does working in pieces change the result?** No. The first area, assembled from four overlapping requests, was compared
with one uninterrupted run over all 504 frames at the same run length and resolution: no pixel differs. If the two are
left to choose their own size (90% and 95%), they do differ, but are equally close to the true picture: 18.73 and
18.79 dB, flicker 6.90 and 6.87.

**Compared with 0.1**, frames 0 to 240 of the first area: 18.63 dB and flicker 7.69, against 18.77 dB and 7.64 at the
higher resolution that 0.1 happened to choose.

**Touching areas:** one text split into two areas that touch, against the same text as one area, 60 frames: 16.73 against
16.93 dB overall, and 21.55 against 21.93 dB in the 24 pixels around the join. No seam is visible, but one area is
slightly better than two.

**Playback** of finished 4K with two areas: 23.8 of 24 frames per second, looping for 90 s, with memory steady between 876
and 949 MB. Jumping to a random frame takes 0.16 s, stepping 0.06 s, and the window never paused for longer than 17 ms.
Matching a 4K project of 6,190 frames and three finished areas takes 0.04 s, on a background thread.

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

## The Windows app (0.3)

Measured on 24 and 25 December 2026 on the same computer. "Source" is the same code run with Python from its development
environment, with the same engine versions.

**Speed.** `clean` from start to finish, including loading the model and encoding with x264, with nothing reused. After one
run to warm up, four runs each, taking turns. Median, and the highest RAM.

| | Source | App | Output |
|---|---|---|---|
| LaMa, 1080p, 120 frames | 39.8 s, 2.4 GB | 39.4 s, 2.4 GB | identical files |
| ProPainter, 1080p, 120 frames | 142.9 s, 3.3 GB | 141.7 s, 3.4 GB | identical files |
| ProPainter, 4K, first 4 s (see below) | 152.3 s, 4.1 GB | 151.6 s, 4.2 GB | identical files |
| Loading the AI engine (`doctor`) | 2.4 s | 2.4 s | |

- A first measurement found the app 2 to 3% slower (44.5, 135.0 and 156.5 s; engine 4.2 s), because a packaged Python
  compiled PyTorch's files again at every start. That was fixed, and the table is from after it. STTN was only measured
  before: 77.6 s from source, 78.8 s in the app, identical files.
- 4K was measured an hour earlier, with a build in which that fix was made in another way. The other rows gave 42.9 and
  41.7 s, and 131.0 and 129.9 s, in that round. So the same work varies by up to 10% between rounds on this computer; only
  compare numbers next to each other.
- In the first measurement, the files of source and app differed in two of four pairs of ProPainter at 1080p, and later once
  in eight runs. In that last case less graphics memory had been free, as tests were running, so the video was split into
  seven runs of frames instead of six. The two pairs were not looked into; a cause in the packaging is unlikely, because
  in the three rounds of eight runs since then, all others of a round gave one and the same file on both sides.

**Starting**, with the files already in Windows' cache:

| | |
|---|---|
| Window visible, no AI installed | 1.1 to 1.2 s here, 2.9 s the first time on GitHub's computer |
| Window visible, AI installed | 2.0 s, measured once |
| Graphics card ready | 13 s after the start, in the background. 12 s of it is the first use of AMD's libraries; from source 14 to 16 s |
| Self-test of all three models with empty caches | 65 to 84 s |

A start right after switching the computer on was not measured.

**Memory while idle**

| | RAM | Graphics memory |
|---|---|---|
| Window, nothing open / a 1080p video open | 186 / 323 MB | 0 |
| Worker with the AMD engine, before the first use | 1.55 GB | 0.3 GB |
| Worker after running all three models | 2.4 GB | 2.6 GB, until CleanFrame is closed |

**Sizes**

| | Download | On disk |
|---|---|---|
| Installer | 67 MB | 256 MB, of which `CleanFrame.exe` is 7 MB |
| Portable version | 103 MB | 256 MB |
| Preview with the new window (0.4.0-preview.1), portable | 119 MB | 297 MB, for Qt Quick and the fonts |
| AI engine for AMD cards | 1.67 GB | 2.37 GB, and 50 MB after the first use |
| AI engine for processors | 183 MB | 613 MB |
| LaMa, STTN, ProPainter | 206, 66, 199 MB | the same |

Installing the app takes 5 to 7 s and updating it 5 to 6 s. Installing the AMD engine and all models needs up to 3.4 GB while it
runs. Preparing them took about 2 minutes after 290 MB had been downloaded before, on a fast connection.
