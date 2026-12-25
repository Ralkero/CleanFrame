pragma Singleton
import QtQuick
// The design system. All values come from assets/tokens.json; see docs/ui/UI_DESIGN_SYSTEM.md.
QtObject {
    id: t
    readonly property var c: studio.tokens.color
    readonly property var g: studio.icons
    property real windowWidth: 1600
    property real windowHeight: 900
    readonly property bool small: windowWidth < 1400 || windowHeight < 800
    readonly property bool compact: studio.likes.density === "auto" ? small : studio.likes.density === "compact"
    readonly property var d: compact ? studio.tokens.density.compact : studio.tokens.density.comfortable
    readonly property int control: d.control
    readonly property int row: d.row
    readonly property int gap: d.gap
    readonly property int pad: d.pad
    readonly property string family: "Inter"
    readonly property int sizeSmall: studio.tokens.type.small
    readonly property int sizeBody: studio.tokens.type.body
    readonly property int sizeTitle: studio.tokens.type.title
    readonly property int radius: studio.tokens.radius.control
    readonly property int popupRadius: studio.tokens.radius.popup
    readonly property int fast: studio.likes.reduced_motion ? 0 : studio.tokens.motion.fast
    readonly property int slow: studio.likes.reduced_motion ? 0 : studio.tokens.motion.panel
    readonly property var digits: ({ "tnum": 1 })
    property int popups: 0 // Open menus and sheets. Single keys do nothing meanwhile.
    function kind(k) { return k === "done" ? c.done : k === "warn" ? c.warn : k === "error" ? c.error : k === "busy" ? c.busy : c.accent }
    function kindIcon(k) { return k === "done" ? "circle-check" : k === "warn" ? "triangle-alert" : k === "error" ? "circle-alert" : "info" }
    function alpha(color, a) { const q = Qt.color(color); return Qt.rgba(q.r, q.g, q.b, a) }
}
