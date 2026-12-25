# Architecture of a new frontend

Two were built and work. The first is [recommended](FRONTEND_EVALUATION.md).

## Qt Quick: one program, one helper

```text
┌──────────── CleanFrame (Python, Qt Quick) ─────────────┐
│ window thread    QML interface, input, all drawing      │
│ player thread    PyAV → blend finished pixels           │
│ picture thread   PyAV → small pictures for the timeline │
│ result thread    matching, reading finished pixels      │
└───────┬─────────────────────────────────────────────────┘
        │ JSON lines
┌───────┴───────────────┐
│ cleanframe.worker     │  unchanged: PyTorch, ROCm, export
└───────────────────────┘
```

Everything except the interface is CleanFrame's own code, called directly: project files, masks, matching, blending,
the connection to the worker. Nothing exists twice. Video goes to the graphics card as the decoder's YUV planes
(`quick/video.py`), and a shader makes colours, marks, comparison and magnifier. Pictures never pass through QML.

Rules for the real window: draw on one thread (`QSG_RENDER_LOOP=basic`), never call a window function from Python that waits
for drawing, keep `studio.py` free of interface details so that it can be tested without a window.

## Rust: a window, two helpers

The rest of this page describes the Rust prototype.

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

## Time left, more honestly

The worker reports one fraction for each stage. The estimate assumes that all parts take the same time, which is wrong
when areas differ in size. Better, with small changes in the worker:

- report each finished window with area, frames, size and seconds;
- estimate from the median time per pixel of the last ten windows, separately for each area size;
- show nothing until three windows are done, then round: "about 25 minutes";
- leave out the first window, as it includes loading the model and building kernels (106 s instead of a few seconds).

## Isolation of the prototypes

Nothing in `src/cleanframe` was changed. The prototypes start the backend from this checkout with folders of their own
for results and temporary files, so the installed CleanFrame and its data are not involved.
