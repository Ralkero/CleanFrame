import QtQuick
import QtQuick.Layouts
import QtQuick.Dialogs
import QtQuick.Controls.Basic
import "."
ApplicationWindow {
    id: root
    readonly property var bridge: studio
    property real speed: 1
    property bool loop: true
    property bool rail: true
    property bool inspector: true
    property bool timeline: true
    width: 1440; height: 900; minimumWidth: 960; minimumHeight: 600
    visible: true
    title: "CleanFrame Quick (prototype)"
    color: Theme.c.back
    font.family: "Inter"; font.pixelSize: Theme.body
    function openFile() { openDialog.open() }
    Connections { target: studio; function onPictureWanted(path) { if (!everything.grabToImage(r => { if (!r.saveToFile(path)) console.warn("not saved") })) console.warn("no picture") } }
    function save() { saveDialog.open() }

    FileDialog { id: openDialog; title: "Open video or project"; nameFilters: ["Videos and projects (*.mp4 *.mkv *.mov *.webm *.avi *.m4v *.ts *.cleanframe)", "All files (*)"]; onAccepted: studio.openUrl(selectedFile) }
    FileDialog { id: saveDialog; title: "Save project"; fileMode: FileDialog.SaveFile; defaultSuffix: "cleanframe"; nameFilters: ["CleanFrame project (*.cleanframe)"]; onAccepted: studio.saveUrl(selectedFile) }
    FileDialog { id: exportDialog; title: "Export the cleaned video"; fileMode: FileDialog.SaveFile; defaultSuffix: "mp4"; nameFilters: ["Video (*.mp4 *.mkv)"]; onAccepted: studio.exportUrl(selectedFile) }
    DropArea { anchors.fill: parent; onDropped: d => { if (d.hasUrls) studio.openUrl(d.urls[0]) } }

    component Key: Shortcut { property var act; context: Qt.ApplicationShortcut; onActivated: act() }
    Key { sequence: "Ctrl+O"; act: openFile }
    Key { sequence: "Ctrl+S"; act: save }
    Key { sequence: "Ctrl+E"; act: () => { if (studio.isOpen) exportDialog.open() } }
    Key { sequence: "Ctrl+Z"; act: () => studio.undo(false) }
    Key { sequences: ["Ctrl+Shift+Z", "Ctrl+Y"]; act: () => studio.undo(true) }
    Key { sequence: "Space"; act: () => studio.togglePlay(root.speed, root.loop) }
    Key { sequence: "Left"; act: () => studio.seek(studio.frame - 1) }
    Key { sequence: "Right"; act: () => studio.seek(studio.frame + 1) }
    Key { sequence: "Shift+Left"; act: () => studio.skip(-1) }
    Key { sequence: "Shift+Right"; act: () => studio.skip(1) }
    Key { sequence: "PgUp"; act: () => studio.skip(-5) }
    Key { sequence: "PgDown"; act: () => studio.skip(5) }
    Key { sequence: "Home"; act: () => studio.seek(0) }
    Key { sequence: "End"; act: () => studio.seek(studio.frames - 1) }
    Key { sequence: "H"; act: () => view.tool = "hand" }
    Key { sequence: "B"; act: () => view.tool = "brush" }
    Key { sequence: "E"; act: () => view.tool = "erase" }
    Key { sequence: "R"; act: () => view.tool = "rectangle" }
    Key { sequence: "["; act: () => view.brush = Math.max(1, Math.round(view.brush / 1.15 - 1)) }
    Key { sequence: "]"; act: () => view.brush = Math.min(600, Math.round(view.brush * 1.15 + 1)) }
    Key { sequence: "F"; act: () => view.fitAll() }
    Key { sequence: "1"; act: () => view.zoomAt(view.width / 2, view.height / 2, 1 / Screen.devicePixelRatio) }
    Key { sequence: "C"; act: () => view.mode = view.mode === "cleaned" ? "original" : "cleaned" }
    Key { sequence: "Shift+C"; act: () => view.mode = view.mode === "split" ? "cleaned" : "split" }
    Key { sequence: "Shift+D"; act: () => view.mode = view.mode === "difference" ? "cleaned" : "difference" }
    Key { sequence: "M"; act: () => { const on = !(view.overlay && !view.hides); view.overlay = on; view.insist = on } }
    Key { sequence: "Shift+M"; act: () => view.maskView = view.maskView ? 0 : 2 }
    Key { sequence: "Z"; act: () => view.magnifier = !view.magnifier }
    Key { sequence: "I"; act: () => studio.areaAction("start") }
    Key { sequence: "O"; act: () => studio.areaAction("stop") }
    Key { sequence: "Delete"; act: () => studio.areaAction("clear") }
    Key { sequence: "Ctrl+Shift+N"; act: () => studio.areaAction("add") }
    Key { sequence: "Ctrl+D"; act: () => studio.areaAction("duplicate") }
    Key { sequence: "P"; act: () => studio.preview(panel.seconds) }
    Key { sequence: "Shift+F"; act: () => line.fit() }
    Key { sequences: ["+", "="]; act: () => line.zoom(1.25, line.at(studio.time_)) }
    Key { sequence: "-"; act: () => line.zoom(0.8, line.at(studio.time_)) }
    Key { sequence: "F6"; act: () => root.inspector = !root.inspector }
    Key { sequence: "F7"; act: () => root.timeline = !root.timeline }
    Key { sequence: "F8"; act: () => root.rail = !root.rail }
    Key { sequence: "F11"; act: () => root.visibility = root.visibility === Window.FullScreen ? Window.Windowed : Window.FullScreen }

    ColumnLayout {
        id: everything
        anchors.fill: parent; spacing: 0
        Rectangle {
            Layout.fillWidth: true; implicitHeight: 38; color: Theme.c.panel
            RowLayout {
                anchors.fill: parent; anchors.leftMargin: 8; anchors.rightMargin: 8; spacing: 4
                TextButton { glyph: "\ue247"; text: "Open"; tip: "Open video or project   Ctrl+O"; onClicked: root.openFile() }
                IconButton { glyph: "\ue14d"; label: "Save project"; keys: "Ctrl+S"; enabled: studio.isOpen; onClicked: root.save() }
                IconButton { glyph: "\ue2a1"; label: "Undo"; keys: "Ctrl+Z"; enabled: studio.canUndo; onClicked: studio.undo(false) }
                IconButton { glyph: "\ue2a0"; label: "Redo"; keys: "Ctrl+Shift+Z"; enabled: studio.canRedo; onClicked: studio.undo(true) }
                Item { Layout.fillWidth: true }
                Rectangle { width: 6; height: 6; radius: 3; color: Theme.c.warn; visible: studio.dirty }
                Words { text: studio.name; font.weight: Font.Medium }
                Words { text: studio.about; color: Theme.c.text2; font.pixelSize: Theme.small; leftPadding: 6 }
                Item { Layout.fillWidth: true }
                IconButton { glyph: "\ue431"; label: "Inspector"; keys: "F6"; on: root.inspector; onClicked: root.inspector = !root.inspector }
                IconButton { glyph: "\ue42c"; label: "Timeline"; keys: "F7"; on: root.timeline; onClicked: root.timeline = !root.timeline }
                TextButton { primary: true; glyph: "\ue0b2"; text: "Export"; enabled: studio.isOpen && studio.engineReady && !studio.work.on; onClicked: exportDialog.open() }
            }
        }
        SplitView {
            Layout.fillWidth: true; Layout.fillHeight: true
            orientation: Qt.Vertical
            handle: Rectangle { implicitHeight: 4; color: SplitHandle.hovered || SplitHandle.pressed ? Theme.c.accent : Theme.c.line }
            SplitView {
                SplitView.fillHeight: true; SplitView.minimumHeight: 160
                handle: Rectangle { implicitWidth: 4; color: SplitHandle.hovered || SplitHandle.pressed ? Theme.c.accent : Theme.c.line }
                RowLayout {
                    SplitView.fillWidth: true; SplitView.minimumWidth: 300; spacing: 0
                    Rectangle {
                        visible: root.rail; Layout.fillHeight: true; implicitWidth: 44; color: Theme.c.panel
                        Column {
                            x: 4; y: 6; spacing: 2
                            Repeater {
                                model: [["hand", "\ue1d7", "Move the picture", "H"], ["brush", "\ue1d3", "Brush", "B"], ["erase", "\ue28f", "Eraser", "E"], ["rectangle", "\ue167", "Rectangle", "R"]]
                                IconButton { size: 36; glyph: modelData[1]; label: modelData[2]; keys: modelData[3]; on: view.tool === modelData[0]; onClicked: view.tool = modelData[0]; glyphSize: 18 }
                            }
                        }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true; Layout.fillHeight: true; spacing: 0
                        Rectangle {
                            Layout.fillWidth: true; implicitHeight: 36; color: Theme.c.panel
                            RowLayout {
                                anchors.fill: parent; anchors.leftMargin: 8; anchors.rightMargin: 8; spacing: 4
                                Words { text: "Size"; color: Theme.c.text2 }
                                Track { label: "Brush size"; implicitWidth: 120; from: 0; to: 1; value: Math.log(view.brush) / Math.log(600); onMoved: view.brush = Math.round(Math.pow(600, value)) }
                                Words { text: Math.round(view.brush) + " px" }
                                Item { Layout.fillWidth: true }
                                Repeater {
                                    model: [["cleaned", "\ue226", "Cleaned", "C"], ["original", "\ue0d0", "Original", "C"], ["split", "\ue098", "Split view", "Shift+C"], ["difference", "\ue30c", "Difference", "Shift+D"]]
                                    IconButton { glyph: modelData[1]; label: modelData[2]; keys: modelData[3]; on: view.mode === modelData[0]; onClicked: view.mode = modelData[0] }
                                }
                                IconButton { id: eye; glyph: "\ue0ba"; label: "Hold for the original"; keys: "Q"; enabled: studio.isOpen; onPressedChanged: view.original = pressed }
                                IconButton { glyph: "\ue529"; label: "Masks over the picture"; keys: "M"; on: view.overlay && !view.hides; onClicked: { const on = !(view.overlay && !view.hides); view.overlay = on; view.insist = on } }
                                IconButton { glyph: "\ue1b6"; label: "Magnifier"; keys: "Z"; on: view.magnifier; onClicked: view.magnifier = !view.magnifier }
                                TextButton { text: view.zoomTo > 0 ? Math.round(view.zoom * Screen.devicePixelRatio * 100) + " %" : "Fit"; tip: "Fit the picture   F"; onClicked: view.fitAll() }
                            }
                        }
                        Viewport {
                            id: view
                            objectName: "viewport"
                            Layout.fillWidth: true; Layout.fillHeight: true
                            focus: true
                            Keys.onPressed: e => { if (e.key === Qt.Key_Q && !e.isAutoRepeat) { original = true; e.accepted = true } }
                            Keys.onReleased: e => { if (e.key === Qt.Key_Q && !e.isAutoRepeat) { original = false; e.accepted = true } }
                        }
                    }
                }
                Inspector { id: panel; visible: root.inspector; view: view; SplitView.preferredWidth: 332; SplitView.minimumWidth: 272; SplitView.maximumWidth: 460 }
            }
            ColumnLayout {
                visible: root.timeline
                SplitView.preferredHeight: 260; SplitView.minimumHeight: 120; spacing: 0
                Rectangle {
                    Layout.fillWidth: true; implicitHeight: 34; color: Theme.c.panel
                    Words { x: 14; height: parent.height; text: studio.clock(studio.time_); font.pixelSize: 15; font.weight: Font.DemiBold }
                    Words { x: 96; height: parent.height; color: Theme.c.text2; font.pixelSize: Theme.small; text: (studio.isOpen ? studio.frame + 1 : 0) + " / " + studio.frames }
                    Words { x: 200; height: parent.height; color: studio.state === 3 ? Theme.c.done : Theme.c.text2; font.pixelSize: Theme.small; visible: studio.isOpen; text: ["Nothing to remove", "Not cleaned yet", "Partly cleaned", "Finished"][studio.state] }
                    Row {
                        anchors.centerIn: parent; spacing: 4; enabled: studio.isOpen
                        IconButton { glyph: "\ue15f"; label: "First frame"; keys: "Home"; onClicked: studio.seek(0) }
                        IconButton { glyph: "\ue147"; label: "One second back"; keys: "Shift+Left"; onClicked: studio.skip(-1) }
                        IconButton { glyph: "\ue3e9"; label: "One frame back"; keys: "Left"; onClicked: studio.seek(studio.frame - 1) }
                        TextButton { width: 40; primary: true; text: ""; glyph: studio.playing ? "\ue12e" : "\ue13c"; objectName: "play"; Accessible.name: "Play or pause"; tip: "Play or pause   Space"; onClicked: studio.togglePlay(root.speed, root.loop) }
                        IconButton { glyph: "\ue3ea"; label: "One frame forward"; keys: "Right"; onClicked: studio.seek(studio.frame + 1) }
                        IconButton { glyph: "\ue0bd"; label: "One second forward"; keys: "Shift+Right"; onClicked: studio.skip(1) }
                        IconButton { glyph: "\ue160"; label: "Last frame"; keys: "End"; onClicked: studio.seek(studio.frames - 1) }
                        IconButton { glyph: "\ue146"; label: "Repeat"; on: root.loop; onClicked: root.loop = !root.loop }
                        TextButton { text: root.speed + "×"; tip: "Speed"; onClicked: { const s = [0.25, 0.5, 1, 2]; root.speed = s[(s.indexOf(root.speed) + 1) % 4] } }
                    }
                    Row {
                        anchors.right: parent.right; anchors.rightMargin: 8; anchors.verticalCenter: parent.verticalCenter; enabled: studio.isOpen
                        Track { label: "Timeline zoom"; width: 110; from: 0; to: 1
                                value: Math.log(line.density / line.least) / Math.log(6000 / line.least)
                                onMoved: line.zoom(line.least * Math.pow(6000 / line.least, value) / line.density, line.at(studio.time_)) }
                        IconButton { glyph: "\ue1c6"; label: "Show the whole timeline"; keys: "Shift+F"; onClicked: line.fit() }
                    }
                }
                Timeline { id: line; objectName: "line"; Layout.fillWidth: true; Layout.fillHeight: true }
            }
        }
        Rectangle {
            Layout.fillWidth: true; implicitHeight: 24; color: Theme.c.panel
            Words { x: 10; height: parent.height; font.pixelSize: Theme.small; color: Theme.c.text2; width: parent.width - 330
                    text: !studio.isOpen ? "Open a video to begin" : ({ hand: "Drag to move the picture.", brush: "Paint what should disappear.   Ctrl: erase   [ ]: size   Shift + wheel: size", erase: "Take paint away.   Ctrl: paint", rectangle: "Drag a rectangle.   Ctrl: erase" })[view.tool] }
            Words { anchors.right: parent.right; anchors.rightMargin: 10; height: parent.height; font.pixelSize: Theme.small; color: Theme.c.text2; text: studio.engineText }
        }
    }
    Rectangle {
        id: toast
        property bool bad
        visible: false; z: 100
        anchors.horizontalCenter: parent.horizontalCenter
        y: parent.height * 0.6; width: Math.min(460, words.implicitWidth + 32); height: words.height + 18; radius: 6
        color: Theme.c.raised; border.color: bad ? Theme.c.error : Theme.c.control_line
        Words { id: words; anchors.centerIn: parent; width: Math.min(428, implicitWidth); wrapMode: Text.Wrap; elide: Text.ElideNone }
        Timer { id: gone; onTriggered: toast.visible = false }
        Connections { target: studio; function onSaid(text, bad) { words.text = text; toast.bad = bad; toast.visible = true; gone.interval = bad ? 9000 : 4000; gone.restart() } }
    }
}
