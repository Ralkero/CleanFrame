# Visual regression

A way to tell a change in CleanFrame from a limit of an AI model. Sixteen videos are drawn by a program, so the picture
*without* the thing to remove is known exactly. CleanFrame removes it, through the same code as the app, and the result
is compared with the truth. The numbers of one day are kept and later runs are set beside them.

Nothing here judges whether a reconstruction is *good*. A model that cannot draw hair scores badly on the hair scene on
every day; that is a limit. If it scores worse tomorrow than today, something in CleanFrame changed; that is a regression.

- Scenes: `src/cleanframe/evaluation/scenarios.py`
- Running and measuring: `src/cleanframe/evaluation/regression.py`, metrics in `evaluation/metrics.py`
- Command: `tools/visual_regression.py`
- Automatic tests: `tests/test_visual_regression.py`, baseline `tests/baselines/visual-tests-opencv.json`
- Baseline of the full-size suite on the development computer: `tests/baselines/visual-extended-rx9070xt.json`

## Running it

```powershell
# Every scene with every installed engine, 480 × 270, 24 frames. About 5 minutes with a GPU.
.venv\Scripts\python tools\visual_regression.py local\visual --suite routine

# Full size: 1080p (every scene, every engine, 48 frames) and 4K (a selection, 24 frames). Under an hour on an RX 9070 XT.
.venv\Scripts\python tools\visual_regression.py local\visual-full --suite extended --repeat 2 --repeat-scenes hair_strands,big_logo,hard_cut,protected --clips

# Against an earlier measurement
.venv\Scripts\python tools\visual_regression.py local\visual-full --suite extended --baseline tests\baselines\visual-extended-rx9070xt.json

# Anything else
.venv\Scripts\python tools\visual_regression.py local\x --scenarios hard_cut,protected --engines sttn --sizes 720p --frames 40

# Is something after a cut a leak, or the engine's own doing? See "Cuts" below.
.venv\Scripts\python tools\cut_control.py --engine propainter --size 2160p

# What every computer runs, Linux in CI included: the basic fill, 320 × 180, in about a minute
.venv\Scripts\python -m pytest tests\test_visual_regression.py
```

The output folder gets `results.json` (every number), `results.md` (a table), `sheets\<scene>-<engine>-<size>.png` and, with
`--clips`, `clips\*.mp4`. `--resume` continues a run that was cut short. The folder is large and does not belong in Git; the
videos of each case are deleted as soon as it is measured unless `--keep` is given.

### How a run ends

A baseline that is given with `--baseline` is compared with, all of it, or the run does not end well. (Up to
0.4.0-preview.3 a case was compared only if the baseline happened to have it, so a run against a baseline of other cases,
or against a file that was not there, ended with 0 having compared nothing.)

| code | meaning |
|---:|---|
| 0 | Every exact rule held and everything that was asked for ran. With a baseline: every planned case was judged against it and none is worse |
| 1 | An exact rule was broken, or a number is worse than the baseline allows |
| 2 | Something that was asked for could not run (an engine is not installed, a case failed) |
| 3 | The comparison is **incomplete**: planned cases are not in the baseline, or some of it was made on other hardware |
| 4 | The comparison is **unavailable**: the baseline is missing, damaged, unfinished or of another format, or not one case of the run could be judged against it |

If several are true the order is 1, 2, 4, 3. The last line of the output says `RESULT <code>: …`.

The summary, and `about.outcome` in `results.json`, keep three things apart that used to share one number:

- **exact checks**: passed or failed. They are made in every run, whatever happens to the baseline.
- **historical comparison**: `not requested` (no baseline was given), `passed` (every planned case was judged, none is
  worse), `regression`, `incomplete`, `unavailable`, or `partial` (see below). Only a whole comparison is ever called passed.
- **execution**: complete or failed.

The baseline is read and checked before anything is measured: a run of hours does not end with "the file was not there".
It is refused, with code 4 and the reason, if it is not there; is not JSON, or is cut off; has no cases; has a case without
scenario, engine, size and device; has the same case twice; has a case without a number for PSNR, SSIM or error; is of
another format; allows differences for other numbers than this version compares; or is the record of a run that was cut
short or in which something could not be run (`about.unfinished`, `about.engines_not_run`,
`about.cases_that_could_not_run`).

