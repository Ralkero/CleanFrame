import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
// All keys at a glance, and a list of every command to give it other ones.
Sheet {
    id: p
    width: Math.min(860, parent.width - 40); height: Math.min(680, parent.height - 40)
    property bool changing: false
    property string catching // The command that waits for a key.
    property var wanted: null // A key that something else has already.
    closePolicy: catching ? Popup.NoAutoClose : Popup.CloseOnEscape | Popup.CloseOnPressOutside
    onAboutToShow: { changing = false; stop() }
    function stop() { catching = ""; wanted = null }
    contentItem: ColumnLayout {
        spacing: 0
        RowLayout {
            Layout.fillWidth: true; Layout.margins: 8; Layout.leftMargin: 18
            Words { text: "Keyboard shortcuts"; font.pixelSize: Theme.sizeTitle; font.weight: Font.DemiBold; Layout.fillWidth: true }
            Entry { id: filter; visible: p.changing; label: "Find a command"; Layout.preferredWidth: 220 }
            TextButton { visible: p.changing && studio.cmd.changed > 0; text: "Reset all"; glyph: "rotate-ccw"; tip: "Back to the usual keys"; onClicked: { p.stop(); studio.cmd.resetKeys("") } }
            TextButton { text: p.changing ? "Done" : "Change keys…"; glyph: p.changing ? "check" : "pencil"; onClicked: { p.stop(); p.changing = !p.changing; if (p.changing) filter.forceActiveFocus() } }
            IconButton { glyph: "x"; label: "Close shortcuts"; onClicked: p.close() }
        }
        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.c.line }
        Flickable {
            id: flick
            visible: !p.changing
            Layout.fillWidth: true; Layout.fillHeight: true; Layout.margins: 6
            contentHeight: flow.implicitHeight + 20; clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: Bar {}
            Row {
                id: flow
                x: 12; y: 8; spacing: 26
                // Two columns of about the same length.
                readonly property var halves: {
                    const all = studio.cmd.keyList, rows = all.reduce((n, g) => n + g.rows.length + 2, 0), out = [[], []]
                    let n = 0
                    for (const g of all) { out[n < rows / 2 ? 0 : 1].push(g); n += g.rows.length + 2 }
                    return out
                }
                Repeater {
                    model: 2
                    Column {
                        required property int index
                        spacing: 14; width: (flick.width - 60) / 2
                        Repeater {
                            model: flow.halves[index]
                            Column {
                                id: group
                                required property var modelData
                                width: parent.width; spacing: 2
                                Heading { text: group.modelData.group; color: Theme.c.accent; height: 20 }
                                Repeater {
                                    model: group.modelData.rows
                                    Item {
                                        required property var modelData
                                        width: group.width; height: Math.max(19, about.implicitHeight + 3)
                                        Words { width: 156; height: parent.height; text: modelData.keys; color: Theme.c.text2; font.pixelSize: Theme.sizeSmall }
                                        Words { id: about; x: 162; width: parent.width - 162; height: parent.height; text: modelData.title.replace("…", ""); wrapMode: Text.Wrap }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
        ListView {
            id: list
            objectName: "keys list"
            visible: p.changing
            Layout.fillWidth: true; Layout.fillHeight: true; Layout.margins: 6
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: Bar {}
            readonly property var words: filter.text.toLowerCase().split(" ").filter(w => w)
            model: p.changing ? studio.cmd.keyTable.filter(c => words.every(w => (c.title + " " + c.group + " " + c.keys).toLowerCase().includes(w))) : []
            delegate: Item {
                id: cell
                required property var modelData
                required property int index
                readonly property bool first: index === 0 || list.model[index - 1].group !== modelData.group
                width: list.width; height: 30 + (first ? 28 : 0)
                Heading { visible: cell.first; x: 12; height: 26; text: cell.modelData.group; color: Theme.c.accent; verticalAlignment: Text.AlignBottom }
                Rectangle {
                    id: row
                    readonly property var modelData: cell.modelData
                    anchors.bottom: parent.bottom
                    readonly property bool waits: p.catching === modelData.id
                    width: list.width; height: 30
                    radius: Theme.radius
                    color: waits ? Theme.c.accent_dim : over.hovered ? Theme.c.raised : "transparent"
                    HoverHandler { id: over }
                    Words { x: 12; width: parent.width - side.width - 30; height: parent.height; text: modelData.title.replace("…", ""); color: Theme.c.text }
                    Row {
                        id: side
                        anchors { right: parent.right; rightMargin: 14; verticalCenter: parent.verticalCenter }
                        spacing: 5
                        Words {
                            visible: row.waits
                            height: parent.height; font.pixelSize: Theme.sizeSmall; color: p.wanted ? Theme.c.warn : Theme.c.text
                            text: p.wanted ? (p.wanted.problem || p.wanted.shown + " is for “" + p.wanted.clash + "” now.") : "Press the new keys. Esc gives up."
                        }
                        TextButton { visible: row.waits && !!p.wanted && !p.wanted.problem; implicitHeight: 24; text: "Use it here"; onClicked: { studio.cmd.setKeys(row.modelData.id, p.wanted.keys); p.stop() } }
                        TextButton { visible: row.waits && !!p.wanted; implicitHeight: 24; flat: true; text: "Cancel"; onClicked: p.stop() }
                        IconButton { visible: !row.waits && modelData.changed; implicitWidth: 24; implicitHeight: 24; glyphSize: 13; glyph: "rotate-ccw"; label: "Back to the usual: " + (modelData.usual || "no keys"); onClicked: studio.cmd.resetKeys(row.modelData.id) }
                        IconButton { visible: !row.waits && modelData.keys !== "" && over.hovered; implicitWidth: 24; implicitHeight: 24; glyphSize: 13; glyph: "x"; label: "No keys for this"; onClicked: studio.cmd.setKeys(row.modelData.id, "") }
                        TextButton {
                            objectName: "keys " + row.modelData.id
                            visible: !row.waits
                            implicitHeight: 24; implicitWidth: Math.max(92, contentItem.implicitWidth + 20)
                            text: modelData.keys || (over.hovered || visualFocus ? "Add keys" : "–"); flat: modelData.keys === ""
                            tip: "Choose other keys"
                            onClicked: { p.wanted = null; p.catching = row.modelData.id; trap.forceActiveFocus() }
                        }
                    }
                }
            }
        }
        Item { // Takes the keys while a command waits for them.
            id: trap
            objectName: "keys trap"
            Keys.onShortcutOverride: e => e.accepted = p.catching !== ""
            Keys.onPressed: e => {
                if (!p.catching) return
                e.accepted = true
                if (e.key === Qt.Key_Escape) return p.stop()
                const got = studio.cmd.pressed(p.catching, e.key, e.modifiers)
                if (!got.keys && !got.problem) return // Only Ctrl, Shift or Alt so far.
                if (got.problem || got.clash) { p.wanted = got; return }
                studio.cmd.setKeys(p.catching, got.keys)
                p.stop()
            }
        }
    }
}
