# Sound

Only the new window plays sound. The classic one stays silent.

## The parts

| | File | Does |
|---|---|---|
| Reading | `media/sound.py` | Decodes one track, with every sample at its place on the video's timeline. Knows no device |
| Playing | `desk/sound.py` | `Clock`, `Plan`, a decoder thread that works one second ahead, and the thread that feeds the output |
| Output on Windows | `desk/wasapi.py` | Windows' own interface, called directly |
| Output elsewhere | `desk/qtsink.py` | Qt Multimedia. Never tried on Linux |
| Output in tests | `desk/silence.py` | None. In use while `CLEANFRAME_SILENT` is set |
| Controls | `quick/hearing.py`, `ui/SoundPanel.qml` | Volume, mute, track, output, delay |
| Waveform | `media/waveform.py`, `quick/waves.py` | See below |

No new library was needed: PyAV decodes, resamples and changes the speed.

## What is the clock

**The sound output is.** Windows says which sample is at the speakers, and when that was. The time at which frames are due follows this, by at most
0.5 ms for each correction, so that no picture jumps. Pictures wait for the sound, never the other way round.

- **Without sound**, because a video has none or the device fails, the same clock simply runs. Nothing that happens to the sound can stop the
  pictures. A second later the output is tried again.
- **Muting** changes only the volume. The sound goes on unheard and stays the clock.
- **More than 40 ms apart**, such as after a pause of the whole computer, sound begins anew at the right place.
- **A seek or a new range** gets a new plan. The output is emptied at once, so nothing old is heard.
- **Loops** go round without a gap. Each round begins where the sum of the exact lengths says, so any number of rounds adds no error.
- **Speeds from 0.5 to 2** keep the pitch (FFmpeg's `atempo`). At others there is no sound, and the sound panel says so.
- **Another output**, or headphones that are pulled out: the next one is taken while playing goes on. A chosen one is used again when it is back.
- **Wireless headphones** often do not tell Windows about their delay. "Sound comes later by" in the sound panel corrects it by hand.

### Times in files

Position 0 is the first picture, whatever the file's own times begin with. Sound that begins later, stops earlier or has holes is
filled with silence. Rounded times are smoothed: only a gap of more than 20 ms counts as one.

### Why not Qt's output on Windows

It says how many samples it has taken, which is 80 to 95 ms ahead of what is heard, and differs with every start. After a seek it was 7 ms off, in a loop
11 ms, with single beeps at 15 ms. With Windows' own clock it is 0 and 2 ms.

## How far apart sound and picture are

Measured on 26 December 2026 with `tools/check_sync.py`: the real window, the real sound output of this computer (48 kHz), generated films
that flash and beep at the same moments. A picture counts as visible one refresh of the screen after Qt handed it to
Windows, a beep as heard when Windows' mixer sends it to the output, recorded from there. In milliseconds, above zero the sound is late. The third
and fourth column do not count the direction.

| | Beeps heard | Median | 95 % below | Worst |
|---|---|---|---|---|
| 24 fps | 12 of 12 | 7.7 | 8.9 | 14.3 |
| 23.976 fps | 12 of 12 | 1.9 | 2.9 | 3.3 |
| 25 fps | 12 of 12 | 3.7 | 4.2 | 4.2 |
| 29.97 fps | 12 of 12 | 2.5 | 3.6 | 4.2 |
| 30 fps | 12 of 12 | 2.2 | 2.8 | 2.8 |
| 50 fps | 12 of 12 | 2.5 | 3.3 | 3.3 |
| 59.94 fps | 12 of 12 | 3.2 | 3.4 | 3.5 |
| 60 fps | 12 of 12 | 2.4 | 2.8 | 3.1 |
| uneven frames | 12 of 12 | 2.7 | 3.2 | 3.3 |
| file starts at 3 s | 12 of 12 | 1.9 | 2.7 | 2.9 |
| sound begins 1 s late | 10 of 12 | 1.3 | 2.0 | 2.2 |
| sound begins 0.3 s early | 12 of 12 | 3.0 | 4.1 | 4.5 |
| 44.1 kHz mono mp3 | 12 of 12 | 2.1 | 2.7 | 3.7 |
| opus | 12 of 12 | 3.1 | 3.7 | 3.9 |
| 5.1 ac3 | 12 of 12 | 2.3 | 2.7 | 2.9 |
| 96 kHz flac | 12 of 12 | 1.6 | 2.6 | 3.0 |
| pause and seek | 12 of 12 | -0.2 | 1.4 | 1.9 |
| loop | 13 of 13 | 2.3 | 3.3 | 4.2 |
| speed 0.5 | 23 of 12 | -3.3 | 6.8 | 11.2 |
| speed 0.75 | 13 of 12 | 0.4 | 8.2 | 10.0 |
| speed 1.25 | 12 of 12 | 3.7 | 4.9 | 8.2 |
| speed 1.5 | 12 of 12 | 5.1 | 6.3 | 8.2 |
| speed 2.0 | 12 of 12 | -0.1 | 7.8 | 8.9 |

In every row, no frame was skipped and the sound never had to begin anew. The film whose sound begins late has only ten beeps. At low speeds
a beep of 6 ms can be heard twice, probably because stretching sound means repeating short pieces of it. The first row
is the first start of the output.

From outside the finished app, by looking at its window every 11 to 15 ms: 162 flashes in 14 runs at 4K, each seen 2 to 22 ms after its
beep. In one other run a single flash of six was seen 165 ms late. It did not happen again, and its cause is not known.

A decoded track of 15 minutes is off by 0.23 ms at most and does not drift.

**Not measured:** the time inside the screen, the sound hardware and a wireless connection. That takes a camera with a microphone.
No person has judged the result yet. Nothing here was measured on Linux.

### A fault that hid behind a good average

Until 26 December the sound had holes of 10 ms, in the finished app for up to a third of the time. Samples were
copied to Windows from memory that had already been given back, and another thread sometimes filled it first. The timing was right all the
while. The measurement had even shown the fault, as beeps that were not found, and they were taken for a weakness of the
recording. `tests/test_wasapi.py` checks every sample now. The lesson: when a measurement misses something, find out why.

## Waveform

- Each bin is the lowest and highest sample of a short time, up to 400 for each second, with coarser levels above, so that drawing never
  looks at more than a few for each pixel. Memory stays at 16 MB or less, even for 24 hours.
- It is made on its own thread, the visible part first, and kept in `waveforms/` in the data folder, 200 MB at most for all videos. It has nothing to do
  with the AI results: deleting it costs only the time to make it again.
- It follows the chosen track. **W** hides it, the lower edge of its row can be pulled, and left and right can be drawn apart.

## Tests

`tests/test_sound.py` checks clock, plans, loops, seeks, devices that vanish and files with odd times. It uses a pretended output
(`tests/speakers.py`), so **it says nothing about what is heard**. Only `tools/check_sync.py` and `packaging/acceptance.py` do that, on a computer
with a sound output. They play beeps at 14 kHz and very low volume, and keep no recording.
