import QtQuick
// A few choices of which one is active. ``choices``: [{id, name, icon?, tip?, keys?}]
Rectangle {
    id: s
    property var choices: []
    property string current
    property bool words: true
    property string label
    signal chosen(string id)
    implicitHeight: Theme.control
    implicitWidth: row.implicitWidth + 4
    radius: Theme.radius; color: Theme.c.back; border.color: Theme.c.control_line
    opacity: enabled ? 1 : 0.45
    Accessible.role: Accessible.Grouping
    Accessible.name: label
    Row {
        id: row
        x: 2; y: 2
        Repeater {
            model: s.choices
            TextButton {
                required property var modelData
                readonly property bool active: s.current === modelData.id
                height: s.height - 4
                implicitWidth: s.words || !modelData.icon ? fit.implicitWidth + 18 + (modelData.icon ? 21 : 0) : 26
                text: s.words || !modelData.icon ? modelData.name : ""
                glyph: modelData.icon || ""
                flat: true
                tip: modelData.tip || (text ? "" : modelData.name)
                keys: modelData.keys || ""
                objectName: s.label + " " + modelData.id
                Accessible.name: modelData.name
                Accessible.role: Accessible.RadioButton
                Accessible.checked: active
                onClicked: s.chosen(modelData.id)
                Words { id: fit; visible: false; text: modelData.name; font.weight: Font.Medium }
                Rectangle { anchors.fill: parent; z: -1; radius: 3; color: Theme.c.accent_dim; visible: parent.active }
                Rectangle { anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 0; leftMargin: 6; rightMargin: 6 } height: 2; radius: 1; color: Theme.c.accent; visible: parent.active }
            }
        }
    }
}
