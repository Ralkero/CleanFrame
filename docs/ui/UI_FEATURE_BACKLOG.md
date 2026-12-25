# Features by priority

Value and effort from 1 to 5. Effort is for production quality, in the chosen frontend. "Shown" means that it can be
tried in a prototype: **R** Rust, **Q** Qt Quick, **c** only as a concept.

## First: small, and useful without a new frontend

| | Value | Effort | Shown | Note |
|---|---:|---:|---|---|
| Draw expansion and feather over the picture | 5 | 2 | R Q | the masks are already calculated with the same functions |
| Brush without offset | 4 | 1 | R | changes new strokes only; saved masks stay as they are |
| Expansion and feather out of "Advanced", with numbers to type | 4 | 1 | R Q | |
| Preset "Precision" (1 px, 1 px, surroundings 1.00, automatic window) | 4 | 1 | R | offered, not the usual setting |
| Hold Q for the original | 3 | 1 | R Q | |
| Even playback | 3 | 1 | R Q | sleep the last 17 ms exactly, as in `quick/studio.py` |
| Ask before Esc stops a job | 2 | 1 | | R has no key for stopping |
| One second by time, not by frames | 2 | 1 | R Q | |

## Second: the reason for a new frontend

| | Value | Effort | Shown |
|---|---:|---:|---|
| Timeline with pictures, zoom, tracks for all areas | 5 | 3 | R Q |
| Full size playback of 4K | 4 | 3 | R Q |
| Queue of jobs, history, starting a failed one again | 5 | 3 | R |
| Markers and loop ranges | 4 | 2 | R |
| Magnifier, straight lines, temporary eraser, lasso | 4 | 2 | R, partly Q |
| Working details: area, position, frames per second, memory | 4 | 2 | R |
| Panels that can be resized, closed, remembered; workspaces | 3 | 2 | R, partly Q |
| Search for commands (Ctrl+Shift+P) | 3 | 1 | R |
| Recent files, jump to time or frame, named undo steps | 3 | 1 | R |
| Difference view, split in both directions, side by side | 3 | 2 | R, partly Q |

## Third: needs work in the backend

| | Value | Effort | Shown | Needs |
|---|---:|---:|---|---|
| Sound | 5 | 4 | | see [architecture](FRONTEND_ARCHITECTURE.md#playback-and-sound) |
| Protection brush: never change what is painted | 4 | 3 | c | a second mask in project and pipeline; it has to become part of what identifies a result |
| Export of a range | 3 | 3 | | exporter, sound and subtitles cut to match |
| Automatic search for bad frames | 4 | 4 | | compare flicker and edges between neighbours; suggest markers |
| Suggest where a title starts and ends | 4 | 4 | | compare the painted area across scene cuts |
| Better estimate of time left | 3 | 2 | | one more message from the worker |
| Finish notification and progress in the task bar | 3 | 2 | | in Rust one small crate for each system |
| Two settings side by side for one clip | 4 | 3 | | results of both are kept already; only the choice is missing |
| Text mask from brightness inside a rectangle | 4 | 3 | | would replace most of the painting around letters |
| Mask that follows a moving object | 3 | 5 | | tracking model and masks per frame |

## Not planned

Editing (cutting, titles, effects), collaboration, cloud. CleanFrame removes things from video.

## Decisions about habits

1. **J/K/L.** Editors expect them for playback. Here L locks an area. Suggestion: J/K/L for playback, Ctrl+L for locking,
   M for markers, Ctrl+M or Tab for the masks. It breaks a habit once.
2. **Usual or Precision** as the setting of new projects.
3. **Previews that start playing by themselves** when finished: on in the Rust window, can be switched off.
