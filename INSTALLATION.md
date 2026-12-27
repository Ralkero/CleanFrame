# Installation

## Windows 10 and 11 (64-bit)

> **There is no published installer yet.** 0.1.0 runs [from source](#from-source-on-windows-or-linux). What follows is for the files of the next release,
> or for those you [build yourself](BUILDING.md).

1. Get **CleanFrame-Setup-…-x64.exe**, later from the [releases page](https://github.com/Ralkero/CleanFrame/releases).
2. Start it. No administrator rights are needed.
3. Start CleanFrame. At the first start it looks at your computer and offers the AI parts that fit.

Nothing else has to be installed: no Python, no FFmpeg, no ROCm. Your graphics driver is not changed.

### Windows warns about the file

CleanFrame has no paid signing certificate, so Windows shows *Windows protected your PC* until many people have used a
version. If you downloaded the file from the releases page above, choose *More info*, then *Run anyway*. To be sure that it
is the right file, compare this with the line in `SHA256SUMS.txt` on the same page:

```powershell
Get-FileHash .\CleanFrame-Setup-0.3.0-beta.1-x64.exe
```

With [GitHub's command line tool](https://cli.github.com) you can also check that the file was built from this source code:

```powershell
gh attestation verify .\CleanFrame-Setup-0.3.0-beta.1-x64.exe -R Ralkero/CleanFrame
```

Do not switch off your virus scanner for CleanFrame. If it reports something, please open an issue.

### Trying a build without installing it

The folder `CleanFrame` of a build is a complete program. Start `CleanFrame.exe` in it; nothing is installed, and an installed
CleanFrame stays as it is. It uses the same data folder, so the AI engine, models, projects and finished results that you have are there at once. To
keep it apart, set `CLEANFRAME_HOME` to another folder before starting it. To remove it, delete the folder.

### What do I need?

| | |
|---|---|
| System | Windows 10 (1903) or 11, 64-bit. Tested on Windows 11 |
| Graphics card | AMD RX 9070 or 9070 XT for AI at full speed. Tested on the 9070 XT |
| Without such a card | AI runs on the processor. Only LaMa is fast enough to be practical there |
| Memory | 16 GB, better 32 GB. Tested with 32 GB |
| Driver | A current AMD driver. Tested with 26.11.2 |

| Part | Download | On disk |
|---|---|---|
| CleanFrame itself | 67 MB | 256 MB |
| AI engine for AMD graphics cards | 1.7 GB | 2.4 GB |
| or: AI engine for processors | 0.2 GB | 0.6 GB |
| LaMa, STTN, ProPainter | 206, 66, 199 MB | the same |

While installing everything for an AMD card, up to 3.4 GB are used for a moment. AMD's libraries also store what they
compiled for your card, up to about 0.75 GB, and Python about 50 MB.

### Portable version

**CleanFrame-Portable-…-x64.zip** needs no installation. Unpack it into a folder of its own and start `CleanFrame.exe`.

- Everything it stores, AI parts included, goes into the folder `Data` next to it. You can move the whole folder.
- If that folder cannot be written to, it uses the shared folder below instead, and says so under More → About (in the new
  window: CleanFrame → About).
- To share the AI parts with an installed CleanFrame, tick that in the setup, or write `{"data": ""}` into `portable.json`.
- The path must not be too long: up to about 80 letters, because the AI engine has files with very long names.

### For everybody on a computer, or without questions

```powershell
.\CleanFrame-Setup-0.3.0-beta.1-x64.exe /ALLUSERS
```

```powershell
.\CleanFrame-Setup-0.3.0-beta.1-x64.exe /VERYSILENT /SUPPRESSMSGBOXES /CURRENTUSER /DIR="C:\Apps\CleanFrame"
```

## Where things are

| | |
|---|---|
| The app | `%LOCALAPPDATA%\Programs\CleanFrame`, or the folder you chose |
| Everything else | `%USERPROFILE%\.cleanframe`, or `Data` in the portable version |

Inside: `runtime` (AI engine), `models`, `results` (finished previews), `gpu-kernels` (tuning for your card), `recovery`
(unsaved work), `queue` (jobs), `waveforms`, `logs`, `settings.ini`. The AI parts can go to another drive under **AI components**, the results under
**More → Storage**. The variable `CLEANFRAME_HOME` moves everything, `CLEANFRAME_CACHE` only temporary files.

## Updating

Close CleanFrame and run the new setup, or unpack the new portable version over the old one. Settings, projects, finished
previews, models, the queue and AI engines stay. An engine is downloaded again only if the new version needs a different one; the
old one is used until the new one is complete and has passed its test. **More → Check for updates** tells you about new
versions. It never installs anything by itself.

**From version 0.1 or 0.2, started with `CleanFrame.cmd`:** the new app uses the same data folder, so models, results,
settings and projects are there at once. Only the AI engine is downloaded, because the old one belongs to the old folder.
That folder, with its `.venv`, can be deleted when you no longer need it.

## Removing

Use *Installed apps* in Windows. It asks whether AI components and your data should go too. Both are unticked, so
by default they stay. The portable version is one folder: delete it. Your videos and project files are never deleted.

## Something does not work?

See [TROUBLESHOOTING.md](TROUBLESHOOTING.md).

## From source, on Windows or Linux

This needs [uv](https://docs.astral.sh/uv/), which fetches Python 3.12 and all packages into the project folder, and about
5 GB of disk space. On Windows, double-click `CleanFrame.cmd`, or:

```powershell
uv sync --extra rocm
```

```powershell
.venv\Scripts\python -m cleanframe
```

**CachyOS and other Linux: not tested yet.** The lock file includes AMD's Linux packages, but nobody has run it there.
Your user needs access to `/dev/kfd` and `/dev/dri` (normally the groups `render` and `video`). Data goes to
`~/.local/share/cleanframe`.

```bash
./cleanframe.sh
```

The `rocm` extra is for the RX 9070 family (`gfx1201`). For another AMD card, change `device-gfx1201` in `pyproject.toml`.
Without the extra (`uv sync`), only the Fast setting works.
