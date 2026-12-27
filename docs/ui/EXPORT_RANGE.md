# Exporting a part of a video

`media/cut.py` decides, `media/writer.py` writes, `pipeline/export.py` leads. How to use it: [USING.md](USING.md).

## What a range is

`[start, stop)` in frames: `start` is the first picture of the export, `stop` the first one that is not in it any more. It begins when its first
picture appears and ends when the last one has had its time. This also holds for videos whose frames have uneven lengths.

It is kept in the project as `export_range`. Such a project is saved in format 3, see [USING.md](USING.md#projects-and-results). The
classic window keeps the range, but does not show it and exports the whole video.

The export range, the loop range and the times of areas are three separate things. None changes another, unless you ask for it.

## Pictures

- They are always encoded, so a range can begin and end at any frame. The file starts at time 0.
- Only what the range needs is reconstructed, on the usual grid of runs. What is finished is used, whether a preview or another
  export made it, and stays usable for the whole video.

## Sound

Sound is stored in packets of 20 to 40 ms that cannot be divided. The export window says for each track what happens:

| | When | What |
|---|---|---|
| Copied unchanged | The track does not have to be cut at its beginning, and the file type can hold it | The last packet may go on for the rest of its few milliseconds |
| Cut without loss | FLAC, ALAC, PCM and the like | Cut at the exact sample and stored without loss |
| Cut and encoded again | Everything else | Cut at the exact sample, with more data than the source had. The export says so |

Two easier ways were refused, because sound would be off on some computers without a word: beginning up to 40 ms early, and telling the
player to skip the first milliseconds, which many do not do.

## Everything else

- **Subtitles** that touch the range are cut to it. One that is already on screen when the range begins is looked for and shown from the start.
  If that is not possible, as with some picture subtitles, the export says so.
- **Chapters** are cut to the range and counted from its beginning.
- Notes that some programs leave about a whole track, such as its number of bytes, are left out.

## Before and after

- Before: the name is free, the folder can be written to, and there is enough space. A file is only replaced after a question, and the unfinished
  file has another name until it is complete.
- After: frames are counted, and at up to three places sound is compared with that of the source. A difference is an error, not a remark.
  The finished file is decoded once: every picture has to have a time of its own, in order, and for an export of a part the counts
  are those of the part.
- The name is taken in one step that cannot replace a file. If a file of that name appeared in the meantime, the export gets a number,
  unless the save dialog's question about exactly that name was answered with yes. If the name cannot be given at all, the finished and
  checked video stays in the folder as `….finished-….mp4`, and the job offers to save it here or elsewhere without making anything again.

## Names

A pattern in the settings, usually `{name} - cleaned{range}`. Possible are `{name}`, `{project}`, `{range}`, `{date}`, `{time}`, `{height}`, `{codec}` and `{quality}`.
Letters that Windows or Linux do not allow are replaced.

## Tests

`tests/test_range_export.py`, `tests/test_range_window.py`, `tests/test_targets.py`, and steps 19 to 21 and 28 of `packaging/acceptance.py` in the
finished app.
