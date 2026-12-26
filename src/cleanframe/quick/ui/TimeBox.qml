import QtQuick
// A time that can be typed: 1:23.5, 83.5 or, with an f, a frame number.
Entry {
    id: t
    property string value
    signal entered(string text)
    text: value
    implicitHeight: Theme.control
    horizontalAlignment: TextInput.AlignHCenter
    font.features: Theme.digits
    leftPadding: 4; rightPadding: 4
    placeholderText: ""
    onActiveFocusChanged: if (activeFocus) selectAll()
    onEditingFinished: { if (text !== value) entered(text); text = Qt.binding(() => value) }
    onAccepted: focus = false
    Keys.onSpacePressed: { focus = false; studio.cmd.run("play") } // Never part of a time, and everywhere else it plays.
    Keys.onEscapePressed: { text = Qt.binding(() => value); focus = false }
}
