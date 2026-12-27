# Measurements

All four windows, 25 December 2026, on Windows 11 with a Ryzen 9 5950X (32 threads), 32 GB and an RX 9070 XT: the classic window as it is now, the
two prototypes of phase 1.4A, and the new window. All were measured again on the same afternoon. Summary first, all figures below.

## What it means

| Question | Answer |
|---|---|
| Does the new window play smoothly? | **Yes.** No frame is skipped in any of the nine videos, also not with 4K at 60 fps or with finished areas in 4K. The classic window skips 34 frames of 4K at 60 fps in five seconds |
| What does playback cost? | A tenth of the classic window's processor time: 23 instead of 312 % of one thread in 1080p, 99 instead of 985 % in 4K at 60 fps |
| Does it react as fast as Rust? | Not quite, by 1 to 5 ms. Zooming the timeline takes 5 ms, 9 at worst; the prototype with Qt Quick took up to 147 |
| Is anything slower than in the classic window? | **Yes, three things.** The window is there 0.23 s later, it needs 60 to 185 MB more memory while nothing happens, and 80 to 125 MB of graphics memory, which the AI then does not have |
| Where is it slower than Rust? | Start (0.9 s), and dragging fast through a long video (62 instead of 108 pictures in 2.5 s) |

## Phase 1.4C against 1.4B

26 December 2026, the same computer and videos, both versions measured one after the other with the same programs. This is the table for
"what did sound, waveform, queue and the rest cost". The figures of the other windows below are from 25 December, a day on which starts were
0.15 s faster for the same version, so compare columns only inside one table.

| | 1.4B | **1.4C** |
|---|---|---|
| Skipped frames while playing, nine videos up to 4K at 60 fps, with and without finished areas | 0 | **0** |
| Gap between frames, 4K at 60 fps (16.7 is ideal) | 16.6 / 17.6 / 21.1 ms | 16.6 / 17.7 / 19.7 ms |
| Window there, median and worst of six starts | 1.63 / 1.66 s | 1.79 / 1.83 s |
| First picture of a 1080p video | 2.43 / 2.45 s | 2.60 / 2.64 s |
| Memory at rest, 1080p / 4K at 60 fps | 329 / 722 MB | 357 / 730 MB |
| Memory while playing, 1080p / 4K at 60 fps | 336 / 679 MB | 363 / 723 MB |
| Graphics memory, 1080p / 4K | 81 / 122 MB | 80 / 122 MB |
| Processor while playing 4K at 60 fps, percent of one thread | 111 | 110 |
| Processor at rest | 0 to 1 % | 0 to 1 %, and 18 % for as long as a waveform is being made |
| Jump to any frame, 1080p | 39 / 54 / 55 ms | 40 / 55 / 59 ms |
| Jump to any frame, 4K | 100 / 156 / 164 ms | 106 / 160 / 168 ms |
| Next frame, 1080p / 4K, median | 3.7 / 5.8 ms | 3.9 / 6.1 ms |
| Zooming the timeline, 1080p | 4.8 / 6.1 / 8.0 ms | 5.3 / 7.7 / 10.3 ms |
| Export of 480 finished 4K frames, four times | 19.6 to 19.8 s | 16.9 to 20.0 s |
| Cleaning 480 frames in 4K with the Fast method | 45.6 and 46.8 s | 24 % and 27 % less, see below |
| Closing with a 4K video open | 0.18 s, program ended after 0.28 | 0.17 s, 0.27 |
| Closing while the AI engine loads: window gone, program ended | 3.18 s, 3.28 | 3.18 s, 3.28 |
| ProPainter, 72 frames in 1080p, first time / after that | 74 / 41.1 s | 53 / 42.7 s |
| STTN, the same | 21 / 19.6 s | 21 / 19.6 s |
| LaMa, the same | 23 / 6.7 s | 8 / 6.6 s |
| ProPainter, 72 frames in 4K | 92 / 57.7 s | 77 / 60.3 s |

