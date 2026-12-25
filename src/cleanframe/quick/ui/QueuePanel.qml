import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
// What runs with all that is known about it, what waits, and what is done.
// Not a popup: while one is open no shortcut of the window works, and this one stays open during other work.
FocusScope {
    id: q
    objectName: "queue panel"
    readonly property var p: studio.jobs.progress
    readonly property var tasks: studio.jobs.tasks
    signal closed() // Closed while it had the keyboard.
    function open() { visible = true; appear.restart() }
    function close() { const had = activeFocus; visible = false; if (had) closed() }
    visible: false
    z: 4
    x: parent.width - width - 10; y: parent.height - height - 10
    width: Math.min(440, parent.width - 20); height: Math.min(parent.height - 20, column.implicitHeight + 2)
    Accessible.role: Accessible.Pane
    Accessible.name: "Queue"
    NumberAnimation { id: appear; target: q; property: "opacity"; from: 0; to: 1; duration: Theme.slow }
    Rectangle { anchors.fill: parent; color: Theme.c.panel; border.color: Theme.c.control_line; radius: Theme.popupRadius }
    MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons; hoverEnabled: true; onWheel: e => e.accepted = true } // Nothing goes through to the picture.
    ColumnLayout {
        id: column
        anchors { fill: parent; margins: 1 }
        spacing: 0
        RowLayout {
            Layout.fillWidth: true; Layout.leftMargin: 14; Layout.rightMargin: 6; Layout.topMargin: 6
            Words { text: "Queue"; font.pixelSize: Theme.sizeTitle; font.weight: Font.DemiBold; Layout.fillWidth: true }
            IconButton { glyph: "trash-2"; label: "Clear finished jobs from the list"; enabled: q.tasks.some(t => t.over); onClicked: studio.jobs.act("clear", "") }
            IconButton { glyph: "x"; label: "Close"; onClicked: q.close() }
        }
        ColumnLayout { // Now
            visible: q.p.on
            Layout.fillWidth: true; Layout.margins: 14; Layout.topMargin: 4
            spacing: 6
            RowLayout {
                Layout.fillWidth: true
                Words { text: q.p.title; font.weight: Font.Medium; Layout.fillWidth: true; elide: Text.ElideMiddle }
                Words { text: Math.floor(q.p.overall * 100) + "%"; font.pixelSize: Theme.sizeTitle; font.weight: Font.DemiBold }
            }
            Meter { Layout.fillWidth: true; implicitHeight: 6; value: q.p.overall; tint: q.p.paused ? Theme.c.warn : Theme.c.busy }
            GridLayout {
                Layout.fillWidth: true; Layout.topMargin: 3
                columns: 2; columnSpacing: 14; rowSpacing: 3
                Repeater {
                    model: q.p.rows.length * 2
                    Words {
                        required property int index
                        readonly property var row: q.p.rows[Math.floor(index / 2)] || { name: "", value: "" }
                        text: index % 2 ? row.value : row.name
                        color: index % 2 ? Theme.c.text : Theme.c.text2
                        font.pixelSize: Theme.sizeSmall
                        Layout.fillWidth: index % 2 === 1; Layout.preferredWidth: index % 2 ? -1 : 104
                        wrapMode: index % 2 ? Text.Wrap : Text.NoWrap
                    }
                }
            }
            RowLayout {
                spacing: 6; Layout.topMargin: 2
                TextButton { text: q.p.paused ? "Continue" : "Pause"; glyph: q.p.paused ? "play" : "pause"; enabled: !q.p.stopping; onClicked: studio.jobs.act(q.p.paused ? "resume" : "pause", "") }
                TextButton { text: "Stop"; glyph: "square"; tip: "Finished work is kept"; enabled: !q.p.stopping; onClicked: studio.jobs.act("cancel", "") }
            }
        }
        RowLayout {
            visible: studio.jobs.held !== "" && !studio.jobs.held.startsWith("A dialog")
            Layout.fillWidth: true; Layout.margins: 14; Layout.topMargin: 0
            Icon { name: "triangle-alert"; color: Theme.c.warn }
            Words { text: studio.jobs.held; Layout.fillWidth: true; wrapMode: Text.Wrap }
            TextButton { text: "Start again"; onClicked: studio.jobs.act("release", "") }
        }
        Rectangle { visible: list.count > 0; Layout.fillWidth: true; implicitHeight: 1; color: Theme.c.line }
        ListView {
            id: list
            Layout.fillWidth: true; Layout.fillHeight: true
            Layout.preferredHeight: Math.min(contentHeight, 340)
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: Bar {}
            model: q.tasks.filter(t => t.over || t.state === "waiting")
            delegate: Rectangle {
                id: t
                required property var modelData
                required property int index
                width: list.width; height: body.implicitHeight + 14
                color: over.hovered ? Theme.c.raised : "transparent"
                HoverHandler { id: over }
                RowLayout {
                    id: body
                    anchors { left: parent.left; right: parent.right; top: parent.top; margins: 7; leftMargin: 14 }
                    spacing: 9
                    Icon {
                        Layout.alignment: Qt.AlignTop; Layout.topMargin: 2
                        name: ({ waiting: "clock", done: "circle-check", failed: "circle-alert", stopped: "square" })[modelData.state]
                        color: ({ waiting: Theme.c.text2, done: Theme.c.done, failed: Theme.c.error, stopped: Theme.c.warn })[modelData.state]
                    }
                    ColumnLayout {
                        Layout.fillWidth: true; spacing: 1
                        Words { text: modelData.title; Layout.fillWidth: true; elide: Text.ElideMiddle; font.weight: Font.Medium }
                        Words {
                            Layout.fillWidth: true; font.pixelSize: Theme.sizeSmall; color: Theme.c.text2
                            text: [modelData.video, modelData.areas, modelData.state === "waiting" ? modelData.engines : "", modelData.reused, modelData.took].filter(x => x).join("   ·   ")
                        }
                        Words { visible: text !== ""; Layout.fillWidth: true; text: modelData.error || modelData.outdated; wrapMode: Text.Wrap; font.pixelSize: Theme.sizeSmall; color: modelData.error ? Theme.c.error : Theme.c.warn }
                    }
                    Row {
                        opacity: over.hovered ? 1 : 0.45
                        component Small: IconButton { implicitWidth: 23; implicitHeight: 23; glyphSize: 14 }
                        Small { visible: modelData.refreshable; glyph: "refresh-cw"; label: "Use the areas as they are now"; onClicked: studio.jobs.act("refresh", modelData.id) }
                        Small { visible: modelData.state === "waiting"; enabled: index > 0; glyph: "arrow-up"; label: "Earlier"; onClicked: studio.jobs.act("up", modelData.id) }
                        Small { visible: modelData.state === "waiting"; glyph: "arrow-down"; label: "Later"; onClicked: studio.jobs.act("down", modelData.id) }
                        Small { visible: ["failed", "stopped"].includes(modelData.state); glyph: "rotate-cw"; label: "Try again. What it finished is reused."; onClicked: studio.jobs.act("retry", modelData.id) }
                        Small { visible: modelData.state === "done" && modelData.mine && modelData.kind !== "export"; glyph: "arrow-right"; label: "Go there"; onClicked: studio.jobs.act("go", modelData.id) }
                        Small { visible: modelData.state === "done" && modelData.kind === "export"; glyph: "folder-open"; label: "Show in folder"; onClicked: studio.jobs.act("reveal", modelData.id) }
                        Small { glyph: "x"; label: "Take off the list"; onClicked: studio.jobs.act("remove", modelData.id) }
                    }
                }
            }
        }
        Words { visible: !q.p.on && list.count === 0; Layout.fillWidth: true; Layout.margins: 14; Layout.topMargin: 2; text: "Nothing is running. Previews and exports wait here for their turn, so you can add several and go on working."; wrapMode: Text.Wrap; color: Theme.c.text2; lineHeight: 1.2 }
    }
}
