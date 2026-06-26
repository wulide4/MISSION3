import QtQuick 2.15
import QtQuick.Controls.Basic 2.15
import QtQuick.Layouts 1.15

Rectangle {
    id: root
    property bool busy: false
    property bool canSend: input.text.trim().length > 0
    signal sendRequested(string text)
    signal stopRequested()

    Layout.fillWidth: true
    Layout.preferredHeight: composerLayout.implicitHeight + 18
    color: "#081321"
    border.color: "#0F2238"
    border.width: 1

    ColumnLayout {
        id: composerLayout
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: 10
        spacing: 8

        RowLayout {
            Layout.fillWidth: true
            spacing: 6

            Text {
                Layout.fillWidth: true
                text: root.busy ? "正在分析当前事件" : "AI 只读解释，不修改风险等级和分析结论"
                color: root.busy ? "#8FD3FF" : "#64748B"
                font.pixelSize: 11
                font.weight: root.busy ? Font.DemiBold : Font.Normal
                wrapMode: Text.WordWrap
            }

            Row {
                visible: root.busy
                spacing: 4
                Repeater {
                    model: 3
                    Rectangle {
                        width: 4
                        height: 4
                        radius: 2
                        color: "#38BDF8"
                        opacity: 0.35
                        SequentialAnimation on opacity {
                            loops: Animation.Infinite
                            PauseAnimation { duration: index * 130 }
                            NumberAnimation { to: 1.0; duration: 260; easing.type: Easing.OutCubic }
                            NumberAnimation { to: 0.35; duration: 420; easing.type: Easing.InOutCubic }
                            PauseAnimation { duration: 220 }
                        }
                    }
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 8

            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: Math.max(50, Math.min(112, input.contentHeight + 22))
                radius: 12
                color: root.busy ? "#091624" : "#0A1727"
                border.color: input.activeFocus ? "#22D3EE" : "#17314E"
                clip: true

                Text {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.margins: 12
                    visible: input.text.length === 0
                    text: root.busy ? "等待当前回答完成..." : "询问当前事件、证据或下一步建议..."
                    color: root.busy ? "#435873" : "#5F7895"
                    font.pixelSize: 13
                }

                TextEdit {
                    id: input
                    anchors.fill: parent
                    anchors.margins: 12
                    color: "#EAF4FF"
                    selectionColor: "#1EA7FF"
                    selectedTextColor: "#FFFFFF"
                    font.pixelSize: 13
                    wrapMode: TextEdit.Wrap
                    enabled: !root.busy
                    clip: true

                    Keys.onPressed: function(event) {
                        if ((event.key === Qt.Key_Return || event.key === Qt.Key_Enter) && !(event.modifiers & Qt.ShiftModifier)) {
                            var text = input.text.trim()
                            if (text.length > 0) {
                                root.sendRequested(text)
                                input.text = ""
                            }
                            event.accepted = true
                        }
                    }
                }
            }

            Button {
                Layout.preferredWidth: 44
                Layout.preferredHeight: 42
                hoverEnabled: true
                enabled: !root.busy && root.canSend
                onClicked: {
                    var text = input.text.trim()
                    if (text.length > 0) {
                        root.sendRequested(text)
                        input.text = ""
                    }
                }
                contentItem: Item {
                    Canvas {
                        id: sendIcon
                        anchors.centerIn: parent
                        width: root.busy ? 18 : 19
                        height: root.busy ? 18 : 19
                        opacity: root.busy ? 0.8 : (parent.parent.enabled ? 1.0 : 0.42)
                        onPaint: {
                            var ctx = getContext("2d")
                            ctx.reset()
                            ctx.lineCap = "round"
                            ctx.lineJoin = "round"
                            ctx.strokeStyle = root.busy ? "#8FD3FF" : "#EAF4FF"
                            ctx.fillStyle = root.busy ? "#8FD3FF" : "#EAF4FF"
                            ctx.lineWidth = 1.8
                            if (root.busy) {
                                ctx.beginPath()
                                ctx.roundRect(5, 5, 8, 8, 2, 2)
                                ctx.fill()
                                return
                            }
                            ctx.beginPath()
                            ctx.moveTo(3, 4)
                            ctx.lineTo(16, 9.5)
                            ctx.lineTo(3, 15)
                            ctx.lineTo(6.8, 10)
                            ctx.lineTo(3, 4)
                            ctx.closePath()
                            ctx.stroke()
                            ctx.beginPath()
                            ctx.moveTo(6.8, 10)
                            ctx.lineTo(16, 9.5)
                            ctx.stroke()
                        }
                        Connections {
                            target: root
                            function onBusyChanged() { sendIcon.requestPaint() }
                            function onCanSendChanged() { sendIcon.requestPaint() }
                        }
                    }
                }
                background: Rectangle {
                    radius: 12
                    color: root.busy
                           ? "#0E2336"
                           : (parent.enabled
                              ? (parent.hovered ? "#0E7490" : "#155E75")
                              : "#102033")
                    border.color: root.busy
                                  ? "#1E4B6B"
                                  : (parent.enabled ? "#22D3EE" : "#17314E")
                }
            }
        }
    }
}
