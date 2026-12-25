# Measurements

Today's window and both prototypes, 25 December 2026, on Windows 11 with a Ryzen 9 5950X (32 threads), 32 GB and an RX
9070 XT. Summary first, all figures below.

## What it means

| Question | Answer |
|---|---|
| Is drawing on the graphics card worth it? | **Yes.** 1080p playback costs 13 to 27 % of one processor thread instead of 214 %, 4K at 60 fps about 100 % instead of 1025 %. No frame is skipped |
| Is Rust faster than Qt Quick? | Yes, by 2 to 4 ms where the window reacts, by half a second until the window appears, by a factor of 2.4 in processor load with finished 4K areas |
| Does one notice? | Hardly. A picture lasts 7 ms on a 144 Hz screen, and jumps, opening and thumbnails are decided by decoding, which is equal. Noticeable is only Qt Quick's timeline zoom: single steps took 47 to 152 ms while thumbnails were being made |
| What does it cost? | Memory: both prototypes need more than today's window, in 4K about twice as much. Up to 457 MB (Rust) or 123 MB (Qt Quick) of graphics memory, which the AI then does not have |
| Does the AI get slower? | No. The window adds nothing measurable: the first finished picture appears before the engine is done with the clip |

## How it was measured

- `tools/bench.py`, the same videos, the same 30 jumps, strokes and window sizes for all three, one program at a time.
- The time runs from the input until the picture with the change has been handed to the graphics card (Rust, Qt Quick) or
  painted (Widgets). The time until the screen lights up is not included; it is the same for all.
- Waiting for the screen's refresh was off, as it would hide differences. In daily use nothing appears faster than the
  screen allows.
- On a desktop that is not visible. Memory, processor and graphics card were read from outside, with all helper programs.
- Figures with slashes: **median / 95 of 100 are faster / slowest**. 30 jumps and steps, 40 to 100 for the rest.
- The files were in Windows' cache. **A cold start was not measured.**
- "Finished areas" were made with the Fast method. Playing them back does not depend on the method.
- Today's window makes videos wider than 1600 px smaller while playing. The prototypes show every pixel.
- Rust's memory while playing includes a stock of decoded pictures, which could be made smaller.
- During playback of 24 fps the ideal gap is 41.7 ms, of 60 fps 16.7 ms.

A frame's way to the graphics card in Rust, until it has arrived: 1080p 0.42 ms, 4K 1.32 ms (`cargo run --example upload`).
Qt gives no moment of arrival; its call takes 0.05 to 0.06 ms.

Qt Quick with everything on one thread, as recommended in the [evaluation](FRONTEND_EVALUATION.md) and now set in the
prototype. The tables further down were measured before, with two threads:

| | Two threads (tables below) | One thread |
|---|---|---|
| 4K, 60 fps | 60.0 fps, 0 skipped, 16.7 / 17.5 / 17.8 | 60.0 fps, 0 skipped, 16.6 / 17.4 / 18.6 |
| 4K, two finished areas: step | 51.4 / 62.0 / 169.9 | 40.8 / 47.0 / 157.3 |
| 4K, two finished areas: processor | 291 % | 173 % |
| 1080p: brush movement | 3.6 / 4.0 / 5.3 | 4.3 / 4.8 / 5.0 |
| 1080p: timeline zoom | 6.4 / 47.2 / 51.3 | 6.0 / 49.6 / 82.7 |

The Slint trial, with the Rust prototype's decoder: 1080p 24 fps 42.5 / 42.8 / 43.1 ms between frames, 4K 60 fps 294 frames
in 5 s, none too late (14.4 / 21.3 / 21.7). It is not in the tables, as it does too little to be compared.

## All figures
### Starting, median and worst of six starts

| | Today (Widgets) | Rust (egui) | Qt Quick |
|---|---|---|---|
| Window visible | 1.21 s / 1.22 s | 0.55 s / 0.56 s | 1.06 s / 1.10 s |
| First picture of a 1080p video | 1.37 s / 1.38 s | 1.22 s / 1.23 s | 1.19 s / 1.22 s |
| Preview key to first finished picture | 605 ms / 777 ms | 526 ms / 549 ms | 725 ms / 885 ms |

The AI engine alone needs 840 ms for the whole clip (worst 1059).

### Playing for 5 seconds: frames per second, skipped frames, gap between frames in ms

