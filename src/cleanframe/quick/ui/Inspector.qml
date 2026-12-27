import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
// The selected area: what it covers, how it is repaired, and previews of it.
Rectangle {
    id: ins
    property real most: 480
    readonly property var paint: studio.paint
    readonly property var now: paint.values
    readonly property var area: paint.selected
    readonly property bool free: !area.locked
    implicitWidth: Math.max(268, Math.min(studio.likes.inspector_width, 460, most))
    color: Theme.c.panel
    Rectangle { width: 1; height: parent.height; color: Theme.c.line }
    Resizer { z: 3; x: -3; width: 7; height: parent.height; onMoved: by => studio.likes.inspector_width = Math.max(268, Math.min(460, ins.width - by)); onBack: studio.likes.inspector_width = 316 }
    AreaMenu { id: areaMenu }
    Connections { target: studio; function onRenameWanted(n) { const row = list.itemAtIndex(n); if (row) row.rename() } }
    ColumnLayout {
        anchors.fill: parent; anchors.leftMargin: 1
        spacing: 0
        Flickable {
            id: flick
            Layout.fillWidth: true; Layout.fillHeight: true
            contentHeight: all.implicitHeight; contentWidth: width
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            interactive: false // Dragging changes values, so only the wheel and the bar scroll.
            WheelHandler { onWheel: e => flick.contentY = Math.max(0, Math.min(flick.contentHeight - flick.height, flick.contentY - e.angleDelta.y * 0.6)) }
            ScrollBar.vertical: Bar {}
            onContentHeightChanged: contentY = Math.max(0, Math.min(contentY, contentHeight - height))
            Follow { view: flick }
            ColumnLayout {
                id: all
                width: flick.width
                spacing: 0
                Section {
                    key: "areas"; title: "Areas"; note: area.name
                    corner: [
                        CmdButton { command: "area.duplicate"; implicitWidth: 25 },
                        CmdButton { command: "area.delete"; implicitWidth: 25 },
                        CmdButton { command: "area.add"; implicitWidth: 25 },
                        IconButton {
                            glyph: "chevron-down"; glyphSize: 13; implicitWidth: 18; label: "Areas from and for other videos"
                            onClicked: reuse.popup(this, width - reuse.width, height + 3)
                            Choices {
                                id: reuse
                                CmdChoice { command: "areas.load" }
                                CmdChoice { command: "batch" }
                                Gap {}
                                CmdChoice { command: "mask.load" }
                                CmdChoice { command: "mask.save" }
                            }
                        }
                    ]
                    ListView {
                        id: list
                        Layout.fillWidth: true
                        Layout.leftMargin: -5; Layout.rightMargin: -5
                        implicitHeight: Math.min(contentHeight, (Theme.row + 1) * (Theme.compact ? 4 : 6) + Theme.row / 2)
                        model: paint.model
                        spacing: 1; clip: true
                        boundsBehavior: Flickable.StopAtBounds
                        ScrollBar.vertical: Bar {}
                        currentIndex: area.index
                        onCurrentIndexChanged: positionViewAtIndex(currentIndex, ListView.Contain)
                        delegate: AreaRow {
                            required property var model
                            width: list.width
                            state_: model.state
                            onMenuWanted: (x, y) => areaMenu.popup(this, x, y)
                        }
                    }
                }
                Rectangle { // Why everything below is grey.
                    objectName: "locked notice"
                    visible: area.locked === true
                    Layout.fillWidth: true; implicitHeight: Theme.control + 14
                    color: Theme.c.raised
                    RowLayout {
                        anchors { fill: parent; leftMargin: Theme.pad; rightMargin: Theme.pad }
                        Icon { name: "lock"; color: Theme.c.accent }
                        Told { text: "This area is locked"; Layout.fillWidth: true }
                        TextButton { text: "Unlock"; implicitHeight: Theme.control; onClicked: studio.cmd.run("lock") }
                    }
                }
                Section {
                    key: "mask"; title: "Mask"; note: now.expand + " / " + now.feather + " px"
                    enabled: free
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6
                        Segments {
                            label: "Preset"
                            current: now.preset
                            choices: [{ id: "standard", name: "Standard", tip: "Reaches a little beyond the paint, which suits most text and watermarks" },
                                      { id: "precision", name: "Precision", tip: "One pixel of each. Keeps hair, line art and small details close to the paint" }]
                            onChosen: id => paint.preset(id)
                        }
                        Item { Layout.fillWidth: true }
                        IconButton {
                            glyph: "ellipsis"; label: "Your own presets"
                            onClicked: own.popup(this, width - own.width, height + 3)
                            Choices {
                                id: own
                                Instantiator {
                                    model: studio.likes.presets
                                    delegate: Choice { required property var modelData; text: modelData.name; note: modelData.expand + " / " + modelData.feather + " px"; on: now.preset === modelData.name; onTriggered: paint.preset(modelData.name) }
                                    onObjectAdded: (i, o) => own.insertItem(i, o)
                                    onObjectRemoved: (i, o) => own.removeItem(o)
                                }
                                Gap { visible: studio.likes.presets.length > 0 }
                                Choice { text: "Save these settings as a preset…"; glyph: "save"; onTriggered: saving.open() }
                                Choice { text: "Forget “" + now.preset + "”"; glyph: "trash-2"; visible: studio.likes.presets.some(p => p.name === now.preset); onTriggered: paint.forgetPreset(now.preset) }
                                Choice { text: "Back to standard"; glyph: "rotate-ccw"; onTriggered: paint.reset("mask") }
                            }
                        }
                    }
                    Field { Layout.fillWidth: true; label: "Expansion"; tip: "Removes additional pixels around your paint. Negative values remove less than you painted."; from: -20; to: 60; unit: " px"; value: now.expand; usual: now.usual.expand; onEdited: v => paint.setValue("expand", v); onReset: paint.reset("expand") }
                    Field { Layout.fillWidth: true; label: "Feathering"; tip: "Softens the transition between the repaired and the original picture."; from: 0; to: 40; unit: " px"; value: now.feather; usual: now.usual.feather; onEdited: v => paint.setValue("feather", v); onReset: paint.reset("feather") }
                    Told { Layout.fillWidth: true; text: now.reach; color: Theme.c.text2; font.pixelSize: Theme.sizeSmall; wrapMode: Text.Wrap; lineHeight: 1.2; Layout.preferredHeight: Math.max(implicitHeight, 28); verticalAlignment: Text.AlignTop }
                    Told { visible: area.kept > 0; Layout.fillWidth: true; text: Number(area.kept).toLocaleString(Qt.locale(), "f", 0) + " painted pixels are protected and stay visible."; color: Theme.c.protect; font.pixelSize: Theme.sizeSmall; wrapMode: Text.Wrap }
                }
                Section {
                    key: "method"; title: "Repair"; note: { const m = paint.methods.find(x => x.id === now.backend); return m ? m.name : "" }
                    enabled: free
                    Drop {
                        Layout.fillWidth: true
                        label: "Quality"
                        choices: paint.methods.map(m => ({ id: m.id, name: m.name, note: m.model + (m.ready ? "" : ", not installed") }))
                        current: now.backend
                        onChosen: id => paint.setValue("backend", id)
                    }
                    Told { Layout.fillWidth: true; text: { const m = paint.methods.find(x => x.id === now.backend); return m ? m.about : "" } color: Theme.c.text2; font.pixelSize: Theme.sizeSmall; wrapMode: Text.Wrap; lineHeight: 1.2 }
                    TextButton { visible: !now.ready; Layout.fillWidth: true; command: "components"; text: "Install this model…" }
                    Segments {
                        label: "These settings are for"
                        current: now.own ? "own" : "shared"
                        choices: [{ id: "shared", name: "Shared settings", tip: "The project's settings, used by every area without its own" }, { id: "own", name: "Only this area", tip: "Mask and repair settings of this area, whatever the others use" }]
                        onChosen: id => paint.setOwn(id === "own")
                    }
                    Told { Layout.fillWidth: true; text: now.scope; color: now.own ? Theme.c.accent : Theme.c.text3; font.pixelSize: Theme.sizeSmall; wrapMode: Text.Wrap; lineHeight: 1.2 }
                }
                Section {
                    key: "time"; title: "Active time"; note: area.span
                    enabled: free
                    component When: RowLayout {
                        id: when
                        property string name
                        property string value
                        property string command
                        property string which
                        spacing: 6
                        Words { text: when.name; Layout.preferredWidth: 46 }
                        TimeBox { Layout.fillWidth: true; label: when.name; value: when.value; onEntered: t => paint.setTime(when.which, t) }
                        TextButton { text: "Playhead"; tip: studio.cmd.info(when.command).title; keys: studio.cmd.info(when.command).keys; glyph: ""; objectName: when.command; onClicked: studio.cmd.run(when.command) }
                    }
                    When { Layout.fillWidth: true; name: "From"; value: area.startText; command: "area.start"; which: "start" }
                    When { Layout.fillWidth: true; name: "To"; value: area.stopText; command: "area.stop"; which: "stop" }
                    RowLayout {
                        Layout.fillWidth: true
                        TextButton { command: "area.whole"; text: "Whole video"; glyph: "" }
                        TextButton { command: "area.split"; text: "Split here"; glyph: "" }
                    }
                }
                Section {
                    key: "advanced"; title: "Advanced"; note: now.context.toFixed(2) + (now.window ? ", " + now.window : ", auto")
                    enabled: free
                    Field { Layout.fillWidth: true; label: "Surroundings"; tip: "How much of the picture around the area the AI looks at. More can help with patterns, and costs time and memory."; from: 0.25; to: 3; step: 0.05; digits: 2; value: now.context; usual: now.usual.context; onEdited: v => paint.setValue("context", v); onReset: paint.reset("context") }
                    Field { Layout.fillWidth: true; enabled: now.temporal; label: "Window"; tip: "How many frames are rebuilt together. Automatic takes what fits into memory. Only for models that use time."; from: 0; to: 400; step: 8; zero: "Auto"; value: now.window; usual: now.usual.window; onEdited: v => paint.setValue("window", v); onReset: paint.reset("window") }
                    Rectangle { Layout.fillWidth: true; Layout.topMargin: 4; Layout.bottomMargin: 2; implicitHeight: 1; color: Theme.c.soft_line }
                    Words { text: "For the whole project"; color: Theme.c.text3; font.pixelSize: Theme.sizeSmall }
                    RowLayout {
                        Layout.fillWidth: true
                        Words { text: "Run on"; Layout.preferredWidth: 78 }
                        Drop {
                            Layout.fillWidth: true; label: "Device"
                            readonly property var names: ({ auto: "Automatic", cuda: "Graphics card", cpu: "Processor (slow)" })
                            choices: ["auto", "cuda", "cpu"].map(d => ({ id: d, name: names[d], note: studio.media.devices.includes(d) ? "" : "not available here" }))
                            current: studio.media.limits.device
                            onChosen: id => studio.limit("device", id)
                        }
                    }
                    Field { Layout.fillWidth: true; label: "Card memory"; tip: "The most graphics memory to use. Less leaves room for other programs, and may lower the working resolution of large areas."; from: 0; to: 24; step: 1; unit: " GB"; zero: "No limit"; value: studio.media.limits.vram_limit_gb; usual: 0; onEdited: v => studio.limit("vram_limit_gb", v); onReset: studio.limit("vram_limit_gb", 0) }
                    Field { Layout.fillWidth: true; label: "Memory"; tip: "The most main memory to use for frames."; from: 0; to: 64; step: 1; unit: " GB"; zero: "No limit"; value: studio.media.limits.ram_limit_gb; usual: 0; onEdited: v => studio.limit("ram_limit_gb", v); onReset: studio.limit("ram_limit_gb", 0) }
                    Check { text: "Only from frames that can be read"; tip: "For damaged videos. Normally, when a frame cannot be read, the nearest readable one stands in for it while the frames around it are reconstructed, and you are told. With this, that part is not reconstructed at all, and results made that way are not used."; on: studio.media.limits.strict_input; onFlipped: on => studio.limit("strict_input", on) }
                    Field { Layout.fillWidth: true; visible: !studio.media.limits.strict_input; label: "Bridge unreadable frames"; tip: "How far away a readable frame may be to stand in for one that cannot be read. The engines look closely at the five frames before and after each one, so up to 5 changes little. More can show as a jump."; from: 0; to: 120; step: 1; unit: " frames"; zero: "None"; value: studio.media.limits.stand_in_limit; usual: 5; onEdited: v => studio.limit("stand_in_limit", v); onReset: studio.limit("stand_in_limit", 5) }
                }
                Section {
                    key: "info"; title: "Results"; note: studio.jobs.coverage.text
                    Told { Layout.fillWidth: true; text: area.about.split("\n").slice(1).join("\n") || "Not cleaned yet."; wrapMode: Text.Wrap; color: Theme.c.text2; font.pixelSize: Theme.sizeSmall; lineHeight: 1.25 }
                    Meter { Layout.fillWidth: true; value: studio.jobs.coverage.share; tint: Theme.c.done }
                    Told { Layout.fillWidth: true; text: "Whole project: " + studio.jobs.coverage.text.toLowerCase(); color: Theme.c.text3; font.pixelSize: Theme.sizeSmall }
                    Told { Layout.fillWidth: true; visible: text !== ""; text: studio.jobs.coverage.stood; wrapMode: Text.Wrap; color: Theme.c.warn; font.pixelSize: Theme.sizeSmall; lineHeight: 1.25 }
                    Told { objectName: "results kept out"; Layout.fillWidth: true; visible: text !== ""; text: studio.jobs.coverage.kept_out; wrapMode: Text.Wrap; color: Theme.c.warn; font.pixelSize: Theme.sizeSmall; lineHeight: 1.25 }
                    TextButton { visible: studio.jobs.coverage.stood !== ""; command: "render.stood"; text: "Reconstruct those again"; glyph: "" }
                    RowLayout { TextButton { command: "clear.area"; text: "Clear results…"; glyph: "" } TextButton { command: "storage"; text: "Storage…"; glyph: "" } }
                }
            }
        }
        // Always in reach, whatever is unfolded above.
        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.c.line }
        ColumnLayout {
            Layout.fillWidth: true; Layout.margins: Theme.pad
            spacing: Theme.gap
            RowLayout {
                Layout.fillWidth: true; spacing: 1
                TextButton { Layout.fillWidth: true; command: "preview"; text: "Preview " + studio.likes.clip + " s"; primary: true; implicitHeight: Theme.control + 3 }
                IconButton {
                    implicitHeight: Theme.control + 3; glyph: "chevron-down"; label: "More ways to preview"
                    onClicked: ways.popup(this, width - ways.width, -ways.height - 4)
                    Choices {
                        id: ways
                        Choices {
                            title: "Length: " + studio.likes.clip + " s"
                            Repeater { model: studio.jobs.lengths; Choice { required property var modelData; text: modelData + (modelData === 1 ? " second" : " seconds"); on: studio.likes.clip === modelData; onTriggered: studio.likes.clip = modelData } }
                        }
                        Gap {}
                        CmdChoice { command: "preview.area" }
                        CmdChoice { command: "preview.all" }
                        CmdChoice { command: "preview.loop" }
                        CmdChoice { command: "preview.whole area" }
                        CmdChoice { command: "clean" }
                        Gap {}
                        CmdChoice { command: "preview.again" }
                        CmdChoice { command: "preview.again all" }
                        Gap {}
                        CmdChoice { command: "autoplay" }
                        CmdChoice { command: "loop.preview" }
                        Gap {}
                        CmdChoice { command: "clear.here" }
                        CmdChoice { command: "clear.project" }
                    }
                }
            }
            RowLayout {
                Layout.fillWidth: true
                TextButton { Layout.fillWidth: true; Layout.preferredWidth: 1; command: "preview.frame"; text: "This frame"; glyph: "" }
                TextButton { Layout.fillWidth: true; Layout.preferredWidth: 1; command: "clean"; text: "Whole video"; glyph: "" }
            }
        }
    }
    Sheet {
        id: saving
        width: 340; title: "Save as a preset"
        onAboutToShow: { presetName.text = ""; presetName.forceActiveFocus() }
        contentItem: ColumnLayout {
            spacing: 10
            Words { text: "Save as a preset"; font.pixelSize: Theme.sizeTitle; font.weight: Font.DemiBold; Layout.margins: 16; Layout.bottomMargin: 0 }
            Words { Layout.fillWidth: true; Layout.leftMargin: 16; Layout.rightMargin: 16; wrapMode: Text.Wrap; color: Theme.c.text2; text: "Expansion " + now.expand + " px, feathering " + now.feather + " px, surroundings " + now.context.toFixed(2) + ", window " + (now.window || "automatic") + "." }
            Entry { id: presetName; focus: true; Layout.fillWidth: true; Layout.leftMargin: 16; Layout.rightMargin: 16; label: "Name"; maximumLength: 40; onAccepted: ok.click() }
            RowLayout {
                Layout.alignment: Qt.AlignRight; Layout.margins: 16; Layout.topMargin: 0
                TextButton { text: "Cancel"; onClicked: saving.close() }
                TextButton { id: ok; text: "Save"; primary: true; why: presetName.text.trim() ? "" : "Give it a name first"; onClicked: { paint.savePreset(presetName.text); saving.close() } }
            }
        }
    }
}
