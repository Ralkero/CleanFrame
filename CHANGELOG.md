# Changelog

## 0.4.0-preview.4 (unreleased)

Corrections after a second independent audit of 0.4.0-preview.3 (findings CF-08 to CF-14), and of the paths beside each
correction. Every change, its reason and how it was tested: [docs/audits](docs/audits/PHASE_1_4D_1_CORRECTIVE_AUDIT.md).
Nothing about engines, models, quality, masks or speed of reconstruction changed.

- **A queue that is "saved" can really go on.** A job counts as saved only when its own copy of the project is on disk, whole.
  If the folder takes the list of jobs but not the copies, the window says whose work is not saved, and closing asks.
- **"Only from frames that can be read" and the stand-in distance decide which finished results count**, for quick checks too.
  A result made with a stand-in, or from farther away than is allowed now, is not used silently. Results from before
  0.4.0-preview.3 cannot say how they were made; under strict input they are kept out, left where they are, and that part is made again when you ask for it.
- **An export never replaces a file unless you said so**, in both windows and on the command line (`--replace` is new there;
  without it a file that is there is kept and the video gets a number). If another program takes the name while the video is
  written, or holds it open, the finished video is kept and can be saved later or elsewhere without making anything again,
  also after CleanFrame was closed, the engine stopped, or the job was stopped at that moment.
- **Two jobs are the same only if they would do the same and may do the same**: leave to replace, leaving out unreadable
  frames, codec, quality and what the areas beside an area look like all count.
- **One record says how an export went**, and the list of jobs, the report, its text and its JSON all read that record.
  Frames that are missing are never counted as present; what the decoder refused is told; a check says what it rests on.
- **What a file says about the times of its pictures is kept as it came.** A picture stored twice, without a time or out of
  order in an exported file fails the export instead of being tidied away before the check. Exported files are decoded
  once more to establish the order of their pictures. Copying the pictures of a video whose times repeat is refused.
- **Visual regression cannot pass by not comparing.** A baseline that is asked for is compared with, case by case, or the run
  ends with a code of its own (3 incomplete, 4 unavailable) and never says "passed".

## 0.4.0-preview.3 (unreleased)

Corrections after an independent audit, and a way to see what a job really did. Every change, with its reason and how it was
tested: [docs/audits](docs/audits/PHASE_1_4D_INTEGRITY_AUDIT.md). Nothing about engines, models, quality or masks changed.

- **An export is complete, or it is not saved.** If a damaged video has frames that cannot be read, the export stops, says which,
  and leaves an existing file alone. "Leave out frames that cannot be read" in the export window, or "Export what can be read" on
  the refused job, saves what there is, in step with the sound, and tells you exactly which frames are missing. Before, such a
  file was saved as finished with a note.
- **Scene cuts between strongly coloured shots are found.** A calculation overflowed and missed them. Videos are examined once
  more, which takes seconds. Finished results are kept; the few that reached across such a cut are made again.
- **Frames that cannot be read while cleaning.** The nearest readable frame may still stand in, now only within the same scene and
  at most 5 frames away, and you are told how many and which. "Only from frames that can be read" under Process refuses it.
- **Report of a job.** Each finished job in the queue has a report: what was asked for, which engine, model and graphics card
  really did it, at what size, what was used again, every check with its result, and anything that went differently. Copy it,
  or save it as text or JSON. It stays on your computer.
- **A queue that cannot be saved says so**, offers another folder, and closing asks before waiting jobs would be lost.
- **Two windows starting together** no longer both take over the jobs that a closed window left.
- An export never takes the name of a file that appeared while it was being written, on any system. If it cannot get its name at
  all, the finished video stays in the folder under its working name instead of being deleted.

For developers: tests cannot change a person's data through a link or junction either, and a second, independent check compares
the real data folders before and after every run. `tools/visual_regression.py` measures reconstructions against pictures that are
known to be right: [docs/VISUAL_REGRESSION.md](docs/VISUAL_REGRESSION.md).

## 0.4.0-preview.2 (unreleased)

The new window is now the one that opens. The classic one stays: "Switch to the classic window…" in the CleanFrame menu, or
`--legacy`. Whoever chose a window keeps it.

- **Sound.** Playback has sound, in step with the pictures, with volume, mute, the choice of track and output, and a correction for
  slow wireless headphones. At other speeds the pitch stays. The sound's waveform is on the timeline.
- **Export of a part.** Drag the green handles on the timeline or press `Alt+[` and `Alt+]`. Only that part is exported, exact to the
  frame, and only what it needs is made. Sound is copied where that is exact, and otherwise cut to the sample. The export window
  remembers settings and folders, and names files by a pattern of your choice.
- **A queue that lasts.** Jobs are kept when CleanFrame closes or the computer stops, with the areas as they were. Jobs can be paused,
  put in another order, edited and tried again. A job that no longer fits says why.
- **Many videos at once.** "Use these areas for more videos…" fits the areas to other sizes and frame rates, shows each on a picture,
  and queues them.
- **Long jobs.** How far it is, how long it takes and when it will be done, for the job and the whole queue. Notifications, keeping the
  computer awake, and what to do about a full disk or a lost connection to the graphics card, are in the settings.
- **Timeline:** scene cuts, an overview of the whole video while it is zoomed, more in the menus, and jumping between cuts.
- **Keys of your choice**, for every command: F1, then "Change keys…".
- Screen readers get the plain texts and the timeline, too, not only the controls.
- Export: a name typed with `.mkv` or another known ending chooses that format.
- "About this video and project…" shows what is known about both.
- Areas say what hiding, switching off and locking do. A locked area says why its settings are grey.

Fixed:

