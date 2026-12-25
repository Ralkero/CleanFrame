import QtQuick
Text {
    property string glyph
    text: glyph
    font.family: "lucide"
    font.pixelSize: 15
    color: Theme.c.text2
    horizontalAlignment: Text.AlignHCenter
    verticalAlignment: Text.AlignVCenter
    Accessible.ignored: true
}