Listed separately in the summary and in `about.historical_comparison`: cases judged, numbers worse, planned cases that
are not in the baseline, cases in the baseline that this run did not plan (a baseline of a whole suite may be used for
a part of it; that is no fault), cases whose baseline was made on other hardware, and settings that are not the same
(model, working scale, window, number of areas; these cases are judged all the same).

Two options say that less than everything is meant. Neither makes nothing enough: if not one case can be compared, the
run ends with 4 with either.

- `--allow-partial-baseline`: planned cases that are not in the baseline, or cannot be judged against it, do not end the
  run with 3. They are listed, the comparison is called **PARTIAL**, and the exit code is 0 if at least one case was
  judged and none is worse.
- `--cross-hardware`: for a baseline made on other hardware. The differences are shown as *measured, not judged*, and
  the comparison is called **PARTIAL**, never passed.

It uses installed models for reading only and never touches a person's CleanFrame data (`tools/isolated.py`).

## The scenes

Each is `frames × height × width`, drawn from a seed. The same seed gives the same video on every computer, which a test
checks. Everything scales with the height.

| | Scene | What it is there to catch |
|---|---|---|
| 1 | `flat_colour` | Flat-colour animation. Any wrong shade or leftover edge shows at once |
| 2 | `lines_through_text` | Thin ink lines pass under text and have to continue on the other side |
| 3 | `hair_strands` | Strands a pixel or two wide that sway: smearing and flicker |
| 4 | `saturated_cuts` | Four shots in pure colours. Colour of one shot in the next is plain to see (the case behind CF-01) |
| 5 | `live_texture` | Detail as a camera records it, moving slowly: the usual case |
| 6 | `moving_fabric` | A fine weave that ripples. Repeats make wrong guesses look plausible, and shimmer |
| 7 | `small_letters` | Each letter painted by itself: many small holes with real picture between them |
| 8 | `big_logo` | A large opaque box. Nothing of the picture is left inside it |
| 9 | `translucent` | A half-transparent overlay. It is removed like any other; nothing is "un-mixed" |
| 10 | `moving_background` | A steady pan: what is hidden now was visible a moment ago |
| 11 | `fast_camera` | The picture moves far between frames, with shake |
| 12 | `hard_cut` | Two unrelated shots. Nothing of one may appear in the other |
| 13 | `gradual_fade` | One shot dissolves into another: no cut to respect, brightness changes |
| 14 | `several_areas` | Three areas far apart, each for its own stretch of time |
| 15 | `overlapping` | Two areas painted side by side that overlap once each is widened |
| 16 | `protected` | A sign that must stay, right beside what goes; painted over and protected |

No footage of anybody is used, so there is no licence to consider and nothing private in the evidence.

## What is done with a scene

1. The video with the overlay and the video without it are written **without loss** (H.264, `qp=0`), through the same
   conversion to YUV 4:2:0. So what CleanFrame reads is exactly what is compared, and away from the overlay the two files
   hold the same samples.
2. The areas are painted as a person would: a band over text, a box over a logo, letter by letter for scene 7.
   Expansion and feathering are the defaults for that picture height.
3. `Job` reconstructs and `export()` writes the file, also without loss. These are the classes the app uses; no shortcut
   is taken around planning, scene detection, sizing, storing or blending.
4. The export is read back and measured.

## What is measured

**Exact rules.** They hold whatever an engine paints, on every computer, and are not thresholds:

| | Rule |
|---|---|
| Frames | The export has as many frames as the source |
| Timing | Every frame is at its time in the source, to the tick (`timing_ms` is 0) |
| Size | Same width and height |
| Outside the mask | No stored sample differs from the source by even one level: brightness for every pixel outside the *effective* mask, colour for every colour sample none of whose four pixels is inside it (`outside_luma`, `outside_colour`) |
| Protection | No brightness sample of a protected pixel differs (`protected_luma`) |

The effective mask is taken from what the job itself worked with (the painted area after expansion and feathering, minus
protection), not from the scene's description. Colour is stored once for four pixels in 4:2:0, so a colour sample that a
protected pixel shares with a replaced one does change; that is how the format works, and it is why the protection rule is
stated for brightness.

**Quality inside the removed part**, against the true picture:

