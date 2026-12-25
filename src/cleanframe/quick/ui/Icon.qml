import QtQuick
Text {
    property string name
    text: name && Theme.g[name] ? Theme.g[name] : ""
    font.family: "lucide"
    font.pixelSize: 16
    color: Theme.c.text2
    horizontalAlignment: Text.AlignHCenter
    verticalAlignment: Text.AlignVCenter
    textFormat: Text.PlainText
    Accessible.ignored: true
    Behavior on color { ColorAnimation { duration: Theme.fast } }
}
