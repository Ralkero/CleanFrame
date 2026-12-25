import QtQuick
import QtQuick.Layouts
Rectangle {
    implicitWidth: Theme.d.rail
    color: Theme.c.panel
    Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: Theme.c.line }
    ColumnLayout {
        anchors { top: parent.top; topMargin: 6; horizontalCenter: parent.horizontalCenter }
        spacing: Theme.compact ? 1 : 3
        Repeater {
            model: studio.toolList
            ColumnLayout {
                required property string modelData
                spacing: 0
                CmdButton {
                    command: "tool." + modelData
                    implicitWidth: Theme.d.rail - 12; implicitHeight: Theme.compact ? 28 : 33
                    glyphSize: studio.tokens.icon.tool
                    Rectangle { x: -6; width: 3; height: parent.height - 8; y: 4; radius: 1.5; color: Theme.c.accent; visible: parent.on }
                }
                Rectangle { visible: ["hand", "eraser", "lasso", "protect"].includes(modelData); Layout.fillWidth: true; Layout.margins: Theme.compact ? 3 : 5; implicitHeight: 1; color: Theme.c.line }
            }
        }
    }
}
