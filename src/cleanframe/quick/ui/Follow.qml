import QtQuick
// Inside a Flickable: whatever gets the keyboard is scrolled into view.
Item {
    id: f
    required property Flickable view
    readonly property Item now: Window.activeFocusItem
    onNowChanged: {
        for (let p = now; p; p = p.parent) {
            if (p !== view.contentItem) continue
            const y = now.mapToItem(view.contentItem, 0, 0).y, room = 6
            const most = Math.max(0, view.contentHeight - view.height)
            if (y - room < view.contentY) view.contentY = Math.max(0, y - room)
            else if (y + now.height + room > view.contentY + view.height) view.contentY = Math.min(most, y + now.height + room - view.height)
            return
        }
    }
}
