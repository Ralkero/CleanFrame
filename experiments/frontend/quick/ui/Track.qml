import QtQuick
import QtQuick.Controls.Basic
Slider {
    id: s
    property string label
    implicitHeight: Theme.control
    Accessible.name: label
    objectName: label
    background: Rectangle {
        x: 6; y: s.height / 2 - 1.5; width: s.width - 12; height: 3; radius: 1; color: Theme.c.control_line
        Rectangle {
            readonly property real zero: s.from < 0 ? -s.from / (s.to - s.from) : 0
            x: parent.width * Math.min(zero, s.position); width: parent.width * Math.abs(s.position - zero)
            height: 3; radius: 1; color: Theme.c.accent
        }
    }
    handle: Rectangle {
        x: 6 + s.position * (s.width - 12) - 5; y: s.height / 2 - 5
        width: 10; height: 10; radius: 5; color: Theme.c.text
        border.color: s.visualFocus ? Theme.c.accent : Theme.c.panel; border.width: 1.5
    }
}