| Number | Meaning | Better |
|---|---|---|
| `psnr`, `ssim` | Likeness to the truth, over the effective mask only, so untouched background cannot flatter it | higher |
| `untouched_psnr`, `untouched_ssim` | The same for the video with the overlay still in it: what doing nothing scores | |
| `error` | Mean difference in 8-bit levels | lower |
| `edge_error` | The same in a ring just inside the mask's edge: the seam | lower |
| `flicker` | How far the change from frame to frame departs from the true change. A wrong but steady fill scores low | lower |
| `warp_error` | Change along the true motion (optical flow of the truth) | lower |
| `cut_error`, `shot_error` | Error on the two frames each side of a cut, and elsewhere | |
| `cut_leak_percent` | Around cuts: of the pixels where the two shots differ clearly, the share that looks more like the *other* shot than its own, by at least 16 levels | lower |

**Cost:** seconds for reconstruction and export, frames per second, peak memory of the process and peak GPU memory. These
describe one run on one computer with whatever else was running; speed is compared properly by `tools/measure.py`.

**Also recorded:** device, working scale, frames per run, number of pieces, stand-ins, memory events, and what the
exporter's own integrity check said.

## Evidence

For every case, one picture with five panels for a frame in the middle (and for the first frame after a cut): the true
picture, the video with the overlay, the effective mask, CleanFrame's result, and the difference to the truth, times 8.
With `--clips`, a video of truth, overlay and result side by side, at full size and at most 960 × 540 around the removed
part, because scaling down would hide exactly the shimmer it is for.

A few of these pictures are in [audits/images](audits/images) as examples. The rest are made by the command.

## Baselines, and how much a number may move

**No threshold was chosen before measuring.** The order was: build the scenes, measure, repeat, and only then decide what
counts as different.

1. **Spread between repeated runs.** With `--repeat N`, each case runs N times from nothing, and the largest difference of
   each number is recorded, as is the largest difference of any pixel between two results.
2. **Allowed difference** = three times that spread, and never less than a floor: 0.1 dB PSNR, 0.005 SSIM, 0.25 levels of
   error, edge error and flicker, 0.5 points of cut leak. The floor is what rounding of the stored numbers and a
   different build of the same libraries can move. It is stored in the baseline file under `about.allowed`, so a
   baseline always carries its own rule.
3. **Only worse counts.** A number that improved is never reported.
4. **Hardware.** A case is judged against the baseline only if both were made on the same thing: the same device word,
   and for `cuda` the same graphics card by name (`about.gpu`, as PyTorch names it). The word alone does not say that:
   the AMD runtime CleanFrame uses on Radeon cards calls itself `cuda`, as every NVIDIA card does. A baseline that does not
   name its card is not taken for the same card. On the processor nothing more is asked, so the basic fill is judged on
   any computer. Anything else is listed as *other hardware, not judged*, because a different GPU, driver or PyTorch
   build may legitimately give other pixels, and makes the comparison incomplete unless `--cross-hardware` says it is
   meant. The exact rules are judged everywhere. Assumptions: two cards of the same name are taken for equal, and the
   driver and PyTorch versions are recorded (`about.pytorch`, `about.platform`) and not compared.
5. **Missing is not passing.** A number that is absent on one side is reported as missing.

What was observed:

| Suite | Cases | Repeated | Largest difference of any number between repeats | Largest difference of any pixel |
|---|---:|---:|---:|---:|
| tests (320 × 180, OpenCV fill, processor) | 16 | all | 0 | 0 |
| routine (480 × 270, four engines) | 64 | all | 0 | 0 |
| extended (1080p and 4K, four engines) | 80 | 26 (four scenes, every engine and size they have) | 0 | 0 |

On this computer (RX 9070 XT, PyTorch 2.15.0 with ROCm 10.2, Windows 11) every repeated run gave the same file, pixel for
pixel, on the processor and on the graphics card. So the measured spread is zero and the floor alone decides here. That is a
statement about this computer and these library versions. It is not a promise that GPU inference is deterministic anywhere
else, which is why the margin is not set to zero.

