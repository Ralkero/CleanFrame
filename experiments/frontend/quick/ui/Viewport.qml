import QtQuick
import QtQuick.Controls.Basic
import Video
Item {
    id: v
    property string tool: "brush"
    property real brush: 30
    property bool overlay: true
    property bool insist: false
    property real opacity_: 0.55
    property var show: [true, true, true]
    property string mode: "cleaned"
    property bool original: false
    property bool magnifier: false
    property int maskView: 0
    property real zoomTo: 0        // 0 fits the picture.
    property point center: Qt.point(0, 0)
    readonly property real fit: Math.min((width - 14) / studio.videoWidth, (height - 14) / studio.videoHeight)
    readonly property real zoom: zoomTo > 0 ? zoomTo : fit
    readonly property bool hides: studio.state === 3 && mode !== "original" && !original && !insist && !mouse.painting
    property alias mouse: mouse
    clip: true
    function toVideo(x, y) { return Qt.point(center.x + (x - width / 2) / zoom, center.y + (y - height / 2) / zoom) }
    function toItem(p) { return Qt.point((p.x - center.x) * zoom + width / 2, (p.y - center.y) * zoom + height / 2) }
    function fitAll() { zoomTo = 0; center = Qt.point(studio.videoWidth / 2, studio.videoHeight / 2) }
    function zoomAt(x, y, to) {
        const p = toVideo(x, y)
        zoomTo = Math.min(40, Math.max(Math.min(1, fit) * 0.5, to))
        center = Qt.point(p.x - (x - width / 2) / zoom, p.y - (y - height / 2) / zoom)
    }
    Connections { target: studio; function onMediaChanged() { v.fitAll() } }

    Rectangle { anchors.fill: parent; color: Theme.c.viewport }
    VideoItem {
        id: video
        objectName: "video"
        anchors.fill: parent
        visible: studio.isOpen
        source: root.bridge
        zoom: v.zoom; centerX: v.center.x; centerY: v.center.y
        mode: v.original ? "original" : v.mode
        split: 0.5
        maskOpacity: v.overlay && !v.hides && !studio.playing ? v.opacity_ : 0
        show: v.show
        maskView: v.overlay && !v.hides ? v.maskView : 0
    }
    Rectangle {
        visible: studio.isOpen && v.mode === "split" && !v.original
        x: video.split * parent.width - 1; width: 1.5; height: parent.height; color: "white"
        Rectangle { anchors.centerIn: parent; width: 18; height: 18; radius: 9; color: "white"; Icon { anchors.centerIn: parent; glyph: "\ue1c6"; font.pixelSize: 12; color: Theme.c.back } }
    }
    component Tag: Rectangle {
        property alias text: words.text
        width: words.implicitWidth + 14; height: 22; radius: 4; color: Theme.c.back; opacity: 0.88
        Words { id: words; anchors.centerIn: parent; font.pixelSize: Theme.small; font.weight: Font.Medium }
    }
    Tag { x: 10; y: 10; visible: studio.isOpen && (v.original || v.mode !== "cleaned"); text: v.original ? "Original" : v.mode === "difference" ? "Difference" : "Original" }
    Tag { x: parent.width - width - 10; y: 10; visible: studio.isOpen && v.mode === "split" && !v.original; text: "Cleaned" }
    Tag {
        x: 10; y: parent.height - height - 10
        visible: studio.isOpen && !studio.playing && (studio.state === 1 || studio.state === 2) && v.mode !== "original"
        text: studio.state === 2 ? "Some areas are not cleaned here yet" : "Not cleaned here yet, so this is the original"
    }

    MouseArea {
        id: mouse
        objectName: "picture"
        anchors.fill: parent
        enabled: studio.isOpen
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton | Qt.MiddleButton
        property bool painting: false
        property bool panning: false
        property bool splitting: false
        property point last
        property point from
        property bool erasing: false
        cursorShape: panning || v.tool === "hand" ? Qt.OpenHandCursor : v.tool === "rectangle" ? Qt.CrossCursor : containsMouse ? Qt.BlankCursor : Qt.ArrowCursor
        onPressed: e => {
            const p = v.toVideo(e.x, e.y)
            last = Qt.point(e.x, e.y); from = p
            if (e.button === Qt.MiddleButton || v.tool === "hand") { panning = true; return }
            if (v.mode === "split" && Math.abs(e.x - video.split * width) < 10) { splitting = true; return }
            if (!studio.beginStroke()) return
            erasing = (v.tool === "erase") !== !!(e.modifiers & Qt.ControlModifier)
            painting = true
            if (v.tool !== "rectangle") studio.stroke([[p.x - 0.5, p.y - 0.5]], v.brush, erasing)
        }
        onPositionChanged: e => {
            const now = Qt.point(e.x, e.y), p = v.toVideo(e.x, e.y)
            if (panning) { v.zoomTo = v.zoom; v.center = Qt.point(v.center.x - (now.x - last.x) / v.zoom, v.center.y - (now.y - last.y) / v.zoom) }
            else if (splitting) video.split = Math.min(1, Math.max(0, e.x / width))
            else if (painting && v.tool !== "rectangle") { const a = v.toVideo(last.x, last.y); studio.stroke([[a.x - 0.5, a.y - 0.5], [p.x - 0.5, p.y - 0.5]], v.brush, erasing) }
            last = now
        }
        onReleased: e => {
            if (painting) {
                const p = v.toVideo(e.x, e.y)
                if (v.tool === "rectangle") studio.rectangle(from.x, from.y, p.x, p.y, erasing); else studio.endStroke()
            }
            painting = panning = splitting = false
        }
        onWheel: e => {
            const n = e.angleDelta.y / 120
            if (e.modifiers & Qt.ShiftModifier) v.brush = Math.max(1, Math.min(600, Math.round(v.brush * Math.pow(1.15, n || e.angleDelta.x / 120) + Math.sign(n))))
            else v.zoomAt(e.x, e.y, v.zoom * Math.pow(1.2, n))
        }
    }
    Rectangle {
        visible: mouse.painting && v.tool === "rectangle"
        readonly property point a: v.toItem(mouse.from)
        x: Math.min(a.x, mouse.mouseX); y: Math.min(a.y, mouse.mouseY)
        width: Math.abs(mouse.mouseX - a.x); height: Math.abs(mouse.mouseY - a.y)
        color: "transparent"; border.color: "white"; border.width: 1.5
    }
    Item {
        visible: mouse.containsMouse && (v.tool === "brush" || v.tool === "erase") && !mouse.panning && studio.isOpen
        x: mouse.mouseX; y: mouse.mouseY
        component Ring: Rectangle { property real d; x: -d / 2; y: -d / 2; width: d; height: d; radius: d / 2; color: "transparent" }
        Ring { d: v.brush * v.zoom + 2; border.color: "#a0000000"; border.width: 1.5 }
        Ring { d: v.brush * v.zoom; border.color: "white"; border.width: 1.5 }
        Ring { d: (v.brush + 2 * studio.settings.expand) * v.zoom; border.color: Theme.c.expand; border.width: 1; opacity: 0.8; visible: studio.settings.expand !== 0 && d > 0 }
    }
    Rectangle {
        id: lens
        visible: v.magnifier && mouse.containsMouse && studio.isOpen
        width: 200; height: 200; border.color: Theme.c.control_line; color: "black"
        x: mouse.mouseX + 226 > parent.width ? mouse.mouseX - 226 : mouse.mouseX + 26
        y: mouse.mouseY + 226 > parent.height ? mouse.mouseY - 226 : mouse.mouseY + 26
        Loader {
            anchors.fill: parent; anchors.margins: 1
            active: lens.visible
            sourceComponent: VideoItem {
                source: root.bridge
                readonly property point at: v.toVideo(mouse.mouseX, mouse.mouseY)
                zoom: 4; centerX: at.x; centerY: at.y; mode: video.mode; maskOpacity: video.maskOpacity; show: v.show
            }
        }
    }
    Column {
        anchors.centerIn: parent
        visible: !studio.isOpen
        spacing: 10
        Icon { anchors.horizontalCenter: parent.horizontalCenter; glyph: "\ue0d0"; font.pixelSize: 34 }
        Words { anchors.horizontalCenter: parent.horizontalCenter; text: "Drop a video or project here"; font.pixelSize: 16; font.weight: Font.DemiBold }
        Words { anchors.horizontalCenter: parent.horizontalCenter; text: "The original file is never changed. Nothing leaves this computer."; color: Theme.c.text2 }
        TextButton { anchors.horizontalCenter: parent.horizontalCenter; primary: true; glyph: "\ue247"; text: "Open video or project"; onClicked: root.openFile() }
    }
}
