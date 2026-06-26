import QtQuick 2.15
import QtQuick.Controls.Basic 2.15
import QtQuick.Layouts 1.15

ColumnLayout {
    id: root
    property string countText: "证据来源"
    property var sources: []
    property bool expanded: false

    spacing: 7

    Button {
        Layout.fillWidth: true
        Layout.preferredHeight: 28
        hoverEnabled: true
        onClicked: root.expanded = !root.expanded
        contentItem: RowLayout {
            spacing: 6
            Text {
                Layout.fillWidth: true
                text: root.countText
                color: "#8EA7C4"
                font.pixelSize: 11
                font.bold: true
                elide: Text.ElideRight
            }
            Text {
                text: root.expanded ? "收起" : "展开"
                color: "#38BDF8"
                font.pixelSize: 11
                font.bold: true
            }
        }
        background: Rectangle {
            radius: 8
            color: parent.hovered ? "#0F2238" : "#071522"
            border.color: "#17314E"
        }
    }

    ColumnLayout {
        Layout.fillWidth: true
        visible: root.expanded
        spacing: 4
        Repeater {
            model: root.sources || []
            delegate: Text {
                Layout.fillWidth: true
                text: "· " + modelData
                color: "#8EA7C4"
                font.pixelSize: 11
                lineHeight: 1.35
                wrapMode: Text.WordWrap
            }
        }
    }
}
