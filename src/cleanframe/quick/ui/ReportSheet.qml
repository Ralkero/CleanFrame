import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
// What one job of the queue did: a few lines first, what is not simply fine below, the rest on request.
Sheet {
    id: p
    objectName: "report"
    readonly property var r: studio.jobs.jobReport
    property bool all: false
    width: Math.min(720, parent.width - 40); height: Math.min(parent.height - 40, 660)
    onAboutToShow: all = false
    onClosed: studio.jobs.closeReport()
    readonly property var tint: ({ "passed": Theme.c.done, "failed": Theme.c.error, "completed with warnings": Theme.c.warn, "inconclusive": Theme.c.warn, "not performed": Theme.c.text2, "not applicable": Theme.c.text3 })
    readonly property var sign: ({ "passed": "circle-check", "failed": "circle-alert", "completed with warnings": "triangle-alert", "inconclusive": "info", "not performed": "circle-dashed", "not applicable": "minus" })
    contentItem: ColumnLayout {
        spacing: 0
        RowLayout {
            Layout.fillWidth: true; Layout.margins: 8; Layout.leftMargin: 18
            spacing: 9
            Icon { name: p.sign[p.r.state] || "info"; color: p.tint[p.r.state] || Theme.c.text2 }
            ColumnLayout {
                Layout.fillWidth: true; spacing: 0
                Told { objectName: "report state"; text: p.r.label || ""; font.pixelSize: Theme.sizeTitle; font.weight: Font.DemiBold; Layout.fillWidth: true }
                Told { text: p.r.title || ""; font.pixelSize: Theme.sizeSmall; color: Theme.c.text2; Layout.fillWidth: true; elide: Text.ElideMiddle }
            }
            IconButton { glyph: "x"; label: "Close the report"; onClicked: p.close() }
        }
        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.c.line }
        Flickable {
            id: flick
            Layout.fillWidth: true; Layout.fillHeight: true
            contentHeight: rows.implicitHeight + 28; clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: Bar {}
            ColumnLayout {
                id: rows
                x: 18; y: 12; width: flick.width - 36
                spacing: 5
                Repeater {
                    model: p.r.lines || []
                    Told { required property string modelData; text: modelData; Layout.fillWidth: true; wrapMode: Text.Wrap }
                }
                Heading { visible: !p.all && (p.r.problems || []).length > 0; text: "Worth knowing"; color: Theme.c.accent; Layout.topMargin: 12 }
                Repeater {
                    model: p.all ? [] : p.r.problems || []
                    RowLayout {
                        id: one
                        required property var modelData
                        Layout.fillWidth: true; spacing: 8
                        Icon { Layout.alignment: Qt.AlignTop; Layout.topMargin: 2; name: p.sign[one.modelData.state]; color: p.tint[one.modelData.state]; font.pixelSize: 14 }
                        Told { Layout.fillWidth: true; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: one.modelData.title + ": " + one.modelData.label + (one.modelData.detail ? ". " + one.modelData.detail : "") }
                    }
                }
                Told { visible: !p.all && (p.r.problems || []).length === 0 && (p.r.checks || []).length > 0; Layout.topMargin: 10; color: Theme.c.text2; text: "Every check that applies was made and passed." }
                TextButton {
                    objectName: "report details"
                    Layout.topMargin: 12
                    flat: true; glyph: p.all ? "chevron-down" : "chevron-right"
                    text: p.all ? "Technical details" : "Technical details: every check, sizes, engines, times"
                    onClicked: p.all = !p.all
                }
                Repeater {
                    model: p.all ? p.r.checks || [] : []
                    RowLayout {
                        id: check
                        required property var modelData
                        Layout.fillWidth: true; spacing: 8
                        Icon { Layout.alignment: Qt.AlignTop; Layout.topMargin: 2; name: p.sign[check.modelData.state]; color: p.tint[check.modelData.state]; font.pixelSize: 14 }
                        Told { Layout.preferredWidth: 220; Layout.alignment: Qt.AlignTop; wrapMode: Text.Wrap; text: check.modelData.title }
                        Told { Layout.fillWidth: true; wrapMode: Text.Wrap; textFormat: Text.PlainText; color: Theme.c.text2; text: check.modelData.label + (check.modelData.detail ? ". " + check.modelData.detail : "") }
                    }
                }
                TextEdit {
                    objectName: "report text"
                    visible: p.all
                    Layout.fillWidth: true; Layout.topMargin: 10
                    readOnly: true; selectByMouse: true; wrapMode: TextEdit.Wrap; textFormat: TextEdit.PlainText
                    text: p.all ? p.r.text || "" : ""
                    color: Theme.c.text2; selectionColor: Theme.c.accent
                    font.family: Qt.platform.os === "windows" ? "Consolas" : "monospace"; font.pixelSize: Theme.sizeSmall
                }
            }
        }
        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.c.line }
        RowLayout {
            Layout.fillWidth: true; Layout.margins: 12; Layout.leftMargin: 18; Layout.rightMargin: 18
            spacing: 8
            Told { Layout.fillWidth: true; font.pixelSize: Theme.sizeSmall; color: Theme.c.text3; elide: Text.ElideRight; text: "Stays on this computer." }
            TextButton { objectName: "report copy"; text: "Copy"; glyph: "copy"; tip: "The whole report as text"; onClicked: studio.jobs.copyReport() }
            TextButton { objectName: "report save text"; text: "Save as text…"; onClicked: studio.jobs.saveReport("txt") }
            TextButton { objectName: "report save json"; text: "Save as JSON…"; tip: "The same, as data for programs"; onClicked: studio.jobs.saveReport("json") }
            TextButton { text: "Close"; primary: true; onClicked: p.close() }
        }
    }
}
