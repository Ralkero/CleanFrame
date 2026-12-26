import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
// Everything about what is heard. None of it changes an export.
Popup {
    id: p
    readonly property var sound: studio.sound
    readonly property var now: sound.now
    width: 290
    padding: 12
    onAboutToShow: sound.lookForOutputs()
    background: Rectangle { color: Theme.c.raised; border.color: Theme.c.control_line; radius: Theme.radius }
    contentItem: ColumnLayout {
        spacing: 6
        Words { visible: p.now.problem !== ""; text: p.now.problem + "."; Layout.fillWidth: true; wrapMode: Text.Wrap; lineHeight: 1.2; color: p.now.state === "none" || p.now.state === "speed" ? Theme.c.text2 : Theme.c.warn; font.pixelSize: Theme.sizeSmall; Layout.bottomMargin: 4 }
        RowLayout {
            spacing: 6
            CmdButton { command: "mute" }
            Track { objectName: "volume in panel"; label: "Volume"; Layout.fillWidth: true; value: p.now.volume; opacity: p.now.muted ? 0.5 : 1; onMoved: sound.setVolume(value) }
            Words { text: p.now.percent; Layout.preferredWidth: 38; horizontalAlignment: Text.AlignRight; color: p.now.muted ? Theme.c.text3 : Theme.c.text; font.pixelSize: Theme.sizeSmall }
        }
        Words { visible: p.sound.tracks.length > 1; text: "Track"; color: Theme.c.text2; font.pixelSize: Theme.sizeSmall; Layout.topMargin: 4 }
        Drop { objectName: "sound track"; visible: p.sound.tracks.length > 1; label: "Sound track"; Layout.fillWidth: true; choices: p.sound.tracks; current: p.sound.current; onChosen: n => p.sound.setTrack(n) }
        Words { visible: p.sound.tracks.length > 0; text: { const t = p.sound.tracks.find(x => x.id === p.sound.current); return t ? t.note : "" } Layout.fillWidth: true; elide: Text.ElideRight; color: Theme.c.text3; font.pixelSize: Theme.sizeSmall }
        Words { text: "Output"; color: Theme.c.text2; font.pixelSize: Theme.sizeSmall; Layout.topMargin: 4 }
        Drop { label: "Sound output"; Layout.fillWidth: true; choices: p.sound.outputs; current: studio.likes.output; onChosen: k => studio.likes.output = k }
        RowLayout {
            Layout.topMargin: 4
            Words { text: "Sound comes later by"; color: Theme.c.text2; font.pixelSize: Theme.sizeSmall; Layout.fillWidth: true }
            NumberBox { label: "Milliseconds that the sound comes late"; number: studio.likes.sound_delay; from: -500; to: 1000; implicitWidth: 56; onEdited: v => studio.likes.sound_delay = v }
            Words { text: "ms"; color: Theme.c.text2; font.pixelSize: Theme.sizeSmall }
        }
        Words { text: "For wireless headphones that do not tell Windows about their delay."; Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.c.text3; font.pixelSize: Theme.sizeSmall; lineHeight: 1.2 }
        Check { text: "Sound while moving the playhead"; on: studio.likes.scrub_sound; onFlipped: on => studio.likes.scrub_sound = on }
    }
}
