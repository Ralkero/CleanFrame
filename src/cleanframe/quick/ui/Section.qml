import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
// A part of the inspector that can be folded. ``key`` names it in the preferences.
ColumnLayout {
    id: s
    property string key
    property string title
    property string note
    readonly property bool shown: studio.likes.sections[key]
    default property alias content: inside.data
    property alias corner: cornerRow.data // Small buttons in the heading.
    spacing: 0
    Layout.fillWidth: true
    AbstractButton {
        id: head
        Layout.fillWidth: true
        implicitHeight: Theme.control + 4
        focusPolicy: Qt.TabFocus
        objectName: "section " + s.key
        Accessible.name: s.title + (s.shown ? ", open" : ", closed")
        Keys.onShortcutOverride: e => e.accepted = visualFocus && e.key === Qt.Key_Space
        onClicked: { const now = Object.assign({}, studio.likes.sections); now[s.key] = !now[s.key]; studio.likes.sections = now }
        background: Rectangle { color: head.hovered ? Theme.c.raised : Theme.c.panel; border.width: head.visualFocus ? 1 : 0; border.color: Theme.c.accent; Behavior on color { ColorAnimation { duration: Theme.fast } } }
        contentItem: Item {
            Icon { x: Theme.pad - 5; width: 14; height: parent.height; name: "chevron-right"; font.pixelSize: 13; rotation: s.shown ? 90 : 0; Behavior on rotation { NumberAnimation { duration: Theme.slow } } }
            Heading { id: name; x: Theme.pad + 12; height: parent.height; text: s.title; color: s.shown ? Theme.c.text : Theme.c.text2 }
            Words { anchors.left: name.right; anchors.leftMargin: 8; anchors.right: cornerRow.left; height: parent.height; text: s.note; visible: !s.shown; font.pixelSize: Theme.sizeSmall; color: Theme.c.text3; horizontalAlignment: Text.AlignRight }
            Row { id: cornerRow; anchors.right: parent.right; anchors.rightMargin: Theme.pad - 4; anchors.verticalCenter: parent.verticalCenter }
        }
    }
    ColumnLayout {
        id: inside
        visible: s.shown
        Layout.fillWidth: true
        Layout.leftMargin: Theme.pad; Layout.rightMargin: Theme.pad
        Layout.topMargin: 2; Layout.bottomMargin: Theme.pad
        spacing: Theme.gap
    }
    Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.c.soft_line }
}
