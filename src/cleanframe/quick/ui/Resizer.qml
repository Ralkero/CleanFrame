import QtQuick
// The edge of a panel that can be pulled. ``moved`` gives the distance since the last call.
MouseArea {
    id: r
    property bool vertical: false // The edge of a height rather than a width.
    property real last
    signal moved(real by)
    signal back()
    cursorShape: vertical ? Qt.SizeVerCursor : Qt.SizeHorCursor
    hoverEnabled: true
    preventStealing: true
    onPressed: e => last = vertical ? mapToItem(null, 0, e.y).y : mapToItem(null, e.x, 0).x
    onPositionChanged: e => {
        if (!pressed) return
        const now = vertical ? mapToItem(null, 0, e.y).y : mapToItem(null, e.x, 0).x
        moved(now - last); last = now
    }
    onDoubleClicked: back()
    Rectangle {
        anchors.centerIn: parent
        width: r.vertical ? parent.width : 2; height: r.vertical ? 2 : parent.height
        color: Theme.c.accent; opacity: r.pressed ? 1 : r.containsMouse ? 0.6 : 0
        Behavior on opacity { NumberAnimation { duration: Theme.fast } }
    }
}
