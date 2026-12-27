# Troubleshooting

In the new window of 0.4, what these pages call **More** is the **CleanFrame** menu at the top left.

First: **More → About → Diagnostics** shows what CleanFrame knows about your computer, with a button to copy it. Your user
name, folders and file names are replaced. Nothing is sent unless you paste it somewhere yourself.
The log is under **More → Open the logs folder**.

## Installing and starting

**"Windows protected your PC".** Expected, see [INSTALLATION.md](INSTALLATION.md#windows-warns-about-the-file).

**Setup says that CleanFrame is running.** Close it and try again. If no window is open, end `CleanFrame` and
`CleanFrameWorker` in the Task Manager.

**Nothing opens.** Look at `%USERPROFILE%\.cleanframe\logs\app.log`. If the last lines say that the processing engine
could not be started, a virus scanner may have removed `CleanFrameWorker.exe`. Look into its quarantine, then run the setup
again.

**"The path of that folder is too long".** Windows allows 259 letters for a file, and the AI engine uses up to 164 of
them. Choose a shorter folder, for example `D:\CleanFrame`.

**The window is too big or too small.** CleanFrame follows the scaling that is set in Windows for each display.

## AI

**"No AI engine is installed".** Choose **Set up AI** or **AI components**. The Fast setting works without it.

**My graphics card is not offered.** Only the AMD RX 9070 and 9070 XT are supported so far. Other cards would need another
engine that nobody has tested. The processor engine works everywhere, slowly.

**A download stops.** Choose *Continue installing*. It goes on where it stopped. Files that do not match their checksum are
thrown away and downloaded again.

**"The AI engine does not work".** Open **AI components** and choose *Check files*, then *Repair*. This downloads only
the damaged parts. If it still fails, install the current AMD driver, then *Test everything*.

**The first preview is very slow.** AMD's libraries tune themselves once for each picture size. That is stored, so the next one
is much faster. After every start the graphics libraries also need about 10 s, in the background.

**It became much slower, or the resolution was lowered.** Another program is using the graphics memory. Close games and
browser tabs, then preview again.

**AI components says "not tested yet".** Installed only means that all files are there. *Test everything* runs every model
on a few small frames and shows what really works, and on which device.

## Results

**Something is left, or the filled part looks soft or wrong.** See *Limits* in [KNOWN_ISSUES.md](KNOWN_ISSUES.md). Often it
helps to paint a little more generously, to raise *Expand* under Advanced, or to choose High quality.

**The disk fills up.** Finished previews are kept until you delete them: **More → Storage**.

## From a terminal

`CleanFrameWorker.exe`, next to `CleanFrame.exe`, can do most things without a window:

```powershell
& "$env:LOCALAPPDATA\Programs\CleanFrame\CleanFrameWorker.exe" doctor
```

| Command | |
|---|---|
| `doctor` | Hardware, and which engines can run |
| `selftest` | Runs every installed model for a moment |
| `engines list`, `install`, `verify`, `repair`, `remove` | AI engines |
| `models list`, `install`, `verify`, `remove` | Models |
| `clean VIDEO OUTPUT --rect x,y,width,height` | Removes a rectangle from a video |

## Reporting a problem

[Open an issue](https://github.com/Ralkero/CleanFrame/issues/new/choose) and paste the diagnostics. Please do not upload
videos that you may not share.
