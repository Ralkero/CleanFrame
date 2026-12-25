import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
// Which part of the masks is shown, how strongly, and what the colours mean.
Popup {
    id: p
    width: 268; padding: Theme.pad
    onAboutToShow: Theme.popups++
    onAboutToHide: Theme.popups--
    background: Rectangle { color: Theme.c.raised; border.color: Theme.c.control_line; radius: Theme.popupRadius }
    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.fast } }
    contentItem: ColumnLayout {
        spacing: 3
        Heading { text: "Show" }
        Repeater {
            model: ["all", "paint", "expanded", "feather", "effective", "blend", "protected"]
            AbstractButton {
                id: row
                required property string modelData
                readonly property bool on: studio.look.masks === modelData
                Layout.fillWidth: true; implicitHeight: Theme.control - 1
                focusPolicy: Qt.TabFocus
                objectName: "masks " + modelData
                Accessible.name: words.text; Accessible.role: Accessible.RadioButton; Accessible.checked: on
                onClicked: studio.show_masks(modelData)
                background: Rectangle { radius: Theme.radius; color: row.on ? Theme.c.accent_dim : row.hovered ? Theme.c.hover : "transparent"; border.color: Theme.c.accent; border.width: row.visualFocus ? 1 : 0 }
                contentItem: Words { id: words; leftPadding: 7; text: studio.cmd.info("masks." + row.modelData).title.replace("Masks: ", "") }
            }
        }
        Item { implicitHeight: 4 }
        Heading { text: "Strength" }
        Field { Layout.fillWidth: true; label: "Removal"; labelWidth: 62; from: 0; to: 100; step: 5; unit: "%"; value: Math.round(studio.likes.mask_opacity * 100); onEdited: v => studio.likes.mask_opacity = v / 100 }
        Field { Layout.fillWidth: true; label: "Protected"; labelWidth: 62; from: 0; to: 100; step: 5; unit: "%"; value: Math.round(studio.likes.shield_opacity * 100); onEdited: v => studio.likes.shield_opacity = v / 100 }
        Check { text: "Show what the colours mean"; on: studio.likes.legend; onFlipped: on => studio.likes.legend = on }
        TextButton { text: "Change the colours…"; flat: true; onClicked: { p.close(); studio.cmd.run("settings") } }
    }
}
