import QtQuick
import QtQuick.Controls.Basic
AbstractButton {
    id: b
    property string glyph
    property string label
    property string keys
    property string why // Why it is switched off.
    property bool on: false
    property int glyphSize: 16
    property color tint: Theme.c.text2
    implicitWidth: Theme.control; implicitHeight: Theme.control
    focusPolicy: Qt.TabFocus
    objectName: label
    Accessible.name: label
    Accessible.description: why
    Accessible.role: Accessible.Button
    Accessible.checked: on
    Keys.onShortcutOverride: e => e.accepted = visualFocus && (e.key === Qt.Key_Space || e.key === Qt.Key_Return)
    Keys.onReturnPressed: click()
    HoverHandler { id: over }
    Tip { visible: over.hovered && b.label !== "" && !b.down; text: b.why ? b.label + "\n" + b.why + "." : b.label; keys: b.keys }
    background: Rectangle {
        radius: Theme.radius
        color: b.on ? Theme.c.accent_dim : b.down ? Theme.c.pressed : b.hovered ? Theme.c.hover : Theme.alpha(Theme.c.hover, 0)
        border.color: Theme.c.accent; border.width: b.visualFocus ? 1.5 : 0
        Behavior on color { ColorAnimation { duration: Theme.fast } }
    }
    contentItem: Icon {
        name: b.glyph; font.pixelSize: b.glyphSize
        opacity: b.enabled ? 1 : 0.35
        color: b.on ? Theme.c.accent : b.hovered && b.enabled ? Theme.c.text : b.tint
    }
}
