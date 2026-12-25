import QtQuick
import QtQuick.Shapes
import QtQuick.Window
import CleanFrame 1.0
Item {
    id: v
    readonly property var look: studio.look
    readonly property var hand: studio.hand
    readonly property bool pictureFocus: mouse.activeFocus
    function focusPicture() { mouse.forceActiveFocus() }
    function place() { if (width > 0 && height > 0) look.resize(width, height, Screen.devicePixelRatio) }
    onWidthChanged: place()
    onHeightChanged: place()
    Component.onCompleted: place()
    clip: true
    Rectangle { anchors.fill: parent; color: Theme.c.viewport }
    VideoItem { objectName: "video"; anchors.fill: parent; source: studio }
    MouseArea {
        id: mouse
        objectName: "picture"
        anchors.fill: parent
        hoverEnabled: true
        focus: true
        acceptedButtons: Qt.LeftButton | Qt.MiddleButton | Qt.RightButton
        cursorShape: ({ "none": Qt.BlankCursor, "cross": Qt.CrossCursor, "open hand": Qt.OpenHandCursor, "closed hand": Qt.ClosedHandCursor, "horizontal": Qt.SplitHCursor, "vertical": Qt.SplitVCursor })[hand.pointer] ?? Qt.ArrowCursor
        Accessible.role: Accessible.Graphic
        Accessible.name: "Picture"
        onPressed: e => {
            forceActiveFocus()
            if (e.button === Qt.RightButton && hand.line.length === 0) return
            hand.press(e.x, e.y, e.button, e.modifiers)
        }
        onClicked: e => { if (e.button === Qt.RightButton && hand.active === "" && hand.line.length === 0 && !justClosed) menu.popup(this, e.x, e.y); justClosed = false }
        property bool justClosed: false
        onPositionChanged: e => hand.move(e.x, e.y, e.modifiers)
        onReleased: e => { if (e.button === Qt.RightButton) justClosed = hand.active !== ""; hand.release(e.x, e.y) }
        onCanceled: hand.release(mouseX, mouseY)
        onExited: hand.leave()
        onWheel: e => hand.wheel(e.x, e.y, e.angleDelta.y / 120 || e.angleDelta.x / 120, e.modifiers)
        Rectangle { anchors.fill: parent; color: "transparent"; border.color: Theme.alpha(Theme.c.accent, 0.5); visible: mouse.activeFocus && keyFocus.on }
        QtObject { id: keyFocus; property bool on: false }
    }
    Choices {
        id: menu
        CmdChoice { command: "preview" }
        CmdChoice { command: "preview.frame" }
        Gap {}
        CmdChoice { command: "marker.add" }
        CmdChoice { command: "area.start" }
        CmdChoice { command: "area.stop" }
        Gap {}
        CmdChoice { command: "area.focus" }
        CmdChoice { command: "fit" }
        CmdChoice { command: "actual" }
        CmdChoice { command: "lens" }
        CmdChoice { command: "masks" }
        Gap {}
        CmdChoice { command: "frame.copy" }
        CmdChoice { command: "frame.save" }
        CmdChoice { command: "area.clear" }
    }
    // The brush, exactly where it would paint. Dark and light, so that it shows on every picture.
    Rectangle {
        id: ring
        readonly property rect box: hand.ringBox
        visible: box.width > 0
        x: box.x; y: box.y; width: box.width; height: box.height
        radius: Math.min(width, height) < 5 ? 0 : width / 2
        color: "transparent"
        border.color: hand.ringKind.startsWith("shield") ? studio.likes.color_protect : "white"
        border.width: hand.ringKind.endsWith("off") ? 1 : 1.5
        antialiasing: true
        Rectangle { anchors.fill: parent; anchors.margins: -1; radius: ring.radius ? width / 2 : 0; color: "transparent"; border.color: "#b0000000"; border.width: 1; antialiasing: true }
        Rectangle { visible: ring.width > 26; anchors.centerIn: parent; width: 3; height: 3; radius: 1.5; color: "white"; border.color: "#90000000"; border.width: 0.5 }
        Icon { visible: hand.ringKind.endsWith("off") && ring.width > 40; anchors.centerIn: parent; anchors.verticalCenterOffset: -10; name: "minus"; color: "white"; font.pixelSize: 12 }
    }
    Shape { // The outline that is being drawn.
        anchors.fill: parent
        visible: hand.line.length > 1
        preferredRendererType: Shape.GeometryRenderer
        ShapePath { strokeColor: "#c0000000"; strokeWidth: 3; fillColor: "transparent"; PathPolyline { path: hand.line } }
        ShapePath {
            strokeColor: hand.ringKind.startsWith("shield") ? studio.likes.color_protect : "white"
            strokeWidth: 1.5; strokeStyle: ShapePath.DashLine; dashPattern: [4, 3]
            fillColor: Theme.alpha(hand.ringKind.startsWith("shield") ? studio.likes.color_protect : studio.likes.color_paint, 0.18)
            PathPolyline { path: hand.line }
        }
    }
    Rectangle { visible: hand.tool === "polygon" && hand.line.length > 0; x: visible ? hand.line[0].x - 4 : 0; y: visible ? hand.line[0].y - 4 : 0; width: 8; height: 8; radius: 4; color: "white"; border.color: "black" }
    // The line between original and cleaned.
    Item {
        readonly property bool stack: look.compare === "stack"
        visible: !look.held && (stack || look.compare === "split")
        x: stack ? 0 : look.split * v.width - 1; y: stack ? look.split * v.height - 1 : 0
        width: stack ? v.width : 2; height: stack ? 2 : v.height
        Rectangle { anchors.fill: parent; color: "white"; opacity: 0.85 }
        Rectangle {
            x: parent.stack ? v.width / 2 - 14 : -8; y: parent.stack ? -8 : v.height / 2 - 14
            width: parent.stack ? 28 : 18; height: parent.stack ? 18 : 28; radius: 4; color: Theme.c.raised; border.color: "white"
            Icon { anchors.centerIn: parent; name: "grip-vertical"; rotation: parent.parent.stack ? 90 : 0; font.pixelSize: 13; color: Theme.c.text }
        }
    }
    component Side: Rectangle {
        property alias text: words.text
        width: words.implicitWidth + 14; height: 21; radius: Theme.radius; color: Theme.alpha(Theme.c.back, 0.78)
        Words { id: words; anchors.centerIn: parent; font.pixelSize: Theme.sizeSmall; color: Theme.c.text }
    }
    readonly property string mode: look.held ? "original" : look.compare
    Side { x: 10; y: 10; text: mode === "difference" ? "Difference ×" + look.difference : "Original"; visible: mode !== "cleaned" }
    Side { x: mode === "side" ? v.width / 2 + 10 : mode === "stack" ? 10 : v.width - width - 10; y: mode === "stack" ? v.height - height - 10 : 10; text: "Cleaned"; visible: ["split", "stack", "side"].includes(mode) }
    Rectangle { visible: mode === "side"; x: v.width / 2; width: 1; height: v.height; color: Theme.c.line }
    // The magnifier. Its picture is drawn by the video item; this is the frame around it.
    Item {
        readonly property rect box: look.lensBox
        visible: box.width > 0
        x: box.x; y: box.y; width: box.width; height: box.height
        Rectangle { anchors.fill: parent; anchors.margins: -1; color: "transparent"; border.color: Theme.c.control_line; border.width: 2 }
        Rectangle { anchors.horizontalCenter: parent.horizontalCenter; y: parent.height / 2 - 14; width: 1; height: 9; color: "white" }
        Rectangle { anchors.horizontalCenter: parent.horizontalCenter; y: parent.height / 2 + 5; width: 1; height: 9; color: "white" }
        Rectangle { anchors.verticalCenter: parent.verticalCenter; x: parent.width / 2 - 14; width: 9; height: 1; color: "white" }
        Rectangle { anchors.verticalCenter: parent.verticalCenter; x: parent.width / 2 + 5; width: 9; height: 1; color: "white" }
        Rectangle { // The brush, as large as it is there.
            readonly property real zoomed: hand.isRound && look.zoom > 0 ? ring.width / look.zoom * look.lensPower / Screen.devicePixelRatio : 0
            visible: zoomed > 3 && zoomed < parent.width - 4
            anchors.centerIn: parent; width: zoomed; height: zoomed; radius: zoomed / 2; color: "transparent"; border.color: "white"; antialiasing: true
        }
        Side { anchors { left: parent.left; bottom: parent.bottom; margins: 4 } text: Math.round(look.lensPower * 100) + "%   " + hand.spot }
    }
    Legend { anchors { left: parent.left; bottom: parent.bottom; margins: 10; bottomMargin: mode === "stack" ? 38 : 10 } }
}
