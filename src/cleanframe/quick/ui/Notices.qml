import QtQuick
import QtQuick.Layouts
// Messages that come and go without moving anything.
Column {
    id: all
    spacing: 7
    z: 5
    width: Math.min(420, parent.width - anchors.rightMargin - 14)
    Repeater {
        model: studio.notices
        Rectangle {
            id: n
            required property var modelData
            anchors.right: parent.right
            width: all.width; height: row.implicitHeight + 16
            radius: Theme.popupRadius; color: Theme.c.raised; border.color: Theme.c.control_line
            Accessible.role: Accessible.AlertMessage
            Accessible.name: modelData.text
            Rectangle { x: 1; y: 6; width: 3; height: parent.height - 12; radius: 1.5; color: Theme.kind(modelData.kind) }
            RowLayout {
                id: row
                anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: 12; rightMargin: 5 }
                spacing: 8
                Icon { name: Theme.kindIcon(modelData.kind); color: Theme.kind(modelData.kind); Layout.alignment: Qt.AlignTop; Layout.topMargin: 2 }
                Words { Layout.fillWidth: true; text: modelData.text; wrapMode: Text.Wrap; elide: Text.ElideRight; maximumLineCount: 9; lineHeight: 1.12 }
                TextButton { visible: modelData.button !== ""; text: modelData.button; onClicked: studio.answer(modelData.id); Layout.maximumWidth: 150 }
                IconButton { glyph: "x"; glyphSize: 13; implicitWidth: 22; implicitHeight: 22; label: "Close"; onClicked: studio.dismiss(modelData.id); Layout.alignment: Qt.AlignTop }
            }
        }
    }
}
