import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
Sheet {
    id: p
    readonly property var l: studio.likes
    width: Math.min(560, parent.width - 40); height: Math.min(640, parent.height - 40)
    component Part: Heading { Layout.topMargin: 14; Layout.bottomMargin: 2; color: Theme.c.text }
    component About: Words { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.c.text3; font.pixelSize: Theme.sizeSmall; lineHeight: 1.2 }
    contentItem: ColumnLayout {
        spacing: 0
        RowLayout {
            Layout.fillWidth: true; Layout.margins: 8; Layout.leftMargin: 18
            Words { text: "Settings"; font.pixelSize: Theme.sizeTitle; font.weight: Font.DemiBold; Layout.fillWidth: true }
            IconButton { glyph: "x"; label: "Close settings"; onClicked: p.close() }
        }
        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.c.line }
        Flickable {
            id: flick
            Layout.fillWidth: true; Layout.fillHeight: true
            contentHeight: c.implicitHeight + 24; clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: Bar {}
            Follow { view: flick }
            ColumnLayout {
                id: c
                x: 18; width: flick.width - 40
                spacing: 3
                Part { text: "Previews and playback" }
                Check { text: "Play a preview when it is ready"; on: l.autoplay; onFlipped: on => l.autoplay = on }
                RowLayout {
                    Words { text: "Repeat"; Layout.preferredWidth: 90 }
                    Drop { label: "Repeat"; choices: studio.time.loops; current: l.loop; onChosen: id => studio.time.setLoop(id) }
                }
                Part { text: "Sound" }
                About { text: "Only what is heard here. An export always keeps the video's own sound." }
                RowLayout {
                    Words { text: "Output"; Layout.preferredWidth: 90 }
                    Drop { label: "Sound output in settings"; choices: studio.sound.outputs; current: l.output; onChosen: id => l.output = id; Component.onCompleted: studio.sound.lookForOutputs() }
                }
                Check { text: "Sound while moving the playhead"; tip: "A short piece for each frame the playhead comes to"; on: l.scrub_sound; onFlipped: on => l.scrub_sound = on }
                Part { text: "Timeline" }
                Check { text: "Show a picture under the mouse"; on: l.hover; onFlipped: on => l.hover = on }
                Check { text: "Snap to the playhead, markers and edges"; tip: "Hold Alt while dragging to leave it out once"; on: l.snap; onFlipped: on => l.snap = on }
                Check { text: "Follow the playhead"; on: l.follow; onFlipped: on => l.follow = on }
                Check { text: "Keep the playhead in the middle"; on: l.centered; onFlipped: on => l.centered = on }
                Part { text: "Exports" }
                RowLayout {
                    Words { text: "Names"; Layout.preferredWidth: 90 }
                    Entry { id: names; objectName: "export name"; Layout.fillWidth: true; implicitHeight: Theme.control; label: "Pattern for the names of exports"; text: l.export_name; maximumLength: 200
                        onEditingFinished: { if (!studio.badName(text)) l.export_name = text; else text = Qt.binding(() => l.export_name) } }
                }
                About { text: studio.badName(names.text) || "For example “" + studio.sampleName(names.text) + "”. Possible: " + studio.nameFields }
                Part { text: "Long work" }
                RowLayout {
                    Words { text: "Notify"; Layout.preferredWidth: 90 }
                    Drop { label: "Notify"; choices: [{ id: "queue", name: "When everything is finished" }, { id: "job", name: "After each job" }, { id: "off", name: "Never" }]; current: l.notify; onChosen: id => l.notify = id }
                }
                About { text: "Only while another window is in front. If a job does not work, you hear about it at once, unless this is off." }
                Check { text: "Play the system's sound when everything is finished"; enabled: l.notify !== "off"; on: l.notify_sound; onFlipped: on => l.notify_sound = on }
                Check { text: "Progress on the button in the taskbar"; on: l.taskbar; onFlipped: on => l.taskbar = on }
                Check { text: "Icon beside the clock while something runs"; tip: "Its tooltip says how far it is"; on: l.tray; onFlipped: on => l.tray = on }
                Check { text: "Minimize to the icon beside the clock"; tip: "Work goes on. A click on the icon brings the window back."; on: l.to_tray; onFlipped: on => l.to_tray = on }
                Check { text: "Keep the computer awake while something runs"; tip: "The screen may still switch off. Your power settings stay as they are."; on: l.stay_awake; onFlipped: on => l.stay_awake = on }
                Part { text: "Colours of the masks" }
                About { text: "Only how masks look on screen. This never changes a result." }
                Repeater {
                    model: [["color_paint", "Paint"], ["color_expand", "Expansion"], ["color_feather", "Soft edge"], ["color_protect", "Protected"], ["color_other", "Other areas"]]
                    RowLayout {
                        required property var modelData
                        spacing: 8
                        Words { text: modelData[1]; Layout.preferredWidth: 90 }
                        AbstractButton {
                            id: swatch
                            implicitWidth: 44; implicitHeight: Theme.control - 3
                            focusPolicy: Qt.TabFocus
                            objectName: "colour " + modelData[0]
                            Accessible.name: "Colour of " + modelData[1]
                            background: Rectangle { radius: Theme.radius; color: l[modelData[0]]; border.color: swatch.hovered || swatch.visualFocus ? "white" : Theme.c.control_line }
                            onClicked: { picker.key = modelData[0]; picker.selectedColor = l[modelData[0]]; picker.open() }
                        }
                        Entry {
                            implicitWidth: 86; implicitHeight: Theme.control; label: "Colour code of " + modelData[1]; placeholderText: ""
                            text: l[modelData[0]]; maximumLength: 7
                            onEditingFinished: { if (/^#[0-9a-fA-F]{6}$/.test(text)) l[modelData[0]] = text; text = Qt.binding(() => l[modelData[0]]) }
                        }
                    }
                }
                TextButton { text: "Usual colours"; onClicked: studio.resetColors() }
                Part { text: "Layout" }
                RowLayout {
                    Words { text: "Spacing"; Layout.preferredWidth: 90 }
                    Drop { label: "Spacing"; choices: [{ id: "auto", name: "By window size" }, { id: "comfortable", name: "Comfortable" }, { id: "compact", name: "Compact" }]; current: l.density; onChosen: id => l.density = id }
                }
                Check { text: "Less movement"; tip: "No fading and sliding of panels and menus"; on: l.reduced_motion; onFlipped: on => l.reduced_motion = on }
                TextButton { command: "workspace.reset"; glyph: "" }
                Part { text: "Files" }
                Check { text: "Remember recent files"; tip: "The list stays on this computer. Switching this off also deletes it."; on: l.history; onFlipped: on => l.history = on }
                Check { text: "Open the last file when CleanFrame starts"; enabled: l.history; on: l.reopen; onFlipped: on => l.reopen = on }
                Part { text: "Window" }
                About { text: "The classic window stays available. Projects and finished results work in both." }
                TextButton { command: "classic"; glyph: "" }
            }
        }
    }
    ColorDialog { id: picker; property string key; options: ColorDialog.DontUseNativeDialog; onAccepted: l[key] = selectedColor.toString().slice(-6).replace(/^/, "#") }
}
