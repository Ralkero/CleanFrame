import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
Rectangle {
    id: p
    color: Theme.c.panel
    property var view
    property real seconds: 2
    readonly property var s: studio.settings
    Rectangle { width: 1; height: parent.height; color: Theme.c.line }
    ColumnLayout {
        anchors.fill: parent; anchors.margins: 12; spacing: 8
        ScrollView {
            id: scroll
            Layout.fillWidth: true; Layout.fillHeight: true
            contentWidth: availableWidth
            clip: true
            ColumnLayout {
                width: scroll.availableWidth; spacing: 7
                Words { text: "Areas"; font.pixelSize: 14; font.weight: Font.DemiBold }
                Repeater {
                    model: studio.areaModel
                    Rectangle {
                        id: row
                        required property int index
                        required property string name
                        required property int start
                        required property int stop
                        required property bool on
                        required property bool seen
                        required property bool locked
                        required property bool chosen
                        required property bool painted
                        required property int percent
                        required property bool own
                        Layout.fillWidth: true; implicitHeight: 40
                        color: chosen ? Theme.c.accent_dim : area.containsMouse ? Theme.c.hover : "transparent"; radius: 4
                        MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; onClicked: studio.choose(row.index); onDoubleClicked: { edit.visible = true; edit.forceActiveFocus(); edit.selectAll() } }
                        CheckBox {
                            id: tick
                            x: 4; anchors.verticalCenter: parent.verticalCenter; checked: row.on; padding: 4
                            Accessible.name: "Remove " + row.name
                            onClicked: { studio.flip(row.index, "enabled"); checked = Qt.binding(() => row.on) }
                            indicator: Rectangle { x: 4; y: 4; width: 15; height: 15; radius: 3; color: tick.checked ? Theme.c.accent : Theme.c.back; border.color: Theme.c.control_line; Icon { anchors.centerIn: parent; visible: tick.checked; glyph: "\ue06c"; font.pixelSize: 12; color: Theme.c.on_accent } }
                        }
                        Words { x: 32; y: 5; width: parent.width - 90; text: row.name; font.weight: Font.Medium }
                        Words { x: 32; y: 22; width: parent.width - 90; font.pixelSize: Theme.small; color: Theme.c.text2
                                text: !row.painted ? "Nothing painted yet" : (row.start === 0 && row.stop === studio.frames ? "Whole video" : studio.clock(studio.timeOf(row.start)) + " – " + studio.clock(studio.timeOf(row.stop))) + "  ·  " + row.percent + " %" + (row.own ? "  ·  own settings" : "") }
                        TextField { id: edit; visible: false; x: 28; y: 6; width: parent.width - 90; text: row.name; color: Theme.c.text; font.family: "Inter"; font.pixelSize: Theme.body
                                    onAccepted: { studio.rename(row.index, text); visible = false } onActiveFocusChanged: if (!activeFocus) visible = false }
                        IconButton { anchors.right: parent.right; anchors.rightMargin: 28; anchors.verticalCenter: parent.verticalCenter; size: 24; glyph: row.seen ? "\ue0ba" : "\ue0bb"; label: row.seen ? "Hide" : "Show"; onClicked: studio.flip(row.index, "visible") }
                        IconButton { anchors.right: parent.right; anchors.rightMargin: 4; anchors.verticalCenter: parent.verticalCenter; size: 24; glyph: row.locked ? "\ue10b" : "\ue10c"; label: row.locked ? "Unlock" : "Lock"; onClicked: studio.flip(row.index, "locked") }
                    }
                }
                RowLayout {
                    enabled: studio.isOpen
                    TextButton { glyph: "\ue13d"; text: "Add area"; onClicked: studio.areaAction("add") }
                    IconButton { glyph: "\ue09e"; label: "Duplicate area"; keys: "Ctrl+D"; onClicked: studio.areaAction("duplicate") }
                    IconButton { glyph: "\ue18e"; label: "Delete area"; onClicked: studio.areaAction("delete") }
                }
                Rectangle { Layout.fillWidth: true; height: 1; color: Theme.c.line }
                Words { text: "Removal"; font.pixelSize: 14; font.weight: Font.DemiBold }
                ComboBox {
                    id: method
                    Layout.fillWidth: true; implicitHeight: 28
                    objectName: "Method"; Accessible.name: "Method"
                    model: studio.methods; textRole: "name"; valueRole: "id"
                    currentIndex: studio.methods.findIndex(m => m.id === p.s.backend)
                    onActivated: { studio.setValue("backend", currentValue); currentIndex = Qt.binding(() => studio.methods.findIndex(m => m.id === p.s.backend)) }
                    contentItem: Words { leftPadding: 10; text: method.displayText }
                    background: Rectangle { radius: 4; color: method.hovered ? Theme.c.hover : Theme.c.raised; border.color: method.visualFocus ? Theme.c.accent : Theme.c.control_line }
                    indicator: Icon { x: method.width - 22; height: method.height; glyph: "\ue06d" }
                    delegate: ItemDelegate { width: method.width; height: 28; highlighted: method.highlightedIndex === index
                        contentItem: Words { text: modelData.name } background: Rectangle { color: highlighted ? Theme.c.hover : Theme.c.raised } }
                    popup: Popup { y: method.height + 2; width: method.width; padding: 1; implicitHeight: contentItem.implicitHeight + 2
                        contentItem: ListView { clip: true; implicitHeight: contentHeight; model: method.popup.visible ? method.delegateModel : null; currentIndex: method.highlightedIndex }
                        background: Rectangle { color: Theme.c.raised; border.color: Theme.c.control_line; radius: 4 } }
                }
                Field { Layout.fillWidth: true; label: "Expansion"; tip: "Grows or shrinks the painted area"; value: p.s.expand; from: -20; to: 80; unit: " px"; onEdited: v => studio.setValue("expand", v) }
                Field { Layout.fillWidth: true; label: "Feather"; tip: "Softens the edge of the repair"; value: p.s.feather; from: 0; to: 60; unit: " px"; onEdited: v => studio.setValue("feather", v) }
                Field { Layout.fillWidth: true; label: "Surroundings"; tip: "How much picture around the area the AI sees"; value: p.s.context; from: 0.5; to: 4; step: 0.05; digits: 2; unit: "×"; onEdited: v => studio.setValue("context", v) }
                Field { Layout.fillWidth: true; label: "Window"; tip: "Frames that are worked on together"; value: p.s.window; from: 0; to: 200; zero: "Auto"; onEdited: v => studio.setValue("window", v) }
                CheckBox {
                    id: own
                    checked: p.s.own; text: "Only for this area"; padding: 2
                    onClicked: { studio.setOwn(checked); checked = Qt.binding(() => p.s.own) }
                    indicator: Rectangle { y: 4; width: 15; height: 15; radius: 3; color: own.checked ? Theme.c.accent : Theme.c.back; border.color: Theme.c.control_line; Icon { anchors.centerIn: parent; visible: own.checked; glyph: "\ue06c"; font.pixelSize: 12; color: Theme.c.on_accent } }
                    contentItem: Words { leftPadding: 22; text: own.text }
                }
                Rectangle { Layout.fillWidth: true; height: 1; color: Theme.c.line }
                Words { text: "What gets changed"; font.pixelSize: 14; font.weight: Font.DemiBold }
                Repeater {
                    model: [["Paint", Theme.c.paint], ["Expansion", Theme.c.expand], ["Feather", Theme.c.feather]]
                    RowLayout {
                        Layout.fillWidth: true
                        Rectangle { width: 12; height: 12; radius: 3; color: modelData[1] }
                        Words { text: modelData[0]; Layout.fillWidth: true }
                        Words { color: Theme.c.text2; font.pixelSize: Theme.small; text: (index ? "+" : "") + Number(studio.counts[index]).toLocaleString(Qt.locale("en_US"), "f", 0) + " px" }
                        IconButton { size: 20; glyph: p.view.show[index] ? "\ue0ba" : "\ue0bb"; label: "Show " + modelData[0].toLowerCase()
                                     onClicked: { const v = p.view.show.slice(); v[index] = !v[index]; p.view.show = v } }
                    }
                }
                Field { Layout.fillWidth: true; label: "Opacity"; value: Math.round(p.view.opacity_ * 100); from: 0; to: 100; unit: " %"; onEdited: v => p.view.opacity_ = v / 100 }
            }
        }
        ColumnLayout {
            visible: studio.work.on
            Layout.fillWidth: true; spacing: 4
            RowLayout { Words { text: studio.work.title; font.weight: Font.Medium; Layout.fillWidth: true } Words { text: Math.round(studio.work.fraction * 100) + " %"; color: Theme.c.text2 } }
            Rectangle { Layout.fillWidth: true; height: 6; radius: 3; color: Theme.c.back; border.color: Theme.c.control_line
                        Rectangle { width: parent.width * studio.work.fraction; height: 6; radius: 3; color: studio.work.paused ? Theme.c.warn : Theme.c.accent } }
            Words { text: studio.work.paused ? "Paused" : studio.work.stage; color: Theme.c.text2; font.pixelSize: Theme.small; Layout.fillWidth: true }
            RowLayout { TextButton { text: studio.work.paused ? "Continue" : "Pause"; onClicked: studio.control("pause") } TextButton { text: "Stop"; tip: "Everything finished so far is kept"; onClicked: studio.control("cancel") } }
        }
        RowLayout {
            Layout.fillWidth: true
            enabled: studio.isOpen && studio.engineReady && !studio.work.on
            TextButton { Layout.fillWidth: true; primary: true; glyph: "\ue13c"; text: "Preview"; tip: "Clean " + p.seconds + " seconds around the playhead   P"; onClicked: studio.preview(p.seconds) }
            TextButton { Layout.fillWidth: true; glyph: "\ue0d0"; text: "Clean all"; onClicked: studio.cleanAll() }
        }
    }
}
