"""Writes ``src/cleanframe/components/runtimes.json``: every package of the optional AI engines, pinned by checksum.

Run it by hand when versions change, test the result on real hardware, then commit it:

    python tools/pin_runtime.py local/wheels

It downloads each package once (about 2 GB in total) from AMD or PyPI, because AMD's index publishes no checksums. For
packages from PyPI the checksum that PyPI publishes must agree.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import tarfile
import urllib.request
import zipfile
from pathlib import Path

AMD = "https://stable.repo.amd.com/rocm/"
OUT = Path(__file__).parents[1] / "src/cleanframe/components/runtimes.json"
PYTHON = "cp312"

ROCM, TORCH, VISION = "10.2.0", "2.15.0", "0.29.2"
SHARED = {  # Needed by PyTorch, torchvision and ProPainter whatever the device. NumPy comes with the app.
    "filelock": "4.0.8", "fsspec": "2026.9.0", "jinja2": "3.1.6", "markupsafe": "3.0.3", "mpmath": "1.3.0",
    "networkx": "3.7", "pillow": "12.3.0", "sympy": "1.14.0", "typing-extensions": "4.16.0",
    "setuptools": "81.0.0", "einops": "0.8.2", "scipy": "1.18.1",
}
# Compilers and headers, for building software with ROCm. CleanFrame only runs finished kernels, and compiles the few
# that are made at run time through amd_comgr.dll in ``bin``. Leaving these out saves 2 GB of disk space.
SKIP_ROCM = ["_rocm_sdk_core/lib/llvm/*", "_rocm_sdk_core/include/*", "_rocm_sdk_core/bin/hipify-clang.exe",
             "torch/include/*"]


def amd(kind: str, name: str, version: str, tag: str) -> str:
    return f"{AMD}{kind}/whl-next/{name}/{name.replace('-', '_')}-{version.replace('+', '%2B')}-{tag}-win_amd64.whl"


def rocm_urls(target: str, family: str) -> list[str]:
    torch, vision, native = f"{TORCH}+rocm{ROCM}", f"{VISION}+rocm{ROCM}", f"{PYTHON}-{PYTHON}"
    return [
        amd("core", "rocm-sdk-core", ROCM, "py3-none"),
        amd("core", "rocm-sdk-libraries", ROCM, "py3-none"),
        amd("core", f"rocm-sdk-device-{target}", ROCM, "py3-none"),
        amd("pytorch", "torch", torch, native),
        amd("pytorch", f"amd-torch-device-{family}", torch, native),
        amd("pytorch", f"amd-torch-device-{target}", torch, native),
        amd("pytorch", "torchvision", vision, "py3-none"),
        amd("pytorch", f"amd-torchvision-device-{target}", vision, "py3-none"),
        f"{AMD}core/whl-next/rocm-bootstrap/rocm_bootstrap-0.3.0-py3-none-any.whl",
        # Finds and loads the libraries above. Only published as a source archive, but it needs no building.
        f"{AMD}core/whl-next/rocm/rocm-{ROCM}.tar.gz",
    ]


def pypi(name: str, version: str) -> tuple[str, str]:
    data = json.load(urllib.request.urlopen(f"https://pypi.org/pypi/{name}/{version}/json"))
    fits = [f for f in data["urls"] if f["filename"].endswith(
        (f"{PYTHON}-{PYTHON}-win_amd64.whl", "py3-none-win_amd64.whl", "-none-any.whl"))]
    assert len(fits) == 1, (name, version, [f["filename"] for f in data["urls"]])
    return fits[0]["url"], fits[0]["digests"]["sha256"]


def skipped(name: str, patterns: list[str]) -> bool:
    return any(name.startswith(p[:-1]) if p.endswith("/*") else name == p for p in patterns)


def describe(url: str, cache: Path, expected: str, skip: list[str]) -> tuple[dict, int, int]:
    """The manifest entry, the installed size and the longest path inside."""
    name = url.rsplit("/", 1)[1].replace("%2B", "+")
    file = cache / name
    if not file.is_file():
        part = file.with_suffix(".part")
        print("downloading", name, flush=True)
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "CleanFrame"})) as r, \
                part.open("wb") as out:
            while block := r.read(1 << 22):
                out.write(block)
        part.replace(file)
    with file.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    assert not expected or digest == expected, f"{name}: PyPI says {expected}, got {digest}"
    if name.endswith(".tar.gz"):
        with tarfile.open(file) as t:
            used = [i for i in t if i.isreg() and "/src/" in i.name and ".egg-info/" not in i.name]
        size, longest = sum(i.size for i in used), max(len(i.name.split("/src/")[1]) for i in used)
        return {"file": name, "url": url, "size": file.stat().st_size, "sha256": digest}, size, longest
    with zipfile.ZipFile(file) as z:
        used = [i for i in z.infolist() if not skipped(i.filename, skip)]
        odd = {i.filename.split("/")[1] for i in used if re.match(r"[^/]+\.data/", i.filename)}
        if odd:
            print("  note:", name, "has .data folders", odd)
        size, longest = sum(i.file_size for i in used), max(len(i.filename) for i in used)
    return {"file": name, "url": url, "size": file.stat().st_size, "sha256": digest}, size, longest


def runtime(cache: Path, packages: list[tuple[str, str]], skip: list[str], **about) -> dict:
    out, installed, longest = [], 0, 0
    for url, expected in packages:
        entry, size, path = describe(url, cache, expected, skip)
        out.append(entry)
        installed, longest = installed + size, max(longest, path)
    # The folder name. It changes exactly when what gets installed changes, so app versions can share a runtime.
    identity = hashlib.sha256(json.dumps([[p["sha256"] for p in out], skip]).encode()).hexdigest()[:8]
    return {**about, "revision": identity, "python": PYTHON, "installed_size": installed, "longest_path": longest,
            "skip": skip, "packages": out}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("cache", type=Path)
    cache = parser.parse_args().cache
    cache.mkdir(parents=True, exist_ok=True)
    shared = [pypi(n, v) for n, v in SHARED.items()]
    rocm = [(u, "") for u in rocm_urls("gfx1201", "gfx12-0")]
    cpu = [pypi("torch", TORCH), pypi("torchvision", VISION)]
    runtimes = {
        "rocm-gfx1201": runtime(
            cache, rocm + shared, SKIP_ROCM, name="AMD graphics acceleration", device="cuda", targets=["gfx1201"],
            summary="Runs the AI models on Radeon RX 9070 graphics cards. Many times faster than the processor.",
            versions=f"PyTorch {TORCH}, ROCm {ROCM}",
            license="PyTorch: BSD-3-Clause. AMD ROCm libraries: mostly MIT, with parts under other terms",
            license_url="https://rocm.docs.amd.com/en/latest/about/license.html", publisher="AMD and PyTorch"),
        "cpu": runtime(
            cache, cpu + shared, ["torch/include/*"], name="AI on the processor", device="cpu", targets=[],
            summary="Runs the AI models without a supported graphics card. Works on any computer, but slowly.",
            versions=f"PyTorch {TORCH}", license="BSD-3-Clause",
            license_url="https://github.com/pytorch/pytorch/blob/main/LICENSE", publisher="PyTorch"),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"format": 1, "runtimes": runtimes}, indent=1) + "\n", "utf-8", newline="\n")
    for key, r in runtimes.items():
        print(f"{key}: download {sum(p['size'] for p in r['packages']) / 1e6:,.0f} MB, "
              f"installed {r['installed_size'] / 1e6:,.0f} MB, longest path {r['longest_path']}, {r['revision']}")


if __name__ == "__main__":
    main()
