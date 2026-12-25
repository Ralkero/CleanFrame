import QtQuick
import QtQuick.Controls.Basic
// A tooltip. Every button uses the same one; ``keys`` is drawn like a key.
ToolTip {
    id: tip
    property string keys
    delay: 550
    padding: 7
    leftPadding: 9; rightPadding: 9
    font.family: Theme.family; font.pixelSize: Theme.sizeSmall
    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.fast } }
    exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: Theme.fast } }
    background: Rectangle { color: Theme.c.raised; border.color: Theme.c.control_line; radius: Theme.radius }
    contentItem: Row {
        spacing: 9
        Words {
            id: words
            text: tip.text
            font.pixelSize: Theme.sizeSmall
            wrapMode: Text.Wrap; elide: Text.ElideNone
            width: Math.min(implicitWidth, 300)
        }
        Rectangle {
            visible: tip.keys !== ""
            anchors.verticalCenter: parent.verticalCenter
            width: keyText.implicitWidth + 10; height: 17; radius: 3
            color: Theme.c.back; border.color: Theme.c.control_line
            Words { id: keyText; anchors.centerIn: parent; text: tip.keys; font.pixelSize: 10; color: Theme.c.text2 }
        }
    }
}