| Video | Today (Widgets) | Rust (egui) | Qt Quick |
|---|---|---|---|
| 1080p, 24 fps | 24.0 fps, 0 skipped, 46.8 / 51.7 / 60.1 | 24.0 fps, 0 skipped, 41.7 / 42.1 / 42.4 | 24.0 fps, 0 skipped, 41.7 / 42.4 / 42.9 |
| 1080p, 60 fps | 59.0 fps, 5 skipped, 15.7 / 30.9 / 32.6 | 60.0 fps, 0 skipped, 16.6 / 17.1 / 17.5 | 60.0 fps, 0 skipped, 16.7 / 17.3 / 18.4 |
| 1440p, 24 fps | 24.1 fps, 0 skipped, 47.2 / 55.8 / 59.7 | 24.0 fps, 0 skipped, 41.7 / 42.1 / 42.5 | 24.0 fps, 0 skipped, 41.7 / 42.4 / 42.8 |
| 4K, 24 fps | 24.0 fps, 0 skipped, 47.1 / 53.3 / 56.3 | 24.0 fps, 0 skipped, 41.7 / 42.1 / 42.3 | 24.0 fps, 0 skipped, 41.7 / 42.5 / 50.4 |
| 4K, 60 fps | 55.5 fps, 21 skipped, 17.1 / 30.5 / 72.0 | 60.0 fps, 0 skipped, 16.6 / 17.1 / 17.5 | 60.0 fps, 0 skipped, 16.7 / 17.5 / 17.8 |
| 1080p, uneven frame times | 26.1 fps, 0 skipped, 32.2 / 48.3 / 62.8 | 26.2 fps, 0 skipped, 41.7 / 42.3 / 42.5 | 26.1 fps, 0 skipped, 41.5 / 42.6 / 43.1 |
| 1080p, 6,190 frames | 24.0 fps, 0 skipped, 47.2 / 48.1 / 48.1 | 24.0 fps, 0 skipped, 41.7 / 42.0 / 42.2 | 24.0 fps, 0 skipped, 41.8 / 47.6 / 49.9 |
| 1080p, two finished areas | 24.0 fps, 0 skipped, 47.0 / 48.2 / 56.5 | 24.0 fps, 0 skipped, 41.6 / 42.0 / 42.2 | 24.0 fps, 0 skipped, 41.7 / 44.7 / 46.9 |
| 4K, two finished areas | 21.9 fps, 7 skipped, 45.6 / 49.2 / 80.4 | 24.0 fps, 0 skipped, 41.7 / 42.1 / 42.5 | 24.0 fps, 0 skipped, 41.7 / 45.1 / 47.8 |

### Jump to any frame, ms

| Video | Today (Widgets) | Rust (egui) | Qt Quick |
|---|---|---|---|
| 1080p, 24 fps | 41 / 54 / 54 | 35 / 53 / 54 | 36 / 50 / 50 |
| 1080p, 60 fps | 45 / 71 / 82 | 37 / 73 / 94 | 40 / 69 / 81 |
| 1440p, 24 fps | 61 / 78 / 81 | 54 / 80 / 81 | 56 / 74 / 75 |
| 4K, 24 fps | 108 / 140 / 144 | 102 / 142 / 144 | 99 / 137 / 139 |
| 4K, 60 fps | 137 / 238 / 255 | 110 / 237 / 261 | 125 / 225 / 262 |
| 1080p, uneven frame times | 39 / 55 / 58 | 32 / 73 / 85 | 35 / 50 / 56 |
| 1080p, 6,190 frames | 41 / 50 / 53 | 41 / 55 / 63 | 38 / 49 / 49 |
| 1080p, two finished areas | 54 / 64 / 65 | 35 / 52 / 53 | 45 / 54 / 55 |
| 4K, two finished areas | 156 / 193 / 196 | 102 / 141 / 147 | 135 / 165 / 168 |

### Step to the next frame, ms

| Video | Today (Widgets) | Rust (egui) | Qt Quick |
|---|---|---|---|
| 1080p, 24 fps | 10.9 / 12.2 / 52.9 | 1.9 / 10.7 / 41.5 | 4.2 / 4.7 / 45.1 |
| 1080p, 60 fps | 11.0 / 12.2 / 63.6 | 2.3 / 2.7 / 53.8 | 4.3 / 4.6 / 54.5 |
| 1440p, 24 fps | 15.1 / 16.2 / 68.8 | 2.2 / 2.8 / 3.2 | 5.3 / 7.8 / 74.8 |
| 4K, 24 fps | 27.3 / 30.7 / 138.5 | 3.6 / 12.9 / 117.6 | 7.0 / 8.4 / 123.5 |
| 4K, 60 fps | 26.6 / 31.1 / 195.4 | 3.5 / 5.4 / 172.8 | 7.0 / 8.2 / 183.5 |
| 1080p, uneven frame times | 11.1 / 12.5 / 34.3 | 2.1 / 2.3 / 2.3 | 4.2 / 4.8 / 26.4 |
| 1080p, 6,190 frames | 11.2 / 11.8 / 44.3 | 2.6 / 3.4 / 39.2 | 4.1 / 4.7 / 38.4 |
| 1080p, two finished areas | 22.0 / 24.8 / 62.8 | 6.4 / 15.1 / 45.9 | 13.5 / 14.8 / 53.1 |
| 4K, two finished areas | 78.1 / 85.8 / 194.5 | 19.6 / 23.3 / 134.4 | 51.4 / 62.0 / 169.9 |

