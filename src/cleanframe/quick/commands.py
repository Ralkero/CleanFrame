"""Every action once: its name, keys, what it does, and why it may not be possible. Buttons, menus, tooltips, shortcuts
and the search all read this list, so they cannot disagree."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import Property, QObject, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QKeySequence

from ..desk.queue import OVER
from .tools import TOOLS

NO_VIDEO = "Open a video first"


@dataclass
class Command:
    id: str
    title: str
    group: str
    run: Callable[[], object]
    keys: tuple[str, ...] = ()
    icon: str = ""
    why: Callable[[], str] | None = None  # Why it is not possible now, or an empty text.
    on: Callable[[], bool] | None = None  # For something that is switched on and off.
    video: bool = True  # Needs an open video.
    repeat: bool = False  # Holding the key does it again and again.
    words: str = ""  # Other words people may search for.
    search: bool = True


# Keys with Shift arrive as the sign they make. Shortcuts are written with the key itself.
PLAIN = dict(zip('{}<>+_?:"|!@#$%^&*()~', "[],.=-/;'\\1234567890`", strict=True))
TAKEN = {"Q": "Q shows the original while it is held", "X": "X shows the magnifier while it is held",
         "Tab": "Tab goes from one control to the next", "Return": "Return confirms what is typed",
         "Enter": "Enter confirms what is typed", "Alt+F4": "Alt+F4 closes the window"}


class Commands(QObject):
    ticked = Signal()  # Something may be possible now that was not, or the other way round.
    keysChanged = Signal()  # noqa: N815

    def __init__(self, studio) -> None:
        super().__init__()
        self.s = studio
        self.all: dict[str, Command] = {}
        self._tick = 0
        self._soon = QTimer(self, singleShot=True, interval=15, timeout=self._ticked)  # Many changes come together.
        self._fill()
        self.usual = {c.id: c.keys for c in self.all.values()}
        self._take_keys()
        s = studio
        for signal in (s.told, s.opened, s.edit.changed, s.edit.maskChanged, s.work.changed, s.work.queueChanged,
                       s.play.stateChanged, s.line.markersChanged, s.cuts.made, s.prefs.changed, s.view.looked,
                       s.tools.changed):
            signal.connect(self.refresh)

    def refresh(self, *_args) -> None:
        if not self._soon.isActive():
            self._soon.start()

    def _ticked(self) -> None:
        self._tick += 1
        self.ticked.emit()

    def add(self, key: str, title: str, group: str, run, *keys: str, **more) -> None:
        self.all[key] = Command(key, title, group, run, keys, **more)

    def _fill(self) -> None:
        s = self.s
        add, d, edit, play, line, view, work, tools, prefs = (
            self.add, s.dialogs, s.edit, s.play, s.line, s.view, s.work, s.tools, s.prefs)

        def switch(key: str, title: str, group: str, name: str, *keys: str, **more) -> None:
            add(key, title, group, lambda: prefs.set(name, not prefs.get(name)), *keys, video=False,
                on=lambda: prefs.get(name), **more)

        def busy() -> str:
            return "Wait until nothing is running, or stop it first" if work.queue.running() else ""

        def locked() -> str:
            doc = edit.document
            return "This area is locked. Unlock it first" if doc and doc.layer.locked else ""

        def no_marker() -> str:
            return "" if edit.document and edit.document.markers else "There are no markers yet"

        def no_preview() -> str:
            return "" if work.previews else "There is no preview yet"

        g = "File"
        add("open", "Open video or project…", g, d.choose, "Ctrl+O", icon="folder-open", video=False)
        add("save", "Save project", g, s.save, "Ctrl+S", icon="save")
        add("save as", "Save project as…", g, lambda: s.save(True), "Ctrl+Shift+S", icon="save")
        add("export", "Export video…", g, d.export, "Ctrl+E", icon="upload", words="render save encode")
        add("export.reveal", "Show the exported video in its folder", g, lambda: s.reveal(work.last_export),
            icon="folder-open", why=lambda: "" if work.last_export else "Nothing has been exported yet")
        add("recover", "Recover unsaved work…", g, d.recover, icon="history", video=False)
        add("reveal source", "Show the original video in its folder", g, lambda: s.reveal(s.info.path),
            icon="folder-open", words="explorer")
        add("frame.save", "Save this frame as a picture…", g, s.save_frame, "Ctrl+Alt+S", icon="image-down",
            words="screenshot png still")
        add("frame.copy", "Copy this frame to the clipboard", g, s.copy_frame, "Ctrl+Shift+C", icon="copy",
            words="screenshot still")
        add("mask.save", "Save paint as a picture…", g, d.save_mask, icon="image-down",
            why=lambda: "This area has no paint" if edit.document and edit.document.layer.is_empty() else "")
        add("mask.load", "Use a picture as paint…", g, d.load_mask, icon="image", why=locked)
        add("areas.load", "Use areas from another project…", g, d.load_areas, icon="layers",
            words="import mask paint preset template watermark logo reuse")
        add("batch", "Use these areas for more videos…", g, s.batch_.show, icon="list-video",
            words="batch several many files folder same logo watermark queue")
        add("project.info", "About this video and project…", g, s.infoWanted.emit, "Alt+Return", icon="info",
            words="information properties codec size details")
        add("close file", "Close this video", g, s.close_file, "Ctrl+W", icon="x")
        add("recent.clear", "Clear the list of recent files", g, lambda: s.recent.clear(False), icon="trash-2",
            video=False, words="history privacy")

        g = "Edit"
        add("undo", "Undo", g, lambda: edit.undo(), "Ctrl+Z", icon="undo-2", repeat=True,
            why=lambda: "" if edit.document and edit.document.can_undo() else "There is nothing to undo")
        add("redo", "Redo", g, lambda: edit.undo(True), "Ctrl+Shift+Z", "Ctrl+Y", icon="redo-2", repeat=True,
            why=lambda: "" if edit.document and edit.document.can_redo() else "There is nothing to redo")

        g = "Tools"
        for name, title, key, icon, about in TOOLS:
            add(f"tool.{name}", title, g, lambda n=name: tools.setProperty("tool", n), key, icon=icon, words=about,
                on=lambda n=name: tools.tool == n)
        add("brush.smaller", "Smaller brush", g, lambda: tools.grow(-1), "[", icon="minus", repeat=True)
        add("brush.larger", "Larger brush", g, lambda: tools.grow(1), "]", icon="plus", repeat=True)
        add("target", "Shapes protect instead of remove", g, lambda: tools.setProperty(
            "target", "remove" if tools.target == "protect" else "protect"), icon="shield",
            on=lambda: tools.target == "protect")

        g = "Area"
        add("area.add", "New area", g, lambda: edit.act("add"), "Ctrl+N", icon="plus")
        add("area.duplicate", "Duplicate area", g, lambda: edit.act("duplicate"), "Ctrl+D", icon="copy-plus")
        add("area.delete", "Delete area", g, lambda: edit.act("delete"), "Shift+Delete", icon="trash-2", why=locked)
        add("area.rename", "Rename area", g, lambda: s.renameWanted.emit(edit.document.current), "F2", icon="pencil")
        add("area.clear", "Clear this area's paint", g, lambda: edit.act("clear"), "Delete", icon="eraser",
            why=lambda: locked() or ("This area has no paint" if edit.document.layer.is_empty() else ""))
        add("area.unprotect", "Clear this area's protection", g, lambda: edit.act("clear shield"), icon="shield-off",
            why=lambda: locked() or ("Nothing is protected in this area"
                                     if edit.document.layer.protected() is None else ""))
        add("area.split", "Split area at the playhead", g, lambda: edit.act("split"), "Ctrl+B", icon="scissors",
            why=lambda: locked() or ("" if edit.document.layer.start < play.position < edit.document.layer.stop else
                                     "Move the playhead inside this area's time first"))
        add("area.start", "Area starts here", g, lambda: edit.act("start"), "I", icon="arrow-right-from-line",
            why=locked, words="in point")
        add("area.stop", "Area ends here", g, lambda: edit.act("stop"), "O", icon="arrow-right-to-line", why=locked,
            words="out point")
        add("area.whole", "Area covers the whole video", g, lambda: edit.act("whole"),
            icon="move-horizontal", why=locked)
        add("area.goto", "Go to where the area starts", g, lambda: play.seek(edit.document.layer.start),
            "Shift+I", icon="skip-back")
        add("lock", "Lock area", g, lambda: edit.flip(edit.document.current, "locked"), "L", icon="lock",
            on=lambda: edit.document.layer.locked, words="unlock")
        add("area.on", "Area is used", g, lambda: edit.flip(edit.document.current, "on"), "Shift+V", icon="power",
            on=lambda: edit.document.layer.enabled, words="enable disable switch off")
        add("area.show", "Show this area's paint", g, lambda: edit.flip(edit.document.current, "seen"), "V",
            icon="eye", on=lambda: edit.document.layer.visible, words="hide")
        add("area.next", "Next area", g, lambda: edit.select((edit.document.current + 1) % edit.number),
            "Alt+Down", icon="chevron-down")
        add("area.previous", "Previous area", g, lambda: edit.select((edit.document.current - 1) % edit.number),
            "Alt+Up", icon="chevron-up")
        add("area.focus", "Zoom to this area's paint", g, s.focus_area, "Shift+F", icon="focus",
            why=lambda: "This area has no paint" if edit.document.layer.is_empty() else "")
        add("settings.copy", "Copy area settings", g, edit.copySettings, "Ctrl+Alt+C", icon="copy")
        add("settings.paste", "Paste area settings", g, edit.pasteSettings, "Ctrl+Alt+V", icon="clipboard-paste",
            why=lambda: locked() or ("" if edit.can_paste() else "Copy the settings of an area first"))
        add("settings.share", "Use its settings for all areas", g, edit.share, icon="layers")
        add("settings.own", "Area has settings of its own", g,
            lambda: edit.setOwn(edit.document.layer.settings is None), icon="sliders-horizontal", why=locked,
            on=lambda: edit.document.layer.settings is not None)
        add("mask.precision", "Mask preset: Precision", g, lambda: edit.preset("precision"), icon="crosshair",
            why=locked, on=lambda: edit.preset_name() == "precision", words="1 pixel hair line art")
        add("mask.standard", "Mask preset: Standard", g, lambda: edit.preset("standard"), icon="circle-dashed",
            why=locked, on=lambda: edit.preset_name() == "standard")

        add("device.auto", "Let CleanFrame choose the device", g, lambda: s.limit("device", "auto"), icon="cpu",
            on=lambda: s.limits["device"] == "auto", words="graphics card processor")

        g = "Preview"
        why = work.why_not
        add("preview", "Preview a clip", g, lambda: work.start("clip"), "P", icon="sparkles", why=why,
            words="render test")
        add("preview.area", "Preview selected area only", g, lambda: work.start("clip", True), "Shift+P",
            icon="sparkles", why=why)
        add("preview.frame", "Check this frame", g, lambda: work.start("frame"), "Ctrl+Shift+P", icon="image",
            why=why, words="single quick")
        add("preview.loop", "Preview the loop range", g, lambda: work.start("loop"), icon="repeat",
            why=lambda: why() or ("" if s.loop else "There is no loop range yet"))
        add("preview.all", "Update all previews", g, lambda: work.start("previews"), "Ctrl+P", icon="refresh-cw",
            why=lambda: why() or no_preview())
        add("preview.again", "Make selected area again here", g, lambda: work.start("clip", True, True),
            icon="rotate-cw", why=why, words="render force")
        add("preview.again all", "Make everything again here", g, lambda: work.start("clip", False, True),
            icon="rotate-cw", why=why, words="render force")
        add("preview.whole area", "Clean the selected area in all of its time", g, lambda: work.start("area", True),
            icon="sparkles", why=why)
        add("clean", "Clean the whole video", g, lambda: work.start("rest"), icon="film", why=why,
            words="render remaining rest everything")
        add("preview.watch", "Watch the last preview", g, work.watch, icon="play", why=no_preview)
        add("render.stood", "Reconstruct again where frames could not be read", g, work.again_stood,
            icon="refresh-cw", why=lambda: busy() or ("" if work.found.stood_in else "No result was made that way"),
            words="stand-in damaged unreadable retry")
        add("clear.area here", "Clear selected area's results here…", g, lambda: work.clear("area here"),
            icon="trash-2", why=lambda: busy() or locked())
        add("clear.area", "Clear all results of the selected area…", g, lambda: work.clear("area"), icon="trash-2",
            why=lambda: busy() or locked())
        add("clear.here", "Clear this preview…", g, lambda: work.clear("here"), icon="trash-2", why=busy)
        add("clear.project", "Clear all previews…", g, lambda: work.clear("project"), icon="trash-2", why=busy)
        switch("autoplay", "Play previews when they are ready", g, "autoplay", icon="play")

        g = "Queue"
        run = work.queue.running
        idle = "Nothing is running"
        add("queue", "Show the queue", g, s.queueWanted.emit, "Ctrl+J", icon="list-checks", video=False,
            words="jobs progress")
        add("queue.pause", "Pause", g, lambda: work.act("resume" if run() and run().state == "paused" else "pause"),
            icon="pause", video=False, why=lambda: "" if run() else idle, words="resume continue",
            on=lambda: bool(run() and run().state == "paused"))
        add("queue.cancel", "Stop what is running", g, work.queue.cancel, icon="square", video=False,
            why=lambda: "" if run() else idle, words="cancel abort")
        unkept = lambda: "" if work.queue.persistence()["state"] not in ("saved", "none") else "The queue is saved"  # noqa: E731
        add("queue.report", "Report of the last job: what it did and what was checked…", g, work.report_last,
            icon="file-text", video=False, words="diagnostics details checks log",
            why=lambda: "" if any(t.state in OVER for t in work.queue.tasks) else "No job has ended yet")
        add("queue.save", "Try to save the queue again", g, work.save_queue, icon="save", video=False, why=unkept,
            words="persist disk retry")
        add("queue.elsewhere", "Keep the queue in another folder…", g, work.keep_queue_elsewhere, icon="folder",
            video=False, words="persist disk storage location")
        add("queue.usual", "Keep the queue in the usual place again", g, lambda: work.keep_queue_elsewhere(True),
            icon="folder", video=False, why=lambda: "It is there already" if work.persist["usual"] else "")
        add("queue.unkept", "Go on without saving the queue", g, work.queue.accept_unsaved, icon="triangle-alert",
            video=False, why=lambda: unkept() or ("" if work.persist["at_risk"] else "Nothing would be lost"))
        add("queue.cancel all", "Stop everything and empty the queue", g, work.queue.cancel_all, icon="square",
            video=False, why=lambda: "" if run() or work.queue.waiting() else idle)
        add("queue.release", "Start the queue again", g, lambda: work.act("release"), icon="play", video=False,
            why=lambda: "" if work.queue.held else "The queue is not held up")
        add("queue.continue", "Go on with the queue from the last time", g, lambda: work.act("resume all"), icon="play",
            video=False, words="resume restore interrupted",
            why=lambda: "" if work.queue.restored() else "Nothing is left from the last time")
        add("queue.clear", "Clear finished jobs from the list", g, work.queue.clear_history, icon="trash-2",
            video=False)

        g = "Playback"
        add("play", "Play or pause", g, play.toggle, "Space", icon="play", on=lambda: play.playing)
        add("frame.back", "One frame back", g, lambda: play.step(-1), "Left", ",", icon="step-back", repeat=True)
        add("frame.forward", "One frame forward", g, lambda: play.step(1), "Right", ".", icon="step-forward",
            repeat=True)
        for seconds, key in ((1, "Shift"), (5, "Alt"), (10, "Ctrl+Alt")):
            unit = "second" if seconds == 1 else "seconds"
            add(f"back {seconds}", f"{seconds} {unit} back", g, lambda n=seconds: play.skip(-n), f"{key}+Left",
                icon="rewind", repeat=True)
            add(f"forward {seconds}", f"{seconds} {unit} forward", g, lambda n=seconds: play.skip(n), f"{key}+Right",
                icon="fast-forward", repeat=True)
        add("first", "First frame", g, lambda: play.jump("first"), "Home", icon="chevron-first")
        add("last", "Last frame", g, lambda: play.jump("last"), "End", icon="chevron-last")
        add("preview.previous", "Previous preview", g, lambda: play.jump("-preview"), "Ctrl+Left", icon="skip-back",
            why=no_preview)
        add("preview.next", "Next preview", g, lambda: play.jump("+preview"), "Ctrl+Right", icon="skip-forward",
            why=no_preview)
        add("marker.previous", "Previous marker", g, lambda: play.jump("-marker"), "Shift+PgUp", icon="skip-back",
            why=no_marker)
        add("marker.next", "Next marker", g, lambda: play.jump("+marker"), "Shift+PgDown", icon="skip-forward",
            why=no_marker)
        add("unfinished.previous", "Previous unfinished part", g, lambda: play.jump("-unfinished"), "Ctrl+PgUp",
            icon="skip-back")
        add("unfinished.next", "Next unfinished part", g, lambda: play.jump("+unfinished"), "Ctrl+PgDown",
            icon="skip-forward")
        add("edge.previous", "Previous start or end of an area", g, lambda: play.jump("-edge"), "PgUp",
            icon="skip-back")
        add("edge.next", "Next start or end of an area", g, lambda: play.jump("+edge"), "PgDown", icon="skip-forward")
        cut = lambda: "" if s.cuts.number or not s.cuts.done else "No scene cuts were found"  # noqa: E731
        add("scene.previous", "Previous scene", g, lambda: play.jump("-scene"), "Ctrl+Up", icon="skip-back", why=cut,
            words="shot cut")
        add("scene.next", "Next scene", g, lambda: play.jump("+scene"), "Ctrl+Down", icon="skip-forward", why=cut,
            words="shot cut")
        add("slower", "Play slower", g, lambda: play.faster(-1), "Shift+,", icon="gauge")
        add("faster", "Play faster", g, lambda: play.faster(1), "Shift+.", icon="gauge")
        ear = s.hearing
        silent = lambda: "" if ear.track is not None else "This video has no sound"  # noqa: E731
        add("mute", "Mute", g, ear.toggle, "Shift+M", icon="volume-x", video=False, on=lambda: prefs.get("muted"),
            words="sound audio volume silent off")
        add("volume.up", "Louder", g, lambda: ear.louder(1), "Shift+Up", icon="volume-2", video=False, repeat=True,
            words="sound audio volume")
        add("volume.down", "Quieter", g, lambda: ear.louder(-1), "Shift+Down", icon="volume-1", video=False,
            repeat=True, words="sound audio volume")
        add("sound.track", "Next sound track", g, ear.next_track, icon="audio-lines", words="audio language",
            why=lambda: silent() or ("" if len(s.info.audio) > 1 else "This video has only one sound track"))
        for how, title in (("off", "No repeat, play on"), ("preview", "Repeat the preview"),
                           ("area", "Repeat the selected area"), ("custom", "Repeat the loop range"),
                           ("part", "Repeat the export range"),
                           ("video", "Repeat the whole video")):
            add(f"loop.{how}", title, g, lambda h=how: play.setLoop(h),
                icon="repeat" if how != "off" else "arrow-right", on=lambda h=how: prefs.get("loop") == h)
        add("time.go", "Go to a time or frame…", g, s.timeWanted.emit, "Ctrl+G", icon="clock")
        add("time.copy", "Copy the current time", g, lambda: s.copy_text(play.timeText), icon="copy")
        add("frame number.copy", "Copy the current frame number", g, lambda: s.copy_text(str(play.position + 1)),
            icon="copy")

        g = "Timeline"
        add("line.in", "Zoom in on the timeline", g, lambda: line.zoomBy(1.5), "+", "=", icon="zoom-in", repeat=True)
        add("line.out", "Zoom out on the timeline", g, lambda: line.zoomBy(1 / 1.5), "-", icon="zoom-out",
            repeat=True)
        add("line.fit", "Show the whole video on the timeline", g, line.fit, "Shift+Z", icon="move-horizontal")
        add("line.area", "Zoom timeline to the selected area", g, lambda: line.zoomTo("area"), icon="scan-search")
        add("line.preview", "Zoom timeline to the preview", g, lambda: line.zoomTo("preview"), icon="scan-search",
            why=no_preview)
        add("line.loop", "Zoom timeline to the loop range", g, lambda: line.zoomTo("loop"), icon="scan-search",
            why=lambda: "" if s.loop else "There is no loop range yet")
        add("line.frames", "Zoom timeline to single frames", g, lambda: line.zoomTo("frames"), icon="scan-search")
        add("line.tracks", "Only show the selected area's track", g, line.toggleTracks, icon="chevrons-down-up",
            on=lambda: line.collapsed, words="collapse expand")
        switch("snap", "Snap to the playhead, markers and edges", g, "snap", "N", icon="magnet")
        switch("follow", "Timeline follows the playhead", g, "follow", icon="move-right")
        switch("centered", "Keep the playhead in the middle", g, "centered", icon="align-center-vertical")
        switch("overview", "Show an overview of the whole video while zoomed in", g, "overview", icon="scan-search",
               words="strip map navigate")
        switch("follow.render", "Follow the render", g, "follow_render", icon="crosshair",
               words="show the frame that is made progress")
        switch("wave", "Show the sound's waveform", g, "wave", "W", icon="audio-waveform", words="audio loudness")
        switch("wave.stereo", "Waveform: left and right apart", g, "wave_stereo", icon="audio-waveform",
               words="audio stereo channels")
        switch("hover", "Show pictures under the mouse", g, "hover", icon="image")

        g = "Markers"
        add("marker.add", "Add a marker here", g, s.mark, "Ctrl+M", icon="bookmark-plus")
        for kind, title in (("review", "Review"), ("artifact", "Artifact"), ("residue", "Residual text"),
                            ("scene", "Scene transition"), ("approved", "Approved"), ("fix", "Needs correction")):
            add(f"marker.{kind}", f"Mark this frame: {title}", g, lambda k=kind: line.addMarker(k), icon="bookmark")

        g = "Scenes"
        scenes = s.cuts
        here = lambda: line.scene_here() is None and ("This scene was not searched completely yet"  # noqa: E731
                                                     if not scenes.done else "The video is a single scene") or ""
        switch("scenes", "Show scene cuts", g, "scenes", icon="clapperboard", words="shots")
        add("scenes.find", "Find the scene cuts", g, scenes.find, icon="scan-search", words="detect shots search",
            why=lambda: "The whole video was searched already" if scenes.done else
            "The search is running" if scenes.searching else "")
        add("scenes.stop", "Stop looking for scene cuts", g, scenes.stop, icon="square",
            why=lambda: "" if scenes.searching else "No search is running")
        add("scene.preview", "Preview this scene", g, lambda: line.with_scene("preview"), icon="sparkles",
            why=lambda: here() or work.why_not(), words="shot render")
        add("scene.loop", "Loop range from this scene", g, lambda: line.with_scene("loop"), icon="repeat", why=here,
            words="select shot")
        add("scene.part", "Export range from this scene", g, lambda: line.with_scene("part"), icon="scissors",
            why=here, words="shot")
        add("scene.area", "Selected area covers this scene", g, lambda: line.with_scene("area"),
            icon="move-horizontal", why=lambda: locked() or here(), words="shot time")

        g = "Loop range"
        add("range.start", "Loop range starts here", g, lambda: line.loopHere("start"), "Shift+[", icon="repeat")
        add("range.stop", "Loop range ends here", g, lambda: line.loopHere("stop"), "Shift+]", icon="repeat")
        add("range.area", "Loop range from the selected area", g, lambda: line.loopHere("area"), icon="repeat")
        add("range.preview", "Loop range from this preview", g, lambda: line.loopHere("preview"), icon="repeat",
            why=no_preview)
        add("range.off", "Remove the loop range", g, lambda: line.loopHere("off"), icon="x",
            why=lambda: "" if s.loop else "There is no loop range")

        g = "Export range"
        whole = lambda: "" if s.part else "The entire video is exported already"  # noqa: E731
        words = "export in out point cut trim part selection"
        add("part.start", "Export range starts here", g, lambda: line.partHere("start"), "Alt+[",
            icon="arrow-right-from-line", words=words)
        add("part.stop", "Export range ends here", g, lambda: line.partHere("stop"), "Alt+]",
            icon="arrow-right-to-line", words=words)
        add("part.area", "Export range from the selected area", g, lambda: line.partHere("area"), icon="scissors",
            words=words)
        add("part.preview", "Export range from this preview", g, lambda: line.partHere("preview"), icon="scissors",
            why=no_preview, words=words)
        add("part.loop", "Export range from the loop range", g, lambda: line.partHere("loop"), icon="scissors",
            why=lambda: "" if s.loop else "There is no loop range yet", words=words)
        add("part.markers", "Export range between the markers here", g, lambda: line.partHere("markers"),
            icon="scissors", words=words,
            why=lambda: no_marker() or ("" if line.between_markers() else
                                        "Move the playhead between two markers first"))
        add("part.off", "Export the entire video", g, lambda: line.partHere("off"), icon="rotate-ccw", why=whole,
            words="reset remove export range")
        add("part.watch", "Play the export range", g, s.watch_part, icon="play", why=whole)
        add("part.make", "Preview the export range", g, lambda: work.start("part"), icon="sparkles",
            why=lambda: work.why_not() or whole(), words="render clean export range")
        add("line.part", "Zoom timeline to the export range", g, lambda: line.zoomTo("part"), icon="scan-search",
            why=whole)

        g = "View"
        for mode, title, icon, key in (
                ("cleaned", "Cleaned", "sparkles", "F5"), ("original", "Original", "film", "F6"),
                ("split", "Split, side to side", "square-split-horizontal", "F7"),
                ("stack", "Split, top to bottom", "square-split-vertical", "F8"),
                ("side", "Side by side", "columns-2", "F9"), ("difference", "Difference", "diff", "F10")):
            add(f"view.{mode}", f"View: {title}", g, lambda m=mode: view.setProperty("compare", m), key, icon=icon,
                on=lambda m=mode: view._mode == m, words="compare before after")
        add("compare", "Next way to compare", g, s.next_view, "C", icon="columns-2")
        add("masks", "Show or hide masks", g, edit.toggleMasks, "M", icon="scan-eye",
            on=lambda: not edit.masksHidden)
        for name, title in (("all", "Everything together"), ("paint", "Only what was painted"),
                            ("expanded", "Paint and expansion"), ("feather", "Only the soft edge"),
                            ("effective", "Everything that is replaced"), ("blend", "Blending strength"),
                            ("protected", "Only what is protected")):
            add(f"masks.{name}", f"Masks: {title}", g, lambda n=name: s.show_masks(n), icon="scan-eye",
                on=lambda n=name: view._masks == n)
        add("fit", "Fit picture to the window", g, view.fit, "F", "0", icon="maximize")
        add("actual", "Actual size, 100%", g, view.actual, "1", icon="fullscreen")
        add("zoom.in", "Zoom into the picture", g, lambda: view.step(1.25), "Ctrl++", "Ctrl+=", icon="zoom-in",
            repeat=True)
        add("zoom.out", "Zoom out of the picture", g, lambda: view.step(0.8), "Ctrl+-", icon="zoom-out", repeat=True)
        add("lens", "Magnifier", g, lambda: view.set_lens(not view._lens), "Shift+X", icon="search",
            on=lambda: view._lens, words="loupe pixels")
        for power in (2, 4, 8):
            add(f"lens.{power}", f"Magnifier at {power}00%", g, lambda p=power: s.lens(p), icon="search",
                on=lambda p=power: view.lens_zoom == p)
        switch("lens.corner", "Magnifier: stay in a corner", g, "lens_docked", icon="search", words="docked loupe")
        switch("lens.grid", "Magnifier: pixel grid", g, "lens_grid", icon="search", words="lines loupe")

        g = "Window"
        for name, title in (("standard", "Standard"), ("precision", "Precision"), ("timeline", "Timeline"),
                            ("review", "Review"), ("minimal", "Minimal")):
            add(f"workspace.{name}", f"Workspace: {title}", g, lambda n=name: s.workspace(n), icon="layout-dashboard",
                video=False, on=lambda n=name: prefs.get("workspace") == n, words="layout")
        add("workspace.reset", "Reset the layout", g, s.reset_layout, icon="rotate-ccw", video=False)
        switch("show.tools", "Tools", g, "show_tools", icon="panel-left", words="panel show hide")
        switch("show.inspector", "Inspector", g, "show_inspector", icon="panel-right", words="panel show hide")
        switch("show.timeline", "Timeline", g, "show_timeline", icon="panel-bottom", words="panel show hide")
        add("quiet", "Hide all panels for a moment", g, s.quietWanted.emit, "Tab", icon="eye-off",
            words="distraction free")
        add("fullscreen", "Full screen", g, s.fullscreenWanted.emit, "F11", icon="fullscreen", video=False)

        g = "CleanFrame"
        add("search", "Search for a command…", g, s.searchWanted.emit, "Ctrl+K", icon="search", video=False,
            search=False)
        add("settings", "Settings…", g, s.settingsWanted.emit, "Ctrl+,", icon="settings", video=False,
            words="preferences options colours")
        add("shortcuts", "Keyboard shortcuts…", g, s.shortcutsWanted.emit, "F1", icon="keyboard", video=False,
            words="keys help")
        add("components", "AI components…", g, d.components, icon="cpu", video=False,
            words="models install engine propainter")
        add("setup", "Set up CleanFrame…", g, d.setup, icon="wand-sparkles", video=False, why=busy)
        add("storage", "Storage…", g, d.storage, icon="hard-drive", video=False, words="results disk space clear")
        add("updates", "Check for updates…", g, d.updates, icon="download", video=False)
        add("logs", "Open the logs folder", g, s.show_logs, icon="file-text", video=False)
        add("about", "About CleanFrame…", g, d.about, icon="info", video=False, words="version licences")
        add("classic", "Switch to the classic window…", g, s.switch, icon="arrow-left-right", video=False,
            words="legacy old interface")
        add("escape", "Give up", g, s.escape, "Esc", video=False, search=False)

    # -- keys that the user chose
    def _take_keys(self) -> None:
        own = self.s.prefs.get("keys")
        for c in self.all.values():
            mine = own.get(c.id)
            c.keys = tuple(k for k in mine if isinstance(k, str) and k) if isinstance(mine, list) else self.usual[c.id]
        self.keysChanged.emit()

    @Slot(str, int, int, result="QVariantMap")
    def pressed(self, key: str, code: int, modifiers: int) -> dict:
        """What a press means for a command: the ``keys``, how they are ``shown``, who has them already (``clash``), or
        why they cannot be used (``problem``). All empty while only Shift, Ctrl or Alt are down."""
        out = {"keys": "", "shown": "", "clash": "", "problem": ""}
        if code in (Qt.Key.Key_Shift, Qt.Key.Key_Control, Qt.Key.Key_Alt, Qt.Key.Key_Meta, Qt.Key.Key_AltGr, 0,
                    Qt.Key.Key_unknown):
            return out
        held = modifiers & ~Qt.KeyboardModifier.KeypadModifier.value & ~Qt.KeyboardModifier.GroupSwitchModifier.value
        shift = bool(held & Qt.KeyboardModifier.ShiftModifier.value)
        name = QKeySequence(code).toString(QKeySequence.SequenceFormat.PortableText)
        if name == "Backtab":
            name = "Tab"
        name = PLAIN.get(name, name) if shift else name
        mod = Qt.KeyboardModifier
        parts = [n for n, m in (("Ctrl", mod.ControlModifier), ("Alt", mod.AltModifier), ("Shift", mod.ShiftModifier),
                                ("Meta", mod.MetaModifier)) if held & m.value]
        text = "+".join([*parts, name])
        if text in TAKEN:
            return {**out, "problem": TAKEN[text] + "."}
        clash = next((c.title.rstrip("…") for c in self.all.values() if c.id != key and self._same(text, c.keys)), "")
        return {**out, "keys": text, "shown": pretty((text,)), "clash": clash}

    @staticmethod
    def _same(text: str, keys: tuple[str, ...]) -> bool:
        """Whether one of them is the same. The order of Shift and Alt does not matter."""
        return any(QKeySequence(k) == QKeySequence(text) for k in keys)

    @Slot(str, str)
    def setKeys(self, key: str, text: str) -> None:  # noqa: N802
        """Give a command these keys and no others, or none. Whatever had them loses them."""
        own = dict(self.s.prefs.get("keys"))
        for c in self.all.values():
            if text and c.id != key and self._same(text, c.keys):
                own[c.id] = [k for k in c.keys if not self._same(text, (k,))]
        own[key] = [text] if text else []
        self._store(own)

    @Slot(str)
    def resetKeys(self, key: str) -> None:  # noqa: N802
        """The usual ones for one command, or for all. A key that something else uses now stays there."""
        if not key:
            return self._store({})
        own = {k: v for k, v in self.s.prefs.get("keys").items() if k != key}
        free = [k for k in self.usual[key] if not any(
            self._same(k, tuple(own.get(c.id, self.usual[c.id]))) for c in self.all.values() if c.id != key)]
        if len(free) < len(self.usual[key]):
            own[key] = free
            self.s.say("Something else uses its usual keys now.")
        return self._store(own)

    def _store(self, own: dict) -> None:
        own = {k: v for k, v in own.items() if k in self.usual and tuple(v) != self.usual[k]}
        self.s.prefs.set("keys", own)
        self._take_keys()

    def _table(self) -> list[dict]:
        return [{"id": c.id, "title": c.title, "group": c.group, "keys": pretty(c.keys), "changed":
                 c.keys != self.usual[c.id], "usual": pretty(self.usual[c.id])} for c in self.all.values()
                if c.id != "escape"]

    # -- for QML
    def blocked(self, c: Command) -> str:
        if c.video and self.s.info is None:
            return NO_VIDEO
        return c.why() if c.why else ""

    @Slot(str)
    def run(self, key: str) -> None:
        for what in ("retry", "recover", "report"):
            if key.startswith(f"queue.{what} "):
                return self.s.work.act(what, key.partition(" ")[2])
        c = self.all[key]
        if reason := self.blocked(c):
            return self.s.say(f"{c.title.rstrip('…')}: {reason[0].lower()}{reason[1:]}.") if key != "escape" else None
        c.run()
        self.refresh()
        return None

    @Slot(str, result="QVariantMap")
    def info(self, key: str) -> dict:
        """What a command is. Only its keys can change."""
        c = self.all[key]
        return {"title": c.title, "keys": pretty(c.keys), "icon": c.icon, "toggle": c.on is not None}

    @Slot(str, int, result=str)
    def why(self, key: str, _tick: int) -> str:
        return self.blocked(self.all[key])

    @Slot(str, int, result=bool)
    def on(self, key: str, _tick: int) -> bool:
        c = self.all[key]
        return bool(c.on and not (c.video and self.s.info is None) and c.on())

    @Slot(str, result="QVariantList")
    def find(self, text: str) -> list[dict]:
        """For the search: best matches first. Possible ones come before others that match as well."""
        words, out = text.lower().split(), []
        for n, c in enumerate(self.all.values()):
            if not c.search:
                continue
            title, extra = c.title.lower(), f"{c.group} {c.words} {pretty(c.keys)}".lower()
            score = 0
            for w in words:
                starts = any(part.startswith(w) for part in title.replace("…", "").split())
                hit = 4 if title.startswith(w) else 3 if starts else 2 if w in title else 1 if w in extra else 0
                if not hit:
                    break
                score += hit
            else:
                why = self.blocked(c)
                out.append((-score, bool(why), n, {"id": c.id, "title": c.title, "group": c.group, "icon": c.icon,
                                                   "keys": pretty(c.keys), "why": why,
                                                   "on": self.on(c.id, 0)}))
        return [row[3] for row in sorted(out, key=lambda r: r[:3])]

    def _shortcuts(self) -> list[dict]:
        return [{"id": c.id, "keys": list(c.keys), "repeat": c.repeat} for c in self.all.values() if c.keys]

    def _keys(self) -> list[dict]:
        """For the list of shortcuts, by group."""
        out: dict[str, list] = {}
        for c in self.all.values():
            if c.keys:
                out.setdefault(c.group, []).append({"keys": pretty(c.keys), "title": c.title})
        out["Mouse and held keys"] = [{"keys": k, "title": t} for k, t in HELD]
        return [{"group": g, "rows": rows} for g, rows in out.items()]

    tick = Property(int, lambda s: s._tick, notify=ticked)
    shortcuts = Property("QVariantList", _shortcuts, notify=keysChanged)
    keyList = Property("QVariantList", _keys, notify=keysChanged)  # noqa: N815
    keyTable = Property("QVariantList", _table, notify=keysChanged)  # noqa: N815
    changed = Property(int, lambda s: sum(c.keys != s.usual[c.id] for c in s.all.values()), notify=keysChanged)


HELD = (("Q", "Show the original for as long as it is held"), ("X", "Magnifier for as long as it is held"),
        ("Ctrl or Alt", "The brush erases, the eraser paints, shapes take away"),
        ("Shift + click", "A straight line from the last stroke"), ("Wheel", "Zoom the picture"),
        ("Shift + wheel", "Size of the brush"), ("Middle button", "Move the picture or the timeline"),
        ("Ctrl + wheel, on the timeline", "Zoom"), ("Shift + wheel, on the timeline", "Move in time"),
        ("Shift + drag, in the ruler", "Choose a loop range"), ("Alt + drag, on the timeline", "Without snapping"),
        ("Double-click the ruler", "Show the whole video"))


def pretty(keys: tuple[str, ...]) -> str:
    """The first one, as this system writes it."""
    if not keys:
        return ""
    return {"Left": "←", "Right": "→"}.get(keys[0]) or QKeySequence(keys[0]).toString(
        QKeySequence.SequenceFormat.NativeText).replace("Left", "←").replace("Right", "→")
