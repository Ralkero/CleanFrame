import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import CleanFrame
Sheet {
    id: p
    objectName: "batch"
    readonly property var b: studio.batch
    readonly property var s: b.sheet
    readonly property bool some: b.videos.length > 0
    width: Math.min(1060, parent.width - 40); height: Math.min(720, parent.height - 40)
    closePolicy: Popup.CloseOnEscape
    onClosed: studio.batch.leave()
    component Small: Told { font.pixelSize: Theme.sizeSmall; color: Theme.c.text2 }
    component Line: Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.c.line }
    contentItem: ColumnLayout {
        spacing: 0
        RowLayout {
            Layout.fillWidth: true; Layout.margins: 8; Layout.leftMargin: 18
            Words { text: "Use these areas for more videos"; font.pixelSize: Theme.sizeTitle; font.weight: Font.DemiBold }
            Small { Layout.fillWidth: true; Layout.leftMargin: 8; text: (s.areas === 1 ? "One area" : s.areas + " areas") + " of the open video, with paint, times and settings" }
            IconButton { glyph: "x"; label: "Close"; onClicked: p.close() }
        }
        Line {}
        RowLayout {
            Layout.fillWidth: true; Layout.fillHeight: true
            spacing: 0
            ColumnLayout {
                Layout.preferredWidth: 340; Layout.maximumWidth: 340; Layout.fillHeight: true
                spacing: 0
                RowLayout {
                    Layout.margins: 10; Layout.leftMargin: 18
                    Heading { text: "Videos"; Layout.fillWidth: true }
                    TextButton { text: "Add videos…"; glyph: "plus"; onClicked: b.pick() }
                }
                ListView {
                    id: list
                    objectName: "batch list"
                    Layout.fillWidth: true; Layout.fillHeight: true
                    clip: true; boundsBehavior: Flickable.StopAtBounds
                    model: b.videos
                    ScrollBar.vertical: Bar {}
                    delegate: Rectangle {
                        id: row
                        required property var modelData
                        required property int index
                        width: list.width; height: 46
                        color: index === s.current ? Theme.c.accent_dim : over.hovered ? Theme.c.raised : "transparent"
                        HoverHandler { id: over }
                        TapHandler { onTapped: b.select(row.index) }
                        Accessible.role: Accessible.ListItem; Accessible.name: modelData.name
                        RowLayout {
                            anchors { fill: parent; leftMargin: 18; rightMargin: 10 }
                            spacing: 8
                            Check { text: ""; objectName: "batch use " + row.index; Accessible.name: "Use " + row.modelData.name; implicitWidth: 18; enabled: row.modelData.usable; on: row.modelData.on; onFlipped: on => b.tick(row.index, on) }
                            ColumnLayout {
                                Layout.fillWidth: true; spacing: 1
                                Words { Layout.fillWidth: true; text: row.modelData.name; elide: Text.ElideMiddle; font.weight: Font.Medium; color: row.modelData.usable || row.modelData.state === "reading" ? Theme.c.text : Theme.c.text3 }
                                Small { Layout.fillWidth: true; text: row.modelData.facts; elide: Text.ElideRight }
                            }
                            Icon {
                                readonly property string at: row.modelData.state
                                name: ({ reading: "loader-circle", bad: "circle-x", warn: "triangle-alert", good: "circle-check", new: "eye" })[at]
                                color: ({ reading: Theme.c.text3, bad: Theme.c.error, warn: Theme.c.warn, good: Theme.c.done, new: Theme.c.text2 })[at]
                                HoverHandler { id: why }
                                Tip { visible: why.hovered; text: ({ reading: "Being read", bad: "Cannot be used", warn: "Something to check", good: "You have looked at it", new: "Not looked at yet" })[parent.at] }
                            }
                            IconButton { implicitWidth: 22; implicitHeight: 22; glyphSize: 13; glyph: "x"; label: "Take off the list"; opacity: over.hovered ? 1 : 0.4; onClicked: b.drop_out(row.index) }
                        }
                    }
                    DropArea { anchors.fill: parent; onEntered: e => { e.accepted = e.hasUrls }
                        onDropped: e => { if (e.hasUrls) b.drop(e.urls.map(u => u.toString())) } }
                    Words { anchors { left: parent.left; right: parent.right; margins: 18 } y: 6; visible: !p.some; wrapMode: Text.Wrap; lineHeight: 1.25; color: Theme.c.text2
                        text: "Add videos with the same logo or caption, or drop them here.\n\nA text can be in another place in another video, so look at each one before you start. Every video is repaired on its own: only the paint, times and settings are taken over, never pictures." }
                }
            }
            Rectangle { Layout.fillHeight: true; implicitWidth: 1; color: Theme.c.line }
            ColumnLayout {
                Layout.fillWidth: true; Layout.fillHeight: true
                spacing: 6
                Item {
                    Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumHeight: 120
                    SamplePicture { id: view; anchors.fill: parent; source: b; objectName: "batch picture" }
                    MouseArea {
                        x: view.picture.x; y: view.picture.y; width: view.picture.width; height: view.picture.height
                        enabled: s.usable && view.shows === "original"
                        cursorShape: enabled ? (pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor) : Qt.ArrowCursor
                        property point from
                        property bool moved
                        onPressed: m => { from = Qt.point(m.x, m.y); moved = false }
                        onPositionChanged: m => { if (moved || Math.abs(m.x - from.x) + Math.abs(m.y - from.y) > 3) { moved = true; b.drag((m.x - from.x) / width, (m.y - from.y) / height); from = Qt.point(m.x, m.y) } }
                        onReleased: if (moved) b.settle()
                    }
                    Words { anchors.centerIn: parent; width: parent.width - 60; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap; visible: view.shows === ""; color: Theme.c.text2; text: s.error || (s.current < 0 ? (p.some ? "Choose a video to look at" : "") : "Reading…") }
                    Rectangle {
                        visible: view.shows === "cleaned"; x: view.picture.x + 8; y: view.picture.y + 8
                        width: tag.implicitWidth + 14; height: 20; radius: 4; color: Theme.c.panel
                        Small { id: tag; anchors.centerIn: parent; text: "Cleaned"; color: Theme.c.done }
                    }
                }
                RowLayout {
                    Layout.fillWidth: true; Layout.leftMargin: 14; Layout.rightMargin: 14
                    enabled: s.time !== ""
                    spacing: 8
                    Track { id: place; objectName: "batch place"; Layout.fillWidth: true; label: "Place in the video"; from: 0; to: 1; value: s.at; onMoved: b.seek(value) }
                    Small { text: s.time; Layout.preferredWidth: 130; horizontalAlignment: Text.AlignRight }
                }
                Flow {
                    Layout.fillWidth: true; Layout.leftMargin: 14; Layout.rightMargin: 14
                    enabled: s.usable
                    spacing: 5
                    TextButton { text: s.busy || "Make a short sample"; glyph: "sparkles"; tip: "Repairs two seconds around this place, before anything else in the queue. It is used again for the export."; enabled: s.usable && s.busy === ""; onClicked: b.preview() }
                    TextButton { text: s.cleaned ? "Show where the areas are" : "Show the cleaned result"; glyph: "eye"; onClicked: b.set_cleaned(!s.cleaned) }
                    Row {
                        spacing: 1
                        component Nudge: IconButton { implicitWidth: 24; glyphSize: 14 }
                        Nudge { glyph: "arrow-left"; label: "Move the areas to the left"; onClicked: b.nudge(-1, 0) }
                        Nudge { glyph: "arrow-right"; label: "Move the areas to the right"; onClicked: b.nudge(1, 0) }
                        Nudge { glyph: "arrow-up"; label: "Move the areas up"; onClicked: b.nudge(0, -1) }
                        Nudge { glyph: "arrow-down"; label: "Move the areas down"; onClicked: b.nudge(0, 1) }
                    }
                    TextButton { visible: s.moved; text: "Moved by " + s.shift + "  ·  Put back"; flat: true; onClicked: b.nudge(0, 0) }
                }
                Flickable {
                    Layout.fillWidth: true; Layout.preferredHeight: Math.min(notes.implicitHeight, 92); Layout.leftMargin: 14; Layout.rightMargin: 8; Layout.bottomMargin: 8
                    contentHeight: notes.implicitHeight; clip: true; boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: Bar {}
                    Column {
                        id: notes
                        width: parent.width - 10; spacing: 4
                        Repeater {
                            model: s.failed ? [{ level: "no", text: "The sample did not work. " + s.failed }, ...s.notes] : s.notes
                            Row {
                                required property var modelData
                                width: notes.width; spacing: 7
                                Icon { name: ({ no: "circle-x", warn: "triangle-alert", info: "info" })[modelData.level]; color: ({ no: Theme.c.error, warn: Theme.c.warn, info: Theme.c.text3 })[modelData.level]; font.pixelSize: 14 }
                                Small { width: parent.width - 24; text: modelData.text; wrapMode: Text.Wrap; lineHeight: 1.15; color: modelData.level === "info" ? Theme.c.text2 : Theme.c.text }
                            }
                        }
                        Small { visible: s.usable; width: parent.width; wrapMode: Text.Wrap; color: Theme.c.text3; text: "If the text is a little beside the paint, drag the areas in the picture. That only counts for this video." }
                    }
                }
            }
        }
        Line {}
        GridLayout {
            Layout.fillWidth: true; Layout.margins: 14; Layout.leftMargin: 18; Layout.rightMargin: 18
            columns: 4; columnSpacing: 10; rowSpacing: 7
            Words { text: "Save in"; color: Theme.c.text2 }
            RowLayout {
                Layout.fillWidth: true; Layout.preferredWidth: 10
                TextButton { objectName: "batch folder"; text: s.folder; glyph: "folder-open"; listed: true; Layout.fillWidth: true; Layout.preferredWidth: 10; tip: s.folder; onClicked: b.choose("folder", "") }
            }
            Words { text: "Format"; color: Theme.c.text2 }
            Row {
                spacing: 5
                Drop { label: "Format"; choices: s.suffixes; current: s.suffix; onChosen: id => b.choose("suffix", id) }
                Drop { label: "Video codec"; choices: s.encoders; current: s.encoder; width: 170; onChosen: id => b.choose("encoder", id) }
                Drop { label: "Quality"; choices: s.qualities; current: s.quality; onChosen: id => b.choose("quality", id) }
            }
            Words { text: "Names"; color: Theme.c.text2 }
            Entry { id: names; objectName: "batch names"; Layout.fillWidth: true; Layout.preferredWidth: 10; implicitHeight: Theme.control; label: "Pattern for the names"; text: s.names; maximumLength: 200
                onEditingFinished: { if (!studio.badName(text)) b.choose("names", text); else text = Qt.binding(() => s.names) } }
            Words { text: s.timed > 0 ? "Times" : ""; color: Theme.c.text2 }
            Row {
                spacing: 12
                Drop { visible: s.timed > 0; label: "Times of the areas"; choices: [{ id: "same", name: "At the same time as here" }, { id: "all", name: "Through the whole video" }]; current: s.times; onChosen: id => b.choose("times", id) }
                Check { text: "Keep separate subtitle tracks"; on: s.subtitles; onFlipped: on => b.choose("subtitles", on) }
            }
            Item {}
            Small { Layout.columnSpan: 3; Layout.fillWidth: true; elide: Text.ElideMiddle; color: studio.badName(names.text) ? Theme.c.warn : Theme.c.text3; text: studio.badName(names.text) || (s.sample ? "For example “" + s.sample + "”. A name that exists already gets a number; nothing is replaced." : "Possible: " + studio.nameFields) }
        }
        Line {}
        RowLayout {
            objectName: "batch queue unsaved"
            visible: studio.jobs.persist.text !== ""
            Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; Layout.topMargin: 8
            spacing: 10
            Icon { name: "triangle-alert"; color: Theme.c.warn }
            Told { Layout.fillWidth: true; wrapMode: Text.Wrap; font.pixelSize: Theme.sizeSmall; text: studio.jobs.persist.text + " See the queue for what you can do." }
        }
        RowLayout {
            Layout.fillWidth: true; Layout.margins: 12; Layout.leftMargin: 18; Layout.rightMargin: 18
            spacing: 10
            Icon { visible: said.color === Theme.c.warn; name: "triangle-alert"; color: Theme.c.warn }
            Told { id: said; Layout.fillWidth: true; elide: Text.ElideRight
                color: s.count > 0 && (s.unseen > 0 || s.tight) ? Theme.c.warn : Theme.c.text2
                text: s.count === 0 ? s.why : s.tight ? "There may be too little space: " + s.space : s.unseen > 0 ? (s.unseen === 1 ? "You have not looked at one of them yet." : "You have not looked at " + s.unseen + " of them yet.") : "One after the other, " + s.space }
            TextButton { text: "Cancel"; onClicked: p.close() }
            TextButton { objectName: "batch submit"; text: s.count === 0 ? "Add to the queue" : s.count === 1 ? "Add 1 video to the queue" : "Add " + s.count + " videos to the queue"; primary: true; why: s.why; onClicked: if (b.submit()) p.close() }
        }
    }
}