The engines were not changed, and the later runs differ by 4 % or less. The first runs of 1.4B took longer because it was measured first, while
the files were not in memory yet; that is no difference between the versions. In 4K both worked at 70 % resolution, because other programs were using
part of the graphics memory. No call failed.

**Slower:** the start, by 0.16 s. About 0.1 s of it is loading 23 more modules of the program, none of which stands out. Memory at rest grew by
7 to 28 MB in eight of nine videos. In 4K at 24 fps it was 172 MB the first time, and 61 and 62 MB in two repetitions. Cleaning with the Fast
method began with a quarter of the film already done in 1.4C, so those two figures cannot be compared.

### What is new, with the real sound output

`tools/measure.py`, muted sound still plays silence. Seven seconds each.

| | Frames shown | Skipped | Gap 95 % / worst | Processor | Memory at rest / playing |
|---|---|---|---|---|---|
| 1080p, 24 fps, sound | 169 | 0 | 44.3 / 49.3 ms | 19 % | 318 / 346 MB |
| 1080p, 24 fps, muted | 169 | 0 | 42.9 / 47.8 ms | 25 % | 310 / 337 MB |
| 4K, 24 fps, sound | 169 | 0 | 43.8 / 48.9 ms | 37 % | 714 / 826 MB |
| 4K, 24 fps, muted | 169 | 0 | 43.9 / 46.3 ms | 39 % | 703 / 816 MB |
| **4K, 60 fps, sound** | 420 | **0** | 18.9 / 22.9 ms | 152 % | 693 / 802 MB |
| 4K, 60 fps, muted | 420 | 0 | 18.9 / 25.6 ms | 156 % | 705 / 814 MB |
| 4K, 24 fps, two sound tracks | 169 | 0 | 45.9 / 51.2 ms | 59 % | 702 / 814 MB |

The same videos in 1.4B: 22 % (1080p), 42 % (4K at 24 fps), 179 % (4K at 60 fps), also without a skipped frame. Differences of a quarter between two such
short measurements are chance; what they show is that sound costs less than that. By itself:

| | |
|---|---|
| Decoding one sound track, AAC / AC-3 | 0.31 / 0.23 % of one thread |
| The same at double speed with the pitch kept | 1.1 / 0.9 % |
| Waveform of 4 minutes / 2 hours: first piece | 0.10 / 0.10 s |
| All of it | 1.3 / 38 s |
| Read from disk the next time | 13 / 89 ms |
| Memory for the waveform | 0.5 / 12.6 MB |
| Export of 120 frames of 480, finished / nothing finished | 6.6 / 18.6 s |
| Opening with 0 / 20 / 60 jobs in the queue | 2.05 / 2.26 / 2.23 s |
| Writing / reading a queue of 60 jobs | 11 / 26 ms |

