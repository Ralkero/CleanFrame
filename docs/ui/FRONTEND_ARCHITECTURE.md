# Architecture of the new window

One Python program with Qt Quick, beside the classic window and on top of the same core. This page first describes what is in
`src/cleanframe/quick`, then plans for sound, then the Rust prototype.

```text
┌─────────────────── CleanFrame (Python, Qt Quick) ───────────────────┐
│ window thread     QML, input, all drawing (basic render loop)       │
│ player thread     PyAV → keep the originals of repaired parts →     │
│                   blend finished pixels (six helpers for the rows)  │
│ picture thread    PyAV → small pictures for the timeline            │
│ result thread     matching the project with the results on disk     │
└───────┬─────────────────────────────────────────────────────────────┘
        │ JSON lines
┌───────┴───────────────┐
│ cleanframe.worker     │  the same as for the classic window: PyTorch, ROCm, export
└───────────────────────┘
```

## Who owns what

| Object | In QML | Decides |
|---|---|---|
| `Studio` | `studio` | The open project: opening, saving, recovery, frames on screen |
| `Editor` | `studio.paint` | Areas, paint, settings, presets, undo |
| `Tools` | `studio.hand` | What the mouse does on the picture |
| `View` | `studio.look` | Zoom, place, comparison, magnifier, mask views |
| `Playback` | `studio.time` | Playhead, speed, repeating |
| `Timeline` | `studio.strip` | Visible time, dragging, snapping, markers |
| `Work` | `studio.jobs` | What goes into the queue and what comes of it |
| `Commands` | `studio.cmd` | Every action once: name, keys, what it does, why it is not possible now |
| `Prefs` | `studio.likes` | What the user prefers. Never changes a result |

QML shows and passes on. It has no rules about masks, times or results. Buttons, menus, tooltips, shortcuts and the command search all read `commands.py`, so
they cannot disagree.

## Rules worth keeping

- **Everything is drawn on one thread** (`QSG_RENDER_LOOP=basic`). With two, Python's lock and Qt's drawing thread can wait
  for each other for ever. Measured, the simple way costs nothing.
- **The video never passes through QML.** `video.py` puts the decoder's YUV planes into textures, and one shader makes colours, comparison,
  magnifier, difference and masks. The masks are one texture with four values for each pixel, made by `desk/marks.py`
  with the function that reconstruction uses. A change of paint uploads only the rectangle that it touched.
- **What was asked last wins.** Jumps carry a number, and answers to older questions are never drawn. Pictures that belong to
  an earlier state of the results are drawn again, not kept: phase 1.4A had a fault there that no test of the program's *state* could
  see. `tools/check_pixels.py` therefore reads the drawn window and compares every pixel with a calculation of its own, with
  the graphics card and with Windows' software renderer. It can put the old fault back (`--stale`) to prove that it notices.
- **A panel that stays open is not a `Popup`.** Qt switches off the window's shortcuts while one is open. The queue was one,
  and no key worked beside it.
- **The timeline is one painted item** (`canvas.py`). Hundreds of small ones made zooming slow in the prototype.
- **Dialogs are the classic ones** (export, setup, storage, components, updates, About), opened over the new window.

## When something fails

| | What happens |
|---|---|
| The new window cannot start | The classic one opens, says why, and stays the choice until it is changed |
| The worker crashes | The running job is marked as failed, the queue waits, paint and window are untouched. "Try again" starts a new worker and reuses finished parts |
| The window crashes | The worker ends when its input closes. At the next start the recovery copy is offered |
| A result on disk is damaged or gone | It is noticed when it is read, shown as unfinished, and made again |
| The graphics device is lost | Qt makes a new one, and the video item uploads everything again. **Not provoked in a test** |

## Tests

`tests/test_quick.py` uses the window like a person: clicks, drags, keys and wheel turns. `tests/test_access.py` walks through it by
keyboard, `tests/test_graphics.py` compares pixels, `tests/test_launcher.py` starts and switches windows, `tests/test_gpu.py` uses the graphics
card. `tools/acceptance.py` does a whole project at 4K with ProPainter. `tools/check_sizes.py` tries screen sizes and scalings.

## Playback and sound

There is no sound in any version. The plan:

1. FFmpeg decodes the audio stream on the player thread; `swresample` brings it to 48 kHz stereo float.
2. A ring buffer of 200 ms feeds the sound card, on Rust with `cpal` (Apache 2.0), on Qt with `QAudioSink` (LGPL).
3. **The sound card is the clock.** The number of samples played gives the time, and the video frame that is due follows
   from it. This replaces the present clock in one place.
