import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import CleanFrame 1.0
// Transport controls and the timeline.
Rectangle {
    id: panel
    property bool bare: false // Only the transport controls.
    property real most: 500
    readonly property var time: studio.time
    readonly property var line: studio.strip
    readonly property var lanes: line.layout
    readonly property bool shown: studio.likes.show_timeline && !bare
    readonly property real wanted: Theme.windowHeight < 460 ? 80 : Math.max(92, Math.min(studio.likes.timeline_height, most, Theme.windowHeight < 680 ? 118 : 2000))
    implicitHeight: bar.height + (shown ? wanted : 0) + 1
    color: Theme.c.panel
    Rectangle { width: parent.width; height: 1; color: Theme.c.line }
    Resizer { z: 5; y: -3; width: parent.width; height: 7; vertical: true; enabled: panel.shown; onMoved: by => studio.likes.timeline_height = Math.max(92, Math.min(panel.most, panel.wanted - by)); onBack: studio.likes.timeline_height = 208 }
    // -- transport
    Item {
        id: bar
        y: 1
        width: parent.width; height: Theme.d.transport
        readonly property bool wide: width > 1180
        RowLayout {
            anchors { left: parent.left; leftMargin: Theme.pad; verticalCenter: parent.verticalCenter }
            spacing: 5
            TimeBox {
                id: now
                objectName: "time"
                label: "Current time"
                value: time.timeText
                implicitWidth: 96; implicitHeight: Theme.control + 1
                font.pixelSize: studio.tokens.type.time - (Theme.compact ? 2 : 0); font.weight: Font.Medium
                onEntered: t => studio.go(t)
                Connections { target: studio; function onTimeWanted() { now.forceActiveFocus() } }
                HoverHandler { id: overTime }
                Tip { visible: overTime.hovered && !now.activeFocus; text: "Type a time such as 1:23.5, or a frame such as f120"; keys: "Ctrl+G" }
            }
            Told { text: "/ " + time.lengthText; color: Theme.c.text2; font.pixelSize: Theme.sizeSmall; visible: bar.width > 860 }
            Divider {}
            Words { text: "Frame"; color: Theme.c.text2; font.pixelSize: Theme.sizeSmall; visible: bar.wide }
            NumberBox { label: "Frame"; number: time.frame + 1; from: 1; to: Math.max(1, time.frames); implicitWidth: 62; onEdited: v => time.seek(Math.round(v) - 1) }
            Told { text: "of " + time.frames.toLocaleString(Qt.locale(), "f", 0); color: Theme.c.text2; font.pixelSize: Theme.sizeSmall; visible: bar.width > 1020 }
        }
        RowLayout {
            anchors.centerIn: parent
            spacing: 1
            CmdButton { command: "preview.previous"; visible: bar.wide }
            CmdButton { command: "first" }
            IconButton { glyph: "rewind"; label: "Back"; onClicked: backMenu.popup(this, 0, -backMenu.height - 4); visible: bar.width > 1080
                Choices { id: backMenu; CmdChoice { command: "back 1" } CmdChoice { command: "back 5" } CmdChoice { command: "back 10" } Gap {} CmdChoice { command: "preview.previous" } CmdChoice { command: "marker.previous" } CmdChoice { command: "scene.previous" } CmdChoice { command: "unfinished.previous" } CmdChoice { command: "edge.previous" } } }
            CmdButton { command: "frame.back"; autoRepeat: true }
            IconButton {
                implicitWidth: Theme.control + 12; implicitHeight: Theme.control + 3
                glyph: time.isPlaying ? "pause" : "play"; glyphSize: 19; label: time.isPlaying ? "Pause" : "Play"; keys: "Space"
                tint: Theme.c.text
                objectName: "play"
                onClicked: studio.cmd.run("play")
            }
            CmdButton { command: "frame.forward"; autoRepeat: true }
            IconButton { glyph: "fast-forward"; label: "Forward"; onClicked: nextMenu.popup(this, 0, -nextMenu.height - 4); visible: bar.width > 1080
                Choices { id: nextMenu; CmdChoice { command: "forward 1" } CmdChoice { command: "forward 5" } CmdChoice { command: "forward 10" } Gap {} CmdChoice { command: "preview.next" } CmdChoice { command: "marker.next" } CmdChoice { command: "scene.next" } CmdChoice { command: "unfinished.next" } CmdChoice { command: "edge.next" } } }
            CmdButton { command: "last" }
            CmdButton { command: "preview.next"; visible: bar.wide }
            Divider {}
            Drop {
                flat: true; label: "Speed"; tip: "How fast to play"
                choices: time.rates.map(r => ({ id: r, name: r + "×" }))
                current: time.rate
                onChosen: r => time.setSpeed(r)
            }
            IconButton {
                glyph: studio.likes.loop === "off" ? "arrow-right" : "repeat"
                label: (time.loops.find(l => l.id === studio.likes.loop) || {}).name || ""
                on: studio.likes.loop !== "off"
                objectName: "loop"
                onClicked: loopMenu.popup(this, 0, -loopMenu.height - 4)
                Choices {
                    id: loopMenu
                    CmdChoice { command: "loop.off" }
                    CmdChoice { command: "loop.preview" }
                    CmdChoice { command: "loop.area" }
                    CmdChoice { command: "loop.custom"; title: "Repeat the loop range" + (line.loopText ? ", " + line.loopText : "") }
                    CmdChoice { command: "loop.part" }
                    CmdChoice { command: "loop.video" }
                    Gap {}
                    CmdChoice { command: "range.start" }
                    CmdChoice { command: "range.stop" }
                    CmdChoice { command: "range.area" }
                    CmdChoice { command: "range.preview" }
                    CmdChoice { command: "range.off" }
                }
            }
            Divider {}
            IconButton {
                id: speaker
                objectName: "speaker"
                readonly property var ear: studio.sound.now
                glyph: ear.icon || ""
                enabled: ear.has || !studio.media.open
                tint: ear.muted || ear.state === "device" || ear.state === "damaged" ? Theme.c.warn : Theme.c.text2
                label: ear.problem || (ear.muted ? "Sound is off, " : "Sound on, ") + ear.percent
                keys: "Shift+M"
                onClicked: studio.cmd.run("mute")
                WheelHandler { onWheel: e => studio.cmd.run(e.angleDelta.y > 0 ? "volume.up" : "volume.down") }
            }
            Track { objectName: "volume"; label: "Volume"; visible: bar.width > 1240; enabled: speaker.enabled; implicitWidth: 72; value: speaker.ear.volume; onMoved: studio.sound.setVolume(value)
                HoverHandler { id: overVolume }
                Tip { visible: overVolume.hovered || parent.pressed; text: "Volume " + speaker.ear.percent } }
            IconButton { id: soundMore; objectName: "sound settings"; glyph: "chevron-down"; glyphSize: 13; implicitWidth: 18; label: "Sound track, output and volume"; onClicked: soundPanel.open()
                SoundPanel { id: soundPanel; x: soundMore.width / 2 - width / 2; y: -height - 6 } }
        }
        RowLayout {
            anchors { right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter }
            spacing: 2
            CmdButton { command: "marker.add" }
            IconButton {
                glyph: "chevron-down"; glyphSize: 13; implicitWidth: 18; label: "Markers"
                onClicked: markerMenu.popup(this, width - markerMenu.width, -markerMenu.height - 4)
                Choices {
                    id: markerMenu
                    Instantiator {
                        model: line.markers.slice(0, 14)
                        delegate: Choice { required property var modelData; text: modelData.title; note: modelData.time; dot: modelData.tint; onTriggered: time.seek(modelData.frame) }
                        onObjectAdded: (i, o) => markerMenu.insertItem(i, o)
                        onObjectRemoved: (i, o) => markerMenu.removeItem(o)
                    }
                    Choice { enabled: false; visible: line.markers.length === 0; text: "No markers yet" }
                    Gap {}
                    Choices { title: "Mark this frame as"; CmdChoice { command: "marker.review"; title: "Review" } CmdChoice { command: "marker.artifact"; title: "Artifact" } CmdChoice { command: "marker.residue"; title: "Residual text" } CmdChoice { command: "marker.scene"; title: "Scene transition" } CmdChoice { command: "marker.approved"; title: "Approved" } CmdChoice { command: "marker.fix"; title: "Needs correction" } }
                    CmdChoice { command: "marker.previous" }
                    CmdChoice { command: "marker.next" }
                }
            }
            CmdButton { command: "snap" }
            CmdButton { command: "follow"; visible: bar.width > 1100 }
            Divider {}
            CmdButton { command: "line.out"; visible: panel.shown }
            Track { visible: panel.shown && bar.width > 900; label: "Timeline zoom"; plain: true; implicitWidth: bar.wide ? 110 : 64; value: line.level; onMoved: line.level = value }
            CmdButton { command: "line.in"; visible: panel.shown }
            CmdButton { command: "line.fit"; visible: panel.shown }
        }
    }
    // -- the timeline
    Item {
        id: body
        visible: panel.shown
        y: bar.height + 1
        width: parent.width; height: panel.wanted
        readonly property real head: Theme.compact ? 118 : 148
        Rectangle { width: parent.width; height: 1; color: Theme.c.soft_line; z: 2 }
        Item { // Names of what is in each row.
            width: body.head; height: parent.height - rail.height - 2
            clip: true
            component Label: Words { x: Theme.pad; width: body.head - x - 6; font.pixelSize: Theme.sizeSmall; color: Theme.c.text2 }
            Label { y: 0; height: lanes.ruler; text: line.partText ? "Export range" : studio.media.rate; color: line.partText ? Theme.c.range : Theme.c.text2 }
            Label { y: lanes.ruler; height: lanes.flags; text: studio.scenes.searching ? studio.scenes.text : line.loopText ? "Loop " + line.loopText : line.markers.length ? "Markers" : ""; color: line.loopText && studio.likes.loop === "custom" ? Theme.c.accent : Theme.c.text2 }
            Label { visible: lanes.high > 14; y: lanes.film; height: Math.min(20, lanes.high); text: "Video" }
            Label { visible: lanes.high > 44; y: lanes.film + lanes.high - 20; height: 18; text: studio.jobs.coverage.short; color: Theme.c.text3 }
            Item { // The waveform's name, and its lower edge to pull.
                visible: lanes.waveHigh > 0
                y: lanes.wave; width: parent.width; height: lanes.waveHigh
                HoverHandler { id: overWave }
                Label { width: body.head - x - 24; height: Math.min(20, parent.height); text: (studio.sound.tracks.find(t => t.id === studio.sound.current) || {}).name || "Sound" }
                IconButton { visible: overWave.hovered; anchors { right: parent.right; rightMargin: 3 } implicitWidth: 18; implicitHeight: Math.min(20, parent.height); glyph: "x"; glyphSize: 12; label: "Hide the waveform"; keys: "W"; focusPolicy: Qt.NoFocus; onClicked: studio.cmd.run("wave") }
            }
            Item {
                y: lanes.tracks; width: parent.width; height: Math.max(0, parent.height - y)
                clip: true
                Repeater {
                    model: studio.paint.model
                    AbstractButton {
                        id: track
                        required property int index
                        required property var model
                        readonly property bool making: line.render.row === index
                        visible: !lanes.single || model.chosen
                        y: (lanes.single ? 0 : index) * lanes.row - lanes.up
                        width: body.head; height: lanes.row
                        objectName: "track " + index
                        Accessible.name: model.name
                        onClicked: studio.paint.select(index)
                        onDoubleClicked: { studio.paint.select(index); studio.cmd.run("area.rename") }
                        background: Rectangle { border.color: Theme.c.accent; border.width: track.visualFocus ? 1.5 : 0; color: track.model.chosen ? Theme.alpha(Theme.c.accent, 0.16) : track.hovered ? Theme.c.raised : "transparent"; Rectangle { width: 3; height: parent.height - 1; color: track.model.tint; opacity: track.model.on ? 1 : 0.4 } Rectangle { y: parent.height - 1; width: parent.width; height: 1; color: Theme.c.soft_line } }
                        contentItem: Item {
                            Words { x: Theme.pad; width: parent.width - x - icons.width - 6; height: parent.height; text: track.making ? line.render.name : track.model.name; font.pixelSize: Theme.sizeSmall; color: track.making ? Theme.c.busy : track.model.on ? Theme.c.text : Theme.c.text3 }
                            Row {
                                id: icons
                                anchors { right: parent.right; rightMargin: 3; verticalCenter: parent.verticalCenter }
                                component Tiny: IconButton { implicitWidth: 18; implicitHeight: Math.min(20, lanes.row - 2); glyphSize: 12; focusPolicy: Qt.NoFocus }
                                Tiny { visible: track.hovered || !track.model.on; glyph: "power"; tint: track.model.on ? Theme.c.text2 : Theme.c.warn; label: track.model.on ? "Switch off: previews and exports leave this area out" : "Switch on: previews and exports clean this area again"; onClicked: studio.paint.flip(track.index, "on") }
                                Tiny { visible: track.hovered || !track.model.seen; glyph: track.model.seen ? "eye" : "eye-off"; label: track.model.seen ? "Hide its paint. Only what you see here changes, not the result" : "Show its paint. It is cleaned either way"; onClicked: studio.paint.flip(track.index, "seen") }
                                Tiny { visible: track.hovered || track.model.locked; glyph: track.model.locked ? "lock" : "lock-open"; tint: track.model.locked ? Theme.c.accent : Theme.c.text2; label: track.model.locked ? "Unlock, so that it can be changed again" : "Lock against changes by accident. It is still cleaned"; onClicked: studio.paint.flip(track.index, "locked") }
                            }
                        }
                    }
                }
            }
        }
        Rectangle { x: body.head; width: 1; height: parent.height; color: Theme.c.line }
        Item {
            id: field
            x: body.head + 1; width: parent.width - x; height: parent.height - rail.height - 2
            function place() { if (width > 10 && height > 10) line.resize(width, height) }
            onWidthChanged: place()
            onHeightChanged: place()
            clip: true
            TimeCanvas { id: canvas; objectName: "timeline"; anchors.fill: parent; source: studio }
            MouseArea {
                anchors.fill: parent
                hoverEnabled: true
                acceptedButtons: Qt.LeftButton | Qt.MiddleButton | Qt.RightButton
                property string shape: "arrow"
                cursorShape: ({ "horizontal": Qt.SplitHCursor, "open hand": Qt.OpenHandCursor, "closed hand": Qt.ClosedHandCursor, "pointing": Qt.PointingHandCursor })[shape] ?? Qt.ArrowCursor
                objectName: "timeline field"
                Accessible.name: "Timeline"
                Accessible.role: Accessible.Graphic
                onPressed: e => {
                    forceActiveFocus() // Whatever is being typed ends here, so that keys are commands again.
                    if (e.button === Qt.RightButton) {
                        const kind = studio.spot.look(e.x, e.y)
                        if (kind === "marker") { flagMenu.key = studio.spot.about.id; flagMenu.popup(field, e.x, e.y) }
                        else if (kind === "area") trackMenu.popup(field, e.x, e.y)
                        else if (kind !== "") spotMenu.popup(field, e.x, e.y)
                        return
                    }
                    line.press(e.x, e.y, e.button, e.modifiers); shape = line.cursor(e.x, e.y)
                }
                onPositionChanged: e => { line.move(e.x, e.y, e.modifiers); shape = line.cursor(e.x, e.y) }
                onReleased: e => line.release(e.x, e.y)
                onCanceled: line.release(mouseX, mouseY)
                onExited: line.leave()
                onDoubleClicked: e => line.doubleClick(e.x, e.y)
                onWheel: e => line.wheel(e.x, e.y, e.angleDelta.x / 120, e.angleDelta.y / 120, e.modifiers)
            }
            Item { // Where the render is: like the playhead, in the colour of work.
                id: maker
                objectName: "render head"
                readonly property bool on: line.renderAt >= 0
                property real frame: line.renderAt
                Behavior on frame { enabled: maker.on && maker.visible; SmoothedAnimation { duration: 500; velocity: -1 } }
                x: { line.begin; line.level; field.width; return Math.round(line.place(Math.round(frame))) - 0.5 }
                width: 2; height: parent.height
                visible: on && x > -8 && x < field.width + 8
                Rectangle { width: 2; y: lanes.ruler; height: parent.height - y; color: Theme.c.busy }
                Rectangle { x: -5; y: lanes.ruler - 9; width: 12; height: 9; radius: 2; color: Theme.c.busy }
                Rectangle { x: -2.25; y: lanes.ruler - 3; width: 6.5; height: 6.5; rotation: 45; color: Theme.c.busy }
            }
            Rectangle { // The playhead.
                objectName: "playhead"
                x: Math.round(line.head) - 0.5; width: 1.5; height: parent.height
                visible: x > -8 && x < field.width + 8
                color: Theme.c.text
                Rectangle { x: -5.25; y: lanes.ruler - 9; width: 12; height: 9; radius: 2; color: Theme.c.text }
                Rectangle { x: -2.5; y: lanes.ruler - 3; width: 6.5; height: 6.5; rotation: 45; color: Theme.c.text }
            }
            Rectangle { visible: line.hoverOn; x: line.hoverX; width: 1; height: parent.height; color: Theme.alpha(Theme.c.text, 0.35) }
        }
        Resizer { // How high the waveform is.
            objectName: "waveform edge"
            visible: lanes.waveHigh > 0; z: 3
            y: lanes.tracks - 4; width: parent.width; height: 5; vertical: true
            onMoved: by => studio.likes.wave_height = Math.max(14, Math.min(160, lanes.waveHigh + by))
            onBack: studio.likes.wave_height = 36
        }
        Rectangle { // Which part is visible. Drag it to move in time.
            id: rail
            readonly property bool overview: studio.likes.overview && line.share < 0.999 && studio.media.open
            x: field.x; y: parent.height - height - 1; width: field.width; height: overview ? (Theme.compact ? 14 : 20) : 7
            color: Theme.c.back
            Rectangle {
                id: thumb
                visible: line.share < 0.999 && !rail.overview
                width: Math.max(26, rail.width * line.share); height: 5; y: 1; radius: 2.5
                x: (rail.width - width) * (line.share < 1 ? line.begin / (1 - line.share) : 0)
                color: drag.pressed ? Theme.c.text2 : drag.containsMouse ? Theme.c.text3 : Theme.c.control_line
            }
            MouseArea {
                id: drag
                visible: !rail.overview
                property real from
                anchors.fill: parent; anchors.topMargin: -2; hoverEnabled: true
                onPressed: e => { from = e.x - thumb.x; if (from < 0 || from > thumb.width) from = thumb.width / 2; go(e.x) }
                onPositionChanged: e => { if (pressed) go(e.x) }
                function go(x) { if (rail.width > thumb.width) line.scrollTo((x - from) / (rail.width - thumb.width) * (1 - line.share)) }
            }
            Overview { anchors.fill: parent; visible: rail.overview }
        }
        Words { visible: rail.overview; x: Theme.pad; y: rail.y; width: body.head - x - 6; height: rail.height; text: line.seen; font.pixelSize: Theme.sizeSmall; color: Theme.c.text3 }
    }
    // Another moment, without going there.
    Rectangle {
        id: peek
        objectName: "peek"
        visible: panel.shown && line.hoverOn
        parent: panel.Window.contentItem // A layout would make room for it.
        z: 50
        readonly property real ratio: studio.look.picture.height > 0 ? studio.look.picture.width / studio.look.picture.height : 1.78
        readonly property real high: Theme.compact ? 96 : 122
        readonly property real shotWidth: Math.max(110, Math.min(220, high * ratio))
        width: shotWidth + 8; height: Math.min(high, shotWidth / ratio) + 26 + (about.visible ? about.implicitHeight + 4 : 0)
        x: Math.max(4, Math.min(panel.x + field.x + line.hoverX - width / 2, panel.x + panel.width - width - 4))
        y: panel.y + bar.height + 2 - height
        color: Theme.c.raised; border.color: Theme.c.control_line; radius: Theme.radius
        StillPicture { x: 4; y: 4; width: peek.shotWidth; height: Math.min(peek.high, peek.shotWidth / peek.ratio); source: studio; frame: peek.visible ? line.hoverFrame : -1 }
        Words { x: 7; y: Math.min(peek.high, peek.shotWidth / peek.ratio) + 5; height: 18; text: line.hoverTime; font.pixelSize: Theme.sizeSmall; font.weight: Font.Medium }
        Words { anchors.right: parent.right; anchors.rightMargin: 7; y: Math.min(peek.high, peek.shotWidth / peek.ratio) + 5; height: 18; text: "f" + (line.hoverFrame + 1); font.pixelSize: Theme.sizeSmall; color: Theme.c.text2 }
        Words { id: about; visible: text !== ""; x: 7; width: parent.width - 14; anchors.bottom: parent.bottom; anchors.bottomMargin: 5; text: line.hoverAbout; font.pixelSize: Theme.sizeSmall; color: Theme.c.text2; wrapMode: Text.Wrap; lineHeight: 1.15 }
    }
    AreaMenu { id: trackMenu; spot: true }
    Choices {
        id: flagMenu
        property string key
        Choice { text: "Go here"; glyph: "move-right"; onTriggered: studio.spot.act("go") }
        Choice { text: "Edit marker…"; glyph: "pencil"; onTriggered: studio.markerWanted(flagMenu.key) }
        Choices {
            title: "Kind"
            Repeater {
                model: line.kinds
                Choice {
                    required property var modelData
                    text: modelData.name; dot: modelData.color
                    onTriggered: { const m = line.markers.find(x => x.id === flagMenu.key); if (m) line.editMarker(m.id, m.name, m.note, modelData.id, "") }
                }
            }
        }
        Choice { text: "Move to the playhead"; glyph: "move-horizontal"; onTriggered: line.moveMarker(flagMenu.key, time.frame) }
        Gap {}
        Choice { text: "Delete marker"; glyph: "trash-2"; onTriggered: line.deleteMarker(flagMenu.key) }
    }
    SpotMenu { id: spotMenu }
}
