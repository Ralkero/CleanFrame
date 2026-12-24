# Installation

Everything goes into two places: the project folder (`.venv`) and a data folder for models, caches and logs. Nothing is
installed system-wide, and no system driver or Python is changed.

| | Data folder |
|---|---|
| Windows | `%USERPROFILE%\.cleanframe` |
| Linux | `~/.local/share/cleanframe` |

Temporary results are kept so jobs can resume. They are removed after 14 days, or sooner if they exceed 20 GB.
Set `CLEANFRAME_HOME` to move it, or `CLEANFRAME_CACHE` to move only the temporary results.

## Requirements

- [uv](https://docs.astral.sh/uv/). It also fetches Python 3.12.
- About 5 GB of disk space for PyTorch and the AMD libraries (more while installing), plus 0.5 GB for the models.
- For GPU use: an RDNA4 card (RX 9070 / 9070 XT, `gfx1201`) with a current AMD driver.
- FFmpeg is **not** needed separately.

## Windows 11 (tested)

Double-click `CleanFrame.cmd`. The first start downloads several GB. The same by hand:

```powershell
uv sync --extra rocm
```

```powershell
.venv\Scripts\python -m cleanframe
```

## CachyOS and other Linux (not tested yet)

The same AMD package index has Linux builds and the lock file includes them, but nobody has run CleanFrame on Linux.

```bash
./cleanframe.sh
```

Your user needs access to `/dev/kfd` and `/dev/dri` (normally the `render` and `video` groups). The AMD wheels bring
their own ROCm libraries, so no system ROCm packages should be needed.

## Models

Open **Models** in the app, or from a terminal:

```powershell
.venv\Scripts\python -m cleanframe models
```

Each file is pinned to an exact version and checked against a SHA-256. After that CleanFrame works offline.

## Other hardware

The `rocm` extra targets `gfx1201`. For another AMD card, change `device-gfx1201` in `pyproject.toml` to its
architecture. The engines use ordinary PyTorch, so an NVIDIA build should work, but neither has been tested.
Without the extra (`uv sync`), only the Fast setting works. With it but no usable GPU, AI runs on the processor.

## Check it

```powershell
.venv\Scripts\python -m cleanframe doctor
```

## Uninstall

Delete the project folder and the data folder. AMD's libraries also keep small caches in `~/.miopen` and
`%LOCALAPPDATA%\comgr`, which other ROCm programs may share.
