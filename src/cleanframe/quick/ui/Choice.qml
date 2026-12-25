import QtQuick
import QtQuick.Controls.Basic
MenuItem {
    id: m
    property string glyph
    property string keys
    property string note // Small text on the right, or why it is not possible.
    property bool on: false
    property color dot: "transparent"
    readonly property real wish: 30 + name.implicitWidth + (side.text ? side.implicitWidth + 28 : 12) + (subMenu ? 18 : 0)
    implicitHeight: visible ? Theme.control : 0
    objectName: text
    Accessible.name: text
    Accessible.description: note
    background: Rectangle { radius: Theme.radius; color: m.highlighted && m.enabled ? Theme.c.accent_dim : "transparent" }
    arrow: Icon { x: m.width - 18; height: m.height; name: "chevron-right"; visible: m.subMenu; font.pixelSize: 13 }
    indicator: null
    contentItem: Item {
        Icon { x: 2; width: 16; height: parent.height; font.pixelSize: 14; name: m.on ? "check" : m.glyph; color: m.on ? Theme.c.accent : m.enabled ? Theme.c.text2 : Theme.c.text3; opacity: m.enabled ? 1 : 0.6 }
        Rectangle { visible: m.dot.a > 0; x: 5; anchors.verticalCenter: parent.verticalCenter; width: 9; height: 9; radius: 2; color: m.dot }
        Words { id: name; x: 24; height: parent.height; width: parent.width - 24 - (side.text ? side.width + 12 : 0) - (m.subMenu ? 16 : 0); text: m.text; color: m.enabled ? Theme.c.text : Theme.c.text3 }
        Words { id: side; anchors.right: parent.right; anchors.rightMargin: 4; height: parent.height; text: m.note || m.keys; font.pixelSize: Theme.sizeSmall; color: Theme.c.text3; width: Math.min(implicitWidth, 210) }
    }
    leftPadding: 4; rightPadding: 4; topPadding: 0; bottomPadding: 0
}
