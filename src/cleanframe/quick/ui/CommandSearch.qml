import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
// Ctrl+K: type a few letters of anything CleanFrame can do.
Sheet {
    id: p
    width: Math.min(600, parent.width - 40); height: Math.min(460, parent.height - 60)
    y: Math.max(20, parent.height * 0.12)
    property var found: []
    onAboutToShow: { box.text = ""; found = studio.cmd.find(""); list.currentIndex = 0 }
    function use(i) { const c = found[i]; if (c && !c.why) { close(); studio.cmd.run(c.id) } }
    contentItem: ColumnLayout {
        spacing: 0
        RowLayout {
            Layout.fillWidth: true; Layout.margins: 10
            Icon { name: "search"; Layout.leftMargin: 6 }
            TextField {
                id: box
                focus: true // From the first moment, so that no letter is lost while the panel appears.
                objectName: "command search"
                Layout.fillWidth: true
                font.family: Theme.family; font.pixelSize: 15; color: Theme.c.text
                placeholderText: "What do you want to do?"; placeholderTextColor: Theme.c.text3
                Accessible.name: "Search commands"
                background: null
                onTextChanged: { p.found = studio.cmd.find(text); list.currentIndex = 0 }
                Keys.onDownPressed: list.currentIndex = Math.min(list.count - 1, list.currentIndex + 1)
                Keys.onUpPressed: list.currentIndex = Math.max(0, list.currentIndex - 1)
                onAccepted: p.use(list.currentIndex)
            }
        }
        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.c.line }
        ListView {
            id: list
            Layout.fillWidth: true; Layout.fillHeight: true; Layout.margins: 5
            clip: true; model: p.found
            boundsBehavior: Flickable.StopAtBounds
            highlightMoveDuration: 0
            ScrollBar.vertical: Bar {}
            delegate: Rectangle {
                id: r
                required property var modelData
                required property int index
                width: list.width; height: Theme.row + 1; radius: Theme.radius
                color: ListView.isCurrentItem ? Theme.c.accent_dim : over.hovered ? Theme.c.raised : "transparent"
                Accessible.role: Accessible.ListItem; Accessible.name: modelData.title; Accessible.description: modelData.why
                HoverHandler { id: over }
                TapHandler { onTapped: p.use(r.index) }
                Icon { x: 10; width: 16; height: parent.height; name: modelData.on ? "check" : modelData.icon; font.pixelSize: 14; color: modelData.on ? Theme.c.accent : Theme.c.text2; opacity: modelData.why ? 0.5 : 1 }
                Words { id: t; x: 36; height: parent.height; width: Math.min(implicitWidth, parent.width - 220); text: modelData.title; color: modelData.why ? Theme.c.text3 : Theme.c.text }
                Words { anchors { left: t.right; leftMargin: 10; right: k.left; rightMargin: 8 } height: parent.height; text: modelData.why || modelData.group; color: modelData.why ? Theme.c.warn : Theme.c.text3; font.pixelSize: Theme.sizeSmall }
                Words { id: k; anchors { right: parent.right; rightMargin: 12 } height: parent.height; text: modelData.keys; color: Theme.c.text2; font.pixelSize: Theme.sizeSmall }
            }
            Words { visible: list.count === 0; anchors.centerIn: parent; text: "Nothing found"; color: Theme.c.text3 }
        }
    }
}
