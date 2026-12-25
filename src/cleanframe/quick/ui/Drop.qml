import QtQuick
import QtQuick.Controls.Basic
// Pick one from a list. ``choices``: [{id, name, note?}]
TextButton {
    id: d
    property var choices: []
    property var current
    property string label
    signal chosen(var id)
    menu: true; listed: true
    text: { const c = choices.find(x => x.id === current); return c ? c.name : "" }
    objectName: label
    Accessible.name: label + ": " + text
    Accessible.role: Accessible.ComboBox
    onClicked: list.popup(d, 0, d.height + 3)
    Choices {
        id: list
        Instantiator {
            model: d.choices
            delegate: Choice {
                required property var modelData
                text: modelData.name; note: modelData.note || ""; on: modelData.id === d.current
                onTriggered: d.chosen(modelData.id)
            }
            onObjectAdded: (i, o) => list.insertItem(i, o)
            onObjectRemoved: (i, o) => list.removeItem(o)
        }
    }
}