4. Pause and jump empty the buffer; a request number keeps old samples out, as for frames.
5. Half and double speed use FFmpeg's `atempo`, which keeps the pitch. Outside 0.5 to 2 the sound is off.
6. Reverse playback decodes one group of frames forward and shows it backwards. With long groups at 4K that needs up to
   several GB, so it would use smaller pictures.

J/K/L: L locks an area and K is new for markers. Offering J/K/L means moving those, which is a decision about habits and
listed in the [backlog](UI_FEATURE_BACKLOG.md).

# The Rust prototype

Kept in `experiments/frontend/rust`, no longer developed.

```text
┌──────────────── window (Rust, egui, wgpu) ────────────────┐
│ window thread    input, layout, drawing                    │
│ player thread    FFmpeg → blend finished pixels → GPU      │
│ picture thread   FFmpeg → small pictures for the timeline  │
│ reader threads   one per Python program, only parse lines  │
└───────┬──────────────────────────────────┬─────────────────┘
        │ JSON lines                       │ JSON lines + shared memory
┌───────┴───────────────┐        ┌─────────┴──────────────────┐
│ cleanframe.worker     │        │ results service            │
│ unchanged             │        │ no PyTorch, no GPU         │
│ PyTorch, ROCm, export │        │ project files, matching,   │
│                       │        │ finished pixels            │
└───────────┬───────────┘        └─────────┬──────────────────┘
            └──── results folder and project files (unchanged) ┘
```

## Who does what

| | Where | Why |
|---|---|---|
| Decoding for the screen, colours, playback clock | Rust | constant work on every frame, needs an exact rhythm |
| Brush, expansion, feather on screen | Rust | reaction within one picture |
| Matching results with a project | Python service | the rules exist once, in `pipeline/resolve.py`; a second version would drift |
| Reading finished pixels | Python service, blended in Rust | the storage format stays private to the backend |
| AI, export | Python worker | PyTorch and ROCm |

Rules that exist twice are masks (`expand`, `feather`) and blending. A test compares both with the Python originals for
84 combinations of shape, expansion and feather, for blending with 8 and 10 bits, and for frame numbers and times of
variable, rotated, non-square and long-GOP videos: `cargo test --test reference`. Masks and blending are equal to the
last bit. For the AI and for the export, only the Python version counts.

## How data travels

| Way | Used for | Judgement |
|---|---|---|
| JSON lines over pipes | commands, progress, matching | Kept. Readable, easy to log, already in use, survives a crash of either side |
| Shared memory | finished pixels, masks of a loaded project | Used. Eight fixed slots, one owner at a time, so memory is bounded |
| Pixels in JSON or pipes | | No. 4K RGB is 25 MB per frame |
| Memory-mapped result files | | Possible later. It would make the storage format public to the window |
| Sockets, gRPC | | No gain on one computer, and an open port to protect |
| PyO3 (Python inside the window) | | No. A crash of PyTorch or the graphics driver would take the window and unsaved paint with it, and Python's lock would return to the drawing thread |

### Protocol of the service, version 1

`hello`, `open`, `load`, `look`, `pixels`. Described at the top of
[`cleanframe_service.py`](../../experiments/frontend/service/cleanframe_service.py). `hello` answers with the version, and
the window refuses another one. The worker's protocol has no version number yet; adding one is the first step of the
migration.

### Who owns a frame

1. FFmpeg decodes into its own buffer. The window holds a counted reference; nothing is copied.
2. The three planes go to one of nine texture slots. A shader converts to RGB, for 8 and 10 bits, BT.601, BT.709 and
   BT.2020. A 4K frame is 12 MB this way instead of 33 MB as RGBA.
3. Finished pixels are written by the service into a slot of shared memory that the window has reserved. The window
   blends them into a copy of the affected rows and releases the slot. The service never touches a slot unasked.
4. A slot of textures is free again when the last picture that shows it is gone.

### Jumping

Every request has a number and replaces the one before. The decoder asks between frames whether it is still wanted. A
finished answer for an older request is never drawn. Decoded frames (up to 384 MB) are kept for stepping back.

### Playing ahead

Up to five frames are ready on the graphics card. The clock starts when three are. Which frame is due is decided when the
window draws, so the rhythm is the screen's. A computer that is too slow drops frames and counts them; it does not fall
behind.

### When something fails

| | What happens |
|---|---|
| Worker crashes | The job is marked failed, with the last lines it wrote; the next job starts it again. The window and the paint are untouched |
| Service crashes | Video, painting and saving still work; finished results are not shown until it is restarted |
| Graphics device lost | Not handled in either prototype. Required before production |
| Window crashes | The worker ends when its input closes; finished parts are on disk. A recovery copy of unsaved paint is missing in the prototype |

## Isolation of the prototypes

Nothing in `src/cleanframe` was changed. The prototypes start the backend from this checkout with folders of their own
for results and temporary files, so the installed CleanFrame and its data are not involved.