**Free graphics memory.** Repeating a run gives the same pixels only while the engine is given the same number of frames
per call, and ProPainter takes that number (and at 4K its working size) from the graphics memory that is free when the job
starts. The extended baseline was made at night. Run by day during phase 1.4D.1, with about 3 GB of the card's memory held
by other programs, 78 of 80 cases matched exactly and eight ProPainter cases ran with other settings; one of them
(`big_logo` at 1080p: 43 frames per call instead of 53) was worse than allowed, and the run ended with 1. The
audited version, run right after it under the same conditions, gave the same numbers as the new one. So: close programs
that use the graphics card before comparing with this baseline, and read "judged, with settings that are not the same as
in the baseline" in the summary before reading a regression as one. The cases are still judged, because a difference that
nobody has explained should not pass as a success.

**Windows against Linux.** The baseline of the tests suite was made on Windows. GitHub's Ubuntu machine, with other builds of
OpenCV, FFmpeg and numpy, passes the comparison with the floor margins, and every exact rule (workflow `linux.yml`). The AI
engines have not been run on a second computer; nobody knows yet how far their numbers move between graphics cards.

**Does it notice anything?** A check that cannot fail proves nothing, so `tests/test_visual_regression.py` damages results
on purpose:

| Damage | Noticed |
|---|---|
| One level added to one brightness sample outside the mask | yes, exact rule |
| One level added to one protected pixel | yes, exact rule |
| One frame missing from the export | yes, exact rule |
| One frame 1/24 s late | yes, exact rule |
| An engine that returns the picture unchanged | yes, in all 16 scenes |
| An engine that secretly works at half size and scales up | yes in 15 scenes, **no in `moving_fabric`** |
| Pixels of the other shot at a cut | yes, counted exactly in a constructed case |

## What the suite cannot see

- **Half size on the fabric scene, with the basic fill.** That fill smears a fine weave just as much at full size, so the
  numbers do not move. A hidden reduction of resolution is caught on the other fifteen scenes, and independently by the
  working scale that every result records and every report shows.
- **Whether a picture looks right to a person.** PSNR and SSIM reward blur. An engine that invents sharp, plausible detail in
  the wrong place can score below one that leaves a smear. That is why the sheets and clips exist, and why this suite
  compares a version with itself and does not rank engines.
- **`cut_leak_percent` has a floor that is not leakage.** OpenCV fill and LaMa work on one frame at a time and cannot carry
  anything across a cut, yet they score above zero wherever a blurred fill happens to be nearer to the other shot's colour.
  Their values on a scene are the floor to read STTN's and ProPainter's against.
- **Real footage.** Compression noise, grain, motion blur, interlacing and HDR are not in these scenes. The benchmarks in
  [BENCHMARKS.md](../BENCHMARKS.md) use real clips.
- **Compressed sources.** Scenes are written without loss so that the exact rules can be exact. How CleanFrame treats a
  compressed source is covered by `tests/test_media.py` and `tests/test_blending.py`.
- **Small scenes are hard on the AI engines.** At 320 × 180 and 480 × 270 the crop given to a model is a few dozen pixels
  high; the full-size suite is the one that says something about quality.
- **Translucent overlays.** In PSNR, leaving a half-transparent overlay in can score as well as removing it, since half the
  true picture is still there. The test for that scene therefore does not require the result to beat doing nothing.

## Adding a scene or a number

Add a function to `scenarios.py` and to `SCENARIOS`; it must return the truth, the source and what to paint. Then make the
baselines again and say so in the commit, because every later comparison starts from that day:

```powershell
.venv\Scripts\python tools\visual_regression.py local\b --suite tests --repeat 2 --write-baseline tests\baselines\visual-tests-opencv.json
.venv\Scripts\python tools\visual_regression.py local\c --suite extended --repeat 2 --write-baseline tests\baselines\visual-extended-rx9070xt.json
```

`--write-baseline` saves only a run that is whole and has nothing wrong with it: every planned case measured, every
engine run, no exact rule broken, and, if it was compared with a baseline, nothing worse than that allows. Otherwise it
prints `BASELINE NOT WRITTEN` with the reason and leaves the file that is there as it is. The file is written beside its
place and then put there, so a run that is cut short while saving leaves the old one whole. A saved baseline has
`about.complete: true` and `about.planned`. Baselines that are short on purpose are not made by this tool; a file that
says `about.partial: true` is read, and the summary says that it does.

The allowed differences were not changed for any of this.

A baseline must never be re-made to make a failing comparison pass without the reason being understood and written down.

## Results of the first full run

27 December 2026, RX 9070 XT (16 GB), Ryzen 9 5950X, Windows 11, PyTorch 2.15.0+rocm10.2.0. 80 cases in 67 minutes
(26 of them twice). Every number and the hardware are in `tests/baselines/visual-extended-rx9070xt.json`.

