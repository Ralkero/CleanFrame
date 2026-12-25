import QtQuick
import QtQuick.Controls.Basic
AbstractButton {
    id: b
    property string glyph
    property string tip
    property bool primary: false
    implicitHeight: Theme.control
    implicitWidth: line.implicitWidth + 20
    opacity: enabled ? 1 : 0.4
    focusPolicy: Qt.TabFocus
    objectName: text
    Accessible.name: text
    ToolTip.visible: hovered && tip !== ""; ToolTip.delay: 500; ToolTip.text: tip
    background: Rectangle {
        radius: Theme.radius
        color: b.primary ? (b.hovered ? Qt.lighter(Theme.c.accent, 1.1) : Theme.c.accent) : b.down ? Theme.c.pressed : b.hovered ? Theme.c.hover : Theme.c.raised
        border.color: b.visualFocus ? Theme.c.accent : Theme.c.control_line
        border.width: b.primary && !b.visualFocus ? 0 : 1
    }
    contentItem: Item {
        Row {
            id: line
            anchors.centerIn: parent
            spacing: 7
            Icon { visible: b.glyph !== ""; glyph: b.glyph; height: Theme.control; color: b.primary ? Theme.c.on_accent : Theme.c.text }
            Words { text: b.text; height: Theme.control; font.weight: Font.Medium; color: b.primary ? Theme.c.on_accent : Theme.c.text }
        }
    }
}
