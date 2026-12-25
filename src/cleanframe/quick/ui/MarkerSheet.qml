import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
Sheet {
    id: p
    property string key
    property string kind
    property string tint
    property var marker: ({})
    width: 400
    function edit(id) {
        marker = studio.strip.markers.find(m => m.id === id) || {}
        if (!marker.id) return
        key = id; kind = marker.kind; tint = marker.color; name.text = marker.name; note.text = marker.note
        open()
    }
    onAboutToShow: name.forceActiveFocus()
    function save() { studio.strip.editMarker(key, name.text, note.text, kind, tint); close() }
    contentItem: ColumnLayout {
        spacing: 9
        Words { Layout.margins: 16; Layout.bottomMargin: 0; text: "Marker at " + (p.marker.time || "") + ", frame " + ((p.marker.frame || 0) + 1); font.pixelSize: Theme.sizeTitle; font.weight: Font.DemiBold }
        Entry { id: name; focus: true; Layout.fillWidth: true; Layout.leftMargin: 16; Layout.rightMargin: 16; label: "Name (optional)"; maximumLength: 80; onAccepted: p.save() }
        Flow {
            Layout.fillWidth: true; Layout.leftMargin: 16; Layout.rightMargin: 16
            spacing: 5
            Repeater {
                model: studio.strip.kinds
                TextButton {
                    required property var modelData
                    readonly property bool active: p.kind === modelData.id
                    text: modelData.name; implicitWidth: 34 + fit.implicitWidth
                    onClicked: { p.kind = active ? "" : modelData.id; p.tint = "" }
                    Words { id: fit; visible: false; text: modelData.name; font.weight: Font.Medium }
                    background: Rectangle { radius: Theme.radius; color: parent.active ? Theme.alpha(modelData.color, 0.22) : parent.hovered ? Theme.c.hover : Theme.c.raised; border.color: parent.active ? modelData.color : parent.visualFocus ? Theme.c.accent : Theme.c.control_line
                        Rectangle { x: 8; anchors.verticalCenter: parent.verticalCenter; width: 8; height: 8; radius: 2; color: modelData.color } }
                    contentItem: Words { leftPadding: 22; text: modelData.name; color: Theme.c.text }
                }
            }
        }
        RowLayout {
            Layout.leftMargin: 16; spacing: 6
            Words { text: "Colour"; color: Theme.c.text2 }
            Repeater {
                model: ["", "#579DFF", "#42C98A", "#E8B45B", "#F0646A", "#B78CFF", "#5CC8E0", "#E6EAF0"]
                AbstractButton {
                    required property string modelData
                    implicitWidth: 20; implicitHeight: 20
                    focusPolicy: Qt.TabFocus
                    Accessible.name: modelData || "The kind's colour"
                    onClicked: p.tint = modelData
                    background: Rectangle { radius: 10; color: modelData || Theme.c.back; border.width: p.tint === modelData ? 2 : 1; border.color: p.tint === modelData || parent.visualFocus ? "white" : Theme.c.control_line
                        Icon { visible: !modelData; anchors.centerIn: parent; name: "x"; font.pixelSize: 10 } }
                }
            }
        }
        ScrollView {
            Layout.fillWidth: true; Layout.leftMargin: 16; Layout.rightMargin: 16; Layout.preferredHeight: 84
            TextArea {
                id: note
                objectName: "marker note"
                placeholderText: "Notes (optional)"; placeholderTextColor: Theme.c.text3
                font.family: Theme.family; font.pixelSize: Theme.sizeBody; color: Theme.c.text; wrapMode: TextArea.Wrap; selectByMouse: true
                selectionColor: Theme.c.accent
                Accessible.name: "Notes"
                KeyNavigation.priority: KeyNavigation.BeforeItem; KeyNavigation.tab: ok
                background: Rectangle { radius: Theme.radius; color: Theme.c.back; border.color: note.activeFocus ? Theme.c.accent : Theme.c.control_line }
            }
        }
        RowLayout {
            Layout.fillWidth: true; Layout.margins: 16; Layout.topMargin: 2
            TextButton { text: "Delete marker"; flat: true; onClicked: { studio.strip.deleteMarker(p.key); p.close() } }
            Item { Layout.fillWidth: true }
            TextButton { text: "Cancel"; onClicked: p.close() }
            TextButton { id: ok; text: "Save"; primary: true; onClicked: p.save() }
        }
    }
}
