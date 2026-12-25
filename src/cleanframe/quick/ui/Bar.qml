import QtQuick
import QtQuick.Controls.Basic
ScrollBar {
    id: s
    policy: size < 1 ? ScrollBar.AsNeeded : ScrollBar.AlwaysOff
    implicitWidth: 9
    padding: 2
    contentItem: Rectangle { implicitWidth: 5; radius: 2.5; color: s.pressed ? Theme.c.text2 : s.hovered ? Theme.c.text3 : Theme.c.control_line }
}