### Fast dragging over the whole video: frames drawn of 150 asked in 2.5 s

| Video | Today (Widgets) | Rust (egui) | Qt Quick |
|---|---|---|---|
| 1080p, 24 fps | 150 | 150 | 150 |
| 4K, 24 fps | 85 | 149 | 149 |
| 1080p, 6,190 frames | 61 | 104 | 68 |

### Zooming the timeline, ms

| Video | Today (Widgets) | Rust (egui) | Qt Quick |
|---|---|---|---|
| 1080p, 24 fps | not possible | 0.9 / 1.3 / 2.0 | 6.4 / 47.2 / 51.3 |
| 4K, 24 fps | not possible | 1.1 / 1.4 / 2.6 | 6.8 / 136.7 / 151.5 |
| 1080p, 6,190 frames | not possible | 1.4 / 2.2 / 3.3 | 1.6 / 3.6 / 9.1 |

### Scrolling the timeline, ms

| Video | Today (Widgets) | Rust (egui) | Qt Quick |
|---|---|---|---|
| 1080p, 24 fps | not possible | 0.7 / 1.0 / 1.6 | 3.1 / 3.5 / 3.5 |
| 4K, 24 fps | not possible | 0.8 / 1.1 / 1.1 | 2.9 / 3.3 / 3.4 |
| 1080p, 6,190 frames | not possible | 1.3 / 1.5 / 1.7 | 2.8 / 3.4 / 3.4 |

### Zooming the picture, ms

| Video | Today (Widgets) | Rust (egui) | Qt Quick |
|---|---|---|---|
| 1080p, 24 fps | 2.8 / 3.0 / 3.0 | 0.8 / 0.8 / 0.8 | 3.2 / 3.5 / 3.6 |
| 4K, 24 fps | 2.8 / 3.5 / 5.5 | 0.7 / 0.9 / 1.0 | 3.2 / 3.6 / 4.0 |
| 1080p, 6,190 frames | 2.8 / 4.8 / 6.0 | 1.2 / 1.8 / 1.9 | 3.2 / 3.6 / 4.0 |

### A brush movement, ms

| Video | Today (Widgets) | Rust (egui) | Qt Quick |
|---|---|---|---|
| 1080p, 24 fps | 2.8 / 3.2 / 3.3 | 1.7 / 2.0 / 2.2 | 3.6 / 4.0 / 5.3 |
| 4K, 24 fps | 3.5 / 4.0 / 4.4 | 1.8 / 2.3 / 2.4 | 6.4 / 6.9 / 8.9 |
| 1080p, 6,190 frames | 2.7 / 2.9 / 3.3 | 2.0 / 2.6 / 3.5 | 3.6 / 3.9 / 5.4 |

### Changing the expansion until the mask is redrawn, ms

| Video | Today (Widgets) | Rust (egui) | Qt Quick |
|---|---|---|---|
| 1080p, 24 fps | not possible | 31 / 34 / 34 | 28 / 35 / 35 |
| 4K, 24 fps | not possible | 103 / 125 / 125 | 107 / 116 / 116 |
| 1080p, 6,190 frames | not possible | 33 / 35 / 35 | 28 / 33 / 33 |

### Changing the window size, ms

| Video | Today (Widgets) | Rust (egui) | Qt Quick |
|---|---|---|---|
| 1080p, 24 fps | 8.9 / 9.9 / 9.9 | 7.0 / 7.8 / 7.8 | 1.3 / 7.2 / 7.2 |
| 4K, 24 fps | 9.3 / 12.4 / 12.4 | 7.3 / 8.9 / 8.9 | 1.2 / 8.0 / 8.0 |
| 1080p, 6,190 frames | 9.3 / 10.1 / 10.1 | 8.3 / 9.4 / 9.4 | 1.3 / 7.6 / 7.6 |

### All thumbnails in view, ms

| Video | Today (Widgets) | Rust (egui) | Qt Quick |
|---|---|---|---|
| 1080p, 24 fps | not possible | 268 | 312 |
| 1080p, 60 fps | not possible | 532 | 341 |
| 1440p, 24 fps | not possible | 496 | 512 |
| 4K, 24 fps | not possible | 490 | 910 |
| 4K, 60 fps | not possible | 1283 | 1103 |
| 1080p, uneven frame times | not possible | 532 | 340 |
| 1080p, 6,190 frames | not possible | 352 | 428 |
| 1080p, two finished areas | not possible | 273 | 308 |
| 4K, two finished areas | not possible | 490 | 891 |

