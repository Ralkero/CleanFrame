"""Opening videos and projects, and keeping project files apart. No Qt."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from pathlib import Path

from .. import paths
from ..backends.registry import BACKENDS
from ..components import runtimes
from ..errors import CleanFrameError
from ..masks import AreaSettings, MaskDocument, RefineSettings
from ..media import FrameIndex, MediaInfo, probe
from ..models import installed
from ..pipeline.store import Library, read_json, write_json
from ..project import Project
from .session import saved_as_of

VIDEOS = ("mp4", "mkv", "mov", "avi", "webm", "m4v", "ts", "m2ts", "mpg", "mpeg", "wmv", "flv")
VIDEO_FILTER = f"Videos and projects (*.cleanframe {' '.join(f'*.{s}' for s in VIDEOS)});;All files (*)"
QUEUE_FOLDER = "CleanFrame queue"  # What the folder is called that the user chose for the queue.
PROJECT_FILTER = "CleanFrame project (*.cleanframe)"
PICTURE_FILTER = "Pictures (*.png *.jpg *.bmp *.webp)"


class VideoMissing(Exception):
    """The project's video is not where it was. The argument is where that was."""


@dataclass
class Opened:
    path: Path  # What the user opened.
    info: MediaInfo
    index: FrameIndex
    project: Project | None

    @property
    def recovered(self) -> bool:
        return self.path.parent == paths.sessions_dir()

    @property
    def queued(self) -> bool:
        """It is the copy that belongs to a job, so it must not be saved over. The queue may be kept in a folder
        the user chose; those are called "CleanFrame queue"."""
        return self.path.parent == paths.queue_place() or (
            self.path.parent.name == QUEUE_FOLDER and self.path.suffix == ".cleanframe")

    @property
    def saved_as(self) -> Path | None:
        """The project file that "Save" writes to."""
        if self.queued:
            return None
        return saved_as_of(self.path) if self.recovered else self.path if self.project else None


def open_file(path: str, video: str = "") -> Opened:
    """Read a video or project. ``video`` says where a project's video is now. Takes a moment: call it on a thread."""
    project, media = None, path
    if path.lower().endswith(".cleanframe"):
        project = Project.load(Path(path))
        old = Path(project.source["path"])
        # Where the video was, or next to the project if both were moved.
        media = video or next((str(p) for p in (old, Path(path).with_name(old.name)) if p.is_file()), "")
        if not media:
            raise VideoMissing(project.source["path"])
    info, index = probe(media)
    if project:
        check_same(project, info, index)
    return Opened(Path(path), info, index, project)


def check_same(project: Project, info: MediaInfo, index: FrameIndex) -> None:
    before = project.source.get("fingerprint")
    # Projects of version 0.1 only knew the size, so the number of frames and the picture size have to do.
    same = before == info.fingerprint if before else project.source["size"] == info.size_bytes
    if not same or project.document.n_frames != len(index) or project.size != (info.width, info.height):
        raise CleanFrameError("This is not the video that the project was made with.",
                              f"Its content is different:\n{info.path}\n\nRestore the original file. The project "
                              "and its finished results have not been changed.")


def new_document(info: MediaInfo, index: FrameIndex, backend: str) -> MaskDocument:
    refine = RefineSettings.for_height(info.height)
    document = MaskDocument(info.width, info.height, len(index))
    document.defaults = AreaSettings(backend, refine.expand, refine.feather)
    return document


def usable(backend: str) -> bool:
    """Whether everything an engine needs is installed."""
    model = BACKENDS[backend].model_id
    return not model or (installed(model) and runtimes.ready())


def default_backend(last: str) -> str:
    """The last choice if it can run, else the best installed engine, else the one that needs nothing."""
    return next((b for b in (last, "propainter", "sttn", "lama") if b in BACKENDS and usable(b)), "opencv")


def notes(info: MediaInfo) -> list[str]:
    """What to tell about a video that was just opened."""
    out = list(info.warnings)
    if info.subtitles:
        out.append(f"This video has {len(info.subtitles)} separate subtitle track(s). If those are the text you "
                   "want gone, no painting is needed: choose Export and untick “Keep separate subtitle tracks”.")
    return out


# -- which file a project belongs to
def _place(project_id: str) -> Path:
    return Library().projects / f"{project_id}.place"


def remember_place(project_id: str, path: Path) -> None:
    try:
        write_json(_place(project_id), {"path": str(path)})
    except (CleanFrameError, OSError):
        pass  # Only bookkeeping. A missing results folder is reported when results are looked up.


def new_identity(project_id: str) -> str:
    """For a second project made from an open one. It knows the same finished results from then on."""
    new = uuid.uuid4().hex
    try:
        Library().copy_record(project_id, new)
    except (CleanFrameError, OSError):
        pass
    return new


def tell_copies_apart(project_id: str, path: Path) -> str:
    """A project file that was copied outside the app gets its own identity, so that clearing results in one copy
    cannot take them from the other. Returns the identity to use."""
    try:
        place = (read_json(_place(project_id)) or {}).get("path")
        if place and Path(place) != path and Path(place).is_file() and Project.load(Path(place)).id == project_id:
            project_id = new_identity(project_id)
    except (CleanFrameError, OSError):
        pass
    remember_place(project_id, path)
    return project_id
