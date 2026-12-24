# Third-party licences

## Code adapted into this repository

- `src/cleanframe/backends/lama_net.py` is adapted from [LaMa](https://github.com/advimman/lama), copyright 2021 Samsung
  Research, under the [Apache License 2.0](licenses/Apache-2.0.txt). Changes: inference only, configuration removed.
- `src/cleanframe/backends/sttn_net.py` is adapted from [STTN](https://github.com/researchmm/STTN), under the
  [MIT License](licenses/STTN-MIT.txt). Changes: inference only, dilated convolutions computed in an equivalent form.

## Models downloaded by the user, not included

| Model | Licence | Commercial use |
|---|---|---|
| LaMa `big-lama` | Apache-2.0 | Yes |
| STTN | MIT, distributed by Video Subtitle Remover (Apache-2.0) | Yes |
| ProPainter, with its RAFT and flow completion weights and source files | NTU S-Lab License 1.0 | **No**, unless its authors agree |

RAFT's own code is BSD-3-Clause; the copy used here comes with ProPainter. The table covers the published licences of
code and weights. The datasets they were trained on have terms of their own, which these licences do not address.

## Python packages, installed from their publishers

| Package | Licence |
|---|---|
| PySide6 Essentials (Qt) | LGPL-3.0 |
| PyAV | BSD-3-Clause. Its packages contain FFmpeg with x264 and x265, which are **GPL** |
| PyTorch, torchvision | BSD-3-Clause; AMD's builds include ROCm libraries, mostly MIT |
| OpenCV | Apache-2.0 |
| NumPy, SciPy, psutil | BSD-3-Clause |
| einops | MIT |

CleanFrame is distributed as source and installs these itself. Bundling them into one installer would bring in the
obligations of the LGPL and GPL, so check those first.