### Memory in MB, doing nothing / playing

| Video | Today (Widgets) | Rust (egui) | Qt Quick |
|---|---|---|---|
| 1080p, 24 fps | 206 / 248 | 293 / 706 | 355 / 385 |
| 1080p, 60 fps | 224 / 218 | 410 / 711 | 377 / 391 |
| 1440p, 24 fps | 288 / 338 | 542 / 861 | 598 / 689 |
| 4K, 24 fps | 457 / 656 | 608 / 1219 | 998 / 1214 |
| 4K, 60 fps | 492 / 577 | 882 / 1233 | 1041 / 1180 |
| 1080p, uneven frame times | 212 / 212 | 275 / 706 | 412 / 419 |
| 1080p, 6,190 frames | 207 / 259 | 539 / 910 | 376 / 428 |
| 1080p, two finished areas | 225 / 277 | 287 / 705 | 364 / 416 |
| 4K, two finished areas | 543 / 875 | 608 / 1149 | 972 / 1207 |

### Processor, playing (100 % is one of 32 threads)

| Video | Today (Widgets) | Rust (egui) | Qt Quick |
|---|---|---|---|
| 1080p, 24 fps | 214 % | 13 % | 27 % |
| 1080p, 60 fps | 568 % | 38 % | 38 % |
| 1440p, 24 fps | 297 % | 15 % | 27 % |
| 4K, 24 fps | 305 % | 32 % | 57 % |
| 4K, 60 fps | 1025 % | 87 % | 111 % |
| 1080p, uneven frame times | 314 % | 24 % | 24 % |
| 1080p, 6,190 frames | 234 % | 24 % | 30 % |
| 1080p, two finished areas | 239 % | 42 % | 48 % |
| 4K, two finished areas | 709 % | 122 % | 291 % |

### Processor, doing nothing

| Video | Today (Widgets) | Rust (egui) | Qt Quick |
|---|---|---|---|
| 1080p, 24 fps | 0.9 % | 1.6 % | 0.6 % |
| 1080p, 60 fps | 0.0 % | 1.6 % | 0.3 % |
| 1440p, 24 fps | 3.8 % | 1.3 % | 0.0 % |
| 4K, 24 fps | 6.9 % | 0.3 % | 0.3 % |
| 4K, 60 fps | 7.8 % | 0.9 % | 0.3 % |
| 1080p, uneven frame times | 0.3 % | 0.3 % | 0.0 % |
| 1080p, 6,190 frames | 0.6 % | 1.3 % | 0.6 % |
| 1080p, two finished areas | 0.9 % | 0.9 % | 0.0 % |
| 4K, two finished areas | 7.8 % | 2.2 % | 0.0 % |

### Graphics card, playing: memory and load

| Video | Today (Widgets) | Rust (egui) | Qt Quick |
|---|---|---|---|
| 1080p, 24 fps | 0 MB, 0 % | 232 MB, 1 % | 81 MB, 2 % |
| 1080p, 60 fps | 0 MB, 0 % | 232 MB, 3 % | 79 MB, 4 % |
| 1440p, 24 fps | 0 MB, 0 % | 296 MB, 2 % | 90 MB, 2 % |
| 4K, 24 fps | 0 MB, 0 % | 328 MB, 3 % | 121 MB, 5 % |
| 4K, 60 fps | 0 MB, 0 % | 328 MB, 7 % | 121 MB, 13 % |
| 1080p, uneven frame times | 0 MB, 0 % | 232 MB, 1 % | 79 MB, 2 % |
| 1080p, 6,190 frames | 0 MB, 0 % | 232 MB, 1 % | 81 MB, 2 % |
| 1080p, two finished areas | 0 MB, 0 % | 297 MB, 2 % | 79 MB, 2 % |
| 4K, two finished areas | 0 MB, 0 % | 457 MB, 4 % | 123 MB, 5 % |

"Drawn" in fast dragging: with 6,190 frames, every wish is far from the last one, so none of the three keeps up. They show
the newest wish and leave out the ones between, which is right.

## Repeating it

```powershell
.venv\Scripts\python tools\hidden_desktop.py .venv\Scripts\python experiments\frontend\tools\bench.py build\p14\out\bench
```

For Qt Quick with two threads, as in the tables, set `QSG_RENDER_LOOP=threaded` first. Add `--starts 6 --clips 1080p24` for starting times, `--jobs` for previews. `tools\bench_tables.py build\p14\out\bench` prints the
tables of this page. The videos are made by `tools\footage.py`.
