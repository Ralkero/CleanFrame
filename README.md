# CleanFrame

Paint over something in a video, and CleanFrame rebuilds what was behind it. It runs entirely on your computer, with
AMD graphics cards as the first-class target. There is no account, no upload and no fee.

1. Open or drop a video.
2. Move to a frame where the text or logo is visible and paint over it.
3. Set when it appears, if that is not the whole video.
4. Preview a clip. It repeats, so you can judge how steady it looks.
5. Happy with it? Add the next area. What is finished stays finished: only the new area is rendered.
6. Export. Everything you previewed is reused, and audio, timing, chapters and other tracks are carried over.

## Install on Windows 11

You need an RX 9070 or 9070 XT for full speed, and about 6 GB of disk space.

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/), which fetches Python and the rest.
2. Download the source code (zip) from the [latest release](https://github.com/Ralkero/CleanFrame/releases/latest) and
   unpack it where it may stay.
3. Double-click `CleanFrame.cmd`. The first start downloads several GB; later starts take seconds.
4. In the app, open **Models** and install the ones you want.

There is a `cleanframe.sh` for Linux, but **it has not been tested there yet**. [INSTALLATION.md](INSTALLATION.md) has
the details, including other graphics cards.

## Quality settings

| Setting | Engine | Use it for |
|---|---|---|
| Fast | OpenCV | Checking placement, or a tiny mark on a flat background |
| Balanced | LaMa | Still or slow shots. Fast, but each frame is filled on its own, so moving shots can shimmer |
| Steady | STTN | Moving shots where the licence of High quality is a problem. Soft |
| High quality | ProPainter | Most video. Finds the real background in other frames. **Non-commercial use only** |

AI models are optional downloads with their own licences. See [MODEL_COMPATIBILITY.md](MODEL_COMPATIBILITY.md).

## Working on several areas

Every area is rendered and kept on its own, so you can finish one, then take your time with the next.

- **The list on the right** shows how far each area is. Point at it for the details. Untick an area to leave it alone,
  use the eye to hide it in the viewer only, and the lock to protect it from any change.
- **Own settings for this area** gives it its own engine, expansion, softness and so on. Without it, an area follows the
  project's defaults. Areas that are already rendered keep their settings when you change the defaults.
- **Preview clip** renders only what is new or changed. The arrow next to it has more: only the selected area, every
  preview made so far, or render something again.
- **The bar under the timeline** shows what is finished: tall green for everything, dotted yellow for some areas, striped
  blue while rendering, thin grey for nothing yet.
- **Undo** also brings back the earlier result, without rendering.
- **More → Storage** shows how much space results use, clears them and moves them to another drive. CleanFrame never
  deletes finished results by itself, so look there now and then.
- Areas whose paint touches have to be rendered together where both are active. CleanFrame tells you when. Lock an area
  if you want to keep it exactly as it is.

## What it does not do yet

Masks do not move: one painted shape covers a chosen stretch of time. There is no automatic text detection, tracking
or sound during playback. [KNOWN_ISSUES.md](KNOWN_ISSUES.md) lists the limits and [ROADMAP.md](ROADMAP.md) what is next.

## More

[ARCHITECTURE](ARCHITECTURE.md) · [BENCHMARKS](BENCHMARKS.md) · [DEVELOPMENT](DEVELOPMENT.md) ·
[CHANGELOG](CHANGELOG.md) · [PROJECT_STATE](PROJECT_STATE.md) · [THIRD_PARTY_LICENSES](THIRD_PARTY_LICENSES.md)

CleanFrame's own code is under the MIT License.
