import QtQuick
import QtQuick.Controls.Basic
AbstractButton {
    id: b
    property bool on
    property string tip
    signal flipped(bool on)
    implicitHeight: Math.max(Theme.control - 3, words.implicitHeight)
    implicitWidth: 24 + words.implicitWidth
    focusPolicy: Qt.TabFocus
    opacity: enabled ? 1 : 0.45
    objectName: text
    Accessible.role: Accessible.CheckBox
    Accessible.name: text; Accessible.checked: on
    onClicked: flipped(!on)
    Keys.onShortcutOverride: e => e.accepted = visualFocus && e.key === Qt.Key_Space
    HoverHandler { id: over }
    Tip { visible: over.hovered && b.tip !== ""; text: b.tip }
    contentItem: Item {
        Rectangle {
            y: (Math.min(parent.height, Theme.control) - height) / 2
            width: 15; height: 15; radius: 3
            color: b.on ? Theme.c.accent : Theme.c.back
            border.color: b.on || b.visualFocus ? Theme.c.accent : b.hovered ? Theme.c.text2 : Theme.c.text3
            Icon { anchors.centerIn: parent; name: "check"; visible: b.on; font.pixelSize: 12; color: Theme.c.on_accent }
        }
        Words { id: words; x: 23; width: parent.width - 23; height: parent.height; text: b.text; wrapMode: Text.Wrap }
    }
}
