import QtQuick
import CleanFrame 1.0
// The whole video in a strip while the timeline shows a part of it. Drag the window to move, its edges to zoom.
Item {
    id: o
    objectName: "overview"
    readonly property var line: studio.strip
    readonly property real begin: line.begin
    readonly property real share: Math.min(1, line.share)
    readonly property real least: 10 // Points, so that it can be caught.
    readonly property real wide: Math.max(least, width * share)
    readonly property real edge: Math.max(0, Math.min(width - wide, width * (begin + share / 2) - wide / 2))
    OverviewCanvas { anchors.fill: parent; source: studio }
    Rectangle { width: o.edge; height: parent.height; color: Theme.alpha(Theme.c.back, 0.55) }
    Rectangle { x: o.edge + o.wide; width: parent.width - x; height: parent.height; color: Theme.alpha(Theme.c.back, 0.55) }
    Rectangle {
        objectName: "overview window"
        x: o.edge; width: o.wide; height: parent.height
        radius: 2; color: Theme.alpha(Theme.c.text, area.shape === "move" ? 0.12 : 0.05)
        border.color: area.containsMouse || area.pressed ? Theme.c.text : Theme.c.text2; border.width: 1
    }
    Rectangle { readonly property real there: { line.render; return line.renderAt >= 0 ? line.shareOf(line.renderAt) : -1 } visible: there >= 0; x: Math.round(there * o.width) - 0.5; width: 1.5; height: parent.height; color: Theme.c.busy }
    Rectangle { x: Math.round(line.headShare * o.width) - 0.5; width: 1.5; height: parent.height; color: Theme.c.text }
    MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        property string shape: at(mouseX)
        property string doing
        property real from
        property var was
        cursorShape: (doing || shape) === "move" ? (pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor) : (doing || shape) === "" ? Qt.PointingHandCursor : Qt.SplitHCursor
        Accessible.name: "Overview of the whole video"
        function at(x) {
            const grip = Math.min(6, o.wide / 4)
            return Math.abs(x - o.edge) <= grip ? "left" : Math.abs(x - o.edge - o.wide) <= grip ? "right" : x > o.edge && x < o.edge + o.wide ? "move" : ""
        }
        onPressed: e => {
            forceActiveFocus()
            doing = at(e.x)
            if (doing === "") { line.scrollTo(e.x / o.width - o.share / 2); doing = "move" }
            from = e.x; was = { begin: o.begin, share: o.share }
        }
        onPositionChanged: e => {
            if (!pressed) return
            const by = (e.x - from) / o.width
            if (doing === "move") line.scrollTo(was.begin + by)
            else if (doing === "left") line.spread(Math.max(0, Math.min(was.begin + was.share - 1e-6, was.begin + by)), was.begin + was.share)
            else line.spread(was.begin, Math.min(1, Math.max(was.begin + 1e-6, was.begin + was.share + by)))
        }
        onReleased: doing = ""
        onCanceled: doing = ""
        onDoubleClicked: line.fit()
        onWheel: e => line.wheel(-1, 0, e.angleDelta.x / 120, e.angleDelta.y / 120, e.modifiers)
    }
}
