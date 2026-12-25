import QtQuick
// How far something is.
Rectangle {
    id: m
    property real value
    property color tint: Theme.c.busy
    implicitHeight: 4; radius: height / 2; color: Theme.c.control_line
    Accessible.role: Accessible.ProgressBar
    Accessible.name: Math.round(value * 100) + " percent"
    Rectangle { width: Math.max(m.value > 0 ? m.height : 0, m.width * Math.min(1, m.value)); height: m.height; radius: m.radius; color: m.tint }
}
