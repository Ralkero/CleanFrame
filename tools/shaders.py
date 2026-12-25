"""Compiles the new window's shaders. Only needed after changing them; the results are in the repository.

    python tools/shaders.py [path to qsb]

Qt's compiler ``qsb`` is in the wheel PySide6_Addons, which CleanFrame does not need otherwise. Unpack ``qsb.exe`` from
the version that matches PySide6_Essentials to ``build/p14/tools/qt/PySide6``, or say where it is.
"""

import os
import subprocess
import sys
from pathlib import Path

import PySide6

ROOT = Path(__file__).resolve().parents[1]
qsb = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "build/p14/tools/qt/PySide6/qsb.exe"
env = {**os.environ, "PATH": os.pathsep.join([str(Path(PySide6.__file__).parent), os.environ["PATH"]])}
for source in sorted((ROOT / "src/cleanframe/quick/shaders").glob("video.*")):
    if source.suffix in (".vert", ".frag"):
        subprocess.run([qsb, "--glsl", "300es,430", "--hlsl", "50", "--msl", "12", "-o", f"{source}.qsb", source],
                       env=env, check=True)
        print(source.name, Path(f"{source}.qsb").stat().st_size)
