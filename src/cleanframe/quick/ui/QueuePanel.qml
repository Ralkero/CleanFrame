import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
// What runs with all that is known about it, what waits, and what is done.
// Not a popup: while one is open no shortcut of the window works, and this one stays open during other work.
FocusScope {
    id: q
    objectName: "queue panel"
    readonly property var p: studio.jobs.progress
    readonly property var whole: studio.jobs.overall
    readonly property var tasks: studio.jobs.tasks
    readonly property var n: studio.jobs.counts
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
                Told { text: q.p.title; font.weight: Font.Medium; Layout.fillWidth: true; elide: Text.ElideMiddle }
                Told { text: Math.floor(q.p.overall * 100) + "%"; font.pixelSize: Theme.sizeTitle; font.weight: Font.DemiBold }
            }
            Meter { Layout.fillWidth: true; implicitHeight: 6; value: q.p.overall; tint: q.p.paused ? Theme.c.warn : Theme.c.busy }
            component Facts: GridLayout {
                id: facts
                property var rows
                Layout.fillWidth: true
                columns: 2; columnSpacing: 14; rowSpacing: 3
                Repeater {
                    model: facts.rows.length * 2
                    Told {
                        required property int index
                        readonly property var row: facts.rows[Math.floor(index / 2)] || { name: "", value: "" }
                        text: index % 2 ? row.value : row.name
                        color: index % 2 ? Theme.c.text : Theme.c.text2
                        font.pixelSize: Theme.sizeSmall
                        Layout.fillWidth: index % 2 === 1; Layout.preferredWidth: index % 2 ? -1 : 104
                        wrapMode: index % 2 ? Text.Wrap : Text.NoWrap
                    }
                }
            }
            Facts { rows: q.p.rows; Layout.topMargin: 3 }
            Told { visible: q.p.order !== ""; text: q.p.order; Layout.fillWidth: true; wrapMode: Text.Wrap; font.pixelSize: Theme.sizeSmall; color: Theme.c.text3; lineHeight: 1.15 }
            Facts { rows: q.p.more; visible: studio.likes.queue_details }
            RowLayout {
                spacing: 6; Layout.topMargin: 2
                TextButton { text: q.p.paused ? "Continue" : "Pause"; glyph: q.p.paused ? "play" : "pause"; enabled: !q.p.stopping; onClicked: studio.jobs.act(q.p.paused ? "resume" : "pause", "") }
                TextButton { text: "Stop"; glyph: "square"; tip: "Finished work is kept"; enabled: !q.p.stopping; onClicked: studio.jobs.act("cancel", "") }
                Item { Layout.fillWidth: true }
                IconButton { visible: studio.strip.renderAt >= 0; glyph: "crosshair"; on: studio.likes.follow_render; label: "Follow the render: show the frame that is being made"; onClicked: studio.cmd.run("follow.render") }
                TextButton { text: studio.likes.queue_details ? "Less" : "Details"; flat: true; glyph: studio.likes.queue_details ? "chevron-up" : "chevron-down"; onClicked: studio.likes.queue_details = !studio.likes.queue_details }
            }
        }
        ColumnLayout { // The queue as a whole
            objectName: "queue overall"
            visible: q.whole.on
            Layout.fillWidth: true; Layout.margins: 14; Layout.topMargin: 0
            spacing: 4
            RowLayout {
                Told { text: q.whole.text; Layout.fillWidth: true; font.weight: Font.Medium }
                Words { text: q.p.behind.split(", ")[1] || ""; font.pixelSize: Theme.sizeSmall; color: Theme.c.text2 }
            }
            Meter { Layout.fillWidth: true; implicitHeight: 3; value: q.whole.share; tint: Theme.c.accent }
            Told { text: q.whole.work; font.pixelSize: Theme.sizeSmall; color: Theme.c.text2; Layout.fillWidth: true }
        }
        RowLayout {
            objectName: "queue unsaved"
            visible: studio.jobs.persist.text !== ""
            Layout.fillWidth: true; Layout.margins: 14; Layout.topMargin: 0
            spacing: 9
            Icon { name: "triangle-alert"; color: Theme.c.warn; Layout.alignment: Qt.AlignTop }
            ColumnLayout {
                Layout.fillWidth: true; spacing: 5
                Told { text: studio.jobs.persist.text; Layout.fillWidth: true; wrapMode: Text.Wrap; font.pixelSize: Theme.sizeSmall }
                Flow {
                    Layout.fillWidth: true; spacing: 5
                    TextButton { implicitHeight: 24; font.pixelSize: Theme.sizeSmall; text: "Try again"; onClicked: studio.jobs.act("save", "") }
                    TextButton { implicitHeight: 24; font.pixelSize: Theme.sizeSmall; text: "Keep it elsewhere…"; onClicked: studio.jobs.act("elsewhere", "") }
                    TextButton { implicitHeight: 24; font.pixelSize: Theme.sizeSmall; visible: !studio.jobs.persist.accepted; text: "Go on without saving"; tip: "Stops asking. The work itself goes on either way."; onClicked: studio.jobs.act("unkept", "") }
                }
            }
        }
        RowLayout {
            visible: studio.jobs.held !== "" && !studio.jobs.held.startsWith("A dialog")
            Layout.fillWidth: true; Layout.margins: 14; Layout.topMargin: 0
            Icon { name: "triangle-alert"; color: Theme.c.warn }
            Told { text: studio.jobs.held; Layout.fillWidth: true; wrapMode: Text.Wrap }
            TextButton { text: "Start again"; onClicked: studio.jobs.act("release", "") }
        }
        RowLayout {
            objectName: "queue restored"
            visible: q.n.restored > 0
            Layout.fillWidth: true; Layout.margins: 14; Layout.topMargin: 2
            spacing: 9
            Icon { name: "history"; color: Theme.c.accent }
            Told {
                Layout.fillWidth: true; wrapMode: Text.Wrap; lineHeight: 1.2
                text: (q.n.restored === 1 ? "One job is" : q.n.restored + " jobs are") + " left from the last time. Nothing starts until you say so." + (q.n.interrupted > 0 ? " What was finished is used again." : "")
            }
            TextButton { text: "Go on"; glyph: "play"; primary: true; onClicked: studio.jobs.act("resume all", "") }
        }
        Rectangle { visible: list.count > 0; Layout.fillWidth: true; implicitHeight: 1; color: Theme.c.line }
        ListView {
            id: list
            objectName: "queue list"
            Layout.fillWidth: true; Layout.fillHeight: true
            Layout.preferredHeight: Math.min(contentHeight, 380)
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: Bar {}
            model: q.tasks.filter(t => t.over || t.state === "waiting")
            delegate: Rectangle {
                id: t
                required property var modelData
                required property int index
                readonly property var m: modelData
                readonly property bool waits: m.state === "waiting"
                readonly property string look: waits && m.hold ? m.hold : m.state
                width: list.width; height: body.implicitHeight + 14
                color: over.hovered ? Theme.c.raised : "transparent"
                HoverHandler { id: over }
                RowLayout {
                    id: body
                    anchors { left: parent.left; right: parent.right; top: parent.top; margins: 7; leftMargin: 14 }
                    spacing: 9
                    Icon {
                        Layout.alignment: Qt.AlignTop; Layout.topMargin: 2
                        name: ({ waiting: "clock", restored: "history", paused: "pause", trouble: "triangle-alert", done: m.partly ? "triangle-alert" : "circle-check", failed: "circle-alert", stopped: "square", interrupted: "circle-pause" })[t.look]
                        color: ({ waiting: Theme.c.text2, restored: Theme.c.accent, paused: Theme.c.warn, trouble: Theme.c.warn, done: m.partly ? Theme.c.warn : Theme.c.done, failed: Theme.c.error, stopped: Theme.c.warn, interrupted: Theme.c.warn })[t.look]
                    }
                    ColumnLayout {
                        Layout.fillWidth: true; spacing: 1
                        Told { text: m.title; Layout.fillWidth: true; elide: Text.ElideMiddle; font.weight: Font.Medium }
                        Told {
                            Layout.fillWidth: true; font.pixelSize: Theme.sizeSmall; color: Theme.c.text2
                            text: [({ restored: "From the last time", paused: "Paused", interrupted: "Interrupted", stopped: "Stopped" })[t.look], m.partly ? "Saved with frames missing" : "", m.video, m.areas, t.waits ? (m.how || m.engines) : "", m.reused, m.took, m.over ? m.when : ""].filter(x => x).join("   ·   ")
                        }
                        Told { visible: text !== ""; Layout.fillWidth: true; text: m.trouble || m.error || m.outdated || m.warning || (m.unsaved ? "Not saved yet, so it would not survive closing: " + m.unsaved : ""); wrapMode: Text.Wrap; font.pixelSize: Theme.sizeSmall; color: m.state === "failed" ? Theme.c.error : Theme.c.warn }
                        Flow { // What helps, in words, when something needs a decision.
                            // By what the job says, not by whether a button is visible: a button in a hidden row never
                            // counts as visible, so a row that began without help would never get any.
                            visible: ["missing", "changed", "target"].includes(m.fault) || m.kept || m.trouble !== "" || m.recoverable || m.again || m.refreshable
                            Layout.fillWidth: true; Layout.topMargin: 3; spacing: 5
                            component Help: TextButton { implicitHeight: 24; font.pixelSize: Theme.sizeSmall }
                            Help { visible: m.fault === "missing"; text: "Find the video…"; onClicked: studio.jobs.act("locate", m.id) }
                            Help { visible: m.fault === "changed"; text: "Compare it"; tip: "Reads the whole video. The job goes on if the content is the same."; onClicked: studio.jobs.act("locate", m.id) }
                            Help { objectName: "job elsewhere " + index; visible: m.fault === "target" || m.kept; text: "Save elsewhere…"; tip: m.kept ? "The video is finished; nothing is made again" : ""; onClicked: studio.jobs.act("redirect", m.id) }
                            Help { visible: m.trouble !== ""; text: "Try again"; onClicked: studio.jobs.act("unhold", m.id) }
                            Help { visible: m.recoverable; text: "Export what can be read"; tip: "Leaves out the frames that cannot be read, and tells you which"; onClicked: studio.jobs.act("recover", m.id) }
                            Help { objectName: "job again " + index; visible: m.again; text: m.state === "interrupted" ? "Go on" : m.kept ? "Save it now" : "Try again"; tip: m.kept ? "The video is finished; only saving it is tried again" : "What it finished is used again"; onClicked: studio.jobs.act("retry", m.id) }
                            Help { visible: m.refreshable; text: "Use the areas as they are now"; onClicked: studio.jobs.act("refresh", m.id) }
                        }
                    }
                    Row {
                        Layout.alignment: Qt.AlignTop
                        opacity: over.hovered ? 1 : 0.45
                        component Small: IconButton { implicitWidth: 23; implicitHeight: 23; glyphSize: 14 }
                        Small { visible: t.waits; enabled: index > 0; glyph: "arrow-up"; label: "Earlier"; onClicked: studio.jobs.act("up", m.id) }
                        Small { visible: t.waits; glyph: "arrow-down"; label: "Later"; onClicked: studio.jobs.act("down", m.id) }
                        Small { visible: m.state === "done" && m.mine && m.kind !== "export"; glyph: "arrow-right"; label: "Go there"; onClicked: studio.jobs.act("go", m.id) }
                        Small { visible: m.state === "done" && m.kind === "export"; glyph: "folder-open"; label: "Show in folder"; onClicked: studio.jobs.act("reveal", m.id) }
                        Small { visible: m.over; glyph: "file-text"; label: "Report: what it did and what was checked"; objectName: "job report " + index; onClicked: studio.jobs.act("report", m.id) }
                        Small { glyph: "ellipsis-vertical"; label: "More for this job"; objectName: "job more " + index; onClicked: { rowMenu.m = m; rowMenu.popup(this, width - rowMenu.width, height + 2) } }
                        Small { glyph: "x"; label: "Take off the list"; onClicked: studio.jobs.act("remove", m.id) }
                    }
                }
            }
        }
        Told { visible: !q.p.on && list.count === 0; Layout.fillWidth: true; Layout.margins: 14; Layout.topMargin: 2; text: "Nothing is running. Previews and exports wait here for their turn, so you can add several and go on working. What waits is still here after closing CleanFrame."; wrapMode: Text.Wrap; color: Theme.c.text2; lineHeight: 1.2 }
    }
    Choices {
        id: rowMenu
        property var m: ({})
        readonly property bool waits: m.state === "waiting"
        Choice { visible: rowMenu.waits && !rowMenu.m.hold; text: "Pause this job"; glyph: "pause"; onTriggered: studio.jobs.act("hold", rowMenu.m.id) }
        Choice { visible: rowMenu.waits && !!rowMenu.m.hold; text: "Let it start"; glyph: "play"; onTriggered: studio.jobs.act("unhold", rowMenu.m.id) }
        Choice { visible: !!rowMenu.m.again; text: rowMenu.m.state === "interrupted" ? "Go on" : "Try again"; glyph: "rotate-cw"; onTriggered: studio.jobs.act("retry", rowMenu.m.id) }
        Choice { visible: !!rowMenu.m.mine && (rowMenu.waits || !!rowMenu.m.again); enabled: !!rowMenu.m.refreshable; text: "Use the areas as they are now"; glyph: "refresh-cw"; onTriggered: studio.jobs.act("refresh", rowMenu.m.id) }
        Choice { visible: !!rowMenu.m.mine; text: "Add another one with the present areas"; glyph: "list-plus"; onTriggered: studio.jobs.act("renew", rowMenu.m.id) }
        Choice { visible: !!rowMenu.m.over; text: "Report: what it did and what was checked"; glyph: "file-text"; onTriggered: studio.jobs.act("report", rowMenu.m.id) }
        Choice { visible: !!rowMenu.m.openable; text: "Open its project"; glyph: "folder-open"; onTriggered: studio.jobs.act("open", rowMenu.m.id) }
        Choice { visible: rowMenu.m.kind === "export" && rowMenu.m.state !== "done"; text: "Save elsewhere…"; glyph: "folder-output"; onTriggered: studio.jobs.act("redirect", rowMenu.m.id) }
        Choice { visible: rowMenu.m.kind === "export" && rowMenu.m.state === "done"; text: "Show in folder"; glyph: "folder-open"; onTriggered: studio.jobs.act("reveal", rowMenu.m.id) }
        Gap {}
        Choice { text: rowMenu.waits ? "Cancel this job" : "Take off the list"; glyph: "x"; onTriggered: studio.jobs.act("remove", rowMenu.m.id) }
    }
}
