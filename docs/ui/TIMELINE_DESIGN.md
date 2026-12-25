# Timeline

The timeline is where most of the time in CleanFrame goes: finding something, saying when it is there, seeing what is
finished. This is how the Rust prototype does it. The Qt Quick prototype has the parts marked **Q** as well.

![Zoomed to single frames](images/rust-timeline-frames.png)

## Positions are times

Everything is placed by presentation time, not by frame number. With a variable frame rate, frames are drawn as wide as
they are long. An edit always lands on a frame boundary. The end of a range is the start of the first frame that is not
in it, as in the project file. **Q**

## Layers, from top to bottom

| Layer | Content |
|---|---|
| Ruler **Q** | Steps from minutes to milliseconds; frame numbers once single frames are wide enough. Markers above, loop range and earlier previews below |
| Film **Q** | Real pictures of the video. From one for many seconds to one for each frame |
| Status **Q** | All areas together: full height and green is finished, half height and yellow is partly finished, an outline is not cleaned yet |
| Tracks **Q** | One for each area: name, eye, lock, share finished. Finished parts are a line inside the bar |
| Overview | The whole video in 14 px, with the visible part as a frame that can be dragged |

Coverage is therefore readable without colour: by height, by outline and as a number.

## Film pictures

- A thread of its own decodes them, 108 px high, and keeps up to 480 (about 40 MB). The window never waits for one.
- The list of wanted pictures is replaced whenever the view changes, so nothing is made for a place already left. What
  the decoder reaches by reading on comes first.
- The number of frames under one picture goes 1, 2, 3, 4, 6, 8, 12 …, so most pictures can be used again after zooming.

## Mouse and keys

| Action | Effect |
|---|---|
| Click, drag on ruler or film **Q** | Move the playhead. Requests that were overtaken are dropped, so dragging stays immediate |
| Rest the pointer on the film **Q** | Larger picture with time and frame number. The playhead stays |
| Ctrl + wheel **Q** | Zoom, the time under the pointer stays in place |
| Wheel, middle button **Q** | Scroll |
| `+` `-` **Q** | Zoom at the playhead |
| Shift+F or double-click **Q** | Everything; again: back to the view before (Rust) |
| Shift+A | Zoom to the selected area |
| Drag an edge of a bar **Q** | Change start or end |
| Drag a bar **Q** | Move the range |
| Ctrl+K | Split the area at the playhead: two areas with the same paint and settings |
| Shift+I, Shift+O, Shift+X | Loop range |
| K | Marker; once more at the same frame: name and colour |
| Ctrl+Shift+Left, Right | Scenes found while opening |
| N | Next unfinished frame |

Edges snap to the playhead, markers, loop, scene cuts and other areas within 7 px. A yellow line shows it. Alt switches
it off for one movement. A locked area cannot be moved.

## Edits and finished results

- Renaming, reordering, hiding and collapsing never touch results.
- Making a range shorter keeps the results inside it. Making it longer keeps them too, and only the new part is missing.
- Results belong to paint, settings and scene, not to the area's name or place in the list. Splitting an area therefore
  does not throw anything away that still matches. The backend decides this ("resolve"), not the timeline.

## Playback

The view turns pages when the playhead leaves it. Moving the view by hand never moves the playhead. A click during
playback jumps there and stops.

## Where markers and loops are kept

As an extra entry `studio` in the project file. CleanFrame 0.3 opens such a file normally and ignores the entry, but
drops it when saving. For production it should become part of project format 3.

## Not done

- Marking several areas at once, and moving them together.
- Pictures with the cleaned version in the film.
- A waveform. It needs sound first.
