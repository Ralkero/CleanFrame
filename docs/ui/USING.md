# Using the new window

CleanFrame has two windows, and both work with the same files:

- the **new window**, which opens by itself since 0.4.0-preview.2;
- the **classic window**, the one of 0.1 to 0.3. It has no sound, timeline, queue or partial export.

Whoever chose a window keeps it. This page is about the new one.

## Choosing a window

| From | How |
|---|---|
| The classic window | More → "Switch to the new window…" |
| The new window | CleanFrame menu → "Switch to the classic window…" |
| A terminal | `cleanframe --new` or `cleanframe --legacy`, also with a file. This goes before the choice in the app and does not change it |

Switching asks about unsaved work, starts the other window with the same video and is remembered. If the new window
cannot start, for example because of a graphics driver, the classic one opens and says why.

## Mask: what is changed

| | |
|---|---|
| **Paint** | What you marked |
| **Expansion** | Pixels added around it. They are replaced completely |
| **Soft edge** | Pixels outside of that, in which the repair fades into the original (feathering) |
| **Protected** | Pixels that stay exactly as they are, whatever is painted over them |
| **Other areas** | Paint of the areas that are not selected |

All colours can be changed in the settings, as can their strength. They only concern the screen.

**M** hides the masks, and the arrow beside it chooses the view: everything together, only the paint, paint and expansion, the
soft edge, everything that is replaced, the blending strength in black and white, or the protected pixels. The number of
pixels stands at the lower edge of the picture. What you see is made by the same function that reconstruction and export use.

**Presets.** *Standard* fits the size of the video (about 4 and 3 px at 1080p). *Precision* is 1 px of expansion and 1 px of
soft edge, surroundings 1.00 and an automatic window. Own presets can be saved with "…". Zero expansion works and leaves
just the paint.

**Protection** belongs to an area. Take the protection brush (**K**), or switch a shape from "Remove" to "Protect".
Protected pixels win over paint, expansion and soft edge. The AI does not get to replace them, and in the export they keep the values
that the decoder gave. Changing the protection makes the finished results of that area out of date, as changing the paint does.

**Settings of an area.** New areas share the project's settings. "Only this area" gives one its own. Finished areas keep the
settings they were made with.

| | Repairs it | Shows its paint | Can be changed |
|---|---|---|---|
| Eye off (**V**) | yes | no | yes |
| Area not used (**Shift+V**) | **no**, also not in exports | yes | yes |
| Locked (**L**) | yes, with what is finished | yes | no. "Unlock" stands above the grey settings |

## Looking and comparing

- **Hold Q**: the original, for as long as it is held. Nothing else changes: zoom, frame, playback and layout stay.
- **C** steps through cleaned, original and split. **F5** to **F10** choose: cleaned, original, split side to side, split top to
  bottom, side by side, difference. The difference can be amplified up to 64 times.
- **Z** is the magnifier as a tool; **Shift+X** shows it with every tool. 200, 400 or 800 %, with a pixel grid if wanted, at
  the pointer or in a corner.
- Wheel: zoom at the pointer. Middle button, or the tool "Move picture" (**H**): move. **1** is actual size, **F** fits.
- **Tab** hides all panels for a moment while the picture has the keyboard. Esc brings them back.

## Timeline

| Action | Effect |
|---|---|
| Click, or drag on the ruler or the film | Move the playhead |
| Rest the pointer on the film | A larger picture with time, frame and state. The playhead stays |
| Ctrl + wheel, **+**, **−** | Zoom, from the whole video to single frames |
| Wheel, middle button | Scroll |
| Drag the end of a bar | Change when an area starts or ends |
| Drag a bar | Move the area in time |
| Alt while dragging | Do not snap this once |
| **I**, **O** | The area starts, ends here |
| **Ctrl+B** | Split the area at the playhead. Finished results stay |
| **Shift+[**, **Shift+]** | Loop range starts, ends here |
| **Ctrl+M** | Marker, with name, kind, colour and note |
| **Ctrl+G** | Go to a time (`1:02.5`), a frame (`f300`) or a step (`+2`) |

**While something is rendered**, a blue playhead shows the frame that is being made. Paint in places far from each other is made one place after the
other, each through the whole range. The bar and the name beside it follow: "Area 1 of 2", then "Area 2 of 2". If there are several areas, each
keeps its name, with "spot 2 of 2" where it has several places. Frames with only some places done have a lower, orange line.
If you change an area that is being rendered, a message says that the result will not fit any more, and offers to undo the change.

The line under the film shows all areas together: high and green is finished, half height is partly finished, hatched is
being made, an outline is not cleaned yet. The upper edge of the timeline changes its height. Below about 150 units it shows
only the selected area.

After a preview the clip plays by itself. This, and whether it repeats, are two separate settings.

## Sound

- The loudspeaker below the picture mutes (**Shift+M**), the slider beside it sets the volume, the arrow opens the rest: track, output, and a delay for
  wireless headphones that do not tell Windows how slow they are. If lips and voice do not fit there, raise it until they do.
