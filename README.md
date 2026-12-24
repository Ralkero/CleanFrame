# CleanFrame

Paint over something in a video, and CleanFrame rebuilds what was behind it. It runs entirely on your computer, with
AMD graphics cards as the first-class target. There is no account, no upload and no fee.

1. Open or drop a video.
2. Move to a frame where the text or logo is visible and paint over it.
3. Set when it appears, if that is not the whole video.
4. Preview a clip. It repeats, so you can judge how steady it looks.
5. Export. Audio, timing, chapters and other tracks are carried over.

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

## What it does not do yet

Masks do not move: one painted shape covers a chosen stretch of time. There is no automatic text detection, tracking
or sound during playback. [KNOWN_ISSUES.md](KNOWN_ISSUES.md) lists the limits and [ROADMAP.md](ROADMAP.md) what is next.

## More

[ARCHITECTURE](ARCHITECTURE.md) · [BENCHMARKS](BENCHMARKS.md) · [DEVELOPMENT](DEVELOPMENT.md) ·
[CHANGELOG](CHANGELOG.md) · [PROJECT_STATE](PROJECT_STATE.md) · [THIRD_PARTY_LICENSES](THIRD_PARTY_LICENSES.md)

CleanFrame's own code is under the MIT License.
