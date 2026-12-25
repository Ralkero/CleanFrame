import QtQuick
import QtQuick.Layouts
// Name, slider, number, and a way back to the usual value.
RowLayout {
    id: f
    property string label
    property string tip
    property real value
    property real usual: value
    property alias from: track.from
    property alias to: track.to
    property real step: 1
    property alias unit: box.unit
    property alias zero: box.zero
    property alias digits: box.digits
    property int labelWidth: 78
    signal edited(real v)
    signal reset()
    spacing: 6
    Words {
        text: f.label; Layout.preferredWidth: f.labelWidth; color: f.enabled ? Theme.c.text : Theme.c.text3
        HoverHandler { id: over }
        Tip { visible: over.hovered && f.tip !== ""; text: f.tip }
    }
    Track { id: track; label: f.label; Layout.fillWidth: true; Layout.minimumWidth: 40; stepSize: f.step; value: f.value; onMoved: f.edited(value) }
    NumberBox { id: box; label: f.label; number: f.value; from: track.from; to: track.to; step: f.step; onEdited: v => f.edited(v) }
    IconButton {
        glyph: "rotate-ccw"; glyphSize: 13; implicitWidth: 20
        label: "Reset " + f.label.toLowerCase()
        enabled: f.enabled && f.value !== f.usual
        opacity: enabled ? 1 : 0
        onClicked: f.reset()
    }
}
