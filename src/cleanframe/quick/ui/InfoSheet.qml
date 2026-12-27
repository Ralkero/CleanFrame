import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
// What is known about the open video and its project.
Sheet {
    id: p
    width: Math.min(560, parent.width - 40); height: Math.min(all.implicitHeight, parent.height - 40)
    property var parts: []
    onAboutToShow: parts = studio.facts()
    contentItem: ColumnLayout {
        id: all
        spacing: 0
        RowLayout {
            Layout.fillWidth: true; Layout.margins: 8; Layout.leftMargin: 18
            Words { text: studio.media.title; font.pixelSize: Theme.sizeTitle; font.weight: Font.DemiBold; Layout.fillWidth: true; elide: Text.ElideMiddle }
            IconButton { glyph: "x"; label: "Close information"; onClicked: p.close() }
        }
        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.c.line }
        Flickable {
            id: flick
            Layout.fillWidth: true; Layout.fillHeight: true; Layout.preferredHeight: rows.implicitHeight + 28
            contentHeight: rows.implicitHeight + 28; clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: Bar {}
            ColumnLayout {
                id: rows
                x: 18; y: 10; width: flick.width - 36
                spacing: 4
                Repeater {
                    model: p.parts
                    ColumnLayout {
                        id: part
                        required property var modelData
                        required property int index
                        Layout.fillWidth: true; Layout.topMargin: index ? 12 : 0
                        spacing: 3
                        Heading { text: part.modelData.title; color: Theme.c.accent }
                        Repeater {
                            model: part.modelData.rows
                            RowLayout {
                                required property var modelData
                                Layout.fillWidth: true; spacing: 12
                                Words { text: modelData.name; color: Theme.c.text2; Layout.preferredWidth: 120; Layout.alignment: Qt.AlignTop }
                                Words { text: modelData.value; Layout.fillWidth: true; wrapMode: Text.WrapAnywhere; elide: Text.ElideNone; lineHeight: 1.15 }
                            }
                        }
                    }
                }
            }
        }
        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.c.line }
        RowLayout {
            Layout.fillWidth: true; Layout.margins: 12
            TextButton { command: "reveal source"; text: "Show the video"; }
            TextButton { visible: studio.media.project; text: "Show the project"; glyph: "folder-open"; onClicked: studio.revealProject() }
            Item { Layout.fillWidth: true }
            TextButton { command: "storage"; text: "Storage…"; onClicked: p.close() }
        }
    }
}
