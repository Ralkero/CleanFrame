import QtQuick
Choices {
    CmdChoice { command: "area.rename" }
    CmdChoice { command: "area.duplicate" }
    CmdChoice { command: "area.split" }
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
