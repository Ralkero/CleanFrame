"""``cleanframe [video]`` opens the app. ``cleanframe models|doctor|clean`` work from a terminal."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__


def _models(args: argparse.Namespace) -> int:
    from .models import CATALOG, install, installed, remove, verify

    if args.action == "list":
        for m in CATALOG.values():
            state = "installed" if installed(m.id) else "not installed"
            print(f"{m.id:12} {state:14} {m.size / 1e6:6.0f} MB  {m.license}  {m.license_note}")
    elif args.action == "install":
        spec = CATALOG[args.model]
        if not spec.commercial_use and not args.accept_license:
            print(f"{spec.name}: {spec.license_note}\n{spec.license_url}\nRun again with --accept-license to agree.")
            return 1
        install(spec.id, lambda f: print(f"\r{spec.name}: {f:4.0%}", end="", flush=True))
        print()
    elif args.action == "verify":
        good = verify(args.model)
        print(f"{args.model}: {'OK' if good else 'damaged or missing'}")
        return 0 if good else 1
    elif args.action == "remove":
        remove(args.model)
    return 0


def _doctor(_: argparse.Namespace) -> int:
    from .hardware import describe, prepare_gpu_environment

    prepare_gpu_environment()
    for key, value in describe().items():
        print(f"{key:10} {value}")
    from .backends import BACKENDS, create

    for backend_id in BACKENDS:
        backend = create(backend_id)
        for device in backend.devices:
            print(f"{backend_id:12} {device:5} {backend.unavailable_reason(device) or 'ready'}")
    return 0


def _clean(args: argparse.Namespace) -> int:
    """Remove a rectangle without opening the window. Useful for scripts and tests."""
    from .hardware import prepare_gpu_environment

    prepare_gpu_environment()
    from .errors import CleanFrameError
    from .masks import MaskDocument, RefineSettings
    from .media import probe
    from .project import ExportSettings, ProcessSettings, Project
    from .worker import Worker

    try:
        info, index = probe(args.video)
        doc = MaskDocument(info.width, info.height, len(index))
        x, y, w, h = (int(v) for v in args.rect.split(","))
        doc.rectangle(x, y, x + w, y + h)
        doc.set_range(index.at_time(args.start), index.at_time(args.end) + 1 if args.end else len(index))
        project = Project(info.identity(), (info.width, info.height), doc, RefineSettings.for_height(info.height),
                          ProcessSettings(backend=args.engine, device=args.device),
                          ExportSettings(encoder=args.encoder, quality=args.quality))
        path = Path(args.output).with_suffix(".cleanframe")
        project.save(path)  # Open it in the app to change something: finished work is reused.
        worker = Worker(lambda m: None)

        def report(stage: str, fraction: float) -> None:
            print(f"\r{stage}: {fraction:4.0%}   ", end="", flush=True)

        result = worker.do_export({"project": str(path), "target": args.output}, report)
        print(f"\nSaved {result['path']} ({result['frames']} frames, {result['encoder']})")
        for note in result["notes"]:
            print("Note:", note)
    except CleanFrameError as exc:
        print(f"\n{exc.full_text()}", file=sys.stderr)
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] not in ("models", "doctor", "clean", "-h", "--help", "--version"):
        from .ui.app import run

        return run(argv)
    parser = argparse.ArgumentParser(prog="cleanframe", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(required=True)
    m = sub.add_parser("models", help="list, install, verify or remove models")
    m.add_argument("action", choices=["list", "install", "verify", "remove"])
    m.add_argument("model", nargs="?", choices=["lama", "sttn", "propainter"])
    m.add_argument("--accept-license", action="store_true")
    m.set_defaults(func=_models)
    d = sub.add_parser("doctor", help="show hardware and which engines can run")
    d.set_defaults(func=_doctor)
    c = sub.add_parser("clean", help="remove a rectangle from a video")
    c.add_argument("video")
    c.add_argument("output")
    c.add_argument("--rect", required=True, help="x,y,width,height in video pixels")
    c.add_argument("--start", type=float, default=0.0, help="seconds")
    c.add_argument("--end", type=float, default=0.0, help="seconds; 0 means to the end")
    c.add_argument("--engine", default="propainter", choices=["opencv", "lama", "sttn", "propainter"])
    c.add_argument("--device", default="auto", choices=["auto", "cuda", "cpu"])
    c.add_argument("--encoder", default="")
    c.add_argument("--quality", default="high")
    c.set_defaults(func=_clean)
    args = parser.parse_args(argv)
    if args.func is _models and args.action != "list" and not args.model:
        parser.error("name a model")
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