- **Exact rules: 80 of 80 cases, no exception.** No sample outside the effective mask differs, at 1080p or 4K, with any
  engine; no protected pixel differs; every frame is there at its time. The exporter's own check agreed in all 80
  (frames, order, timing, pictures, size and sound passed).
- **Cases that could not run: 0. Engines not installed: none.**
- **ProPainter worked at reduced size in all seven 4K cases** (55 to 80 %), because the planner found that the crop did not fit
  into the graphics memory otherwise; one of them (`several_areas`) also had two memory events. This is the behaviour of
  1.4C, unchanged, and each result and report records it. It is why ProPainter's 4K numbers are below its 1080p numbers.
  The other engines worked at full size everywhere.
- Highest graphics memory in use by PyTorch: 8.1 GB. Highest memory of the process: 7.2 GB.

### 1080p, 48 frames

PSNR in dB / mean error in levels / flicker, inside the removed part. "untouched" is the PSNR of doing nothing.

| Scene | untouched | Fast (OpenCV) | Balanced (LaMa) | Steady (STTN) | High quality (ProPainter) |
|---|---:|---:|---:|---:|---:|
| `big_logo` | 6.7 | 15.0 / 29.6 / 3.7 | 14.9 / 30.9 / 4.4 | 15.2 / 30.6 / 3.4 | 17.3 / 21.1 / 4.0 |
| `fast_camera` | 10.4 | 19.8 / 15.3 / 15.7 | 22.4 / 12.4 / 12.8 | 21.5 / 12.9 / 14.2 | 23.8 / 8.3 / 9.8 |
| `flat_colour` | 10.4 | 30.5 / 3.9 / 0.8 | 33.3 / 4.1 / 0.5 | 33.5 / 2.6 / 0.3 | 37.3 / 2.2 / 0.7 |
| `gradual_fade` | 10.1 | 17.4 / 18.0 / 5.7 | 19.7 / 15.3 / 5.9 | 18.6 / 16.9 / 6.2 | 19.8 / 13.6 / 5.7 |
| `hair_strands` | 10.5 | 16.5 / 20.9 / 15.1 | 19.9 / 11.9 / 11.3 | 17.9 / 17.2 / 14.7 | 18.3 / 14.3 / 13.5 |
| `hard_cut` | 10.5 | 20.5 / 9.8 / 3.6 | 23.0 / 8.2 / 3.6 | 21.4 / 9.1 / 3.9 | 22.8 / 6.7 / 3.5 |
| `lines_through_text` | 9.7 | 11.5 / 38.9 / 17.0 | 17.3 / 13.3 / 11.7 | 13.3 / 24.4 / 12.1 | 14.7 / 18.1 / 12.2 |
| `live_texture` | 9.8 | 15.4 / 23.4 / 6.0 | 17.3 / 21.4 / 6.4 | 16.9 / 21.5 / 6.7 | 17.7 / 18.1 / 5.9 |
| `moving_background` | 9.4 | 15.2 / 23.8 / 9.9 | 18.1 / 18.7 / 9.3 | 16.4 / 21.1 / 10.6 | 18.9 / 13.9 / 8.5 |
| `moving_fabric` | 11.5 | 21.6 / 16.0 / 7.7 | 23.6 / 12.6 / 8.3 | 22.4 / 14.9 / 7.6 | 22.5 / 14.7 / 8.7 |
| `overlapping` | 7.4 | 17.8 / 18.0 / 3.9 | 20.1 / 15.1 / 4.4 | 18.8 / 15.9 / 3.8 | 17.4 / 17.0 / 4.3 |
| `protected` | 10.1 | 14.3 / 31.1 / 4.0 | 15.6 / 27.5 / 5.0 | 14.6 / 32.3 / 4.0 | 15.9 / 23.2 / 4.2 |
| `saturated_cuts` | 8.8 | 15.8 / 16.6 / 3.7 | 21.8 / 10.8 / 2.5 | 20.5 / 11.9 / 2.8 | 21.9 / 8.1 / 2.5 |
| `several_areas` | 8.1 | 16.1 / 19.6 / 5.6 | 20.5 / 14.2 / 5.2 | 19.6 / 13.4 / 5.1 | 24.3 / 5.9 / 4.0 |
| `small_letters` | 9.7 | 18.7 / 13.1 / 4.1 | 24.2 / 6.7 / 3.8 | 23.1 / 7.9 / 3.9 | 31.6 / 2.8 / 2.3 |
| `translucent` | 14.0 | 12.5 / 37.8 / 8.8 | 13.4 / 34.7 / 9.4 | 13.8 / 34.1 / 8.3 | 14.0 / 28.9 / 8.6 |

