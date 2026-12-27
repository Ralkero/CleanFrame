import QtQuick
Choice {
    property string command
    property string title
    readonly property var about: { studio.cmd.changed; studio.cmd.keyList; return studio.cmd.info(command) }
    readonly property string why: studio.cmd.why(command, studio.cmd.tick)
    text: title || about.title
    objectName: "menu " + command
    glyph: about.icon
    keys: about.keys
    enabled: why === ""
    on: about.toggle && studio.cmd.on(command, studio.cmd.tick)
    onTriggered: studio.cmd.run(command)
    Tip { visible: parent.hovered && parent.why !== ""; text: parent.why }
}
