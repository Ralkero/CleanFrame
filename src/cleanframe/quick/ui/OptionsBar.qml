import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
// What the chosen tool can be set to, and how the picture is shown.
Rectangle {
    id: bar
    readonly property var hand: studio.hand
    readonly property var look: studio.look
    implicitHeight: Theme.control + (Theme.compact ? 8 : 11)
    // One list instead of six buttons as soon as both halves do not fit beside each other, and less of the rest after that.
    readonly property bool tight: tool.implicitWidth + ways.implicitWidth + 350 > width
    readonly property bool tiny: tool.implicitWidth + 430 > width || width < 640
    color: Theme.c.panel
    clip: true
    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.c.line }
    RowLayout {
        id: tool
        anchors { left: parent.left; leftMargin: Theme.pad; verticalCenter: parent.verticalCenter }
        spacing: 8
        Heading { text: studio.cmd.info("tool." + hand.tool).title; color: Theme.c.text; visible: bar.width > 860; Layout.preferredWidth: Math.max(62, implicitWidth) }
        Words { visible: hand.isRound && bar.width > 700; text: "Size"; color: Theme.c.text2 }
        Track {
            visible: hand.isRound && bar.width > 640; implicitWidth: bar.width > 800 ? 120 : 70
            label: "Brush size"; from: 0; to: 1; plain: true
            value: Math.log(hand.size) / Math.log(600)
            onMoved: hand.size = Math.round(Math.pow(600, value))
        }
        NumberBox { visible: hand.isRound; label: "Brush size"; number: hand.size; from: 1; to: 600; unit: " px"; onEdited: v => hand.size = v }
        Segments {
            visible: hand.isShape || hand.tool === "brush" || hand.tool === "eraser"
            label: "Paint kind"
            current: hand.target
            choices: [{ id: "remove", name: "Remove", tip: "Paint marks what should disappear" }, { id: "protect", name: "Protect", tip: "Paint marks what must stay exactly as it is" }]
            onChosen: id => hand.target = id
        }
        Segments {
            visible: hand.tool === "lens"
            label: "Magnifier"
            current: String(Math.round(look.lensPower))
            choices: [{ id: "2", name: "200%" }, { id: "4", name: "400%" }, { id: "8", name: "800%" }]
            onChosen: id => studio.cmd.run("lens." + id)
        }
        Check { visible: hand.tool === "lens" && bar.width > 740; text: "Stay in a corner"; on: studio.likes.lens_docked; onFlipped: on => studio.likes.lens_docked = on }
        Check { visible: hand.tool === "lens" && bar.width > 740; text: "Pixel grid"; tip: "From 800%"; on: studio.likes.lens_grid; onFlipped: on => studio.likes.lens_grid = on }
        Words { visible: !hand.isRound && !hand.isShape && hand.tool !== "lens" && bar.width > 980; text: hand.about; color: Theme.c.text3; Layout.maximumWidth: 300 }
    }
    RowLayout {
        anchors { right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter }
        spacing: 5
        Drop {
            visible: bar.tight
            flat: true; label: "Show"
            choices: ways.choices; current: look.compare
            onChosen: id => look.compare = id
        }
        Segments {
            id: ways
            visible: !bar.tight
            label: "Show"
            words: false
            current: look.compare
            choices: ["cleaned", "original", "split", "stack", "side", "difference"].map(n => { const a = studio.cmd.info("view." + n); return { id: n, name: a.title.replace("View: ", ""), icon: a.icon, keys: a.keys } })
            onChosen: id => look.compare = id
        }
        RowLayout {
            visible: look.compare === "difference"
            spacing: 2
            Words { text: "×"; color: Theme.c.text2 }
            NumberBox { implicitWidth: 36; label: "Amplify the difference"; number: look.difference; from: 1; to: 64; onEdited: v => look.setGain(v) }
        }
        Divider {}
        CmdButton { command: "masks" }
        IconButton {
            glyph: "chevron-down"; glyphSize: 13; implicitWidth: 18; label: "How masks are shown"
            on: maskMenu.visible
            onClicked: maskMenu.open()
            MaskMenu { id: maskMenu; y: parent.height + 6; x: parent.width - width }
        }
        CmdButton { command: "lens"; visible: !bar.tiny }
        Divider {}
        CmdButton { command: "zoom.out"; visible: bar.width > 760 }
        NumberBox { label: "Zoom"; number: look.percent; from: 1; to: 6400; step: 10; unit: "%"; implicitWidth: 52; onEdited: v => look.setPercent(v) }
        CmdButton { command: "zoom.in"; visible: bar.width > 760 }
        CmdButton { command: "fit"; on: look.isFitted }
        TextButton { flat: true; text: "1:1"; tip: "Actual size"; keys: "1"; objectName: "actual"; visible: !bar.tiny; onClicked: studio.cmd.run("actual") }
        CmdButton { command: "fullscreen"; glyph: "expand"; visible: bar.width > 820 }
    }
}
