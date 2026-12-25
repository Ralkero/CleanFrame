import QtQuick
import QtQuick.Controls.Basic
Rectangle {
    id: t
    color: Theme.c.back
    property real begin: 0
    property real pps: 0         // Points for one second. 0 shows everything.
    readonly property real head: 178
    readonly property real lane: Math.max(50, width - head)
    readonly property real least: lane / Math.max(0.01, studio.duration)
    readonly property real density: Math.max(least, pps)
    readonly property real filmHigh: Math.min(74, Math.max(26, height - 26 - 12 - tracks.count * Theme.d.track))
    property real snapped: -1
    clip: true
    function at(time) { return (time - begin) * density }
    function x_(frame) { return at(studio.timeOf(frame)) }
    function settle() { begin = Math.max(0, Math.min(begin, studio.duration - lane / density)) }
    function zoom(by, x) {
        const time = begin + x / density
        pps = Math.max(least, Math.min(6000, density * by))
        begin = time - x / density
        settle()
    }
    function fit() { pps = 0; begin = 0 }
    function follow() {
        const x = at(studio.time_)
        if (x > lane * 0.98 || x < 0) { begin = studio.time_ - lane * 0.05 / density; settle() }
    }
    Connections { target: studio; function onPositionChanged() { if (studio.playing) t.follow() } function onMediaChanged() { t.fit() } }

    Item {
        id: view
        x: t.head; width: t.lane; height: t.height
        clip: true
        // The ruler: as many ticks as fit.
        readonly property real step: { const w = 110 / t.density; for (const s of [0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600]) if (s >= w) return s; return 1200 }
        readonly property int first: Math.floor(t.begin / step)
        Repeater {
            model: studio.isOpen ? Math.ceil(t.lane / t.density / view.step) + 1 : 0
            Item {
                readonly property real time: (view.first + index) * view.step
                x: t.at(time); height: 24; visible: time <= studio.duration
                Rectangle { y: 14; width: 1; height: 9; color: Theme.c.control_line }
                Words { x: 5; y: 3; color: Theme.c.text2; font.pixelSize: Theme.small; text: view.step < 1 ? studio.clock(parent.time) : Math.floor(parent.time / 60) + ":" + String(Math.round(parent.time % 60)).padStart(2, "0") }
            }
        }
        // The film: one cell for every stretch as wide as a thumbnail.
        Item {
            id: film
            y: 24; width: parent.width; height: t.filmHigh
            readonly property real cell: Math.max(20, height * studio.videoWidth / studio.videoHeight)
            readonly property real grid: cell / t.density
            readonly property int first: Math.floor(t.begin / grid)
            Rectangle { anchors.fill: parent; color: Theme.c.viewport }
            Repeater {
                model: studio.isOpen ? Math.ceil(t.lane / film.cell) + 2 : 0
                Image {
                    // Cells keep their pictures while scrolling, because each stands for a fixed place in the video.
                    readonly property int n: { const c = Math.ceil(t.lane / film.cell) + 2; return film.first + ((index - film.first) % c + c) % c }
                    x: t.at(n * film.grid); width: film.cell; height: film.height
                    visible: n * film.grid < studio.duration
                    asynchronous: true; cache: false; fillMode: Image.PreserveAspectCrop
                    source: visible ? "image://thumbs/" + studio.media + "/" + studio.frameAt(n * film.grid) : ""
                }
            }
        }
        // Finished or not, for all areas together.
        Rectangle { y: film.y + film.height + 2; x: t.at(0); width: studio.duration * t.density; height: 8; color: "transparent"; border.color: Theme.c.control_line }
        Repeater {
            model: studio.coverage
            Rectangle {
                visible: modelData[2] > 1
                x: t.x_(modelData[0]); width: Math.max(1, t.x_(modelData[1]) - x)
                y: film.y + film.height + (modelData[2] === 3 ? 2 : 6); height: modelData[2] === 3 ? 8 : 4
                color: modelData[2] === 3 ? Theme.c.done : Theme.c.warn
            }
        }
        MouseArea {
            id: mouse
            objectName: "timeline"
            anchors.fill: parent
            hoverEnabled: true
            enabled: studio.isOpen
            acceptedButtons: Qt.LeftButton | Qt.MiddleButton
            property real last
            onPressed: e => { last = e.x; if (e.button === Qt.LeftButton) studio.seek(studio.frameAt(t.begin + e.x / t.density)) }
            onPositionChanged: e => {
                if (pressedButtons & Qt.MiddleButton) { t.begin -= (e.x - last) / t.density; t.settle() }
                else if (pressedButtons & Qt.LeftButton) studio.seek(studio.frameAt(t.begin + e.x / t.density))
                last = e.x
            }
            onDoubleClicked: e => { if (e.y < 24 + film.height) t.fit() }
            onWheel: e => {
                const n = (e.angleDelta.y || e.angleDelta.x) / 120
                if (e.modifiers & Qt.ControlModifier) t.zoom(Math.pow(1.25, n), e.x)
                else { t.begin -= n * t.lane * 0.12 / t.density; t.settle() }
            }
        }
        // One track for each area.
        Repeater {
            id: tracks
            model: studio.areaModel
            Item {
                id: row
                required property int index
                required property string name
                required property int start
                required property int stop
                required property bool on
                required property bool locked
                required property bool painted
                required property bool chosen
                required property var runs
                y: film.y + film.height + 14 + index * Theme.d.track; width: view.width; height: Theme.d.track
                Rectangle { anchors.fill: parent; color: row.chosen ? Theme.c.accent_dim : "transparent"; opacity: 0.45 }
                Rectangle { y: parent.height - 1; width: parent.width; height: 1; color: Theme.c.raised }
                Rectangle {
                    id: bar
                    objectName: "bar " + (row.index + 1)
                    x: t.x_(row.start); width: Math.max(3, t.x_(row.stop) - x)
                    y: 3; height: parent.height - 6; radius: 3
                    color: Theme.c.raised; border.color: row.chosen ? Theme.c.accent : Theme.c.control_line
                    opacity: row.on ? 1 : 0.5
                    Repeater {
                        model: row.runs
                        Rectangle { x: t.x_(modelData[0]) - bar.x; width: t.x_(modelData[1]) - t.x_(modelData[0]); y: bar.height - 5; height: 4; color: Theme.c.done }
                    }
                    Words { x: Math.max(6, 6 - bar.x); width: parent.width - 12; height: parent.height - 4; font.pixelSize: Theme.small; text: row.painted ? row.name : row.name + "  ·  nothing painted" }
                    MouseArea {
                        id: grab
                        anchors.fill: parent; anchors.leftMargin: -3; anchors.rightMargin: -3
                        hoverEnabled: true
                        property string what
                        property int from
                        property var was
                        property bool begun
                        function side(x) { return x > width - 8 ? "stop" : x < 8 ? "start" : row.start === 0 && row.stop === studio.frames ? "seek" : "move" }
                        cursorShape: row.locked ? Qt.ArrowCursor : side(mouseX) === "seek" ? Qt.ArrowCursor : side(mouseX) === "move" ? Qt.OpenHandCursor : Qt.SizeHorCursor
                        onWheel: e => e.accepted = false
                        onPressed: e => {
                            studio.choose(row.index)
                            what = side(e.x); begun = false; was = [row.start, row.stop]
                            from = studio.frameAt(t.begin + mapToItem(view, e.x, 0).x / t.density)
                        }
                        onPositionChanged: e => {
                            if (!pressed || row.locked) return
                            const x = mapToItem(view, e.x, 0).x
                            let f = studio.frameAt(t.begin + x / t.density)
                            if (what === "seek") return studio.seek(f)
                            const near = p => !(e.modifiers & Qt.AltModifier) && Math.abs(t.x_(p) - t.x_(f)) < 7
                            t.snapped = -1
                            if (what !== "move") {
                                for (const p of [studio.frame, 0, studio.frames]) if (near(p)) { f = p; t.snapped = p }
                                if (f === was[what === "start" ? 0 : 1]) return
                                if (what === "start") studio.setRange(row.index, Math.min(f, was[1] - 1), was[1], !begun)
                                else studio.setRange(row.index, was[0], Math.max(f, was[0] + 1), !begun)
                            } else {
                                const long = was[1] - was[0], a = Math.max(0, Math.min(studio.frames - long, was[0] + f - from))
                                if (a === row.start) return
                                studio.setRange(row.index, a, a + long, !begun)
                            }
                            begun = true
                        }
                        onReleased: { t.snapped = -1; if (what === "seek") return; if (!begun && what === "move") studio.seek(from) }
                    }
                }
            }
        }
        Rectangle { visible: t.snapped >= 0; x: t.x_(t.snapped); width: 1; height: parent.height; color: Theme.c.warn }
        Rectangle {
            id: head_
            visible: studio.isOpen
            x: t.at(studio.time_) - 1; y: 12; width: 2; height: parent.height; color: Theme.c.accent
            Rectangle { x: -5; width: 12; height: 9; radius: 2; color: Theme.c.accent }
        }
        Rectangle { visible: mouse.containsMouse && !mouse.pressed; x: mouse.mouseX; y: 24; width: 1; height: film.height; color: "#b0ffffff" }
    }
    // Names on the left.
    Rectangle {
        width: t.head; height: t.height; color: Theme.c.panel
        Rectangle { x: parent.width - 1; width: 1; height: parent.height; color: Theme.c.line }
        Words { x: 12; y: 24; height: film.height; text: "Video"; color: Theme.c.text2; font.pixelSize: Theme.small }
        Repeater {
            model: studio.areaModel
            Item {
                required property int index
                required property string name
                required property int percent
                required property bool seen
                required property bool locked
                required property bool chosen
                required property bool painted
                y: film.y + film.height + 14 + index * Theme.d.track; width: t.head; height: Theme.d.track
                Rectangle { anchors.fill: parent; anchors.rightMargin: 1; color: parent.chosen ? Theme.c.accent_dim : "transparent"; opacity: 0.6 }
                TapHandler { onTapped: studio.choose(parent.index) }
                Words { x: 12; width: 84; height: parent.height; text: parent.name; font.weight: parent.chosen ? Font.Medium : Font.Normal }
                Words { x: 96; width: 34; height: parent.height; horizontalAlignment: Text.AlignRight; visible: parent.painted; text: parent.percent + " %"; font.pixelSize: Theme.small; color: Theme.c.text2 }
                IconButton { x: 134; y: 3; size: 20; glyph: parent.seen ? "\ue0ba" : "\ue0bb"; label: (parent.seen ? "Hide " : "Show ") + parent.name; onClicked: studio.flip(parent.index, "visible") }
                IconButton { x: 154; y: 3; size: 20; glyph: parent.locked ? "\ue10b" : "\ue10c"; label: (parent.locked ? "Unlock " : "Lock ") + parent.name; onClicked: studio.flip(parent.index, "locked") }
            }
        }
    }
    // A look at another time, without going there.
    Rectangle {
        parent: root.contentItem
        visible: mouse.containsMouse && !mouse.pressed && mouse.mouseY < 24 + film.height && studio.isOpen
        readonly property int f: visible ? studio.frameAt(t.begin + mouse.mouseX / t.density) : 0
        readonly property point at: visible ? t.mapToItem(root.contentItem, t.head + mouse.mouseX, 0) : Qt.point(0, 0)
        x: Math.max(8, Math.min(root.width - width - 8, at.x - width / 2)); y: at.y - height - 6
        width: 204; height: 152; radius: 6; color: Theme.c.raised; border.color: Theme.c.control_line; z: 50
        Image { x: 6; y: 6; width: 192; height: 108; asynchronous: true; cache: false; retainWhileLoading: true; fillMode: Image.PreserveAspectFit; source: parent.visible ? "image://thumbs/" + studio.media + "/" + parent.f : "" }
        Words { x: 8; y: 120; font.weight: Font.DemiBold; text: studio.clock(studio.timeOf(parent.f)) }
        Words { x: 80; y: 121; font.pixelSize: Theme.small; color: Theme.c.text2; text: "Frame " + (parent.f + 1) }
    }
    Words { anchors.centerIn: parent; visible: !studio.isOpen; text: "Open a video to see its timeline"; color: Theme.c.text3 }
}
