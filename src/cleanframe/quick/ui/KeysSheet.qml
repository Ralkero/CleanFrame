import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
Sheet {
    id: p
    width: Math.min(860, parent.width - 40); height: Math.min(680, parent.height - 40)
    contentItem: ColumnLayout {
        spacing: 0
        RowLayout {
            Layout.fillWidth: true; Layout.margins: 8; Layout.leftMargin: 18
            Words { text: "Keyboard shortcuts"; font.pixelSize: Theme.sizeTitle; font.weight: Font.DemiBold; Layout.fillWidth: true }
            IconButton { glyph: "x"; label: "Close shortcuts"; onClicked: p.close() }
        }
        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.c.line }
        Flickable {
            id: flick
            Layout.fillWidth: true; Layout.fillHeight: true; Layout.margins: 6
            contentHeight: flow.implicitHeight + 20; clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: Bar {}
            Row {
                id: flow
                x: 12; y: 8; spacing: 26
                Repeater {
                    model: 2
                    Column {
                        required property int index
                        spacing: 14; width: (flick.width - 60) / 2
                        Repeater {
                            model: studio.cmd.keyList.filter((g, i) => [0, 1, 2, 3, 4, 10].includes(i) === (index === 0))
                            Column {
                                id: group
                                required property var modelData
                                width: parent.width; spacing: 2
                                Heading { text: group.modelData.group; color: Theme.c.accent; height: 20 }
                                Repeater {
                                    model: group.modelData.rows
                                    Item {
                                        required property var modelData
                                        width: group.width; height: Math.max(19, about.implicitHeight + 3)
                                        Words { width: 156; height: parent.height; text: modelData.keys; color: Theme.c.text2; font.pixelSize: Theme.sizeSmall }
                                        Words { id: about; x: 162; width: parent.width - 162; height: parent.height; text: modelData.title.replace("…", ""); wrapMode: Text.Wrap }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
