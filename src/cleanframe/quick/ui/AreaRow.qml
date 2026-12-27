import QtQuick
import QtQuick.Controls.Basic
// One area in the list: click to select, double-click to rename.
Rectangle {
    id: r
    required property int index
    required property string name
    required property string about
    required property string state_
    required property color tint
    required property bool on
    required property bool seen
    required property bool locked
    required property bool chosen
    required property bool own
    required property bool shield
    required property int percent
    property bool editing: false
    signal menuWanted(real x, real y)
    function rename() { editing = true; field.text = name; field.forceActiveFocus(); field.selectAll() }
    height: Theme.row
    radius: Theme.radius
    color: chosen ? Theme.c.accent_dim : over.hovered ? Theme.c.raised : "transparent"
    Behavior on color { ColorAnimation { duration: Theme.fast } }
    objectName: "area " + index
    Accessible.role: Accessible.ListItem
    Accessible.name: name
    Accessible.description: about
    Accessible.selected: chosen
    HoverHandler { id: over }
    Tip { visible: over.hovered && !r.editing && !buttons.hovered; delay: 900; text: r.about }
    TapHandler { onTapped: studio.paint.select(r.index); onDoubleTapped: r.rename() }
    TapHandler { acceptedButtons: Qt.RightButton; onTapped: e => { studio.paint.select(r.index); r.menuWanted(e.position.x, e.position.y) } }
    Rectangle { x: 5; y: 5; width: 4; height: parent.height - 10; radius: 2; color: r.tint; opacity: r.on ? 1 : 0.35 }
    Icon {
        id: mark
        x: 14; width: 16; height: parent.height; font.pixelSize: 14
        name: ({ done: "circle-check", part: "contrast", busy: "loader-circle", none: "circle", empty: "circle-dashed", off: "power", changed: "refresh-cw", damaged: "triangle-alert", error: "circle-alert" })[r.state_] || "circle"
        color: ({ done: Theme.c.done, part: Theme.c.warn, busy: Theme.c.busy, changed: Theme.c.warn, damaged: Theme.c.error, error: Theme.c.error })[r.state_] || Theme.c.text3
        RotationAnimation on rotation { running: r.state_ === "busy" && Theme.fast > 0; from: 0; to: 360; duration: 1400; loops: Animation.Infinite; onRunningChanged: if (!running) mark.rotation = 0 }
    }
    Words {
        x: 36; height: parent.height
        width: r.width - x - buttons.width - 6 - (percent_.visible ? percent_.width + 4 : 0)
        visible: !r.editing
        text: r.name; font.weight: r.chosen ? Font.Medium : Font.Normal
        color: r.on ? Theme.c.text : Theme.c.text3
    }
    Words { id: percent_; anchors { right: buttons.left; rightMargin: 4 } height: parent.height; visible: r.percent > 0 && r.percent < 100 && !r.editing; text: r.percent + "%"; font.pixelSize: Theme.sizeSmall; color: Theme.c.text2 }
    TextField {
        id: field
        visible: r.editing
        x: 32; width: r.width - 38; height: parent.height - 4; y: 2
        padding: 0; leftPadding: 4
        font.family: Theme.family; font.pixelSize: Theme.sizeBody; color: Theme.c.text
        selectByMouse: true; maximumLength: 80
        verticalAlignment: TextInput.AlignVCenter
        Accessible.name: "Name of the area"
        background: Rectangle { color: Theme.c.back; radius: Theme.radius; border.color: Theme.c.accent }
        onAccepted: { studio.paint.rename(r.index, text); r.editing = false }
        onActiveFocusChanged: if (!activeFocus && r.editing) { studio.paint.rename(r.index, text); r.editing = false }
        Keys.onEscapePressed: { text = r.name; r.editing = false }
    }
    Row {
        id: buttons
        readonly property bool hovered: a.hovered || b.hovered || c.hovered || d.hovered
        visible: !r.editing
        anchors { right: parent.right; rightMargin: 3; verticalCenter: parent.verticalCenter }
        component Small: IconButton { implicitWidth: 21; implicitHeight: 22; glyphSize: 14 }
        Small { id: a; visible: over.hovered || !r.on || visualFocus; glyph: "power"; label: r.on ? "Switch off: previews and exports leave this area out" : "Switch on: previews and exports clean this area again"; tint: r.on ? Theme.c.text2 : Theme.c.warn; onClicked: studio.paint.flip(r.index, "on") }
        Small { id: b; visible: over.hovered || r.chosen || !r.seen || visualFocus; glyph: r.seen ? "eye" : "eye-off"; label: r.seen ? "Hide its paint. Only what you see here changes, not the result" : "Show its paint. It is cleaned either way"; tint: r.seen ? Theme.c.text2 : Theme.c.warn; onClicked: studio.paint.flip(r.index, "seen") }
        Small { id: c; visible: over.hovered || r.chosen || r.locked || visualFocus; glyph: r.locked ? "lock" : "lock-open"; label: r.locked ? "Unlock, so that it can be changed again" : "Lock against changes by accident. It is still cleaned"; tint: r.locked ? Theme.c.accent : Theme.c.text2; onClicked: studio.paint.flip(r.index, "locked") }
        Small { id: d; visible: over.hovered || r.chosen; glyph: "ellipsis-vertical"; label: "More for this area"; onClicked: { studio.paint.select(r.index); r.menuWanted(r.width, r.height) } }
    }
}