### 4K, 24 frames

| Scene | untouched | Fast (OpenCV) | Balanced (LaMa) | Steady (STTN) | High quality (ProPainter) |
|---|---:|---:|---:|---:|---:|
| `big_logo` | 6.9 | 14.9 / 30.4 / 4.0 | 14.7 / 32.4 / 4.2 | 14.0 / 36.6 / 3.1 | 15.3 / 26.7 / 5.6 (at 55 %) |
| `flat_colour` | 10.9 | – | – | – | 29.1 / 4.4 / 0.9 (at 70 %) |
| `hair_strands` | 11.1 | 18.8 / 15.4 / 13.4 | 21.7 / 10.2 / 8.9 | 19.2 / 16.1 / 11.6 | 20.0 / 12.7 / 12.5 (at 70 %) |
| `hard_cut` | 10.7 | – | – | – | 18.8 / 13.7 / 5.6 (at 70 %) |
| `live_texture` | 10.3 | 15.3 / 25.7 / 7.7 | 16.8 / 23.6 / 7.9 | 15.3 / 31.9 / 7.6 | 16.8 / 21.3 / 7.7 (at 70 %) |
| `protected` | 10.2 | – | – | – | 15.4 / 26.9 / 5.5 (at 65 %) |
| `several_areas` | 8.1 | – | – | – | 17.6 / 16.7 / 7.7 (at 80 %) |

### Cuts

`cut_leak_percent`, lower is better:

| | OpenCV | LaMa | STTN | ProPainter |
|---|---:|---:|---:|---:|
| `hard_cut` 1080p | 0.52 | 0.54 | 0.48 | 0.33 |
| `saturated_cuts` 1080p | 4.96 | 0.30 | 1.22 | 0.66 |
| `hard_cut` 4K | – | – | – | 4.67 |

OpenCV and LaMa see one frame at a time, so their values are what the measure shows when nothing can leak. STTN and
ProPainter are within that range at 1080p.

The 4.67 at 4K stood out, and its picture shows a pale streak where the caption was
([sheet](audits/images/hard_cut-propainter-2160p.png)). It was looked into, because a leak across a cut is exactly what CF-01
was about. `tools/cut_control.py` reconstructs the scene and then its second shot alone, as a video in which the first shot
does not exist:

| | Frames given to the engine together | Error of the twelve frames after the cut |
|---|---|---|
| with the shot before | 0 to 12, 12 to 24 | 10.88, 10.46, 10.24, 10.01, 9.79, 9.61, 9.37, 8.86, 8.33, 7.85, 7.48, 7.37 |
| second shot alone | 0 to 12 | 10.88, 10.46, 10.24, 10.01, 9.79, 9.61, 9.37, 8.86, 8.33, 7.85, 7.48, 7.37 |

Identical to the last digit, so nothing of the first shot is in it. The streak is what ProPainter paints at 70 % size from
twelve frames of a flat, unmoving picture: a limit of the model at that size, not a leak. The measure cannot tell the two
apart by itself, which is one more reason it is read against a control.

```powershell
.venv\Scripts\python tools\cut_control.py --engine propainter --size 2160p
```

### What the pictures show

Looked at by eye, not only measured: the sheets in [audits/images](audits/images) and the others of the run.

- `small_letters`, `several_areas`, `flat_colour`: ProPainter's result is hard to tell from the truth at 1080p.
- `big_logo`: every engine leaves a blur. Nothing of the picture was visible there in any frame, so there is nothing to find.
- `hair_strands`, `lines_through_text`, `moving_fabric`: fine structure is hard for all four. LaMa continues most of the lines
  across the gap ([sheet](audits/images/lines_through_text-lama-1080p.png)); the basic fill does not.
