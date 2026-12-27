import QtQuick
import QtQuick.Layouts
Rectangle {
    id: bar
    implicitHeight: Theme.d.bar
    color: Theme.c.panel
    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.c.line }
    readonly property bool wide: width > 1240
    RowLayout {
        id: left
        anchors { left: parent.left; leftMargin: 6; top: parent.top; bottom: parent.bottom; bottomMargin: 1 }
        spacing: 3
        TextButton {
            text: "CleanFrame"; flat: true; menu: true; objectName: "main menu"
            tip: "Everything else: files, storage, setup, help"
            onClicked: more.popup(this, 0, height + 3)
            Image { x: 6; anchors.verticalCenter: parent.verticalCenter; source: "../../ui/app.png"; sourceSize: Qt.size(18, 18); visible: false }
            Choices {
                id: more
                CmdChoice { command: "search" }
                Gap {}
                CmdChoice { command: "save as" }
                CmdChoice { command: "areas.load" }
                CmdChoice { command: "batch" }
                CmdChoice { command: "project.info" }
                CmdChoice { command: "recover" }
                CmdChoice { command: "close file" }
                Gap {}
                Choices {
                    title: "Pictures and paint"
                    CmdChoice { command: "frame.save" }
                    CmdChoice { command: "frame.copy" }
                    CmdChoice { command: "mask.save" }
                    CmdChoice { command: "mask.load" }
                }
                Choices {
                    title: "Show in folder"
                    CmdChoice { command: "reveal source"; title: "Original video" }
                    CmdChoice { command: "export.reveal"; title: "Exported video" }
                    CmdChoice { command: "logs"; title: "Logs" }
                }
                Gap {}
                CmdChoice { command: "components" }
                CmdChoice { command: "storage" }
                CmdChoice { command: "setup" }
                CmdChoice { command: "settings" }
                Gap {}
                CmdChoice { command: "shortcuts" }
                CmdChoice { command: "updates" }
                CmdChoice { command: "classic" }
                CmdChoice { command: "about" }
            }
        }
        Divider {}
        TextButton { command: "open"; text: "Open"; flat: true }
        IconButton {
            glyph: "chevron-down"; glyphSize: 13; implicitWidth: 18; label: "Recent files"
            onClicked: recent.popup(this, -40, height + 3)
            RecentMenu { id: recent }
        }
        CmdButton { command: "save" }
        Divider {}
        CmdButton { command: "undo" }
        CmdButton { command: "redo" }
    }
    // The project in the middle, if there is room for it between the two groups.
    Item {
        id: middle
        readonly property real from: left.x + left.width + 14
        readonly property real to: right.x - 14
        x: Math.max(from, Math.min((bar.width - width) / 2, to - width))
        width: Math.min(name.implicitWidth + (facts.visible ? facts.implicitWidth + 14 : 0) + 14, to - from)
        height: bar.height - 1
        visible: studio.media.open && to - from > 90
        Rectangle { id: dot; width: 7; height: 7; radius: 4; anchors.verticalCenter: parent.verticalCenter; color: Theme.c.warn; opacity: studio.status.dirty ? 1 : 0; Accessible.name: studio.status.dirty ? "Not saved" : "" }
        Words {
            id: name
            x: 14; height: parent.height
            width: Math.min(implicitWidth, parent.width - 14 - (facts.visible ? facts.implicitWidth + 14 : 0))
            text: studio.media.title; font.pixelSize: Theme.sizeTitle; font.weight: Font.DemiBold; elide: Text.ElideMiddle
        }
        Words { id: facts; visible: middle.to - middle.from > 320; anchors { left: name.right; leftMargin: 14 } height: parent.height; text: studio.media.size + "   " + studio.media.rate; font.pixelSize: Theme.sizeSmall; color: Theme.c.text2 }
        HoverHandler { id: over; cursorShape: Qt.PointingHandCursor }
        TapHandler { onTapped: studio.cmd.run("project.info") }
        Tip { visible: over.hovered; text: studio.media.more + (studio.status.dirty ? "\n\nNot saved" : studio.media.project ? "\n\nSaved" : "") }
    }
    RowLayout {
        id: right
        anchors { right: parent.right; rightMargin: 8; top: parent.top; bottom: parent.bottom; bottomMargin: 1 }
        spacing: 4
        TextButton {
            readonly property string kind: studio.status.hardwareKind
            flat: true; objectName: "hardware"
            text: bar.wide ? studio.status.hardware : ""
            glyph: "cpu"
            tip: studio.status.hardware + (studio.status.hardwareTip ? "\n" + studio.status.hardwareTip : "")
            onClicked: studio.cmd.run("components")
            Rectangle { x: 18; y: parent.height / 2 - 11; width: 6; height: 6; radius: 3; color: Theme.kind(parent.kind); border.color: Theme.c.panel }
        }
        Drop {
            id: spaces
            visible: bar.width > 1040
            flat: true; label: "Workspace"; tip: "Which panels are shown, and how large"
            choices: [{ id: "standard", name: "Standard" }, { id: "precision", name: "Precision" }, { id: "timeline", name: "Timeline" }, { id: "review", name: "Review" }, { id: "minimal", name: "Minimal" }]
            current: studio.likes.workspace
            onChosen: id => studio.cmd.run("workspace." + id)
        }
        CmdButton { command: "show.tools"; visible: bar.width > 1160 }
        CmdButton { command: "show.timeline"; visible: bar.width > 1160 }
        CmdButton { command: "show.inspector" }
        Divider {}
        CmdButton { command: "search" }
        CmdButton { command: "settings" }
        Item { width: 2 }
        TextButton { command: "export"; text: "Export"; primary: true }
        IconButton {
            objectName: "export more"
            glyph: "chevron-down"; glyphSize: 13; implicitWidth: 18; label: studio.strip.partText ? "Only " + studio.strip.partText + " is exported" : "What an export contains"
            tint: studio.strip.partText ? Theme.c.range : Theme.c.text2
            enabled: studio.media.open
            onClicked: exportMenu.popup(this, width - exportMenu.width, height + 3)
            Choices {
                id: exportMenu
                CmdChoice { command: "export" }
                PartMenu {}
                Gap {}
                CmdChoice { command: "export.reveal" }
            }
        }
    }
}
