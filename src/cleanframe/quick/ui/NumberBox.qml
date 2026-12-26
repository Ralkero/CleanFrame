import QtQuick
import QtQuick.Controls.Basic
// A number that can be typed. The arrow keys and the wheel change it by one step, with Shift by ten.
TextField {
    id: box
    property string label
    property real number
    property real from: 0
    property real to: 100
    property real step: 1
    property int digits: 0
    property string unit
    property string zero // Shown instead of 0.
    signal edited(real v)
    function shown() { return zero && number === 0 ? zero : number.toFixed(digits) + unit }
    function send(v) { if (!isNaN(v)) edited(Math.min(to, Math.max(from, v))); text = Qt.binding(() => shown()) }
    text: shown()
    objectName: label + " number"
    Accessible.name: label
    implicitWidth: 58; implicitHeight: Theme.control
    horizontalAlignment: TextInput.AlignHCenter; verticalAlignment: TextInput.AlignVCenter
    padding: 0; leftPadding: 4; rightPadding: 4
    font.family: Theme.family; font.pixelSize: Theme.sizeBody; font.features: Theme.digits
    color: enabled ? Theme.c.text : Theme.c.text3
    selectionColor: Theme.c.accent; selectedTextColor: Theme.c.on_accent
    selectByMouse: true
    background: Rectangle {
        radius: Theme.radius; color: Theme.c.back
        border.color: box.activeFocus ? Theme.c.accent : box.hovered ? Theme.c.text3 : Theme.c.control_line
    }
    onActiveFocusChanged: if (activeFocus) selectAll()
    onEditingFinished: if (text !== shown()) send(parseFloat(text.replace(",", ".")))
    onAccepted: focus = false
    Keys.onEscapePressed: { text = Qt.binding(() => shown()); focus = false }
    Keys.onSpacePressed: { focus = false; studio.cmd.run("play") } // Never part of a number, and everywhere else it plays.
    Keys.onUpPressed: e => { send(number + step * (e.modifiers & Qt.ShiftModifier ? 10 : 1)); selectAll() }
    Keys.onDownPressed: e => { send(number - step * (e.modifiers & Qt.ShiftModifier ? 10 : 1)); selectAll() }
    WheelHandler { enabled: box.activeFocus; onWheel: e => box.send(box.number + (e.angleDelta.y > 0 ? 1 : -1) * box.step * (e.modifiers & Qt.ShiftModifier ? 10 : 1)) }
}
