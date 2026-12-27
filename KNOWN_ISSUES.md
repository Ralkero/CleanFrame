# Known issues and limits

## Not tested

- **Any graphics card other than the RX 9070 XT**, and any driver other than 26.11.2. The RX 9070 uses the same AMD package.
- **Windows 10**, and Windows 11 on other computers. The app was tested on one Windows 11 computer and, without a graphics
  card, in a bare Windows Server 2025 container and on GitHub's machines.
- **The 0.3 windows in front of a person.** They were operated by a program, with real mouse messages, on a hidden desktop.
  That covers what buttons do and how windows look, but not drag and drop, native file dialogs, several displays with
  different scaling, or how it feels.
- **The new window of 0.4 in front of a person.** The same goes for it: real mouse and key messages, real drawing on the graphics
  card, but on a hidden desktop. Not tested: speech output of a screen reader, two monitors with different scaling, dropping a file, touch and
  pens, and a graphics driver that restarts.
- **Installing for all users** (`/ALLUSERS`).
- **Linux, including CachyOS.** Dependencies resolve for it, and nothing in the code is known to be Windows-only, but it
  has never been run there.
- Videos longer than a few minutes. Matching results with a 6,190 frame project was measured, but not rendering one.
- A disk that really fills up. The tests only pretend that it is full.
- Moving the results or the AI components to another physical drive.
- **Sound in front of a person.** It was measured where Windows hands it to the output. The time inside the screen, the sound hardware and wireless
  headphones were not. See [docs/ui/AUDIO.md](docs/ui/AUDIO.md).
- **Notifications and the icon beside the clock** as they look on a real desktop. The tests check what is handed to Windows.
- A job over many hours. The longest real one here took minutes; time left, sleep and disk space were tested with pretended work.
- Two CleanFrame windows working on the same project at the same time.
- Real downloaded videos with burnt-in captions. Quality was measured on real footage with a caption added by a test
  tool, because that is the only way to know the true background.

## The Windows app

- **Windows warns before the first start**, because the files are not signed. See [INSTALLATION.md](INSTALLATION.md).
- **AI components need a short path.** Folders longer than about 80 letters are refused with an explanation.
- **AI engines come from AMD's, PyTorch's and PyPI's servers.** If they remove a file, that engine can no longer be
  installed until a new CleanFrame version. What is installed keeps working.
- **From source only:** AI on the graphics card fails if a folder on the way has letters that are not in the system's own
  language. The Windows app does not have this problem.

## The new window

- **No sound below half and above double speed**, and no playing backwards.
- **A video file that was being written** when the program ended has to be written again from its start. The cleaned pictures are kept.
- **Sound that is cut at its beginning is encoded again** in an exported part, unless its format is lossless. The export window says so.
- **Pictures in the timeline show the original**, not the cleaned version.
- **Projects with protection, markers, a loop range or an export range** cannot be opened by CleanFrame 0.3.0-beta.1 or older.
- **On screens with less than about 460 units of height** (1280 × 720 at 150 %), the timeline shows no pictures. Below 840 × 430 units, such as
  1920 × 1080 at 250 %, the window does not fit.
- **It opens 0.2 s later than the classic one, and needs more memory**: 60 to 185 MB, and 80 to 125 MB on the graphics card.
- **Do not open the same project in two windows at once**, also not in an installed CleanFrame and the preview: the last one to save wins.

## Limits

- **Damaged videos.** Whether a frame can be read is the decoder's word. A frame that it returns damaged but without an error
  is a frame like any other. After an export, presence, order and time are checked for every frame, the picture itself for
  eight of them.
- **Scene cuts** are found by how different two frames are. A cut between two shots that look alike can be missed; then a run
  of frames given to an engine may span it, and a stand-in for an unreadable frame may come from the other shot. The job's
  report lists the cuts that were found.
- **Reports of results from earlier versions** say *inconclusive* for what those versions did not write down (engine, model,
  size, stand-ins). The results themselves are used as before.
- **A result made with stand-in frames** is ignored by versions before 0.4.0-preview.3, which make it again.
- **Two versions at once.** A window of an earlier version and one of this version that both start in the instant in which a
  third window's queue is left behind can still both take its jobs.
- **Export to a drive without hard links** on Linux systems too old for `renameat2` (FAT, some network storage): for an
  instant a program that swaps the reserved, empty file for its own would lose that file. On Windows this cannot happen.
- **A video that could not get its final name** stays in the folder under its working name (`….finished-….mp4`). The job
  says so and offers "Save here" and "Save elsewhere"; the classic window only says where the file is. CleanFrame removes it
  only once the same video has its name.