- At speeds from 0.5 to 2 the pitch stays. At others there is no sound.
- The waveform on the timeline (**W**) helps to find a word or a cut. Pull its lower edge to change its height.
- All of this only concerns what you hear here. An export always keeps the video's own sound, with all tracks.

How exactly it is in step: [AUDIO.md](AUDIO.md).

## Exporting a part

1. Go to the first frame and press **Alt+[**, go to the last and press **Alt+]**. Or drag the green handles in the ruler, or use "Export range between the
   markers here".
2. **Export** (**Ctrl+E**) offers this part or the whole video, and says what happens to the sound and what still has to be cleaned.

Only what the part needs is cleaned, and it stays finished for later. The loop range is something else and does not matter here.
Details: [EXPORT_RANGE.md](EXPORT_RANGE.md).

The export window remembers format, quality and folder. The pattern for names is in the settings. Exports go into the queue, so you can add several.

### A damaged video

An export has every frame of what you asked for, at its time, or it is not saved. If the video has frames that cannot be
read, the job stops, names them, and leaves a file that already has the name alone. Everything that was cleaned is kept.

To get what can be saved, press **Export what can be read** on that job, or tick **Leave out frames that cannot be read**
in the export window. That holds for this one export and is never remembered. The file then lacks those frames, the rest is
at its original times with the sound in step, and the job reads *saved with frames missing* and lists them.

While cleaning, a frame that cannot be read is another matter: the frames around it still need it. The nearest readable frame
of the same scene stands in, at most 5 frames away, and the message, the Results panel and the job's report say how many and
which. Under **Process**, *Bridge unreadable frames* changes the distance, and *Only from frames that can be read* refuses
it altogether: that part is then not cleaned, and results that were made with stand-ins are not used (they stay on disk).

## Queue

Every preview and export goes into the queue (**Ctrl+J**), and the window stays free. Each job works with the areas as they were
when it was added. If you change one of them afterwards, the job says so, and a click brings it up to date. Waiting
jobs can be moved and removed. A stopped or failed one can be started again and reuses everything that it had finished.
Closing asks if something is running. **The queue is kept**, also after a crash or a power cut. At the next start nothing begins by itself: "Go on"
continues, and uses everything that was finished.

- Jobs can be paused one by one, moved, and tried again. Point at one that does not start to read why, such as a video that was moved.
- For long work, the settings have notifications, progress in the task bar, an icon beside the clock, and keeping the computer awake.
- CleanFrame never switches the computer off.

The details of a running job name the area, the engine, the graphics card, the frames to go, the speed, the time left, the
working size and the graphics memory. If something is not known, it is left out.

**Report.** Every job that has ended has a report: the page button on its row, or "Report of the last job…" in the command
list (**F1**). It begins with a few lines: finished or not, how long, how many frames were made and how many used again, the
file and what was checked in it. *Worth knowing* lists only what was not simply fine. *Technical details* has every check with
its result, the video as it was read, and for each area the engine asked for and the one that made the results, the model,
graphics card or processor, the size the engine worked at, frames per run, anything that happened because memory ran short,
frames that stood in for unreadable ones, and scene cuts. A check reads *passed* only if it ran and was written down;
otherwise it reads *not performed*, *not applicable* or *inconclusive*, with the reason. Results made by an earlier version
say less about themselves, and the report says that instead of guessing. **Copy**, **Save as text…** and **Save as JSON…**
are at the bottom. The report is never sent anywhere.

**If the queue cannot be saved** (a full disk, a folder that cannot be written), the queue says so and work goes on. You can
try again, keep the queue in another folder, or go on without saving. CleanFrame keeps trying by itself, and the message goes
away when it works. Closing asks first if waiting jobs would be lost.

## Workspace

Standard, Precision, Timeline, Review and Minimal are ready-made arrangements, chosen at the top right. Panels can be resized,
closed and brought back, and sections of the inspector folded. All of this is remembered. "Reset the layout" goes back to
the beginning. Spacing is comfortable or compact; "automatic" takes compact on small screens.

## Files

- Recent files on the start page and beside "Open", with pins. They can be switched off, and cleared.
- Unsaved work is copied every few seconds, and offered after a crash.
- Where you were in a video (frame, zoom, timeline, selected area) is remembered for each file, on this computer only.

## The same masks for another video

For a series with the same logo in the same place: open the new video, choose **CleanFrame → Use areas from another project…**
(classic window: **More**), and pick the project of the other video. That project and its video are only read.

- All painted areas come along, with protection and settings. They join what is painted already, and Ctrl+Z takes them out again.
- An area for the whole video covers the whole new video, however long it is. Other times are taken over frame by frame. Check them.
- Paint is scaled if the size differs, such as 4K to 1080p. Videos of another shape, such as 4:3 and 16:9, are refused.
- Expansion and soft edge keep their number of pixels.
- Finished results do not come along: they belong to the other video. Preview, or export, to make new ones.
- Look at a few places before exporting. The app cannot know whether the logo is really in the same place.

"Use a picture as paint" does the same for a single area from a black and white picture.

### Many videos at once

