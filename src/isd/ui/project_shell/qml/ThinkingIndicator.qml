import QtQuick 2.15
import QtQuick.Layouts 1.15

Item {
    id: root
    implicitHeight: 34
    property string text: "正在分析当前事件"

    RowLayout {
        anchors.left: parent.left
        anchors.verticalCenter: parent.verticalCenter
        spacing: 8

        Text {
            text: root.text
            color: "#8EA7C4"
            font.pixelSize: 12
            font.bold: true
        }

        Row {
            spacing: 4
            Repeater {
                model: 3
                Rectangle {
                    width: 5
                    height: 5
                    radius: 3
                    color: "#38BDF8"
                    opacity: 0.3
                    SequentialAnimation on opacity {
                        loops: Animation.Infinite
                        PauseAnimation { duration: index * 130 }
                        NumberAnimation { to: 1.0; duration: 260; easing.type: Easing.OutCubic }
                        NumberAnimation { to: 0.3; duration: 420; easing.type: Easing.InOutCubic }
                        PauseAnimation { duration: 260 }
                    }
                }
            }
        }
    }
}
