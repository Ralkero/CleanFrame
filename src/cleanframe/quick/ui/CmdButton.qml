import QtQuick
// An icon button for one of the commands in commands.py: name, key, icon and state all come from there.
IconButton {
    property string command
    readonly property var about: { studio.cmd.changed; studio.cmd.keyList; return studio.cmd.info(command) }
    label: about.title.replace("…", "")
    objectName: command
    keys: about.keys
    glyph: about.icon
    why: studio.cmd.why(command, studio.cmd.tick)
    enabled: why === ""
    on: about.toggle && studio.cmd.on(command, studio.cmd.tick)
    onClicked: studio.cmd.run(command)
}
