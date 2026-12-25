import QtQuick
Choices {
    id: m
    width: 380
    Instantiator {
        model: studio.files.files
        delegate: Choice {
            required property var modelData
            text: modelData.name
            note: modelData.there ? modelData.when : "not there any more"
            glyph: modelData.pinned ? "pin" : modelData.project ? "layers" : "file-video"
            onTriggered: studio.open(modelData.path)
            Tip { visible: parent.hovered; text: modelData.path }
        }
        onObjectAdded: (i, o) => m.insertItem(i, o)
        onObjectRemoved: (i, o) => m.removeItem(o)
    }
    Choice { visible: studio.files.files.length === 0; enabled: false; text: studio.likes.history ? "Nothing was opened yet" : "The list is switched off in Settings" }
    Gap { visible: studio.files.files.length > 0 }
    CmdChoice { command: "recent.clear"; visible: studio.files.files.length > 0 }
}
