import QtQuick 2.15
import QtQuick.Layouts 1.15

Item {
    id: root
    property string title
    property string body
    property color titleColor: "#EAF4FF"
    property color bodyColor: "#BFD2E6"
    property int revealDelay: 0

    Layout.fillWidth: true
    implicitHeight: sectionColumn.implicitHeight

    Component.onCompleted: revealTimer.start()

    Timer {
        id: revealTimer
        interval: root.revealDelay
        repeat: false
        onTriggered: {
            sectionColumn.opacity = 1
            sectionColumn.y = 0
        }
    }

    ColumnLayout {
        id: sectionColumn
        anchors.left: parent.left
        anchors.right: parent.right
        spacing: 5
        opacity: 0
        y: 5

        Behavior on opacity { NumberAnimation { duration: 170; easing.type: Easing.OutCubic } }
        Behavior on y { NumberAnimation { duration: 170; easing.type: Easing.OutCubic } }

        Text {
            Layout.fillWidth: true
            text: root.title
            color: root.titleColor
            font.pixelSize: 14
            font.weight: Font.DemiBold
            wrapMode: Text.WordWrap
        }

        Text {
            Layout.fillWidth: true
            text: root.body || "-"
            color: root.bodyColor
            font.pixelSize: 13
            lineHeight: 1.5
            wrapMode: Text.WordWrap
            textFormat: Text.PlainText
        }
    }
}
