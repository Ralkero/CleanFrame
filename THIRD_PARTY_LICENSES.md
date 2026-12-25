# Third-party licences

CleanFrame's own source code is under the [MIT License](LICENSE). This page lists everything else, by how it reaches you.
It records what was found, and is not legal advice. Checked in December 2026.

## 1. Adapted into this repository

- `src/cleanframe/backends/lama_net.py` is adapted from [LaMa](https://github.com/advimman/lama), copyright 2021 Samsung
  Research, under the [Apache License 2.0](licenses/Apache-2.0.txt). Changes: inference only, configuration removed.
- `src/cleanframe/backends/sttn_net.py` is adapted from [STTN](https://github.com/researchmm/STTN), under the
  [MIT License](licenses/STTN-MIT.txt). Changes: inference only, dilated convolutions computed in an equivalent form.

## 2. Inside the Windows app

The texts are in the folder `licenses` of the app.

| Part | Licence | |
|---|---|---|
| Python 3.12 with OpenSSL, SQLite, libffi and others | PSF-2.0, Apache-2.0 and others | As built by [python-build-standalone](https://github.com/astral-sh/python-build-standalone) |
| Qt 6 and PySide6 Essentials, only the modules in use | **LGPL-3.0** | Separate DLLs that can be replaced. [Parts of Qt](licenses/Qt%20parts.md) |
| [Inter](https://github.com/rsms/inter), a font | OFL-1.1 | Unchanged, in the new window. [Text](src/cleanframe/quick/assets/INTER-LICENSE.txt) |
| [Lucide](https://lucide.dev), icons | ISC | As a font. [Text](src/cleanframe/quick/assets/LUCIDE-LICENSE.txt) |
| PyAV | BSD-3-Clause | |
| FFmpeg with x264, x265 and others, from PyAV's package | **GPL-3.0-or-later** as built | [List](licenses/FFmpeg.txt) |
| OpenCV (headless), with parts of its own | Apache-2.0 and others | FFmpeg's part of it is left out |
| NumPy with OpenBLAS | BSD-3-Clause | |
| psutil, truststore | BSD-3-Clause, MIT | |
| Microsoft Visual C++ runtime | Microsoft's terms for redistributable files | Signatures are checked in the build |
| PyInstaller's starter | GPL-2.0 with an exception that allows any app | |
| Inno Setup, in the installer | [Its own licence](https://jrsoftware.org/files/is/license.txt), allows any app | |

**What follows from this:** the video libraries are under the GPL, so the Windows app *as a whole* may be passed on under the
[GNU General Public License, version 3](licenses/GPL-3.0.txt). CleanFrame's own source code stays under MIT, which is
compatible. As the GPL and LGPL ask, each release offers the source code of those libraries next to the app, as
`CleanFrame-ThirdParty-Sources-<version>.zip`. [packaging/sources.json](packaging/sources.json) lists it.

## 3. Downloaded by the app when you choose it, from its publisher

CleanFrame does not contain or pass on any of this. It shows the licence before the download.

| Part | From | Licence |
|---|---|---|
| PyTorch, torchvision | AMD's or PyTorch's package index | BSD-3-Clause |
| AMD ROCm libraries | AMD's package index | Mostly MIT, some parts under other terms |
| SciPy, SymPy, NetworkX, Pillow, einops, Jinja2 and other small packages | PyPI | BSD, MIT, HPND |
| LaMa `big-lama` | GitHub | Apache-2.0 |
| STTN | Video Subtitle Remover (Apache-2.0) | MIT |
| ProPainter, with its RAFT and flow completion weights and source files | GitHub | NTU S-Lab License 1.0: **no commercial use** unless its authors agree |

RAFT's own code is BSD-3-Clause; the copy used here comes with ProPainter. The table covers the published licences of
code and weights. The datasets they were trained on have terms of their own, which these licences do not address.

## Open questions

These are not settled. Somebody with legal knowledge should look at them before CleanFrame is used in a business.

1. **ProPainter with GPL libraries.** The worker process loads ProPainter's files, which forbid commercial use, next to
   FFmpeg, which is under the GPL and forbids such extra limits. The user downloads ProPainter separately and CleanFrame
   never passes on the two together, which is why it is an optional download. Whether that is enough has not been
   confirmed by anyone.
2. **AMD's Windows packages** have no licence statement of their own that could be found for every file, and one part, the HIP
   runtime, has historically been closed source on Windows. CleanFrame therefore only links to AMD's server.
3. **Patents.** H.264, H.265 and other formats are covered by patents in some countries. No licence for them is included.
4. **Microsoft's C++ libraries** may be passed on with an app by those who have the right to use Visual Studio. The build
   takes them from a package on PyPI made by somebody else, `msvc-runtime`. They are genuine and signed, but it would be
   cleaner to take them from Microsoft's own installer.
