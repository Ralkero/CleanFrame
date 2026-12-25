import QtQuick
// What the colours over the picture mean, and how many pixels there are.
Rectangle {
    id: l
    readonly property var px: studio.paint.pixels
    readonly property string mode: studio.look.masks
    readonly property var rows: mode === "blend" ? [["#ffffff", "White is replaced, black stays"], ...(studio.paint.number > 1 ? [["color_other", "Other areas"]] : [])] : [
        ["color_paint", "Paint", px.paint, ["all", "paint", "expanded", "effective"]], ["color_expand", "Expansion", px.expansion, ["all", "expanded", "effective"]],
        ["color_feather", "Soft edge", px.feather, ["all", "feather", "effective"]], ["color_protect", "Protected", px.protected, ["all", "protected"]],
        ["color_other", "Other areas", -1, ["all", "effective"]]].filter(r => r[3].includes(mode) && (r[2] > 0 || (r[2] === -1 && studio.paint.number > 1)))
    visible: studio.likes.legend && !studio.paint.masksHidden && rows.length > 0 && !studio.time.isPlaying && !studio.look.held
    width: line.implicitWidth + 16; height: 24; radius: Theme.radius
    color: Theme.alpha(Theme.c.back, 0.82)
    Row {
        id: line
        anchors.centerIn: parent; spacing: 12
        Repeater {
            model: l.rows
            Row {
                required property var modelData
                spacing: 5
                Rectangle { width: 9; height: 9; radius: 2; anchors.verticalCenter: parent.verticalCenter; color: modelData[0].startsWith("#") ? modelData[0] : studio.likes[modelData[0]] }
                Words { text: modelData[1]; font.pixelSize: Theme.sizeSmall }
                Words { visible: modelData[2] > 0 && l.parent.width > 620; text: Number(modelData[2] || 0).toLocaleString(Qt.locale(), "f", 0) + " px"; font.pixelSize: Theme.sizeSmall; color: Theme.c.text2 }
            }
        }
    }
}
