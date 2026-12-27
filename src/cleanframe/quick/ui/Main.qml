import QtQuick
import QtQuick.Window
import QtQuick.Controls.Basic
import QtQuick.Layouts
ApplicationWindow {
    id: root
    visible: false // app.py shows it.
    width: Math.min(1560, Screen.desktopAvailableWidth - 60)
    height: Math.min(960, Screen.desktopAvailableHeight - 60)
    minimumWidth: Math.min(900, Screen.desktopAvailableWidth - 16); minimumHeight: Math.min(560, Screen.desktopAvailableHeight - 40)
    title: (studio.status.dirty ? "• " : "") + (studio.media.open ? studio.media.title + " – " : "") + studio.program
    color: Theme.c.back
    palette { window: Theme.c.panel; windowText: Theme.c.text; text: Theme.c.text; button: Theme.c.raised; buttonText: Theme.c.text; highlight: Theme.c.accent }
    readonly property bool open: studio.media.open
    property bool quiet: false // Panels hidden for a moment.
    property int before: Window.Windowed
    readonly property bool roomy: width >= 1000
    onWidthChanged: Theme.windowWidth = width
    onHeightChanged: Theme.windowHeight = height
    Component.onCompleted: { Theme.windowWidth = width; Theme.windowHeight = height }
    onClosing: e => e.accepted = studio.mayClose()
    function full() {
        if (visibility === Window.FullScreen) visibility = before
        else { before = visibility; visibility = Window.FullScreen }
    }
    Connections {
        target: studio
        function onQuietWanted() { root.quiet = !root.quiet }
        function onFullscreenWanted() { root.full() }
        function onSearchWanted() { palette_.sheet().open() }
        function onSettingsWanted() { settings.sheet().open() }
        function onShortcutsWanted() { keys.sheet().open() }
        function onInfoWanted() { info.sheet().open() }
        function onQueueWanted() { queue.visible ? queue.close() : queue.open() }
        function onBatchWanted() { batch.sheet().open() }
        function onReportWanted() { report.sheet().open() }
        function onMarkerWanted(id) { marker.sheet().edit(id) }
        function onOpened() { if (!studio.media.open) root.quiet = false; viewport.focusPicture() }
        function onEscaped() {
            if (queue.visible) queue.close()
            else if (root.visibility === Window.FullScreen) root.full()
            else if (root.quiet) root.quiet = false
            else viewport.focusPicture()
        }
    }
    // Every shortcut comes from commands.py. Text fields keep the keys they need by themselves.
    Instantiator {
        model: studio.cmd.shortcuts
        delegate: Shortcut {
            required property var modelData
            sequences: modelData.keys
            autoRepeat: modelData.repeat
            enabled: Theme.popups === 0 && (modelData.id !== "quiet" || viewport.pictureFocus)
            onActivated: studio.cmd.run(modelData.id)
        }
    }
    DropArea {
        anchors.fill: parent
        onEntered: e => { e.accepted = e.hasUrls }
        onDropped: e => { if (e.hasUrls) studio.open(e.urls[0].toString()) }
        Rectangle { anchors.fill: parent; z: 100; visible: parent.containsDrag; color: Theme.alpha(Theme.c.accent, 0.08); border.color: Theme.c.accent; border.width: 2 }
    }
    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        TopBar { Layout.fillWidth: true; visible: !root.quiet }
        RowLayout {
            Layout.fillWidth: true; Layout.fillHeight: true
            spacing: 0
            ToolRail { Layout.fillHeight: true; visible: root.open && studio.likes.show_tools && !root.quiet }
            ColumnLayout {
                Layout.fillWidth: true; Layout.fillHeight: true
                spacing: 0
                OptionsBar { Layout.fillWidth: true; visible: root.open && !root.quiet }
                Item {
                    Layout.fillWidth: true; Layout.fillHeight: true
                    Viewport { id: viewport; anchors.fill: parent; visible: root.open }
                    Loader { anchors.fill: parent; active: !root.open; sourceComponent: Welcome {} }
                    Notices { anchors { right: parent.right; bottom: parent.bottom; margins: 14; rightMargin: queue.visible && parent.width - queue.width > 320 ? queue.width + 24 : 14 } }
                    QueuePanel { id: queue; parent: viewport.parent; onClosed: viewport.focusPicture() }
                }
            }
            Inspector { Layout.fillHeight: true; Layout.preferredWidth: width; visible: root.open && studio.likes.show_inspector && !root.quiet; most: root.width - 560 }
        }
        TimePanel { Layout.fillWidth: true; visible: root.open; bare: root.quiet; most: root.height * 0.6 }
        StatusBar { Layout.fillWidth: true; visible: !root.quiet }
    }
    Later { id: palette_; sourceComponent: CommandSearch {} }
    Later { id: settings; sourceComponent: SettingsSheet {} }
    Later { id: keys; sourceComponent: KeysSheet {} }
    Later { id: info; sourceComponent: InfoSheet {} }
    Later { id: batch; sourceComponent: BatchSheet {} }
    Later { id: report; sourceComponent: ReportSheet {} }
    Later { id: marker; sourceComponent: MarkerSheet {} }
}
