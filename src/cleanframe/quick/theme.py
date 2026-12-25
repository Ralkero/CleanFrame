"""Colours, sizes and icons, from ``assets/tokens.json`` and ``assets/icons.json``."""

from __future__ import annotations

import json
from pathlib import Path

ASSETS = Path(__file__).with_name("assets")
TOKENS = json.loads((ASSETS / "tokens.json").read_text("utf-8"))
ICONS = {name: chr(int(code, 16)) for name, code in json.loads((ASSETS / "icons.json").read_text("utf-8")).items()}
C: dict[str, str] = TOKENS["color"]
