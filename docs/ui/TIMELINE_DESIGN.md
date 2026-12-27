# Timeline

The timeline is where most of the time in CleanFrame goes: finding something, saying when it is there, seeing what is
finished. This is how the new window does it (`quick/timeline.py` decides, `quick/canvas.py` paints).

![Zoomed to single frames](images/new-frames.webp)

## Positions are times

Everything is placed by presentation time, not by frame number. With a variable frame rate, frames are drawn as wide as
they are long. An edit always lands on a frame boundary. The end of a range is the start of the first frame that is not
in it, as in the project file.

## Layers, from top to bottom

| Layer | Content |
|---|---|
| Overview | The whole video in a strip, with finished parts, ranges and the visible part. Only while the timeline is zoomed |
| Ruler | Steps from minutes to milliseconds; frame numbers once single frames are wide enough. The export range is a bracket on it |
| Markers, loop range, scene cuts | Only if there are any. Cuts are small triangles above the film |
| Film | Real pictures of the video, from one for many seconds to one for each frame |
| Status | All areas together: full height and green is finished, half height and yellow is partly finished, hatched is being made, an outline is not cleaned yet |
| Sound | The waveform of the chosen track, both channels. Height by dragging |
| Tracks | One for each area, with eye and lock. Finished parts are a line inside the bar |

Coverage is therefore readable without colour: by height, by pattern, and as a number.

**Height.** Between 92 and 60 % of the window, by dragging the upper edge. The film takes what the tracks leave, up to 160 units.
When it gets low, only the track of the selected area stays, then the waveform goes, then the film. Small windows use the low form by themselves.

## Film pictures

- A thread of its own decodes them, 96 px high, and keeps the ones used last (48 MB). The window never waits for one.
- The list of wanted pictures is replaced whenever the view changes, so nothing is made for a place already left. A rough film
  comes first, then every second picture, then the rest.
- The number of frames under one picture is a power of two, so most pictures can be used again after zooming. Where possible the
  picture is a key frame, which is read without the frames before it.

## Sound and cuts

- The waveform is made once for each video by a thread of its own, first where the view is, and kept in the data folder. It has up to 400
  steps for each second, and coarser levels of eight times that width, so drawing costs the same for a minute and for ten hours. More in
  [AUDIO.md](AUDIO.md).
- Scene cuts come from what the engines found while they worked. "Find the scene cuts" looks through the rest of the video in the background,
  and waits while the video plays. Cuts can be jumped to, snapped to, and used as a range.
- Everything outside the export range is darkened, but stays usable.

## Mouse and keys

In [USING.md](USING.md#timeline).

Edges snap to the playhead, markers, scene cuts, previews, the loop and the export range, other areas and the ends of the video, within 7 units, and a
line shows it. Alt
switches it off for one movement. A locked area cannot be moved.

## Edits and finished results

- Renaming, reordering and hiding never touch results.
- Making a range shorter keeps the results inside it. Making it longer keeps them too, and only the new part is missing.
- Results belong to paint, settings and scene, not to the area's name or place in the list. Splitting an area therefore
  does not throw anything away that still matches. `pipeline/resolve.py` decides this, not the timeline.

## Playback

The view turns pages when the playhead leaves it, or keeps it in the middle, as chosen. Moving the view by hand never moves the playhead.

## Where markers, loop and export range are kept

In project format 3, as frame numbers. A project without them, and without protection, stays format 2, which CleanFrame 0.3 can open.

## Not done

- Marking several areas at once, and moving them together.
- Cleaned pictures in the film. They show the original.
- More than one waveform at a time. The one that is heard is shown.
