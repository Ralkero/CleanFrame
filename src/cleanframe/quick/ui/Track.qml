import QtQuick
import QtQuick.Controls.Basic
// A slider. Filled from zero if the range has both signs.
Slider {
    id: s
    property string label
    property bool plain: false // Without a fill, for positions such as the zoom.
    implicitHeight: Theme.control
    implicitWidth: 100
    focusPolicy: Qt.TabFocus
    opacity: enabled ? 1 : 0.4
    Accessible.name: label
    objectName: label
    Keys.onShortcutOverride: e => e.accepted = [Qt.Key_Left, Qt.Key_Right, Qt.Key_Home, Qt.Key_End].includes(e.key)
    background: Rectangle {
        x: 5; y: s.height / 2 - 1.5; width: s.width - 10; height: 3; radius: 1.5; color: Theme.c.control_line
        Rectangle {
            visible: !s.plain
            readonly property real zero: s.from < 0 ? -s.from / (s.to - s.from) : 0
            x: parent.width * Math.min(zero, s.position); width: parent.width * Math.abs(s.position - zero)
            height: 3; radius: 1.5; color: Theme.c.accent
        }
    }
    handle: Rectangle {
        x: s.position * (s.width - 10); y: s.height / 2 - 5
        width: 10; height: 10; radius: 5
        color: s.pressed ? Theme.c.accent : Theme.c.text
        border.color: s.visualFocus ? Theme.c.accent : Theme.c.panel; border.width: 1.5
    }
}
