import QtQuick
import QtQuick.Controls.Basic
AbstractButton {
    id: b
    property string glyph
    property string tip
    property string keys
    property bool primary: false
    property bool flat: false
    property bool menu: false // Shows an arrow.
    property bool listed: false // The text at the left edge and the arrow at the right one, for lists to choose from.
    property string command // Optional: take everything from this command.
    readonly property var about: { studio.cmd.keyList; return command ? studio.cmd.info(command) : null }
    property string why: command ? studio.cmd.why(command, studio.cmd.tick) : ""
    readonly property color ink: !enabled ? Theme.c.text3 : primary ? Theme.c.on_accent : Theme.c.text
    text: about ? about.title.replace("…", "") : ""
    glyph: about ? about.icon : ""
    keys: about ? about.keys : ""
    enabled: why === ""
    implicitHeight: Theme.control
    implicitWidth: line.implicitWidth + (text === "" ? 14 : 22) + (menu && listed ? 18 : 0)
    focusPolicy: Qt.TabFocus
    objectName: command || text
    Accessible.name: text || tip
    Accessible.description: why || tip
    onClicked: if (command) studio.cmd.run(command)
    Keys.onShortcutOverride: e => e.accepted = visualFocus && (e.key === Qt.Key_Space || e.key === Qt.Key_Return)
    Keys.onReturnPressed: click()
    onPressed: over.used = true
    HoverHandler { id: over; property bool used; onHoveredChanged: used = false } // No tooltip over what a click opened.
    Tip { visible: over.hovered && !over.used && !b.down && text !== ""; text: b.why ? b.why + "." : b.tip || (b.keys ? b.text : ""); keys: b.keys }
    background: Rectangle {
        radius: Theme.radius
        color: b.primary && b.enabled ? (b.down ? Qt.darker(Theme.c.accent, 1.15) : b.hovered ? Theme.c.accent_hover : Theme.c.accent)
             : b.down ? Theme.c.pressed : b.hovered && b.enabled ? Theme.c.hover : b.flat ? Theme.alpha(Theme.c.hover, 0) : Theme.c.raised
        border.color: b.visualFocus ? (b.primary ? Theme.c.text : Theme.c.accent) : Theme.c.control_line
        border.width: b.visualFocus ? 1.5 : b.flat || (b.primary && b.enabled) ? 0 : 1
        Behavior on color { ColorAnimation { duration: Theme.fast } }
    }
    contentItem: Item {
        Row {
            id: line
            x: b.listed ? 10 : (parent.width - width) / 2
            anchors.verticalCenter: parent.verticalCenter
            spacing: 6
            Icon { visible: b.glyph !== ""; name: b.glyph; font.pixelSize: 15; height: b.height; color: b.ink }
            Words { visible: b.text !== ""; text: b.text; height: b.height; font.weight: Font.Medium; color: b.ink; width: Math.min(implicitWidth, Math.max(20, b.width - (b.glyph ? 40 : 18) - (b.menu ? 16 : 0))) }
            Icon { visible: b.menu && !b.listed; name: "chevron-down"; font.pixelSize: 12; height: b.height; color: b.enabled ? Theme.c.text2 : Theme.c.text3 }
        }
        Icon { visible: b.menu && b.listed; anchors { right: parent.right; rightMargin: 8 } name: "chevron-down"; font.pixelSize: 12; height: b.height; color: b.enabled ? Theme.c.text2 : Theme.c.text3 }
    }
}
