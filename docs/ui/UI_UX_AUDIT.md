# Audit of the classic window

> This is how the window of 0.3.0-beta.1 was, before phase 1.4B. What became of each finding:

| ID | Finding | Classic window now | New window |
|---|---|---|---|
| A1 | Expansion and feather are not drawn | solved | solved, seven views |
| A2 | Brush offset and extra width | solved, in shared code | solved |
| A3 | Precision settings hidden | solved | solved, with presets |
| A4 | Timeline without zoom or thumbnails | as before | solved |
| A5 | Only one area's times visible | as before | solved |
| A6 | No magnifier, no temporary eraser, no lines | as before | solved, and a lasso |
| A7 | No quick look at the original | solved, hold Q | solved, hold Q |
| A8 | One job at a time | as before | solved, queue |
| A9 | Progress says little | as before | solved |
| A10 | No loop of one's own | as before | solved |
| A11 | No markers | kept, not shown | solved |
| A12 | Fixed panel and list | as before | solved |
| A13 | Uneven playback | solved, in shared code | solved |
| A14 | Playback made smaller above 1600 px | as before | solved |
| A15 | No recent files | as before | solved |
| A16 | No jump to a time or frame | as before | solved |
| A17 | Undo without names | as before | solved |
| A18 | "One second" wrong for variable frame rates | solved | solved |
| A19 | Esc stops a job at once | solved, asks first | solved, Esc never stops a job |
| A20 | No sound | as before | solved in 1.4C |
| A21 | Export always whole | as before | solved in 1.4C |

The rest of this page is unchanged.

---

CleanFrame 0.3.0-beta.1, December 2026. The window was driven with real mouse and key events by
[`experiments/frontend/tools/audit.py`](../../experiments/frontend/tools/audit.py), on generated footage. Counts, sizes
and pixels below were measured that way unless a line says otherwise. Nobody else tested the app, so what a newcomer
would find hard is judgement, not observation.

![The present window](images/existing-1440x900.png)

## The five problems that matter most

1. **The mask on screen is not the mask that is used.** Only the raw paint is drawn. Expansion and feather, which
   decide how much hair or line art is lost, are never visible. With 8 px and 6 px, up to 14 px around the paint change
   without any sign of it. The user found this out from damaged results.
2. **The two settings that decide precision are hidden.** Expansion and feather are in the closed section "Advanced". At
   1280 × 720 not even the choice of quality is on screen without scrolling.
3. **The timeline cannot be used for long videos.** It is 62 px high, without zoom, thumbnails, tracks or markers. In a
   video of 6,190 frames on a 1,440 px window, one pixel is more than four frames.
4. **The brush paints beside the pointer.** Strokes are shifted right and down by 0.5 to 1.2 px and are one pixel wider
   than chosen (table below). This is invisible at 4K and decisive for a 2 px stroke around a letter.
5. **One job blocks the window.** While a preview runs, no other can be queued and no other video opened. A long run
   shows a name, a percentage and an estimate, but not which area, which part of the video or how fast.

### Brush accuracy

One dab centred on the middle of a pixel, made with the same function that the app calls.

| Brush size | Painted size | Off centre, right and down |
|---:|---:|---|
| 2 px | 3 × 3 | 0.83 and 1.17 px |
| 3 px | 4 × 4 | 0.56 and 0.78 px |
| 5 px | 6 × 6 | 0.50 and 0.50 px |
| 8 px | 9 × 9 | 0.68 and 0.68 px |
| 20 px | 21 × 21 | 0.56 and 0.56 px |

## What works and has to survive

- Finished frames are shown without paint over them. State has words and symbols, not only colour.
- Areas with finished results keep their settings when the shared ones change; locking pins them.
- Work is recovered after a crash. Results are found again whenever paint and settings match.
- "Check this frame", "Update all previews" (Ctrl+P), clearing results by area, clip or project.
- The estimate leaves paused time out. Stopping keeps everything finished.
- Setup, AI components, updates and storage each have a clear window. Nothing is downloaded unasked.
- All 50 visible controls have names for screen readers.

## Effort for common tasks

| Task | Clicks | Drags | Keys | |
|---|---:|---:|---:|---|
| Open a video | 1 | | | plus the system's file window, every time: there is no list of recent files |
| Mark a title | 1 | 1 | | |
| Second area with its own times | 1 | 1 | 2 | only the selected area's times are visible |
| Reach expansion and feather | 1 | | | plus scrolling at 900 px height |
| Preview a clip | | | 1 | |
| Compare with the original | | | 2 | C steps through three views; there is no "hold to see" |

## Room for the picture

| Window | Share of the picture | Quality choice visible without scrolling |
|---|---:|---|
| 1280 × 720 | 46 % | no |
| 1366 × 768 | 49 % | 29 px of it |
| 1600 × 900 | 55 % | yes |
| 1920 × 1061 | 60 % | yes |

The side panel is always 316 px wide and the area list always 124 px high (about four rows, names cut at 98 px).
Neither can be resized, closed or remembered.

## The 25 workflows

