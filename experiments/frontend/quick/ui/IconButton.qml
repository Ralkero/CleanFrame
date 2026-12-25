import QtQuick
import QtQuick.Controls.Basic
AbstractButton {
    id: b
    property string glyph
    property string label
    property string keys
    property bool on: false
    property int glyphSize: 15
    property real size: Theme.control
    implicitWidth: size; implicitHeight: size
    opacity: enabled ? 1 : 0.35
    focusPolicy: Qt.TabFocus
    objectName: label
    Accessible.name: label
    Accessible.role: Accessible.Button
    ToolTip.visible: hovered && label !== ""
    ToolTip.delay: 500
    ToolTip.text: label + (keys ? "   " + keys : "")
    background: Rectangle {
        radius: Theme.radius
        color: b.on ? Theme.c.accent_dim : b.down ? Theme.c.pressed : b.hovered ? Theme.c.hover : "transparent"
        border.color: Theme.c.accent; border.width: b.visualFocus ? 1.5 : 0
    }
    contentItem: Icon { glyph: b.glyph; font.pixelSize: b.glyphSize; color: b.on ? Theme.c.accent : b.hovered ? Theme.c.text : Theme.c.text2 }
}
