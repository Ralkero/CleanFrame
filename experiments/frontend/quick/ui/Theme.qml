pragma Singleton
import QtQuick
// Filled from assets/tokens.json, which the Rust prototype reads as well.
QtObject {
    readonly property var c: tokens.color
    readonly property var d: tokens.density.comfortable
    readonly property int small: 11
    readonly property real body: 12.5
    readonly property int control: d.control
    readonly property int radius: 4
}
