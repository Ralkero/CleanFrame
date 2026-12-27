# What each window can do

As of 0.4.0-preview.2. **Yes**: fully there and covered by automatic tests or measurements. Anything less is said in words. "Classic" is the
normal window, "New" the Qt Quick window in `src/cleanframe/quick`. The two prototypes are in `experiments/frontend`, are
experimental as a whole, and are no longer developed.

## Files and projects

| | Classic | Rust prototype | Qt Quick prototype | New |
|---|---|---|---|---|
| Open video or project, drop a file | Yes | Yes | Yes | Yes; dropping itself is unverified (tested only by handing over the file) |
| Save project, markers and loop range | Keeps markers and loop range, does not show them | Yes, in an entry of its own | Without markers | Yes, format 3 |
| Recent files, with pins | No | Without pins | No | Yes |
| Recovery of unsaved work | Yes | No | No | Yes |
| Paint as a picture, both ways | Yes | No | No | Yes |
| Areas from another project, for another video | Yes | No | No | Yes |
| Moved video is found again | Yes | No | No | Yes |
| Open another video while a job runs | No | Yes | No | Yes |

## Painting

| | Classic | Rust prototype | Qt Quick prototype | New |
|---|---|---|---|---|
| Brush, eraser, rectangle, polygon | Yes | Yes | Yes | Yes |
| Brush covers exactly the pixels under it | Yes, since this version | Yes | No | Yes |
| Lasso, straight lines, temporary eraser | No | Yes | Eraser only | Yes |
| Magnifier | No | Yes | Yes | Yes, up to 800 % with a pixel grid |
| Protected pixels | Respected, not editable | Concept, not used by the AI | No | Yes, in reconstruction and export too |
| Undo with names | Without names | Yes | Without names | Yes |

## Masks

| | Classic | Rust prototype | Qt Quick prototype | New |
|---|---|---|---|---|
| Expansion and soft edge drawn on the picture | Yes, since this version | Yes | Yes | Yes |
| Separate views, blending strength, pixel counts | No | Partly | Partly | Yes, seven views |
| Colours and strength can be chosen | No | No | No | Yes |
| Presets: Standard, Precision, own ones | No | Without own ones | No | Yes |

## Areas

| | Classic | Rust prototype | Qt Quick prototype | New |
|---|---|---|---|---|
| Several areas, own settings, lock, hide, rename | Yes | Yes | Yes | Yes |
| Leave an area out without deleting it | Yes | Yes | Yes | Yes |
| All times visible, move and change with the mouse | Selected area only | Yes | Yes | Yes |
| Split at the playhead, copy settings | No | Split only | No | Yes |

## Timeline and playback

| | Classic | Rust prototype | Qt Quick prototype | New |
|---|---|---|---|---|
| Film, zoom to single frames, hover picture | No | Yes | Yes | Yes |
| Markers | No | Name and colour | No | Yes, with kinds and notes |
| Loop range, repeat as a choice | No | Yes | No | Yes |
| Snapping | No | Yes | Partly | Yes |
| Height can be changed, compact form | No | Yes | Height | Yes |
| Overview of the whole video as a strip of its own | No | Yes | No | Yes, while zoomed in |
| Detected scene cuts | No | Yes | No | Yes, with jumping from cut to cut |
| Playback at full size, 4K at 60 fps | Made smaller above 1600 px | Yes | Yes | Yes, see [benchmarks](FRONTEND_BENCHMARKS.md) |
| Playback speeds | ¼ to 2 | Several | Several | 0.1 to 4 |
| Sound, with volume, tracks, output and waveform | No | No | No | Yes on Windows, [measured](AUDIO.md). Linux unverified |

## Results and comparison

| | Classic | Rust prototype | Qt Quick prototype | New |
|---|---|---|---|---|
| Cleaned, original, split | Yes | Yes | Yes | Yes |
| Split top to bottom, side by side, difference | No | Yes | Difference | Yes |
| Hold a key for the original | Yes, since this version | Yes | Yes | Yes |
| Preview: clip, frame, area, loop, all again | Without loop | Partly | Clip and all | Yes |
| Clear results by area, clip, project | Yes | No | No | Yes |

## Work

| | Classic | Rust prototype | Qt Quick prototype | New |
|---|---|---|---|---|
| Queue with order, history, retry | No | Yes | No | Yes, kept after closing and crashes |
| Pause, stop, stop without losing finished work | Yes | Yes | Stop | Yes |
| Details: area, frames, speed, memory, working size | Percentage and time | Yes | Percentage | Yes |
| Says when an edit overtakes a job | No | Partly | No | Yes |

## Program

| | Classic | Rust prototype | Qt Quick prototype | New |
|---|---|---|---|---|
| Export with format, quality, subtitles | Yes | H.264 only | H.264 only | Yes, the same dialog |
| Export of a part, patterns for names | No | No | No | Yes |
| The same areas for many videos | One at a time | No | No | Yes |
| Notifications, task bar, staying awake | No | No | No | Yes |
| Setup, AI components, storage, updates, About | Yes | No | No | Yes, the same windows |
| Command search, workspaces, panels that can be resized | No | Yes | Partly | Yes |
| Keys of one's own | No | No | No | Yes |
| Names for screen readers | Yes | Yes | Without plain texts | Yes, plain texts since 1.4C; real speech output is unverified |
| Everything reachable by keyboard | Yes | Partly | Partly | Yes, tested control by control |
| In the Windows package | Yes | No | No | Yes |
| Linux | Unverified | Unverified | Unverified | Unverified |

The columns about the prototypes come from the documents and code of phase 1.4A and were not tested again.