How far sound and pictures are apart is in [AUDIO.md](AUDIO.md#how-far-apart-sound-and-picture-are).

## How it was measured

- `experiments/frontend/tools/bench.py`, the same videos, the same 30 jumps, strokes and window sizes for all, one program at a time.
- The time runs from the input until the picture with the change has been handed to the graphics card, or painted (classic). The
  time until the screen lights up is not included; it is the same for all.
- Waiting for the screen's refresh was off, as it would hide differences. In daily use nothing appears faster than the screen allows.
- On a desktop that is not visible. Memory, processor and graphics card were read from outside, with all helper programs.
- Figures with slashes: **median / 95 of 100 are faster / slowest**. 30 jumps and steps, 40 to 100 for the rest.
- The files were in Windows' cache. **A cold start was not measured.**
- "Finished areas" were made with the Fast method. Playing them back does not depend on the method.
- The classic window makes videos wider than 1600 px smaller while playing. The others show every pixel.
- During playback of 24 fps the ideal gap is 41.7 ms, of 60 fps 16.7 ms.
- **The first preview after the start takes about 8 s in all four**, as AMD's library is being loaded. The first number in that row is what comes after.
- The slowest single step in each video is the first one, which has to find its place.

### What the measurements changed

| Found | Before | After |
|---|---|---|
| Network modules, sheets and key names were loaded at every start | 1.81 s to the window | 1.49 s |
| Eight threads for decoding were too few for jumps | 1080p at 60 fps: 51 / 98 / 111 ms | 41 / 75 / 89 ms |
| Masks were made in one piece, however empty | 33 ms at 4K, with the same pixels | 14 ms |
| Finished 4K areas were blended on one thread | step 40.8 ms in phase 1.4A | 21.9 ms |
| The measuring tool itself searched the window before opening the video | first picture 2.33 s | 1.65 s, and about half of that difference was never the program's |

## Other times

| | Classic | New |
|---|---|---|
| Closing with a 4K video open | 0.24 and 0.25 s | 0.29 and 0.29 s |
| Closing right after the start, while the AI engine is loading | not measured | 3.1 s in the background, after the window has gone |
| Packaged app: window visible, first / second start | 1.06 / 0.98 s | 2.55 / 1.31 s |
| Packaged app: size on disk / as a zip | 256 / 103 MB (0.3.0-beta.1) | 297 / 119 MB, with both windows |

In the new window, with 4K at 24 fps and real AI (`tools/acceptance.py`, two complete runs):

| | |
|---|---|
| Ten seconds with ProPainter, 241 frames, caches empty | 279 to 280 s, more than a minute of it for loading and for the card's preparations |
| Second area with STTN, the first one reused | 82 s |
| Export of 480 frames in H.264, everything finished | 17.3 and 17.6 s |
| Export with 128 frames still to be made | 46 and 47 s |
| Going to another frame while the AI works | median 2 and 3 ms, worst 171 and 190 |

The AI and the export run in the same worker for both windows, so neither changes their speed.

**Memory over time.** Sixteen videos opened one after another, played and searched: the same 4K video had 825, 878, 889 and 888 MB
in the four rounds, a 1080p video 446, 483, 488 and 499.

## All figures

### Starting, median and worst of six starts

| | Classic | Rust | Quick prototype | **New** |
|---|---|---|---|---|
| Window visible | 1.26 s / 1.28 s | 0.57 s / 0.57 s | 1.09 s / 1.12 s | 1.49 s / 1.49 s |
| First picture of a 1080p video | 1.41 s / 1.44 s | 1.28 s / 1.29 s | 1.21 s / 1.24 s | 1.65 s / 1.66 s |
| Preview key to first finished picture | 598 ms / 8252 ms | 539 ms / 8273 ms | 733 ms / 8351 ms | 619 ms / 8066 ms |

The AI engine alone needs 652 ms for the whole clip (worst 835).

### Playing for 5 seconds: frames per second, skipped frames, gap between frames in ms

| Video | Classic | Rust | Quick prototype | **New** |
|---|---|---|---|---|
| 1080p, 24 fps | 24.0 fps, 0 skipped, 41.7 / 43.1 / 44.2 | 24.0 fps, 0 skipped, 41.7 / 42.0 / 42.3 | 24.0 fps, 0 skipped, 41.8 / 46.6 / 49.4 | 24.0 fps, 0 skipped, 41.6 / 45.6 / 47.0 |
| 1080p, 60 fps | 60.0 fps, 0 skipped, 16.7 / 17.3 / 18.1 | 60.0 fps, 0 skipped, 16.7 / 17.1 / 17.6 | 60.0 fps, 0 skipped, 16.6 / 17.4 / 17.9 | 60.0 fps, 0 skipped, 16.7 / 17.3 / 17.8 |
| 1440p, 24 fps | 24.0 fps, 0 skipped, 41.7 / 42.4 / 48.1 | 24.0 fps, 0 skipped, 41.7 / 42.1 / 42.5 | 24.0 fps, 0 skipped, 41.6 / 43.4 / 46.4 | 24.0 fps, 0 skipped, 41.6 / 46.1 / 47.1 |
| 4K, 24 fps | 24.0 fps, 0 skipped, 41.7 / 42.5 / 43.6 | 24.0 fps, 0 skipped, 41.7 / 42.1 / 42.3 | 24.0 fps, 0 skipped, 41.7 / 42.5 / 48.1 | 24.0 fps, 0 skipped, 41.7 / 45.1 / 46.5 |
| 4K, 60 fps | 53.0 fps, 34 skipped, 16.8 / 46.0 / 65.0 | 60.0 fps, 0 skipped, 16.7 / 17.1 / 18.4 | 60.0 fps, 0 skipped, 16.7 / 17.4 / 19.2 | 60.0 fps, 0 skipped, 16.7 / 17.7 / 18.2 |
| 1080p, uneven frame times | 26.1 fps, 0 skipped, 41.5 / 42.7 / 46.1 | 26.2 fps, 0 skipped, 41.7 / 42.4 / 42.6 | 26.1 fps, 0 skipped, 41.6 / 42.5 / 43.5 | 26.1 fps, 0 skipped, 39.0 / 46.4 / 48.6 |
| 1080p, 6,190 frames | 24.0 fps, 0 skipped, 41.7 / 43.8 / 47.9 | 24.0 fps, 0 skipped, 41.7 / 42.0 / 42.3 | 24.0 fps, 0 skipped, 41.7 / 42.3 / 42.7 | 24.0 fps, 0 skipped, 41.7 / 44.6 / 47.8 |
| 1080p, two finished areas | 24.0 fps, 0 skipped, 41.7 / 42.3 / 47.2 | 24.0 fps, 0 skipped, 41.6 / 42.2 / 42.4 | 24.0 fps, 0 skipped, 41.7 / 42.9 / 53.9 | 24.0 fps, 0 skipped, 41.8 / 46.9 / 49.3 |
| 4K, two finished areas | 24.0 fps, 0 skipped, 41.6 / 51.1 / 67.2 | 24.0 fps, 0 skipped, 41.7 / 42.2 / 42.6 | 24.0 fps, 0 skipped, 41.5 / 44.8 / 51.4 | 24.0 fps, 0 skipped, 41.7 / 45.0 / 48.7 |

### Jump to any frame, ms

| Video | Classic | Rust | Quick prototype | **New** |
|---|---|---|---|---|
| 1080p, 24 fps | 41 / 52 / 53 | 35 / 52 / 52 | 35 / 50 / 50 | 35 / 53 / 53 |
| 1080p, 60 fps | 45 / 70 / 84 | 38 / 73 / 90 | 39 / 68 / 80 | 41 / 75 / 89 |
| 1440p, 24 fps | 59 / 78 / 81 | 49 / 75 / 77 | 54 / 73 / 75 | 59 / 75 / 78 |
| 4K, 24 fps | 118 / 147 / 157 | 102 / 141 / 144 | 96 / 138 / 165 | 95 / 144 / 144 |
| 4K, 60 fps | 144 / 260 / 275 | 104 / 253 / 257 | 121 / 233 / 257 | 124 / 235 / 267 |
| 1080p, uneven frame times | 38 / 55 / 57 | 32 / 77 / 86 | 35 / 49 / 55 | 36 / 48 / 52 |
| 1080p, 6,190 frames | 41 / 52 / 52 | 38 / 52 / 57 | 37 / 47 / 47 | 40 / 53 / 54 |
| 1080p, two finished areas | 59 / 71 / 75 | 33 / 53 / 53 | 44 / 52 / 53 | 40 / 56 / 56 |
| 4K, two finished areas | 157 / 190 / 190 | 112 / 139 / 141 | 119 / 146 / 146 | 107 / 147 / 152 |

### Step to the next frame, ms

| Video | Classic | Rust | Quick prototype | **New** |
|---|---|---|---|---|
| 1080p, 24 fps | 11.0 / 12.3 / 49.7 | 2.2 / 11.0 / 40.7 | 5.4 / 7.2 / 43.3 | 4.5 / 5.0 / 49.7 |
| 1080p, 60 fps | 10.5 / 12.1 / 57.0 | 2.1 / 2.5 / 51.5 | 5.2 / 6.4 / 60.2 | 2.7 / 5.2 / 59.1 |
| 1440p, 24 fps | 15.4 / 23.0 / 67.1 | 2.3 / 2.5 / 2.7 | 6.3 / 10.8 / 64.4 | 5.0 / 6.5 / 71.4 |
| 4K, 24 fps | 27.0 / 33.7 / 134.4 | 3.5 / 18.7 / 112.7 | 8.2 / 9.9 / 123.1 | 6.2 / 8.1 / 131.2 |
| 4K, 60 fps | 25.8 / 39.6 / 189.8 | 3.5 / 5.8 / 167.2 | 8.4 / 9.5 / 208.5 | 6.1 / 8.5 / 176.7 |
| 1080p, uneven frame times | 10.7 / 11.8 / 32.7 | 1.6 / 2.2 / 2.2 | 5.2 / 5.7 / 26.2 | 2.5 / 5.0 / 27.3 |
| 1080p, 6,190 frames | 11.2 / 16.6 / 42.0 | 2.4 / 2.5 / 33.8 | 4.9 / 5.6 / 37.7 | 4.5 / 5.1 / 41.5 |
| 1080p, two finished areas | 24.0 / 31.0 / 62.8 | 5.2 / 15.7 / 49.9 | 12.7 / 16.6 / 51.7 | 6.9 / 12.7 / 55.6 |
| 4K, two finished areas | 66.6 / 100.7 / 174.7 | 18.6 / 22.4 / 129.1 | 31.3 / 45.4 / 141.7 | 21.9 / 28.9 / 143.1 |

### Fast dragging over the whole video: frames drawn of 150 asked in 2.5 s

| Video | Classic | Rust | Quick prototype | **New** |
|---|---|---|---|---|
| 1080p, 24 fps | 150 | 150 | 150 | 150 |
| 4K, 24 fps | 86 | 150 | 148 | 149 |
| 1080p, 6,190 frames | 64 | 108 | 68 | 62 |

### Zooming the timeline, ms

| Video | Classic | Rust | Quick prototype | **New** |
|---|---|---|---|---|
| 1080p, 24 fps | not possible | 1.1 / 1.7 / 2.7 | 6.2 / 48.8 / 82.1 | 5.0 / 6.1 / 8.3 |
| 4K, 24 fps | not possible | 1.2 / 1.4 / 2.8 | 7.0 / 135.0 / 147.2 | 5.1 / 5.9 / 8.2 |
| 1080p, 6,190 frames | not possible | 1.2 / 1.8 / 2.8 | 1.6 / 3.7 / 8.4 | 5.2 / 6.2 / 9.3 |

### Scrolling the timeline, ms

| Video | Classic | Rust | Quick prototype | **New** |
|---|---|---|---|---|
| 1080p, 24 fps | not possible | 1.2 / 1.3 / 1.4 | 3.0 / 3.4 / 3.7 | 5.0 / 5.6 / 6.0 |
| 4K, 24 fps | not possible | 1.1 / 1.3 / 1.8 | 2.9 / 3.3 / 3.7 | 5.0 / 5.9 / 6.6 |
| 1080p, 6,190 frames | not possible | 1.1 / 1.2 / 1.2 | 2.8 / 3.2 / 3.4 | 5.0 / 5.7 / 6.0 |

### Zooming the picture, ms

| Video | Classic | Rust | Quick prototype | **New** |
|---|---|---|---|---|
| 1080p, 24 fps | 2.7 / 3.0 / 3.1 | 0.7 / 0.8 / 0.9 | 1.5 / 2.3 / 3.4 | 1.9 / 3.4 / 6.5 |
| 4K, 24 fps | 2.8 / 5.0 / 10.3 | 1.1 / 1.1 / 1.5 | 1.5 / 2.1 / 3.1 | 1.6 / 2.4 / 3.4 |
| 1080p, 6,190 frames | 2.8 / 3.6 / 4.4 | 0.7 / 1.0 / 1.1 | 1.5 / 2.2 / 3.5 | 1.8 / 2.3 / 3.5 |

### A brush movement, ms

| Video | Classic | Rust | Quick prototype | **New** |
|---|---|---|---|---|
| 1080p, 24 fps | 4.6 / 5.2 / 5.5 | 1.7 / 2.0 / 2.2 | 4.2 / 5.1 / 5.3 | 2.3 / 3.1 / 4.5 |
| 4K, 24 fps | 8.8 / 11.3 / 13.6 | 2.0 / 2.5 / 2.5 | 6.7 / 7.4 / 9.5 | 3.7 / 5.3 / 6.7 |
| 1080p, 6,190 frames | 4.7 / 5.1 / 7.7 | 1.6 / 2.0 / 2.1 | 3.9 / 4.6 / 5.2 | 2.7 / 3.3 / 5.0 |

### Changing the expansion until the mask is redrawn, ms

| Video | Classic | Rust | Quick prototype | **New** |
|---|---|---|---|---|
| 1080p, 24 fps | not possible | 33 / 36 / 36 | 27 / 34 / 34 | 20 / 28 / 28 |
| 4K, 24 fps | not possible | 114 / 129 / 129 | 107 / 114 / 114 | 43 / 48 / 48 |
| 1080p, 6,190 frames | not possible | 33 / 36 / 36 | 23 / 32 / 32 | 22 / 26 / 26 |

### Changing the window size, ms

| Video | Classic | Rust | Quick prototype | **New** |
|---|---|---|---|---|
| 1080p, 24 fps | 8.9 / 9.9 / 9.9 | 7.3 / 9.2 / 9.2 | 0.7 / 10.1 / 10.1 | 2.4 / 12.6 / 12.6 |
| 4K, 24 fps | 9.1 / 9.7 / 9.7 | 7.0 / 8.7 / 8.7 | 0.8 / 11.3 / 11.3 | 2.7 / 23.1 / 23.1 |
| 1080p, 6,190 frames | 8.7 / 10.5 / 10.5 | 7.0 / 9.2 / 9.2 | 0.8 / 10.3 / 10.3 | 2.5 / 8.5 / 8.5 |

### All thumbnails in view, ms

| Video | Classic | Rust | Quick prototype | **New** |
|---|---|---|---|---|
| 1080p, 24 fps | not possible | 272 | 332 | 177 |
| 1080p, 60 fps | not possible | 528 | 338 | 322 |
| 1440p, 24 fps | not possible | 500 | 492 | 481 |
| 4K, 24 fps | not possible | 490 | 907 | 415 |
| 4K, 60 fps | not possible | 1253 | 1104 | 982 |
| 1080p, uneven frame times | not possible | 523 | 329 | 594 |
| 1080p, 6,190 frames | not possible | 357 | 338 | 294 |
| 1080p, two finished areas | not possible | 276 | 313 | 436 |
| 4K, two finished areas | not possible | 488 | 886 | 1088 |

### Memory in MB, doing nothing / playing

| Video | Classic | Rust | Quick prototype | **New** |
|---|---|---|---|---|
| 1080p, 24 fps | 215 / 259 | 298 / 727 | 360 / 415 | 324 / 342 |
| 1080p, 60 fps | 236 / 225 | 404 / 732 | 388 / 405 | 321 / 327 |
| 1440p, 24 fps | 301 / 380 | 566 / 882 | 617 / 709 | 418 / 489 |
| 4K, 24 fps | 497 / 713 | 642 / 1243 | 1016 / 1143 | 623 / 846 |
| 4K, 60 fps | 508 / 592 | 896 / 1218 | 1050 / 1100 | 692 / 790 |
| 1080p, uneven frame times | 239 / 223 | 299 / 728 | 423 / 425 | 301 / 320 |
| 1080p, 6,190 frames | 226 / 269 | 508 / 933 | 381 / 423 | 325 / 338 |
| 1080p, two finished areas | 245 / 303 | 316 / 725 | 378 / 440 | 326 / 363 |
| 4K, two finished areas | 562 / 957 | 642 / 1177 | 1004 / 1367 | 720 / 873 |

### Processor, playing (100 % is one of 32 threads)

| Video | Classic | Rust | Quick prototype | **New** |
|---|---|---|---|---|
| 1080p, 24 fps | 312 % | 24 % | 30 % | 23 % |
| 1080p, 60 fps | 593 % | 32 % | 40 % | 42 % |
| 1440p, 24 fps | 552 % | 47 % | 28 % | 29 % |
| 4K, 24 fps | 566 % | 32 % | 58 % | 55 % |
| 4K, 60 fps | 985 % | 88 % | 120 % | 99 % |
| 1080p, uneven frame times | 267 % | 24 % | 26 % | 28 % |
| 1080p, 6,190 frames | 280 % | 14 % | 14 % | 24 % |
| 1080p, two finished areas | 580 % | 23 % | 50 % | 62 % |
| 4K, two finished areas | 710 % | 112 % | 171 % | 152 % |

### Processor, doing nothing

| Video | Classic | Rust | Quick prototype | **New** |
|---|---|---|---|---|
| 1080p, 24 fps | 0.3 % | 1.6 % | 1.6 % | 0.6 % |
| 1080p, 60 fps | 0.0 % | 1.6 % | 0.0 % | 0.0 % |
| 1440p, 24 fps | 1.3 % | 0.6 % | 0.3 % | 0.0 % |
| 4K, 24 fps | 5.9 % | 0.6 % | 0.0 % | 0.3 % |
| 4K, 60 fps | 5.6 % | 0.9 % | 0.0 % | 0.0 % |
| 1080p, uneven frame times | 0.9 % | 0.9 % | 0.0 % | 0.3 % |
| 1080p, 6,190 frames | 0.9 % | 1.3 % | 0.9 % | 0.0 % |
| 1080p, two finished areas | 1.3 % | 1.3 % | 0.0 % | 0.0 % |
| 4K, two finished areas | 0.9 % | 1.6 % | 0.0 % | 0.0 % |

### Graphics card, playing: memory and load

| Video | Classic | Rust | Quick prototype | **New** |
|---|---|---|---|---|
| 1080p, 24 fps | 0 MB, 0 % | 232 MB, 1 % | 79 MB, 2 % | 79 MB, 1 % |
| 1080p, 60 fps | 0 MB, 0 % | 232 MB, 3 % | 81 MB, 4 % | 80 MB, 3 % |
| 1440p, 24 fps | 0 MB, 0 % | 296 MB, 2 % | 90 MB, 3 % | 88 MB, 2 % |
| 4K, 24 fps | 0 MB, 0 % | 328 MB, 3 % | 121 MB, 5 % | 121 MB, 3 % |
| 4K, 60 fps | 0 MB, 0 % | 328 MB, 7 % | 121 MB, 13 % | 124 MB, 8 % |
| 1080p, uneven frame times | 0 MB, 0 % | 232 MB, 1 % | 77 MB, 2 % | 79 MB, 1 % |
| 1080p, 6,190 frames | 0 MB, 0 % | 232 MB, 1 % | 79 MB, 2 % | 80 MB, 1 % |
| 1080p, two finished areas | 0 MB, 0 % | 297 MB, 2 % | 79 MB, 2 % | 80 MB, 1 % |
| 4K, two finished areas | 0 MB, 0 % | 457 MB, 4 % | 121 MB, 5 % | 122 MB, 3 % |

"Drawn" in fast dragging: with 6,190 frames, every wish is far from the last one, so none keeps up. They show the newest wish and leave out the
ones between, which is right.

## Repeating it

```powershell
.venv\Scripts\python tools\hidden_desktop.py .venv\Scripts\python experiments\frontend\tools\bench.py build\p14\out\bench --only widgets,rust,quick,new
```

Add `--starts 6 --clips 1080p24` for starting times, `--jobs` for previews. `experiments\frontend\tools\bench_tables.py build\p14\out\bench` prints
the tables of this page. The videos are made by `experiments\frontend\tools\footage.py`. The figures of phase 1.4A are in the history of this file.
