"""Every downloadable model, pinned to an exact file or commit and its SHA-256."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass


@dataclass(frozen=True)
class RemoteFile:
    url: str
    name: str
    size: int
    sha256: str


@dataclass(frozen=True)
class SourceArchive:
    """Third-party model code that CleanFrame may use but not redistribute.

    Only ``members`` are extracted, and only if their combined hash matches the files that were reviewed.
    """

    url: str
    prefix: str
    members: tuple[str, ...]
    sha256: str
    folder: str = "source"


@dataclass(frozen=True)
class ModelSpec:
    id: str
    name: str
    summary: str
    license: str
    license_url: str
    commercial_use: bool
    homepage: str
    files: tuple[RemoteFile, ...]
    source: SourceArchive | None = None
    license_note: str = ""

    @property
    def identity(self) -> str:
        """Changes when the weights or the code that runs them do."""
        parts = [f.sha256 for f in self.files] + ([self.source.sha256] if self.source else [])
        return hashlib.sha256(" ".join(parts).encode()).hexdigest()[:16]

    @property
    def size(self) -> int:
        return sum(f.size for f in self.files)


_PP = "https://github.com/sczhou/ProPainter/releases/download/v0.1.0/"
_PP_COMMIT = "326782529a63d997cab80ab21439b92ed422b3d3"
_VSR_COMMIT = "66241f64c1be5ea6673bb33d10862324258e97ad"

CATALOG: dict[str, ModelSpec] = {
    m.id: m
    for m in (
        ModelSpec(
            id="lama",
            name="LaMa",
            summary="Fills single pictures very well. It does not look at neighbouring frames.",
            license="Apache-2.0",
            license_url="https://github.com/advimman/lama/blob/main/LICENSE",
            commercial_use=True,
            homepage="https://github.com/advimman/lama",
            files=(RemoteFile(
                "https://github.com/Sanster/models/releases/download/add_big_lama/big-lama.pt", "big-lama.pt",
                205669692, "344c77bbcb158f17dd143070d1e789f38a66c04202311ae3a258ef66667a9ea9"),),
        ),
        ModelSpec(
            id="sttn",
            name="STTN",
            summary="Looks across neighbouring frames for steady results. Works at low resolution, so it is soft.",
            license="MIT",
            license_url="https://github.com/researchmm/STTN/blob/master/LICENSE",
            commercial_use=True,
            homepage="https://github.com/researchmm/STTN",
            files=(RemoteFile(
                "https://raw.githubusercontent.com/YaoFANGUK/video-subtitle-remover/"
                f"{_VSR_COMMIT}/backend/models/sttn-det/sttn.pth", "sttn.pth",
                66252587, "25b0c2c30042d82efd1893bd42ec726764262d94115393a1718f8d65d2a7817b"),),
        ),
        ModelSpec(
            id="propainter",
            name="ProPainter",
            summary="Follows motion and restores background seen in other frames. Best quality, most memory.",
            license="NTU S-Lab License 1.0",
            license_url="https://github.com/sczhou/ProPainter/blob/main/LICENSE",
            commercial_use=False,
            license_note="Free for non-commercial use only. Commercial use needs permission from its authors.",
            homepage="https://github.com/sczhou/ProPainter",
            files=(
                RemoteFile(_PP + "ProPainter.pth", "ProPainter.pth", 157780510,
                           "12c070c4b48f374c91d8a2a17851140b85c159621080989f9e191bbc18bd6591"),
                RemoteFile(_PP + "raft-things.pth", "raft-things.pth", 21108000,
                           "fcfa4125d6418f4de95d84aec20a3c5f4e205101715a79f193243c186ac9a7e1"),
                RemoteFile(_PP + "recurrent_flow_completion.pth", "recurrent_flow_completion.pth", 20348681,
                           "22939a1a7900da878dbe1ccd011d646b1bfb30b8290039d8ff0e0c2fefbfd283"),
            ),
            source=SourceArchive(
                url=f"https://codeload.github.com/sczhou/ProPainter/zip/{_PP_COMMIT}",
                prefix=f"ProPainter-{_PP_COMMIT}/",
                members=(
                    "LICENSE",
                    "RAFT/__init__.py", "RAFT/corr.py", "RAFT/extractor.py", "RAFT/raft.py", "RAFT/update.py",
                    "RAFT/utils/__init__.py", "RAFT/utils/flow_viz.py", "RAFT/utils/frame_utils.py",
                    "RAFT/utils/utils.py",
                    "model/__init__.py", "model/misc.py", "model/propainter.py",
                    "model/recurrent_flow_completion.py",
                    "model/modules/base_module.py", "model/modules/deformconv.py",
                    "model/modules/flow_comp_raft.py", "model/modules/flow_loss_utils.py",
                    "model/modules/sparse_transformer.py", "model/modules/spectral_norm.py",
                ),
                sha256="073880264547c239feed0ff69d1e4cac8a0dceebfbed6c5a791bfbe09b3262e5",
            ),
        ),
    )
}
