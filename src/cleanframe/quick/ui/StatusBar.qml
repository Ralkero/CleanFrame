import QtQuick
import QtQuick.Layouts
// One line that never changes its height: what to know now on the left, running work on the right.
Rectangle {
    id: s
    implicitHeight: 25
    color: Theme.c.back
    readonly property var p: studio.jobs.progress
    readonly property var tip: studio.tip
    Rectangle { width: parent.width; height: 1; color: Theme.c.line }
    RowLayout {
        anchors { fill: parent; leftMargin: Theme.pad; rightMargin: 6; topMargin: 1 }
        spacing: 7
        Icon { visible: words.text !== ""; name: tip.kind === "info" ? "info" : Theme.kindIcon(tip.kind); font.pixelSize: 13; color: tip.kind === "info" ? Theme.c.text3 : Theme.kind(tip.kind) }
        Told { id: words; objectName: "guide"; text: tip.text; font.pixelSize: Theme.sizeSmall; color: tip.kind === "info" ? Theme.c.text2 : Theme.c.text; Layout.fillWidth: true; Layout.minimumWidth: 40; Layout.preferredWidth: implicitWidth + 2; Layout.maximumWidth: implicitWidth + 2
            HoverHandler { id: over }
            Tip { visible: over.hovered && words.truncated; text: words.text } }
        TextButton { id: act; visible: !!tip.button; flat: true; implicitHeight: 21; text: tip.button; objectName: "guide action"; onClicked: studio.cmd.run(tip.action); contentItem: Words { text: act.text; color: Theme.c.accent; font.pixelSize: Theme.sizeSmall; font.weight: Font.Medium; horizontalAlignment: Text.AlignHCenter } }
        Item { Layout.fillWidth: true; Layout.preferredWidth: 0 }
        // The same width whether something runs or not.
        Item {
            Layout.preferredWidth: Math.min(430, s.width * 0.42); Layout.minimumWidth: Layout.preferredWidth; Layout.fillHeight: true
            RowLayout {
                anchors.fill: parent
                visible: p.on
                spacing: 8
                Told { text: p.stage; font.pixelSize: Theme.sizeSmall; Layout.fillWidth: true; horizontalAlignment: Text.AlignRight }
                Meter { Layout.preferredWidth: 110; value: p.overall; tint: p.paused ? Theme.c.warn : Theme.c.busy }
                Told { text: Math.floor(p.overall * 100) + "%"; font.pixelSize: Theme.sizeSmall; Layout.preferredWidth: 30; horizontalAlignment: Text.AlignRight }
                Told { text: p.left; font.pixelSize: Theme.sizeSmall; color: Theme.c.text2; Layout.preferredWidth: 104 }
                IconButton { implicitWidth: 22; implicitHeight: 21; glyphSize: 13; glyph: p.paused ? "play" : "pause"; label: p.paused ? "Continue" : "Pause"; enabled: !p.stopping; onClicked: studio.cmd.run("queue.pause") }
                IconButton { implicitWidth: 22; implicitHeight: 21; glyphSize: 12; glyph: "square"; label: "Stop. Finished work is kept."; enabled: !p.stopping; onClicked: studio.cmd.run("queue.cancel") }
            }
            Told { visible: !p.on && studio.media.open; anchors.fill: parent; horizontalAlignment: Text.AlignRight; text: studio.jobs.coverage.text; font.pixelSize: Theme.sizeSmall; color: Theme.c.text3 }
        }
        TextButton { flat: true; implicitHeight: 21; visible: studio.jobs.persist.short !== ""; glyph: "triangle-alert"; text: studio.jobs.persist.short; objectName: "queue unsaved note"; tip: studio.jobs.persist.text; onClicked: studio.cmd.run("queue") }
        TextButton { flat: true; implicitHeight: 21; glyph: "list-checks"; text: "Queue" + (studio.jobs.waiting ? "  " + studio.jobs.waiting : ""); objectName: "queue"; keys: "Ctrl+J"; tip: "Everything that runs, waits or is done"; onClicked: studio.cmd.run("queue") }
    }
}