- `translucent`: no engine reaches the PSNR of leaving the overlay in (14.0 dB). The overlay is gone, and what is painted in its
  place is a rough guess of the shapes behind it ([sheet](audits/images/translucent-propainter-1080p.png)).
  This is the weakness of PSNR described above.
- `protected`: the sign that must stay is untouched to the sample with every engine. Around it, STTN smears the sign's red into
  what it paints ([sheet](audits/images/protected-sttn-1080p.png), edge error 16.3); the others do not.

### 480 × 270, the routine suite

PSNR in dB / mean error in levels / flicker. At this size the crop a model sees is a few dozen pixels high.

| Scene | untouched | Fast (OpenCV) | Balanced (LaMa) | Steady (STTN) | High quality (ProPainter) |
|---|---:|---:|---:|---:|---:|
| `big_logo` | 7.5 | 16.2 / 24.1 / 2.9 | 17.3 / 22.8 / 4.8 | 16.9 / 24.3 / 3.2 | 17.2 / 22.0 / 3.1 |
| `fast_camera` | 9.6 | 15.9 / 21.7 / 14.1 | 16.1 / 22.2 / 15.6 | 16.8 / 21.3 / 14.9 | 21.9 / 10.6 / 11.8 |
| `flat_colour` | 8.6 | 30.1 / 2.5 / 0.4 | 32.9 / 3.9 / 0.4 | 33.8 / 2.8 / 0.3 | 34.4 / 1.9 / 0.7 |
| `gradual_fade` | 9.7 | 15.3 / 27.6 / 6.7 | 19.1 / 19.1 / 8.4 | 16.5 / 24.1 / 7.4 | 17.4 / 21.2 / 7.1 |
| `hair_strands` | 10.2 | 17.4 / 22.9 / 13.1 | 18.3 / 17.4 / 14.0 | 18.2 / 18.1 / 12.0 | 18.9 / 17.2 / 12.1 |
| `hard_cut` | 8.9 | 19.3 / 12.0 / 4.5 | 22.6 / 9.0 / 4.6 | 20.5 / 11.3 / 5.3 | 21.8 / 9.5 / 4.5 |
| `lines_through_text` | 7.5 | 12.4 / 42.8 / 11.1 | 13.3 / 30.5 / 15.6 | 13.5 / 28.3 / 8.4 | 13.7 / 27.5 / 9.1 |
| `live_texture` | 9.4 | 16.8 / 16.6 / 6.2 | 21.7 / 11.3 / 6.6 | 20.1 / 12.2 / 7.1 | 21.8 / 9.5 / 5.8 |
| `moving_background` | 10.0 | 16.0 / 22.1 / 9.4 | 18.4 / 19.3 / 10.9 | 17.6 / 18.9 / 10.3 | 18.3 / 16.5 / 9.1 |
| `moving_fabric` | 10.7 | 21.6 / 17.7 / 7.4 | 20.8 / 18.3 / 10.5 | 21.7 / 17.7 / 8.1 | 21.3 / 18.0 / 8.4 |
| `overlapping` | 8.6 | 17.2 / 15.4 / 2.4 | 20.0 / 11.1 / 3.2 | 18.6 / 11.7 / 2.6 | 17.2 / 13.5 / 2.9 |
| `protected` | 8.4 | 15.4 / 27.1 / 3.5 | 19.6 / 17.5 / 4.3 | 15.9 / 25.2 / 3.5 | 19.9 / 14.4 / 3.3 |
| `saturated_cuts` | 8.9 | 14.8 / 17.8 / 6.2 | 21.0 / 8.3 / 3.5 | 16.5 / 13.2 / 5.2 | 20.3 / 7.2 / 3.5 |
| `several_areas` | 9.7 | 16.3 / 21.4 / 4.5 | 19.9 / 14.5 / 5.2 | 23.1 / 10.3 / 4.5 | 25.6 / 7.4 / 3.6 |
| `small_letters` | 8.9 | 16.8 / 19.5 / 2.5 | 20.6 / 13.2 / 3.5 | 18.7 / 16.1 / 2.5 | 22.0 / 10.5 / 2.5 |
| `translucent` | 14.2 | 13.7 / 34.7 / 8.7 | 14.9 / 30.4 / 13.1 | 13.8 / 34.3 / 9.6 | 14.2 / 31.9 / 9.6 |

64 of 64 cases, each twice, 5.8 minutes. Exact rules: no exception. Spread between repeats: 0.
