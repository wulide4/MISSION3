import QtQuick 2.15
import QtQuick.Controls.Basic 2.15
import QtQuick.Layouts 1.15

Rectangle {
    id: root
    property var chatModel
    property var actionModel
    property var contextData: ({})
    property var selectedEvent: ({})
    property var workspaceData: ({})
    property bool busy: false
    property bool compactViewport: width < 390 || height < 780
    signal closeRequested()
    signal questionRequested(string question)
    signal actionRequested(string actionId)

    color: "#081321"
    clip: true

    function hasConversation() {
        return root.chatModel && root.chatModel.count > 0
    }

    function sendQuestion(question) {
        var text = String(question || "").trim()
        if (text.length > 0)
            root.questionRequested(text)
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 56
            color: "#081321"
            border.color: "#132B45"
            border.width: 0

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 16
                anchors.rightMargin: 12
                spacing: 10

                Text {
                    Layout.fillWidth: true
                    text: "AI 研判助手"
                    color: "#EAF4FF"
                    font.pixelSize: 18
                    font.weight: Font.DemiBold
                    elide: Text.ElideRight
                }

                Rectangle {
                    Layout.preferredWidth: 122
                    Layout.preferredHeight: 24
                    radius: 12
                    color: "#0C2B2C"
                    border.color: "#0F766E"
                    Text {
                        anchors.centerIn: parent
                        width: parent.width - 12
                        text: "只读解释 · 不修改结论"
                        color: "#99F6E4"
                        font.pixelSize: 11
                        font.bold: true
                        horizontalAlignment: Text.AlignHCenter
                        elide: Text.ElideRight
                    }
                }

                Button {
                    Layout.preferredWidth: 32
                    Layout.preferredHeight: 32
                    hoverEnabled: true
                    onClicked: root.closeRequested()
                    contentItem: Text {
                        text: "‹"
                        color: "#BFD2E6"
                        font.pixelSize: 22
                        font.bold: true
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                    background: Rectangle {
                        radius: 10
                        color: parent.hovered ? "#102A42" : "#0A1727"
                        border.color: "#17314E"
                    }
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 1
            color: "#132B45"
        }

        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.leftMargin: 14
            Layout.rightMargin: 14
            Layout.topMargin: 12
            spacing: 12

            ContextSummary {
                contextData: root.contextData
                selectedEvent: root.selectedEvent
                workspaceData: root.workspaceData
            }

            Flow {
                Layout.fillWidth: true
                spacing: 8
                visible: !root.hasConversation() || (root.chatModel && root.chatModel.count < 3)

                QuickPromptChip {
                    text: "为什么判为中风险？"
                    onClicked: root.sendQuestion("为什么判为当前风险等级？")
                }
                QuickPromptChip {
                    text: "哪些证据最关键？"
                    onClicked: root.sendQuestion("哪些证据最关键？")
                }
                QuickPromptChip {
                    text: "下一步应该检查什么？"
                    onClicked: root.sendQuestion("我下一步应该优先检查什么？")
                }
                QuickPromptChip {
                    text: "生成报告摘要"
                    visible: !root.hasConversation()
                    onClicked: root.sendQuestion("这段结果写入报告时应该强调什么？")
                }
            }

            ListView {
                id: conversationView
                property int autoScrollTicks: 0
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumHeight: 160
                clip: true
                spacing: 10
                boundsBehavior: Flickable.StopAtBounds
                model: root.chatModel
                ScrollBar.vertical: ScrollBar {
                    policy: conversationView.contentHeight > conversationView.height
                            ? ScrollBar.AsNeeded
                            : ScrollBar.AlwaysOff
                }

                function requestAutoScroll() {
                    autoScrollTicks = 8
                    scrollTimer.restart()
                }

                function scrollToLatest() {
                    forceLayout()
                    positionViewAtEnd()
                }

                onCountChanged: requestAutoScroll()
                onContentHeightChanged: {
                    if (autoScrollTicks > 0)
                        Qt.callLater(scrollToLatest)
                }
                onHeightChanged: {
                    if (autoScrollTicks > 0)
                        Qt.callLater(scrollToLatest)
                }

                Timer {
                    id: scrollTimer
                    interval: 65
                    repeat: true
                    onTriggered: {
                        conversationView.scrollToLatest()
                        conversationView.autoScrollTicks -= 1
                        if (conversationView.autoScrollTicks <= 0)
                            stop()
                    }
                }

                delegate: Item {
                    width: conversationView.width
                    height: bubbleLoader.height
                    opacity: 0

                    Component.onCompleted: {
                        opacity = 1
                    }

                    Behavior on opacity { NumberAnimation { duration: 150; easing.type: Easing.OutCubic } }

                    Loader {
                        id: bubbleLoader
                        width: parent.width
                        height: Math.max(1, item ? item.implicitHeight : 1)
                        sourceComponent: model.roleName === "user"
                                         ? userMessage
                                         : model.roleName === "status"
                                           ? (root.busy ? thinkingMessage : emptyMessage)
                                           : (model.roleName === "cloud"
                                              || model.roleName === "assistant"
                                              || model.roleName === "local")
                                             ? assistantMessage
                                             : errorMessage
                        onHeightChanged: {
                            Qt.callLater(function() {
                                conversationView.forceLayout()
                                if (conversationView.autoScrollTicks > 0)
                                    conversationView.scrollToLatest()
                            })
                        }
                    }

                    Component {
                        id: emptyMessage
                        Item {
                            width: bubbleLoader.width
                            implicitHeight: 1
                            visible: false
                        }
                    }

                    Component {
                        id: userMessage
                        Item {
                            width: bubbleLoader.width
                            implicitHeight: userBubble.implicitHeight
                            Rectangle {
                                id: userBubble
                                width: Math.min(parent.width * 0.82, Math.max(84, userText.implicitWidth + 28))
                                implicitHeight: userText.implicitHeight + 18
                                anchors.right: parent.right
                                radius: 12
                                color: "#123A63"
                                border.color: "#1C5F96"
                                Text {
                                    id: userText
                                    anchors.left: parent.left
                                    anchors.right: parent.right
                                    anchors.top: parent.top
                                    anchors.margins: 9
                                    text: model.body
                                    color: "#EAF4FF"
                                    font.pixelSize: 13
                                    lineHeight: 1.35
                                    wrapMode: Text.WordWrap
                                }
                            }
                        }
                    }

                    Component {
                        id: thinkingMessage
                        Rectangle {
                            width: bubbleLoader.width * 0.72
                            implicitHeight: thinking.implicitHeight + 14
                            radius: 12
                            color: "#0A1727"
                            border.color: "#17314E"
                            ThinkingIndicator {
                                id: thinking
                                anchors.left: parent.left
                                anchors.right: parent.right
                                anchors.top: parent.top
                                anchors.margins: 8
                                text: model.body || "正在分析当前事件"
                            }
                        }
                    }

                    Component {
                        id: assistantMessage
                        AssistantMessage {
                            width: bubbleLoader.width * 0.94
                            body: model.body
                            actionModel: root.actionModel
                            onActionTriggered: root.actionRequested(actionId)
                        }
                    }

                    Component {
                        id: errorMessage
                        Rectangle {
                            width: bubbleLoader.width * 0.94
                            implicitHeight: errorLayout.implicitHeight + 22
                            radius: 12
                            color: "#141C2A"
                            border.color: "#2B3547"
                            ColumnLayout {
                                id: errorLayout
                                anchors.left: parent.left
                                anchors.right: parent.right
                                anchors.top: parent.top
                                anchors.margins: 11
                                spacing: 5
                                Text {
                                    Layout.fillWidth: true
                                    text: "暂时无法生成增强回答"
                                    color: "#FBBF24"
                                    font.pixelSize: 13
                                    font.bold: true
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: String(model.body || "请稍后重试，或检查 Agent 配置。").replace(/Traceback[\s\S]*/g, "")
                                    color: "#BFD2E6"
                                    font.pixelSize: 12
                                    lineHeight: 1.45
                                    wrapMode: Text.WordWrap
                                }
                            }
                        }
                    }
                }

                footer: Item {
                    width: conversationView.width
                    height: 6
                }
            }
        }

        MessageComposer {
            busy: root.busy
            onSendRequested: root.sendQuestion(text)
            onStopRequested: {}
        }
    }
}