| # | Workflow | What gets in the way |
|---:|---|---|
| 1 | First start and setup | Guided and safe. The empty window after it offers only "Open". |
| 2 | Opening a video | No recent files. Not possible while a job runs. |
| 3 | Opening a project | As above. A project whose video moved is handled well. |
| 4 | Moving through a long video | One pixel covers several frames. No zoom, no five-second step, no way to type a time or a frame. "One second" is a fixed number of frames, which is wrong for variable frame rates. |
| 5 | Finding unwanted content | No thumbnails and no hover preview: every look is a jump. Detected scene cuts are used by the engine but not shown. |
| 6 | Creating an area | Fine. |
| 7 | Painting letters exactly | The offset above; smallest brush 2 px; no magnifier; no straight lines; eraser only as a separate tool. |
| 8 | Changing the brush size | `[` and `]`, or a slider that ends at 300 while the keys reach 600. No number to type. |
| 9 | Correcting a selection | Undo works, but does not say what it will undo. |
| 10 | Several areas | Others are drawn in one colour. Only the selected one shows its times. |
| 11 | Settings for one area | Clear once found; found under "Advanced". |
| 12 | Active times | I and O are quick. There is no overview of all areas, and moving a range as a whole is not possible. |
| 13 | Preview clips | Good. The length is under "Advanced". |
| 14 | Looking at a result | The clip repeats by itself and this cannot be switched off. No loop of one's own. |
| 15 | Comparing | A list with three views. No hold, no difference, no horizontal split. |
| 16 | Finding bad frames | Only by watching. Nothing can be marked for later. |
| 17 | Returning to finished parts | Ctrl+Left and Ctrl+Right go to previews. Undiscoverable outside the shortcut list. |
| 18 | Changing one area again | "Preview selected area" exists as Shift+P and in a menu. |
| 19 | Watching a long job | Stage, percentage and estimate. The percentage comes from the engine and starts again: up to 100 % while looking for scenes, then 0 % for 25 seconds and more while the model loads and works on the first piece. A new window alone does not cure this. Not: area, position, speed, memory, history. Esc stops the job without asking. |
| 20 | Saving and reopening | Reliable. The layout and the view are not kept. |
| 21 | Finished results | Clear commands. Why something counts as "changed" is not explained. |
| 22 | Export | Good dialog. Always the whole video. |
| 23 | Errors | Understandable text with a hint. A failed job has to be started again by hand. |
| 24 | Models and engine | Good. |
| 25 | Updates | Good. |

## Playback

- Frames arrive in an uneven rhythm: gaps alternate around 31 and 47 ms instead of 41.7 ms. Windows ends the waits
  that the player uses up to 16 ms late. No frame is lost, but motion is not smooth. The fix is one line, see backlog.
- Videos larger than 1600 px are made smaller during playback, so fine detail cannot be judged in motion.
- There is no sound, no reverse and no J/K/L. The plan for sound is in [FRONTEND_ARCHITECTURE.md](FRONTEND_ARCHITECTURE.md#playback-and-sound).
- When a job starts, the progress bar pushes the picture up by about 24 px.

## Findings by priority

Severity and difficulty from 1 (small) to 5. "Prototype" says where a working version can be tried now: **R** is the Rust
window, **Q** the Qt Quick window.

| ID | Finding | Severity | Difficulty | How often | Benefit | Prototype |
|---|---|---:|---:|---|---|---|
| A1 | Expansion and feather are not drawn | 5 | 2 | every project | prevents damaged detail | R Q |
| A2 | Brush offset and extra width | 4 | 1 | every stroke | exact masks | R only; Q shares the app's stroke code and with it the fault |
| A3 | Precision settings hidden | 4 | 1 | every project | right result at the first try | R Q |
| A4 | Timeline without zoom or thumbnails | 5 | 3 | constantly | finding things | R Q |
| A5 | Only one area's times visible | 4 | 3 | several areas | overview | R Q |
| A6 | No magnifier, no temporary eraser, no lines | 3 | 2 | precise work | speed | R (Q: magnifier, eraser) |
| A7 | No quick look at the original | 3 | 1 | every check | faster judgement | R Q |
| A8 | One job at a time | 4 | 3 | long videos | unattended work | R |
| A9 | Progress says little | 3 | 2 | every long run | trust | R |
| A10 | No loop of one's own | 3 | 2 | every check | inspection | R |
| A11 | No markers | 3 | 2 | long videos | returning to faults | R |
| A12 | Fixed panel and list | 3 | 2 | small screens | room for the picture | R Q |
| A13 | Uneven playback | 3 | 1 | every playback | judging motion | R Q |
| A14 | Playback made smaller above 1600 px | 3 | 4 in Widgets | 4K | judging detail | R Q |
| A15 | No recent files | 2 | 1 | every start | speed | R |
| A16 | No jump to a time or frame | 2 | 1 | long videos | speed | R |
| A17 | Undo without names | 2 | 1 | often | confidence | R |
| A18 | "One second" wrong for variable frame rates | 2 | 1 | rare | correctness | R Q |
| A19 | Esc stops a job at once | 2 | 1 | rare | prevents loss of time | R |
| A20 | No sound | 4 | 4 | every playback | context | planned |
| A21 | Export always whole | 2 | 3 | sometimes | time | planned |

A1, A2, A3, A7, A13, A18 and A19 are small changes that **do not need a new frontend**. They are worth making in the
present window whatever is decided.
