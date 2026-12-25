import QtQuick
import QtQuick.Controls.Basic
// A line of text.
TextField {
    id: e
    property string label
    implicitHeight: Theme.control + 2
    font.family: Theme.family; font.pixelSize: Theme.sizeBody
    color: Theme.c.text; placeholderTextColor: Theme.c.text3
    selectionColor: Theme.c.accent; selectedTextColor: Theme.c.on_accent
    selectByMouse: true
    placeholderText: label
    objectName: label
    Accessible.name: label
    verticalAlignment: TextInput.AlignVCenter
    padding: 0; leftPadding: 8; rightPadding: 8
    background: Rectangle { radius: Theme.radius; color: Theme.c.back; border.color: e.activeFocus ? Theme.c.accent : Theme.c.control_line }
}
