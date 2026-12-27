# What was tested in phase 1.4C

26 December 2026, Windows 11, Ryzen 9 5950X, RX 9070 XT, 32 GB. All of it was done by programs, on a desktop that nobody sees, with real windows, real
mouse and key messages, real drawing, the real sound output and real AI. **No person has used this version yet, and nobody has listened to it.**

| | Result |
|---|---|
| Automatic tests, `tools/test.py` | 577 passed, none skipped, 100 to 110 s |
| Content of the package, `packaging/inspect_app.py` | no problems found, 502 files, 299 MB |
| Tests of the finished app, installer and portable version, `packaging/test_app.py` | all 17 passed, with the installer and the AI engine |
| From the first film to the classic window and back, with the finished app, 34 steps, `packaging/acceptance.py` | all held in one run without a break |
| Sound against pictures, 23 situations, `tools/check_sync.py` | every beep heard, no frame skipped, medians within 8 ms, worst single 14 ms: [AUDIO.md](AUDIO.md#how-far-apart-sound-and-picture-are). Repeated at the end with the final code: medians within 7 ms, worst single 9.5 ms |
| GitHub, without a graphics card and without sound | tests of the source code, build with its tests, and installing on a bare Windows passed for `e9d9235`, from which the tested build was made |
| A person's data folder before and after everything | 1554 files, the same sizes and times |

## The 34 steps with the finished app

`packaging/acceptance.py` operates `CleanFrame.exe` like a person does, with an empty profile, generated films, and what Windows offers to screen
readers. The film is 4K, 20 seconds, with two sound tracks that beep at different times, flashes, scene cuts, and three captions.

| Steps | What | Measured |
|---|---|---|
| 1–8 | Start, open, play with sound, volume, mute, tracks, pause and go on, jumps, waveform | Sound 6 to 13 ms after the picture, distance of the beeps off by 0.0 ms, picture every 15 ms, muted is silent |
| 9–13 | Paint an area, ProPainter on the graphics card, watch it with sound, compare, step through | 241 frames in 281 s at 0.7 of the size, no failed call; with sound -8 to 7 ms after the picture |
| 14–16 | Two more areas with other engines; the first one's files stay as they are; the window says which area is being made | 482 frames made, 241 used again, the first area's 11 files unchanged |
| 17–21 | Markers, loop, export range; the exported part has the right frames, times, repairs and sound | 120 of 120 frames, times off by 0.0 ms, beeps off by 0.0 ms, 8.7 MB in 15 s |
| 22–28 | A preview runs and two exports wait; closing; starting again; the queue is back and goes on; nothing is made twice | The interrupted preview and both exports end by themselves, 360 frames of the exports come from the disk, 47 files kept |
| 29–31 | The areas in a video of another size, and in two videos at once, 1080p and 1440p | 96 of 96 frames each, both sound tracks, beeps at 1, 2 and 3 s |
| 32–34 | To the classic window and back, with all results, jobs and settings | 93 result files, 8 jobs |

"Repaired" is checked against the same film without captions: the error inside the areas has to be less than half of what it was. It was between a quarter
and a twenty-eighth.

## Faults found while testing, all solved

| Fault | Found by |
|---|---|
| **Holes of 10 ms in the sound**, up to a third of the time: samples were copied from memory that Python had already given back | Recording what Windows plays. The averages had looked good. `test_wasapi.py` fails with the old code |
| **The program could end without a message.** Python looks for unused objects in whichever thread is busy, and deleted parts of the window in the one that finds scene cuts. Now only the window's own thread does that, `desk/tidy.py` | GitHub, where all tests run in one process. Here they ran in 14 parts and never showed it. It crashed in 6 of 7 repetitions before, and in none of 3 after |
| Plain texts and the timeline did not exist for screen readers | Acceptance run, which reads the window the same way |
| `film.mkv` typed while MP4 was chosen became `film.mkv.mp4` | Acceptance run |
| An error in the log when the taskbar is not there | Test of the packaged app |
| The playhead stayed at its place on the screen when the timeline was scrolled | Pictures of the window |

One flash out of 168 came 165 ms late, in one of 15 runs. It did not happen again, and its cause is not known.

## Not tested

- A person: how it sounds, feels, and looks on a real screen.
- What happens between Windows and the ear: the delay of a screen's speakers or of wireless headphones. The offset in the settings is for that.
- Other sound hardware than this computer's, exclusive use of the output by another program, and changing the output while a film plays, except with
  pretended outputs.
- Linux. The sound output there has never run.
- Icons as they look on the desktop. The files, the shortcuts and the uninstaller's entry were checked for holding or naming the right one.
- Jobs over many hours, sleep, a full disk and a lost graphics card in reality. All four were tested with pretended conditions.
- Notifications as they look on the desktop.
- Graphics cards other than an RX 9070 XT, Windows 10, two screens with different scaling, installing for all users.

Traces: the acceptance run uses Windows' own file dialogs, which remember the last files and folders for the signed-in person. The names of the test films
are therefore in those lists. The run itself needed corrections before it held: most of all, on a desktop that nobody sees, Windows does not give
the keyboard back after such a window closes, so typed letters got lost. Nothing else outside of the test folders was written.
