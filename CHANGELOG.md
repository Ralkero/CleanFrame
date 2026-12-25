# Changelog

## 0.2.0 (unreleased)

Finished work stays finished.

- Each removal area is rendered and kept separately. Adding, changing, hiding or deleting one no longer throws away the
  others, and undo brings earlier results back at once.
- Any number of previews are kept, for good: across restarts, for projects not saved yet, and for exports, which only
  render what is missing. A second export in another format renders nothing.
- Areas can have their own settings, be locked, hidden, renamed, previewed alone and rendered again.
- A bar under the timeline shows which parts are finished, partly finished, being rendered or damaged.
- Storage window: how much space is used, clearing with an estimate first, and moving results to another drive.
- Unsaved work can be recovered after a crash. A project whose video moved along with it is found again.
- Editing can continue while a preview is rendering.

Fixed:

- An export could contain frames that were never repaired if results had gone missing. It now stops and says so.
- Exports used a temporary name that could already exist. The copied sound is now compared packet by packet.
- Another video with the same name and size could be mistaken for the original.
- When a run of frames did not fit in GPU memory, the same failing size was tried again for every run.

Projects from 0.1 open as before; saving one keeps a copy for the older version. Results cached by 0.1 cannot be reused and
are left alone until you clear them under Storage.

## 0.1.0 (24 December 2026)

First working version.

- Desktop app: open or drop a video, paint (brush, eraser, rectangle, polygon), several areas with their own times,
  frame-exact timeline, before/after comparison, clip and single-frame previews, export, projects, masks as pictures.
- Engines: OpenCV, LaMa, STTN and ProPainter, on AMD GPUs through PyTorch for ROCm or on the processor.
- Export keeps timing, audio, subtitles, chapters, colour information, rotation and bit depth, in H.264, H.265, AV1, VP9
  or FFV1, with AMD hardware encoding as an option.
- Jobs can be paused, cancelled and resumed. They recover from running out of GPU memory.
