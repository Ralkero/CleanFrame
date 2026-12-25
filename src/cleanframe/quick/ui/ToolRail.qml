import QtQuick
import QtQuick.Layouts
Rectangle {
    id: rail
    readonly property alias list: view
    // On a low screen the lines between the groups go first. If that is not enough, the rail scrolls.
    readonly property int each: Theme.compact ? 29 : 36
    readonly property bool low: height < studio.toolList.length * each + (Theme.compact ? 40 : 56)
    implicitWidth: Theme.d.rail
    color: Theme.c.panel
    Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: Theme.c.line }
    Flickable {
        id: view
        anchors { fill: parent; topMargin: rail.low ? 2 : 6 }
        contentHeight: tools.implicitHeight
        interactive: contentHeight > height
        clip: interactive
        boundsBehavior: Flickable.StopAtBounds
        Follow { view: rail.list }
        function reveal(item) {
            const y = item.mapToItem(tools, 0, 0).y
            contentY = Math.max(0, Math.min(contentHeight - height, Math.max(y + item.height + 4 - height, Math.min(contentY, y - 4))))
        }
        ColumnLayout {
            id: tools
            anchors.horizontalCenter: parent.horizontalCenter
            spacing: Theme.compact ? 1 : 3
            Repeater {
                model: studio.toolList
                ColumnLayout {
                    required property string modelData
                    spacing: 0
                    CmdButton {
                        command: "tool." + modelData
                        onOnChanged: if (on && view.interactive) view.reveal(this)
                        implicitWidth: Theme.d.rail - 12; implicitHeight: Theme.compact ? 28 : 33
                        glyphSize: studio.tokens.icon.tool
                        Rectangle { x: -6; width: 3; height: parent.height - 8; y: 4; radius: 1.5; color: Theme.c.accent; visible: parent.on }
                    }
                    Rectangle { visible: !rail.low && ["hand", "eraser", "lasso", "protect"].includes(modelData); Layout.fillWidth: true; Layout.margins: Theme.compact ? 3 : 5; implicitHeight: 1; color: Theme.c.line }
                }
            }
        }
    }
}