- **Export to a drive that can neither link nor rename without replacing** (FAT and some network storage, on Linux): the
  video is copied to its name, which is taken by creating it. While the copy runs, an unfinished file has the final name;
  if the copy fails, an empty file may stay under it; and the drive needs room for the video twice. On Windows this way is
  never taken.
- **An export never replaces a file unless told to.** In the window that is the answer to the save dialog's question, for
  that name only. On the command line it is `--replace`; without it the new file gets a number.
- **Results made before 0.4.0-preview.3 under "Only from frames that can be read"**, or with no stand-in allowed, cannot say
  how they were made and are kept out: that part shows as not done and is made again when asked. They are not deleted; a
  result that is kept out is replaced when the same stretch has been made again, and counts again when the setting is
  changed back. With the default settings they are used as ever.
- **Asking for the same job twice** is recognised by what the job would do, on the careful side: a change to another area
  that overlaps one of the job's areas makes it a different job, although the result might be the same.
- **The check of an exported file decodes it once** to learn the order of its pictures: about 1 s more for 480 frames of
  4K here. A picture comparison still looks at a sample (8 pictures), and says so.
- **Copying the pictures without encoding** is refused in recovery mode for a video in which two pictures have the same
  time: the copy would carry the fault along.
- **Moving the queue to another folder** does not move the uncut lists of jobs that are already done (`*.records`); their
  reports then say that those lists are not to be had.
- **The first start after an update** describes each waiting job of an older list once: about 20 ms per job here.
- **Masks do not move.** Something that travels across the picture needs a painted area that covers its whole path.
- **A background that is never visible has to be invented.** On a still shot with a permanent logo there is nothing to
  restore, and every engine guesses. The same goes for a camera that only moves along the line of the text. Look closely
  at faces, hands and lettering, and preview before exporting.
- **Large painted areas** need more memory. CleanFrame then uses fewer frames at a time, and after that a lower working
  resolution, which looks softer. The panel says when resolution was lowered.
- **The first use of each picture size is slow** while AMD's library tunes itself. The app shows a message. The result is
  kept, so it happens once per size. Every start of the app also spends about 10 s loading GPU libraries in the background.
- **10-bit and HDR video:** untouched parts keep their full precision, but the engines work in 8 bits, so repaired areas
  could show banding in smooth gradients. PQ and HLG video has only been tested with generated clips.
- **10-bit H.265 on the processor is slow** (about 17 frames per second at 1080p), because the encoder bundled with PyAV
  is built without its fast code paths. "H.265 on the AMD GPU" also handles 10-bit, but it drops
  HDR10 brightness hints. The app says so when that applies.
- **Other programs that use graphics memory** (games, many browser tabs) leave less for CleanFrame. It measures this when
  a job starts, not during it.
- **Film grain** is not recreated in repaired areas, which can look cleaner than their surroundings.
- **No sound during playback** in the classic window. Exports have the original sound.
- **Dolby Vision** data is dropped on export, with a warning. Image subtitles cannot go into MP4; choose MKV.
- Cancelling can take several seconds, because a running GPU step cannot be interrupted. After 12 s the engine is
  restarted; finished frames are kept.

- **Finished results take up space until you clear them.** Nothing is deleted automatically. See More → Storage.
- **Previews render a little more than you see**, up to one run of frames past each end, so that later previews join
  without a seam. Overlapping frames are rendered and stored twice.
- **The working resolution is chosen on an area's first preview**, from the graphics memory that is free then. If other
  programs were using it, clear the area's results and preview again to have it chosen afresh.
- **What ProPainter produces depends on the free graphics memory too**, not only how fast it is. It is given as many frames
  at a time as fit, and with fewer frames it sees less of what is behind a large area. Measured with a large logo on a
  still shot at 1080p: 53 frames at a time in one run, 43 in another with about 3 GB in use by other programs, and a result
  that is measurably worse (PSNR 17.3 against 16.8). Every version behaves like this; it was noticed when the visual
  regression suite was run by day. Close programs that use the graphics card before a job that matters.
- **Areas that touch** are rendered again where both are active, once. Lock an area to prevent that; the other one is
  then blended over it.

## Linux

CleanFrame for Linux is not released, and has never been run on CachyOS itself. On GitHub's Ubuntu machine, without a
graphics card, the tests of everything that phases 1.4D and 1.4D.1 corrected are required to pass, and so are the
reproductions of the second audit: each has to show its defect with the audited source and none with this one. The whole
test suite runs there for information. What is known to differ on Linux: removing an installed AI runtime that the engine
still has loaded is not refused there (an open file holds nothing back), so the folder goes while the engine keeps what it
has open. On Windows it is refused as a whole. The test says for each system what is true of it.

## Licence

- **ProPainter (High quality) may not be used commercially** without its authors' permission. LaMa and STTN may.
