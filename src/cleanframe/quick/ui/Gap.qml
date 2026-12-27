import QtQuick
import QtQuick.Controls.Basic
MenuSeparator {
    property real wish: 0
    implicitHeight: visible ? 9 : 0
    padding: 4; leftPadding: 6; rightPadding: 6
    contentItem: Rectangle { implicitHeight: 1; color: Theme.c.control_line }
}
