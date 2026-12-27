import QtQuick
import QtQml
// The right mouse button on the ruler, the film and the sound: what can be done at this place, and with the stretches it lies in.
Choices {
    id: m
    readonly property var at: studio.spot.about
    Choice { enabled: false; text: m.at.title || "" }
    Choice { text: "Go here"; glyph: "move-right"; onTriggered: studio.spot.act("go") }
    Choice { text: "Add a marker here"; glyph: "bookmark-plus"; onTriggered: studio.spot.act("marker") }
    Choice { text: "Preview a clip here"; glyph: "sparkles"; enabled: note === ""; note: studio.cmd.why("preview", studio.cmd.tick); onTriggered: studio.spot.act("preview") }
    Gap { id: beforeSections }
    Instantiator { // Only what is really here.
        model: studio.spot.sections
        delegate: Choices {
            id: part
            required property var modelData
            readonly property string key: modelData.id
            title: modelData.title
            objectName: "section " + key
            Choice { enabled: false; text: part.modelData.note }
            Choice { text: "Preview it"; glyph: "sparkles"; enabled: note === ""; note: studio.cmd.why("preview", studio.cmd.tick); onTriggered: studio.spot.span(part.key, "preview") }
            Choice { text: "Make it again"; glyph: "rotate-cw"; visible: part.modelData.preview; onTriggered: studio.spot.span(part.key, "again") }
            Choice { text: "Export it…"; glyph: "upload"; onTriggered: studio.spot.span(part.key, "export") }
            Choice { text: "Repeat it"; glyph: "repeat"; visible: part.key !== "loop"; onTriggered: studio.spot.span(part.key, "loop") }
            Choice { text: "Use it as export range"; glyph: "scissors"; visible: part.key !== "part"; onTriggered: studio.spot.span(part.key, "part") }
            Choice { text: "Selected area covers it"; glyph: "move-horizontal"; onTriggered: studio.spot.span(part.key, "area") }
            Choice { text: "Zoom to it"; glyph: "scan-search"; onTriggered: studio.spot.span(part.key, "zoom") }
            Choice { text: "Clear its results…"; glyph: "trash-2"; visible: part.modelData.preview; onTriggered: studio.spot.span(part.key, "clear") }
            CmdChoice { command: "part.off"; visible: part.key === "part" }
            CmdChoice { command: "range.off"; visible: part.key === "loop" }
        }
        onObjectAdded: (i, o) => m.insertMenu(5 + i, o)
        onObjectRemoved: (i, o) => m.removeMenu(o)
    }
    Gap { visible: studio.spot.sections.length > 0 }
    Choice { text: "Export starts here"; glyph: "arrow-right-from-line"; keys: studio.cmd.info("part.start").keys; onTriggered: studio.spot.act("part start") }
    Choice { text: "Export ends here"; glyph: "arrow-right-to-line"; keys: studio.cmd.info("part.stop").keys; onTriggered: studio.spot.act("part stop") }
    Choice { text: "Loop starts here"; glyph: "repeat"; keys: studio.cmd.info("range.start").keys; onTriggered: studio.spot.act("loop start") }
    Choice { text: "Loop ends here"; glyph: "repeat"; keys: studio.cmd.info("range.stop").keys; onTriggered: studio.spot.act("loop stop") }
    Gap {}
    Choices {
        title: "Scenes"
        CmdChoice { command: "scene.previous" }
        CmdChoice { command: "scene.next" }
        Gap {}
        CmdChoice { command: "scenes.find"; visible: !studio.scenes.searching }
        CmdChoice { command: "scenes.stop"; visible: studio.scenes.searching }
        CmdChoice { command: "scenes" }
    }
    Choices {
        title: "Zoom"
        CmdChoice { command: "line.fit"; title: "Show the whole video" }
        CmdChoice { command: "line.area"; title: "To the selected area" }
        CmdChoice { command: "line.preview"; title: "To the preview" }
        CmdChoice { command: "line.loop"; title: "To the loop range"; visible: !!m.at.loop }
        CmdChoice { command: "line.part"; title: "To the export range"; visible: !!m.at.part }
        CmdChoice { command: "line.frames"; title: "To single frames" }
    }
    Choices {
        title: "Timeline"
        CmdChoice { command: "overview" }
        CmdChoice { command: "line.tracks" }
        CmdChoice { command: "wave" }
        CmdChoice { command: "wave.stereo" }
        Gap {}
        CmdChoice { command: "snap" }
        CmdChoice { command: "follow" }
        CmdChoice { command: "centered" }
        CmdChoice { command: "follow.render" }
        CmdChoice { command: "hover" }
    }
}
