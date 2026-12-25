import QtQuick
import QtQuick.Controls.Basic
// A menu. Fill it with Choice, CmdChoice and Gap.
Menu {
    id: m
    padding: 5
    implicitWidth: { let w = 180; for (let i = 0; i < count; i++) w = Math.max(w, itemAt(i).wish || 0); return Math.min(420, w + 10) }
    cascade: true
    onAboutToShow: Theme.popups++
    onClosed: Theme.popups--
    delegate: Choice {}
    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.fast } }
    exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: Theme.fast } }
    background: Rectangle { color: Theme.c.raised; border.color: Theme.c.control_line; radius: Theme.popupRadius }
}
