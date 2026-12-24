# Changelog

## 0.1.0 (24 December 2026)

First working version.

- Desktop app: open or drop a video, paint (brush, eraser, rectangle, polygon), several areas with their own times,
  frame-exact timeline, before/after comparison, clip and single-frame previews, export, projects, masks as pictures.
- Engines: OpenCV, LaMa, STTN and ProPainter, on AMD GPUs through PyTorch for ROCm or on the processor.
- Export keeps timing, audio, subtitles, chapters, colour information, rotation and bit depth, in H.264, H.265, AV1, VP9
  or FFV1, with AMD hardware encoding as an option.
- Jobs can be paused, cancelled and resumed. They recover from running out of GPU memory.
