# CleanFrame

Paint over something in a video, and CleanFrame rebuilds what was behind it: captions, logos, watermarks you have the right
to remove, small objects. It runs entirely on your own Windows computer. There is no account, no upload and no fee.

| Paint over it | Cleaned |
|---|---|
| ![A caption painted over in CleanFrame](docs/window.png) | ![The preview without the caption](docs/result.png) |

A generated clip with High quality, in 88 s on an RX 9070 XT, unretouched. The repair is softer than its surroundings, which
is typical for places that no frame ever showed.

> **Beta.** It works, but it has only been tested on a few computers. Keep your originals. CleanFrame never changes them.

> **This page describes what is published: 0.1.0, from source code.** The branches `phase-1.3` to `phase-1.4c` have a Windows
> installer and a new window with a timeline, sound, a queue that lasts and exports of a part. **They are not released yet**, so there is nothing to
> download for them. [Pictures, and how to build it yourself](docs/ui/README.md).

## Install

The [published version](https://github.com/Ralkero/CleanFrame/releases), 0.1.0, has **no installer**. It runs from the source code:
[how to set that up](INSTALLATION.md#from-source-on-windows-or-linux).

From the next release on, there will be two files for Windows 10 or 11, 64-bit. Until then you can [build them](BUILDING.md) in a few minutes:

- **CleanFrame-Setup-…-x64.exe** installs it. No administrator rights are needed.
- **CleanFrame-Portable-…-x64.zip** runs from any folder and keeps its data there.

Windows warns about them, because they have no paid signature.
[What to do then](INSTALLATION.md#windows-warns-about-the-file).

At the first start, CleanFrame looks at your computer, shows which AI parts fit and how big they are, and downloads only
what you choose. After that it works offline.

| Your computer | What you get |
|---|---|
| AMD RX 9070 or 9070 XT | All quality settings at full speed. 2.1 GB to download. **Tested on the 9070 XT** |
| Another graphics card, or none | The Fast setting right away. AI on the processor: slow, only LaMa is practical |

Your graphics driver and the rest of your system are never changed. NVIDIA, Intel and older AMD cards are not used for AI
yet. More in [INSTALLATION.md](INSTALLATION.md).

## First steps

1. Open or drop a video.
2. Move to a frame where the text or logo is visible and paint over it, outline and shadow included.
3. Set when it appears, if that is not the whole video.
4. **Preview clip.** It repeats, so you can judge how steady it looks.
5. Happy with it? Add the next area. What is finished stays finished: only the new area is rendered.
6. **Export.** Everything you previewed is reused, and audio, timing, chapters and other tracks are carried over.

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

Masks do not move: one painted shape covers a chosen stretch of time. There is no automatic text detection or tracking, and
sound during playback only in the new window. [KNOWN_ISSUES.md](KNOWN_ISSUES.md) lists the limits and [ROADMAP.md](ROADMAP.md) what is next.

## Help

[TROUBLESHOOTING](TROUBLESHOOTING.md) answers the usual questions. For a problem or an idea,
[open an issue](https://github.com/Ralkero/CleanFrame/issues/new/choose). **More → About** in the app has a report to paste
there, without your name or file names.

## Licence

CleanFrame's own code is under the MIT License. The Windows app contains FFmpeg with GPL parts, so the app as a whole is
passed on under the GPL, version 3. **ProPainter, the High quality setting, may only be used for non-commercial purposes**;
the app asks before downloading it. Everything is listed in [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).

## For developers

[DEVELOPMENT](DEVELOPMENT.md) · [ARCHITECTURE](ARCHITECTURE.md) · [BUILDING](BUILDING.md) · [RELEASING](RELEASING.md) ·
[BENCHMARKS](BENCHMARKS.md) · [MODEL_COMPATIBILITY](MODEL_COMPATIBILITY.md) · [CHANGELOG](CHANGELOG.md) ·
[PROJECT_STATE](PROJECT_STATE.md)
