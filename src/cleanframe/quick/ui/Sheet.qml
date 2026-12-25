import QtQuick
import QtQuick.Controls.Basic
// A panel in front of the window. Esc and a click beside it close it.
Popup {
    id: p
    property string title
    parent: Overlay.overlay
    modal: true; focus: true
    padding: 0
    x: Math.round((parent.width - width) / 2); y: Math.round((parent.height - height) / 2)
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    onAboutToShow: Theme.popups++
    onAboutToHide: Theme.popups--
    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.slow } } // No fading out: until it ends, Qt gives no key to the window.
    Overlay.modal: Rectangle { color: "#8006080b" }
    background: Rectangle { color: Theme.c.panel; border.color: Theme.c.control_line; radius: Theme.popupRadius }
}