- The playhead stayed at its old place on the screen when the timeline was scrolled or zoomed.
- CleanFrame could close without a message, rarely: Python sometimes deleted forgotten parts of the window in a background thread.

## 0.4.0-preview.1 (unreleased)

A new window, for trying out. The classic one stays, and stays the usual one. The preview build starts the new one by itself.

- **New window**, made with Qt Quick: More → "Try the new window…", or `cleanframe --new`. Everything the classic one can do is there.
  - A timeline with pictures, zoom to single frames, all areas, markers and a loop range.
  - Masks as they are really used, in seven views with colours of your choice. Presets for precise work.
  - A protection brush for what must never change, in the AI step and in the export too.
  - Lasso, straight lines, a magnifier up to 800 %, exact brush sizes from 1 px.
  - Hold Q for the original. Split in both directions, side by side, difference.
  - A queue for previews and exports, with details about the running job. You can go on working meanwhile.
  - Playback at full size, also in 4K.
  - Recent files, command search (Ctrl+K), workspaces, panels that can be resized.
  - How to use it: `docs/ui/USING.md`.
- **Classic window:** expansion and soft edge are drawn on the picture and always in view, hold Q for the original, Esc asks before
  it stops a job, and the picture no longer moves when a job starts.
- **Both:** the brush covers exactly the pixels under it; it used to be one pixel wider and shifted. Playback keeps an even rhythm.
  The name of the graphics card is known at once instead of after ten seconds.
- **Both:** "Use areas from another project…" takes paint, protection, times and settings to another video, for the same logo in the same place.
- **Both:** stopping a job in the first ten seconds could leave the AI engine switched off until a restart, or take the next job down.
- **New window:** playback could stand still until a restart, when pictures arrived faster than the window drew them, such as while results came in.
  Pausing stops the picture; it used to go on while the button said that it was paused.
  Space plays while the cursor is in a number or time field, too, and a click on the timeline ends typing there.
- **New icon** for the app, its installer and project files. The installer names its desktop shortcut as such, and first.
- **New window, while rendering:** a second playhead shows where the render is. The bar and its name say which place is being made, such as
  "Area 2 of 2", because paint in places far from each other goes through the video once for each. Frames where only some places are done count as partly finished.
  An edit that no longer fits the running render is told at once, with a button to undo it.
- Blending finished 4K areas takes about half the time.

Projects with protection, markers or a loop range are saved in a new format that 0.3 cannot open; a copy for 0.3 is kept beside
them. All others stay as they were.

## 0.3.0-beta.1 (unreleased)

An ordinary Windows app: no Python, no terminal, nothing to prepare.

- An installer that needs no administrator rights, and a portable version that keeps its data in its own folder.
- Setup at the first start: it recognises the graphics card, shows what each part is for, how big it is and under which
  licence, and downloads only what you choose. Downloads can be stopped and continued, and every file is checked.
- AI engines are separate from the app, so updating CleanFrame does not download them again. A damaged one can be
  repaired, and the working one stays until its replacement has proved itself.
- "AI components" shows whether something is only installed or has really run on your hardware.
- An optional look for new versions on GitHub. It never installs anything by itself.
- An About window, and a report for bug reports without your name, folders or file names in it.
- Opening `.cleanframe` projects with a double click, and dropping a video on the program.
- An icon.

Fixed:

- Exports of videos whose sound track is stored before the picture track lost the last frames, up to about a second. This
  affects 0.1 too. Exporting again is enough; finished AI work is reused.
- AI on the graphics card failed when the Windows user name or a data folder had letters that are not in the system's own
  language, such as a Japanese name on an English Windows. This is fixed in the Windows app, not when running from source.
- Switches and tools did not react to screen readers and other assistive tools.
- On low screens, or with strong scaling, windows were larger than the screen. They fit now, and the preview buttons stay in
  view while the steps above them scroll.
- Without an AI engine, new videos start with the Fast setting, which works, instead of one that does not.

Results, projects, settings and models of 0.1 and 0.2 are used as they are.

## 0.2.0 (unreleased)

Finished work stays finished.

- Each removal area is rendered and kept separately. Adding, changing, hiding or deleting one no longer throws away the
  others, and undo brings earlier results back at once.
- Any number of previews are kept, for good: across restarts, for projects not saved yet, and for exports, which only
  render what is missing. A second export in another format renders nothing.
- Areas can have their own settings, be locked, hidden, renamed, previewed alone and rendered again.
- A bar under the timeline shows which parts are finished, partly finished, being rendered or damaged.
- Storage window: how much space is used, clearing with an estimate first, and moving results to another drive.
- Unsaved work can be recovered after a crash. A project whose video moved along with it is found again.
- Editing can continue while a preview is rendering.

Fixed:

- An export could contain frames that were never repaired if results had gone missing. It now stops and says so.
- Exports used a temporary name that could already exist. The copied sound is now compared packet by packet.
- Another video with the same name and size could be mistaken for the original.
- When a run of frames did not fit in GPU memory, the same failing size was tried again for every run.

Projects from 0.1 open as before; saving one keeps a copy for the older version. Results cached by 0.1 cannot be reused and
are left alone until you clear them under Storage.

## 0.1.0 (24 December 2026)

First working version.

- Desktop app: open or drop a video, paint (brush, eraser, rectangle, polygon), several areas with their own times,
  frame-exact timeline, before/after comparison, clip and single-frame previews, export, projects, masks as pictures.
- Engines: OpenCV, LaMa, STTN and ProPainter, on AMD GPUs through PyTorch for ROCm or on the processor.
- Export keeps timing, audio, subtitles, chapters, colour information, rotation and bit depth, in H.264, H.265, AV1, VP9
  or FFV1, with AMD hardware encoding as an option.
- Jobs can be paused, cancelled and resumed. They recover from running out of GPU memory.
