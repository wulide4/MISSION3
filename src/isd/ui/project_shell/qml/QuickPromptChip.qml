import QtQuick 2.15
import QtQuick.Controls.Basic 2.15

Button {
    id: root
    property color accent: "#38BDF8"

    implicitHeight: 30
    leftPadding: 12
    rightPadding: 12
    topPadding: 6
    bottomPadding: 6
    hoverEnabled: true
    clip: true

    contentItem: Text {
        text: root.text
        color: root.hovered ? "#EAF4FF" : "#BFD2E6"
        font.pixelSize: 12
        font.bold: true
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        wrapMode: Text.NoWrap
    }

    background: Rectangle {
        radius: 15
        color: root.hovered ? "#102A42" : "#0B1A2B"
        border.color: root.hovered ? root.accent : "#1C3854"
        border.width: 1
    }
}
