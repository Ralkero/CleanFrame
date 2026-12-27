import QtQuick
// An area, in the list or on the timeline. There, ``spot`` adds what is about the place under the mouse.
Choices {
    id: m
    property bool spot: false
    readonly property var at: studio.spot.about
    readonly property bool here: spot && !at.locked
    Choice { visible: m.spot; enabled: false; text: m.at.title || "" }
    Choice { visible: m.spot; text: "Go here"; glyph: "move-right"; onTriggered: studio.spot.act("go") }
    Choice { visible: m.here && !!m.at.split; text: "Split here"; glyph: "scissors"; onTriggered: studio.spot.act("split") }
    Choice { visible: m.here; text: "Starts here"; glyph: "arrow-right-from-line"; onTriggered: studio.spot.act("start") }
    Choice { visible: m.here; text: "Ends here"; glyph: "arrow-right-to-line"; onTriggered: studio.spot.act("stop") }
    Gap { visible: m.spot }
    CmdChoice { command: "area.rename" }
    CmdChoice { command: "area.duplicate" }
    CmdChoice { command: "area.split"; visible: !m.spot }
    CmdChoice { command: "area.focus" }
    CmdChoice { command: "line.area" }
    Gap {}
    Choice { text: "Move up"; glyph: "arrow-up"; enabled: studio.paint.selected.index > 0; onTriggered: studio.paint.reorder(studio.paint.selected.index, studio.paint.selected.index - 1) }
    Choice { text: "Move down"; glyph: "arrow-down"; enabled: studio.paint.selected.index < studio.paint.number - 1; onTriggered: studio.paint.reorder(studio.paint.selected.index, studio.paint.selected.index + 1) }
    Gap {}
    CmdChoice { command: "area.on" }
    CmdChoice { command: "area.show" }
    CmdChoice { command: "lock" }
    Gap {}
    CmdChoice { command: "preview.area" }
    CmdChoice { command: "preview.again" }
    CmdChoice { command: "preview.whole area" }
    Choices {
        title: "Settings"
        CmdChoice { command: "settings.copy" }
        CmdChoice { command: "settings.paste" }
        CmdChoice { command: "settings.share" }
        CmdChoice { command: "settings.own" }
    }
    Choices {
        title: "Clear"
        CmdChoice { command: "area.clear" }
        CmdChoice { command: "area.unprotect" }
        CmdChoice { command: "clear.area here" }
        CmdChoice { command: "clear.area" }
    }
    Gap {}
    CmdChoice { command: "area.delete" }
}
