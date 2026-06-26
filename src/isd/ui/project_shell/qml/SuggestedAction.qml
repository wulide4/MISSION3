import QtQuick 2.15
import QtQuick.Controls.Basic 2.15
import QtQuick.Layouts 1.15

Button {
    id: root
    property bool primary: false

    Layout.fillWidth: true
    Layout.minimumWidth: 0
    Layout.preferredWidth: 1
    Layout.preferredHeight: 34
    hoverEnabled: true
    clip: true

    contentItem: Text {
        text: root.text
        color: root.enabled ? (root.primary ? "#EAF4FF" : "#8FD3FF") : "#64748B"
        font.pixelSize: 12
        font.bold: root.primary
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }

    background: Rectangle {
        radius: 10
        color: !root.enabled ? "#0A1727" : (root.primary ? "#155E75" : (root.hovered ? "#102A42" : "transparent"))
        border.color: !root.enabled ? "#132B45" : (root.primary ? "#22D3EE" : "#1B4167")
        opacity: root.enabled ? 1 : 0.55
    }
}
