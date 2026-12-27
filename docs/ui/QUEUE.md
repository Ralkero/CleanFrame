# The queue, many videos, long jobs

How to use them: [USING.md](USING.md). `desk/queue.py` leads, `desk/keep.py` stores, `desk/batch.py` fits areas to other videos.

## On disk

```text
<data folder>/queue/
    1f0c….json           the jobs of one window
    1f0c….bak            the version before the last change
    1f0c….lock           held by the window for as long as its process lives
    taking-over.gate     held by the one window that is taking lists over right now
    8ab31c02.cleanframe  one job's own copy of the project, with its paint
    8ab31c02.records     the uncut lists of a job's report, where the report itself shows only their beginning
```

```json
{"format": 2,
 "owner": {"pid": 1234, "started": 1790000000.0},
 "closed": false,
 "changed": 1790000100.0,
 "sum": "SHA-256 over the jobs, 32 digits",
 "tasks": [{"id": "8ab31c02", "kind": "export", "state": "waiting", "ranges": [[48, 168]], "target": "…", "source": {}, "batch": "",
            "snapshot": {"name": "8ab31c02.cleanframe", "size": 1520, "sum": "SHA-256 of that file"},
            "basis": "checksum of what the job uses of the project, 32 digits",
            "asked": {"target": "the name that was asked for, before any number", "replace": false}}]}
```

- **Every window has a file of its own.** Two open windows never write the same one, and nothing limits CleanFrame to one window.
- **Taking over.** A window that starts takes over the lists of windows that are gone. A window holds an operating-system lock on
  its `.lock` file (`desk/lock.py`), which the system releases when the process ends, however it ends. To take a list, a window
  needs that lock, writes the jobs into its own list on disk, and only then removes the other. Nothing is renamed. One window at a
  time does this, so each job ends up in exactly one list, also when two windows start together or one dies half-way. Lists written
  by versions before 0.4.0-preview.3 have no lock and are still judged by process number and start time; such an old window and a
  new one that take over the same list in the same instant are not protected from each other.
- **A list that cannot be written.** The queue knows three states apart: saved, latest changes not saved (the list from before is
  intact), never saved. The window shows the last two while jobs would be lost, tries again every 20 seconds, and can keep the queue
  in another folder (`queue_folder` in the settings). A failed write leaves the list and its backup byte for byte as they were.
- **Saved means the list and every copy.** A job that is not finished needs its copy of the project. The list names each copy with
  its size and checksum (`snapshot`), and the queue calls itself saved only when the list was written and every such copy is in this
  folder and is the file the list names (`Queue.persistence`). A copy that could not be written here is kept in a temporary folder
  for as long as the window lives; the window then says which jobs would be lost, tries again every 20 seconds, asks before closing,
  and can keep the queue in another folder. A copy that the list names is never changed: a job that is refreshed gets a new one. At
  the next start a job whose copy is missing or is not the file its list named does not run, and says why.
- **Format 2** (since 0.4.0-preview.4). Lists of format 1 are read, and each waiting job is described once from its copy. Earlier
  versions leave a format-2 list alone, as a list from a newer version.
- **The same job twice.** `basis` is a checksum of what the job uses of the project: its areas and how they look, locks, the engine
  and every setting that changes the result. With the kind of job, the video, the frames, what is to be repeated, and for an export
  the place, the leave to replace a file there and to leave out frames that cannot be read, it says what the job would do
  (`queue.identity`). Asking again for a job that waits or runs and would do the same shows that job instead of adding one. A job
  that would do less or more, or may do less or more, is another job.
- **A file is replaced as a whole**, after the new one has reached the disk. If the checksum is wrong, the version before is used, and
  you are told. If that is damaged too, both are put aside, and the window starts with an empty list.
- **Jobs from a newer version** are left alone.
- Each job works with the areas as they were when it was added. Videos and finished pictures are never in here.
- Paths of videos and exports are. The folder is as private as the projects.

## After closing, a crash or a power cut

| It was | It is |
|---|---|
| waiting | waiting, but nothing starts until you press "Go on" |
| running, whether you closed the window or it ended without a word | *interrupted*, never done. "Go on" continues it |
| paused | waiting, still paused |
| being stopped | stopped |
| done, stopped or failed | in the list, 60 of them at most |

Going on uses every picture that was finished. Only a video file that was being written has to be written again from its start.

Before a job starts, its video and its target are looked at. If the video is gone, has other content, or nothing can be
saved, the job is put aside with the reason and what to do, and the next one starts.

## Many videos

"Use these areas for more videos…" makes a project of its own for each video: own identity, own finished results.

- **Size:** paint is scaled, expansion and soft edge too, so the same part of the picture is covered. Another shape, such as 4:3 for 16:9, is refused.
- **Times** go by the clock, not by the number of a frame, because frame rates may differ. "The whole video" stays the whole video.
- **Placement** has to be looked at: each video is shown with its areas, which can be moved. The app cannot know where a logo is.
- The jobs are made one after the other. One that does not work does not stop the others.

## Long jobs

- **Time left** comes from the last third of the time worked, 40 seconds to two minutes. A standstill, such as loading a model, does not count. Until something is
  known, nothing is said.
- **The whole queue** has an estimate as soon as this computer has done similar work before. Speeds are kept in `speeds.json`.
- **Notifications** go through the system, so its "do not disturb" counts, and only come while another window is in front.
- **Staying awake** is a request that ends with the program. No power setting is changed, and the screen may switch off.
- **The computer is never shut down or restarted** by CleanFrame, and there is no such option.

## Tests

`tests/test_queue.py` (a real process is killed there), `tests/test_batch.py`, `tests/test_long_work.py`, and steps 22 to 31 of
`packaging/acceptance.py` in the finished app.
