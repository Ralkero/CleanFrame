import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
// Name, slider and a number that can be typed.
RowLayout {
    id: f
    property string label
    property string tip
    property real value
    property real from
    property real to
    property real step: 1
    property string unit: ""
    property string zero: ""
    property int digits: 0
    signal edited(real v)
    spacing: 6
    Words {
        text: f.label; Layout.preferredWidth: 88
        HoverHandler { id: h }
        ToolTip.visible: h.hovered && f.tip !== ""; ToolTip.delay: 500; ToolTip.text: f.tip
    }
    Track { label: f.label; Layout.fillWidth: true; from: f.from; to: f.to; stepSize: f.step; value: f.value; onMoved: f.edited(value) }
    TextField {
        id: box
        Layout.preferredWidth: 60; Layout.preferredHeight: Theme.control
        text: f.zero && f.value === 0 ? f.zero : f.value.toFixed(f.digits) + f.unit
        objectName: f.label + " number"
        Accessible.name: f.label
        horizontalAlignment: TextInput.AlignHCenter
        verticalAlignment: TextInput.AlignVCenter
        padding: 0
        font.family: "Inter"; font.pixelSize: Theme.body; color: Theme.c.text
        selectByMouse: true
        background: Rectangle { radius: Theme.radius; color: Theme.c.back; border.color: box.activeFocus ? Theme.c.accent : Theme.c.control_line }
        onActiveFocusChanged: if (activeFocus) selectAll()
        onEditingFinished: {
            const v = parseFloat(text)
            if (!isNaN(v)) f.edited(Math.min(f.to, Math.max(f.from, v)))
            text = Qt.binding(() => f.zero && f.value === 0 ? f.zero : f.value.toFixed(f.digits) + f.unit)
        }
    }
}
