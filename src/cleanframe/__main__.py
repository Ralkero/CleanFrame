"""``cleanframe [video]`` opens the app. ``cleanframe doctor|models|engines|clean`` work from a terminal."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__


def _report(work) -> None:
    from .errors import CleanFrameError

    def progress(what: str, done: int, total: int) -> None:
        print(f"\r{done / max(total, 1):4.0%}  {what:50.50}", end="", flush=True)

    try:
        work(progress)
        print()
    except CleanFrameError as exc:
        sys.exit(f"\n{exc.full_text()}")


def _engines(args: argparse.Namespace) -> int:
    from .components import runtimes

    if args.action == "list":
        for r in runtimes.catalog().values():
            state = "in use" if runtimes.active() == runtimes.location(r) else \
                "installed" if runtimes.installed(r.id) else "not installed"
            print(f"{r.id:14} {state:14} {r.download_size / 1e6:6.0f} MB download, {r.installed_size / 1e6:6.0f} MB on "
                  f"disk  {r.versions}")
        if not runtimes.managed():
            print("This copy runs from source and uses the PyTorch of its own Python environment instead.")
        return 0
    folder = runtimes.location(runtimes.catalog()[args.engine])
    if args.action == "install":
        _report(lambda progress: runtimes.choose(runtimes.install(args.engine, progress)))
    elif args.action == "verify":
        bad: list[str] = []
        _report(lambda progress: bad.extend(runtimes.check(folder, progress)))
        print("OK" if not bad else f"{len(bad)} files are missing or damaged, for example {bad[0]}")
        return 1 if bad else 0
    elif args.action == "repair":
        _report(lambda progress: runtimes.repair(folder, runtimes.check(folder, progress), progress))
    elif args.action == "remove":
        runtimes.remove(folder)
    return 0


def _selftest(args: argparse.Namespace) -> int:
    """Run every installed engine on a few frames."""
    import json

    from .hardware import prepare_gpu_environment
    from .selftest import run

    prepare_gpu_environment()
    result = run()
    print(json.dumps(result, indent=1))
    return 0 if all(e["ok"] for e in result["engines"].values() if e["installed"]) else 1


def _forget(args: argparse.Namespace) -> int:
    from . import forget

    if args.components:
        forget.components()
    if args.data:
        forget.data()
    return 0


def _worker(_: argparse.Namespace) -> int:
    from .worker import main as serve

    serve()
    return 0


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
        _report(lambda progress: install(spec.id, progress))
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
        # Open it in the app to change something: finished work is reused. Like the video, it never takes the name
        # of a file that is there unless --replace says so: the name is taken in one step that fails if it exists.
        path, n = Path(args.output).with_suffix(".cleanframe"), 1
        while not args.replace:
            try:
                open(path, "x").close()
                break
            except FileExistsError:
                n += 1
                path = Path(args.output).with_name(f"{Path(args.output).stem} ({n}).cleanframe")
        project.save(path)
        worker = Worker(lambda m: None)

        def report(stage: str, fraction: float) -> None:
            print(f"\r{stage}: {fraction:4.0%}   ", end="", flush=True)

        result = worker.do_export({"project": str(path), "target": args.output, "recover": args.recover,
                                   "replace": args.replace}, report)
        print(f"\nSaved {result['path']} ({result['frames']} frames, {result['encoder']})")
        for note in result["notes"]:
            print("Note:", note)
    except CleanFrameError as exc:
        print(f"\n{exc.full_text()}", file=sys.stderr)
        if exc.details.get("recoverable"):
            print("Nothing was saved. To do that, run it again with --recover.", file=sys.stderr)
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] not in COMMANDS:
        from .ui.app import run

        return run(argv)
    return command(argv)


COMMANDS = ("models", "engines", "doctor", "selftest", "clean", "forget", "worker", "-h", "--help", "--version")


def command(argv: list[str]) -> int:
    """Everything that needs no window. ``CleanFrameWorker.exe`` in the packaged app does only this."""
    from .components import runtimes

    if sys.stdout and not sys.stdout.isatty():  # Else names with other letters end it with an error.
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    if argv[:1] not in (["worker"], ["engines"]):
        runtimes.activate()  # The worker does it itself, after setting up its channel.
    parser = argparse.ArgumentParser(prog="cleanframe", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(required=True)
    m = sub.add_parser("models", help="list, install, verify or remove models")
    m.add_argument("action", choices=["list", "install", "verify", "remove"])
    m.add_argument("model", nargs="?", choices=["lama", "sttn", "propainter"])
    m.add_argument("--accept-license", action="store_true")
    m.set_defaults(func=_models)
    e = sub.add_parser("engines", help="list, install, verify, repair or remove AI engines (packaged app)")
    e.add_argument("action", choices=["list", "install", "verify", "repair", "remove"])
    e.add_argument("engine", nargs="?", choices=list(runtimes.catalog()))
    e.set_defaults(func=_engines)
    t = sub.add_parser("selftest", help="run every installed model on a few frames")
    t.set_defaults(func=_selftest)
    f = sub.add_parser("forget", help="delete AI engines and models, or all results and settings, for good")
    f.add_argument("--components", action="store_true", help="AI engines and models")
    f.add_argument("--data", action="store_true", help="finished results, settings, logs and recovery copies")
    f.set_defaults(func=_forget)
    w = sub.add_parser("worker", help="used by the app itself")
    w.set_defaults(func=_worker)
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
    c.add_argument("--replace", action="store_true",
                   help="write over OUTPUT and its project file if they exist. Without it they are left alone and "
                        "the new files get a number")
    c.add_argument("--recover", action="store_true",
                   help="for a damaged video: leave out frames that cannot be read, and say which, instead of failing")
    c.set_defaults(func=_clean)
    args = parser.parse_args(argv)
    if args.func is _models and args.action != "list" and not args.model:
        parser.error("name a model")
    if args.func is _engines and args.action != "list" and not args.engine:
        parser.error("name an engine")
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
