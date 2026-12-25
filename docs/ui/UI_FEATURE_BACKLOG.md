# Features by priority

What phase 1.4A listed, and what became of it. "New" means the new window; [PARITY.md](PARITY.md) compares all four in detail.

## Done in phase 1.4B

| | Classic | New |
|---|---|---|
| Expansion and feather over the picture, brush without offset, both out of "Advanced" | yes | yes |
| Preset "Precision", own presets | | yes |
| Hold Q for the original, even playback, ask before Esc stops a job, one second by time | yes | yes |
| Timeline with film, zoom, tracks for all areas | | yes |
| Full size playback of 4K | | yes |
| Queue, history, starting a failed job again, details of the work | | yes |
| Markers and loop ranges | kept | yes |
| Magnifier, straight lines, temporary eraser, lasso | | yes |
| Panels that can be resized and closed, workspaces | | yes |
| Command search, recent files, jump to time or frame, undo with names | | yes |
| Difference, split in both directions, side by side | | yes |
| Protection brush, in reconstruction and export | respected | yes |
| Better estimate of the time left | | yes |

## Next, by value

Value and effort from 1 to 5.

| | Value | Effort | Needs |
|---|---:|---:|---|
| Sound | 5 | 4 | see [architecture](FRONTEND_ARCHITECTURE.md#playback-and-sound) |
| Automatic search for bad frames | 4 | 4 | compare flicker and edges between neighbours; suggest markers |
| Text mask from brightness inside a rectangle | 4 | 3 | would replace most of the painting around letters |
| Suggest where a title starts and ends | 4 | 4 | compare the painted area across scene cuts |
| Two settings side by side for one clip | 4 | 3 | results of both are kept already; only the choice is missing |
| Export of a range | 3 | 3 | exporter, sound and subtitles cut to match |
| Waiting jobs that survive a restart | 3 | 2 | save the queue with its copies of the project |
| Notification and progress in the task bar when a long job ends | 3 | 2 | one small piece for each system |
| Scene cuts on the timeline | 2 | 1 | the engines find them already |
| Cleaned pictures in the film | 2 | 2 | blend in the picture thread |
| Several areas marked and moved together | 2 | 3 | |
| Mask that follows a moving object | 3 | 5 | tracking model and masks per frame |

## Not planned

Editing (cutting, titles, effects), collaboration, cloud. CleanFrame removes things from video.

## Decisions about habits

1. **J/K/L** are not used for playback: L locks an area, as in the classic window. Open.
2. **Usual or Precision** for new projects: usual. Precision is one click.
3. **Previews that start playing by themselves**: on, and separate from repeating. Both can be switched off.