**CleanFrame → Use these areas for more videos…** does this for a whole series. Add the videos, look at each picture and move the areas if the
logo is a little elsewhere, choose format and folder, and add them all to the queue. Here expansion and soft edge grow and shrink with
the size, and times go by the clock, so another frame rate does not matter. Every video gets a project and results of its own.

## Projects and results

| | |
|---|---|
| Projects of 0.1 to 0.3 | open in both windows |
| Finished results | are shared by both windows, and by the installed CleanFrame if it uses the same results folder |
| Project without protection, markers, loop range and export range | is saved in the format of 0.2 and 0.3, which can open it |
| Project with one of them | is saved in format 3. CleanFrame 0.3.0-beta.1 and older refuse it. If the project was opened in the older format, a copy "for CleanFrame 0.3" is kept beside it |
| The classic window of 0.4 | respects protection, and keeps markers, loop range and export range without showing them |

## All keys

**F1** shows them in the app, and "Change keys…" there lets you choose others. If a key is taken already, you are asked. These are the usual ones.
**Ctrl+K** finds every command, also those without a key.

| | |
|---|---|
| **File** | Open video or project `Ctrl+O`; Save project `Ctrl+S`; Save project as `Ctrl+Shift+S`; Export video `Ctrl+E`; Save this frame as a picture `Ctrl+Alt+S`; Copy this frame to the clipboard `Ctrl+Shift+C`; About this video and project `Alt+Return`; Close this video `Ctrl+W` |
| **Edit** | Undo `Ctrl+Z`; Redo `Ctrl+Shift+Z` or `Ctrl+Y` |
| **Tools** | Select `A`; Move picture `H`; Brush `B`; Eraser `E`; Rectangle `R`; Polygon `G`; Lasso `S`; Protection brush `K`; Magnifier `Z`; Smaller brush `[`; Larger brush `]` |
| **Area** | New area `Ctrl+N`; Duplicate area `Ctrl+D`; Delete area `Shift+Delete`; Rename area `F2`; Clear this area's paint `Delete`; Split area at the playhead `Ctrl+B`; Area starts here `I`; Area ends here `O`; Go to where the area starts `Shift+I`; Lock area `L`; Area is used `Shift+V`; Show this area's paint `V`; Next area `Alt+Down`; Previous area `Alt+Up`; Zoom to this area's paint `Shift+F`; Copy area settings `Ctrl+Alt+C`; Paste area settings `Ctrl+Alt+V` |
| **Preview** | Preview a clip `P`; Preview selected area only `Shift+P`; Check this frame `Ctrl+Shift+P`; Update all previews `Ctrl+P` |
| **Queue** | Show the queue `Ctrl+J` |
| **Playback** | Play or pause `Space`; One frame back `Left` or `,`; One frame forward `Right` or `.`; 1 second back `Shift+Left`; 1 second forward `Shift+Right`; 5 seconds back `Alt+Left`; 5 seconds forward `Alt+Right`; 10 seconds back `Ctrl+Alt+Left`; 10 seconds forward `Ctrl+Alt+Right`; First frame `Home`; Last frame `End`; Previous preview `Ctrl+Left`; Next preview `Ctrl+Right`; Previous marker `Shift+PgUp`; Next marker `Shift+PgDown`; Previous unfinished part `Ctrl+PgUp`; Next unfinished part `Ctrl+PgDown`; Previous start or end of an area `PgUp`; Next start or end of an area `PgDown`; Previous scene `Ctrl+Up`; Next scene `Ctrl+Down`; Play slower `Shift+,`; Play faster `Shift+.`; Mute `Shift+M`; Louder `Shift+Up`; Quieter `Shift+Down`; Go to a time or frame `Ctrl+G` |
| **Timeline** | Zoom in on the timeline `+` or `=`; Zoom out on the timeline `-`; Show the whole video on the timeline `Shift+Z`; Snap to the playhead, markers and edges `N`; Show the sound's waveform `W` |
| **Markers** | Add a marker here `Ctrl+M` |
| **Loop range** | Loop range starts here `Shift+[`; Loop range ends here `Shift+]` |
| **Export range** | Export range starts here `Alt+[`; Export range ends here `Alt+]` |
| **View** | View: Cleaned `F5`; View: Original `F6`; View: Split, side to side `F7`; View: Split, top to bottom `F8`; View: Side by side `F9`; View: Difference `F10`; Next way to compare `C`; Show or hide masks `M`; Fit picture to the window `F` or `0`; Actual size, 100% `1`; Zoom into the picture `Ctrl++` or `Ctrl+=`; Zoom out of the picture `Ctrl+-`; Magnifier `Shift+X` |
| **Window** | Hide all panels for a moment `Tab`; Full screen `F11` |
| **CleanFrame** | Search for a command `Ctrl+K`; Settings `Ctrl+,`; Keyboard shortcuts `F1`; Give up `Esc` |

With the mouse while painting: Ctrl or Alt erases for as long as it is held, Shift draws a straight line from the end of the
last stroke, Shift + wheel changes the brush size. A right click opens a menu. In the ruler, dragging with Shift sets the loop range.

Without a mouse: Shift+Tab leaves the picture, then Tab and Shift+Tab go from control to control, Space presses, the arrow
keys change values. Esc goes back to the picture.
