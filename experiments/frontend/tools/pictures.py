"""Copies the pictures for docs/ui from the test folders, small enough for the repository."""

from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parents[3]
OUT, TO = ROOT / "build" / "p14" / "out", ROOT / "docs" / "ui" / "images"
WANTED = {
    "existing-1440x900": "audit/05 two areas", "existing-expansion-hidden": "audit/04 zoomed, expansion 8 and feather 6 do not show",
    "existing-1280x720": "audit/size 1280x720", "existing-working": "audit/07 working",
    **{f"rust-{n}": f"pictures/{n}" for n in ("main", "tracks", "precision", "blend", "split", "side", "processing", "720p", "1440p")},
    **{f"quick-{n}": f"quick-pictures/{n}" for n in ("main", "precision", "split", "processing")},
    "rust-timeline-frames": "look/timeline", "slint-trial": "slint/1080p24",
}
TO.mkdir(parents=True, exist_ok=True)
total = 0
for name, source in WANTED.items():
    image = cv2.imread(str(OUT / f"{source}.png"))
    cv2.imwrite(str(TO / f"{name}.png"), image, [cv2.IMWRITE_PNG_COMPRESSION, 9])
    total += (TO / f"{name}.png").stat().st_size
print(len(WANTED), "pictures,", round(total / 1e6, 1), "MB")
