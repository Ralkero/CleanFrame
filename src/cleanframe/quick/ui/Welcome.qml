import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
Rectangle {
    id: w
    color: Theme.c.viewport
    readonly property bool loading: studio.status.loading !== ""
    readonly property bool two: width > 820 && studio.files.files.length > 0
    RowLayout {
        anchors.centerIn: parent
        width: Math.min(parent.width - 48, two ? 900 : 460)
        height: Math.min(parent.height - 40, 420)
        spacing: 36
        ColumnLayout {
            Layout.preferredWidth: 400; Layout.fillWidth: !w.two; Layout.alignment: w.two ? Qt.AlignTop : Qt.AlignVCenter
            spacing: 12
            Image { source: "../../ui/app.png"; sourceSize: Qt.size(112, 112); Layout.preferredWidth: 56; Layout.preferredHeight: 56 }
            Words { text: w.loading ? "Opening " + studio.status.loading : "Drop a video here"; font.pixelSize: studio.tokens.type.big; font.weight: Font.DemiBold; Layout.fillWidth: true; elide: Text.ElideMiddle }
            Words { text: w.loading ? "Every frame is listed once, so that times are exact later." : "Remove burnt-in text, watermarks and other things from it. Everything happens on this computer, and the original file is never changed."; color: Theme.c.text2; wrapMode: Text.Wrap; Layout.fillWidth: true; lineHeight: 1.25 }
            Item {
                Layout.fillWidth: true; implicitHeight: Theme.control + 6
                RowLayout {
                    visible: !w.loading
                    spacing: 8
                    TextButton { command: "open"; text: "Open video or project"; primary: true; implicitHeight: Theme.control + 6 }
                    TextButton { visible: studio.status.recoverable; command: "recover"; text: "Recover unsaved work"; implicitHeight: Theme.control + 6 }
                }
                Rectangle { visible: w.loading; width: parent.width; height: 3; radius: 1.5; anchors.verticalCenter: parent.verticalCenter; color: Theme.c.control_line; clip: true
                    Rectangle { width: parent.width * 0.3; height: 3; radius: 1.5; color: Theme.c.accent; SequentialAnimation on x { running: w.loading; loops: Animation.Infinite; NumberAnimation { from: -120; to: 460; duration: 1200 } } }
                }
            }
            TextButton { visible: studio.status.setup; command: "setup"; text: "Set up the AI engine"; glyph: "wand-sparkles" }
            Words { text: "Version " + studio.status.version + "   ·   Ctrl+K finds every command"; color: Theme.c.text3; font.pixelSize: Theme.sizeSmall }
        }
        ColumnLayout {
            visible: w.two
            Layout.fillWidth: true; Layout.fillHeight: true
            spacing: 4
            Heading { text: "Recent"; Layout.leftMargin: 10 }
            ListView {
                id: list
                Layout.fillWidth: true; Layout.fillHeight: true
                model: studio.files.files
                clip: true; spacing: 1
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: Bar {}
                delegate: AbstractButton {
                    id: r
                    required property var modelData
                    width: list.width; implicitHeight: 42
                    focusPolicy: Qt.TabFocus
                    objectName: "recent " + modelData.name
                    Accessible.name: modelData.name
                    onClicked: studio.open(modelData.path)
                    background: Rectangle { radius: Theme.radius; color: r.hovered ? Theme.c.raised : "transparent"; border.color: Theme.c.accent; border.width: r.visualFocus ? 1 : 0 }
                    contentItem: Item {
                        opacity: modelData.there ? 1 : 0.5
                        Icon { x: 6; height: parent.height; name: modelData.project ? "layers" : "file-video"; font.pixelSize: 18; color: modelData.project ? Theme.c.accent : Theme.c.text2 }
                        Words { x: 34; y: 1; width: parent.width - 34 - buttons.width - 8; text: modelData.name; elide: Text.ElideMiddle; font.weight: Font.Medium }
                        Words { x: 34; y: 18; width: parent.width - 34 - buttons.width - 8; text: (modelData.there ? modelData.when : "Not there any more") + "   " + modelData.folder; color: Theme.c.text3; font.pixelSize: Theme.sizeSmall; elide: Text.ElideMiddle }
                        Row {
                            id: buttons
                            anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                            opacity: r.hovered || modelData.pinned || r.visualFocus ? 1 : 0
                            IconButton { glyph: modelData.pinned ? "pin-off" : "pin"; glyphSize: 14; label: modelData.pinned ? "Do not keep at the top" : "Keep at the top"; on: modelData.pinned; onClicked: studio.files.pin(modelData.path) }
                            IconButton { visible: r.hovered; glyph: "x"; glyphSize: 14; label: "Take off this list"; onClicked: studio.files.forget(modelData.path) }
                        }
                    }
                }
            }
        }
    }
}
