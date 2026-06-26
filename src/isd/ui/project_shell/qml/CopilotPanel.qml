import QtQuick 2.15
import QtQuick.Controls.Basic 2.15
import QtQuick.Layouts 1.15

Rectangle {
    id: root
    color: "#F6F8FC"

    property bool busy: false
    property string statusText: "只读模式"
    property bool compactViewport: width < 520 || height < 760

    ListModel { id: chatModel }
    ListModel { id: quickModel }
    ListModel { id: actionModel }

    Connections {
        target: copilotBackend

        function onMessageAdded(role, text) {
            chatModel.append({
                kind: "message",
                speaker: role,
                heading: "",
                body: text,
                mood: "normal"
            })
            chatView.positionViewAtEnd()
        }

        function onSegmentAdded(title, content, tone) {
            chatModel.append({
                kind: "segment",
                speaker: "assistant",
                heading: title,
                body: content,
                mood: tone
            })
            chatView.positionViewAtEnd()
        }

        function onActionsReset() {
            actionModel.clear()
        }

        function onActionAdded(index, label, description, enabled, permission, actionId) {
            actionModel.append({
                actionIndex: index,
                label: label,
                description: description,
                enabled: enabled,
                permission: permission,
                actionId: actionId
            })
        }

        function onQuickQuestionsReset() {
            quickModel.clear()
        }

        function onQuickQuestionAdded(question) {
            quickModel.append({ question: question })
        }

        function onStatusChanged(text) {
            root.statusText = text
        }

        function onBusyChanged(value) {
            root.busy = value
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: root.compactViewport ? 62 : 74
            color: "#FFFFFF"

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: root.compactViewport ? 16 : 22
                anchors.rightMargin: root.compactViewport ? 16 : 22
                spacing: root.compactViewport ? 9 : 12

                Rectangle {
                    Layout.preferredWidth: root.compactViewport ? 32 : 38
                    Layout.preferredHeight: root.compactViewport ? 32 : 38
                    radius: root.compactViewport ? 10 : 12
                    color: "#EAF2FF"

                    Text {
                        anchors.centerIn: parent
                        text: "AI"
                        color: "#2563EB"
                        font.pixelSize: 14
                        font.bold: true
                    }
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 3

                    Text {
                        text: "AI 研判助手"
                        color: "#0F172A"
                        font.pixelSize: root.compactViewport ? 16 : 18
                        font.bold: true
                    }

                    Text {
                        text: root.statusText
                        color: "#64748B"
                        font.pixelSize: 12
                        elide: Text.ElideRight
                        Layout.fillWidth: true
                    }
                }

                Rectangle {
                    Layout.preferredWidth: root.compactViewport ? 62 : 72
                    Layout.preferredHeight: root.compactViewport ? 26 : 28
                    radius: 14
                    color: "#ECFDF5"
                    border.color: "#BBF7D0"
                    clip: true

                    Text {
                        anchors.centerIn: parent
                        width: parent.width - 12
                        text: "只读"
                        color: "#047857"
                        font.pixelSize: 12
                        font.bold: true
                        horizontalAlignment: Text.AlignHCenter
                        elide: Text.ElideRight
                    }
                }
            }

            Rectangle {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                height: 1
                color: "#E2E8F0"
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: root.compactViewport ? 40 : 46
            color: "#FFFBEB"

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: root.compactViewport ? 16 : 22
                anchors.rightMargin: root.compactViewport ? 16 : 22
                spacing: 10

                Text {
                    text: "!"
                    color: "#B45309"
                    font.pixelSize: 14
                    font.bold: true
                }

                Text {
                    Layout.fillWidth: true
                    text: "Copilot 只做解释和只读导航，不参与事件判定，不改写风险等级。"
                    color: "#92400E"
                    font.pixelSize: 12
                    wrapMode: Text.WordWrap
                }
            }
        }

        ListView {
            id: chatView
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 12
            boundsBehavior: Flickable.StopAtBounds
            model: chatModel
            leftMargin: root.compactViewport ? 12 : 18
            rightMargin: root.compactViewport ? 12 : 18
            topMargin: root.compactViewport ? 12 : 18
            bottomMargin: root.compactViewport ? 12 : 18

            delegate: Item {
                property string itemSpeaker: speaker || ""
                property string itemHeading: heading || ""
                property string itemBody: body || ""
                property string itemMood: mood || "normal"

                width: ListView.view.width - (root.compactViewport ? 24 : 36)
                height: bubble.implicitHeight
                opacity: 0
                scale: 0.98

                Component.onCompleted: {
                    opacity = 1
                    scale = 1
                }

                Behavior on opacity { NumberAnimation { duration: 160 } }
                Behavior on scale { NumberAnimation { duration: 160; easing.type: Easing.OutCubic } }

                Column {
                    id: bubble
                    width: parent.width
                    spacing: 5

                    Rectangle {
                        width: parent.width * (root.compactViewport ? 0.94 : 0.86)
                        implicitHeight: contentColumn.implicitHeight + 20
                        radius: 18
                        color: itemSpeaker === "user" ? "#2563EB" : (itemMood === "warning" ? "#FFF7ED" : "#FFFFFF")
                        border.color: itemSpeaker === "user" ? "#2563EB" : (itemMood === "warning" ? "#FED7AA" : "#E2E8F0")
                        anchors.right: itemSpeaker === "user" ? parent.right : undefined
                        anchors.left: itemSpeaker === "user" ? undefined : parent.left
                        clip: true

                        Column {
                            id: contentColumn
                            width: parent.width - 28
                            anchors.centerIn: parent
                            spacing: 7

                            Text {
                                visible: itemHeading.length > 0
                                width: parent.width
                                text: itemHeading
                                color: itemSpeaker === "user" ? "#FFFFFF" : "#0F172A"
                                font.pixelSize: 13
                                font.bold: true
                                wrapMode: Text.WordWrap
                            }

                            Text {
                                width: parent.width
                                text: itemBody.length > 0 ? itemBody : "本段内容为空，请重新提问或切换当前事件上下文。"
                                color: itemSpeaker === "user" ? "#EFF6FF" : "#334155"
                                font.pixelSize: 13
                                lineHeight: 1.18
                                wrapMode: Text.WordWrap
                            }
                        }
                    }
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: actionModel.count > 0 ? (root.compactViewport ? 78 : 92) : 0
            visible: actionModel.count > 0
            color: "#F6F8FC"

            ListView {
                anchors.fill: parent
                anchors.leftMargin: 18
                anchors.rightMargin: 18
                orientation: ListView.Horizontal
                spacing: 10
                clip: true
                model: actionModel

                delegate: Button {
                    id: actionButton
                    width: root.compactViewport ? 148 : 166
                    height: root.compactViewport ? 52 : 58
                    enabled: model.enabled && !root.busy
                    text: model.label
                    clip: true
                    onClicked: copilotBackend.executeAction(model.actionIndex)

                    contentItem: Column {
                        spacing: 2
                        Text {
                            width: parent.width
                            text: model.label
                            color: actionButton.enabled ? "#0F172A" : "#94A3B8"
                            font.pixelSize: 12
                            font.bold: true
                            elide: Text.ElideRight
                        }
                        Text {
                            width: parent.width
                            text: model.permission + " / 只读导航"
                            color: actionButton.enabled ? "#2563EB" : "#94A3B8"
                            font.pixelSize: 11
                            elide: Text.ElideRight
                        }
                    }

                    background: Rectangle {
                        radius: 14
                        color: actionButton.enabled ? "#FFFFFF" : "#F1F5F9"
                        border.color: actionButton.enabled ? "#BFDBFE" : "#E2E8F0"
                    }
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: root.compactViewport ? 52 : 62
            color: "#F6F8FC"

            ListView {
                anchors.fill: parent
                anchors.leftMargin: 18
                anchors.rightMargin: 18
                orientation: ListView.Horizontal
                spacing: 8
                clip: true
                model: quickModel

                delegate: Button {
                    height: 34
                    width: Math.min(root.compactViewport ? 180 : 210, quickText.implicitWidth + 28)
                    enabled: !root.busy
                    onClicked: copilotBackend.ask(model.question)
                    clip: true

                    contentItem: Text {
                        id: quickText
                        text: model.question
                        color: "#2563EB"
                        font.pixelSize: 12
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                        elide: Text.ElideRight
                    }

                    background: Rectangle {
                        radius: 17
                        color: "#EFF6FF"
                        border.color: "#BFDBFE"
                    }
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: root.compactViewport ? 72 : 86
            color: "#FFFFFF"

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: root.compactViewport ? 12 : 18
                anchors.rightMargin: root.compactViewport ? 12 : 18
                anchors.topMargin: root.compactViewport ? 10 : 14
                anchors.bottomMargin: root.compactViewport ? 10 : 14
                spacing: 10

                TextArea {
                    id: input
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    placeholderText: "询问当前事件、证据链、图层或报告说明..."
                    wrapMode: TextArea.Wrap
                    enabled: !root.busy
                    font.pixelSize: 13
                    selectByMouse: true
                    color: "#0F172A"
                    leftPadding: 12
                    rightPadding: 12
                    topPadding: 8
                    bottomPadding: 8
                    clip: true
                    background: Rectangle {
                        radius: 16
                        color: "#F8FAFC"
                        border.color: input.activeFocus ? "#60A5FA" : "#E2E8F0"
                    }

                    Keys.onPressed: function(event) {
                        if ((event.key === Qt.Key_Return || event.key === Qt.Key_Enter) && event.modifiers === Qt.NoModifier) {
                            askButton.clicked()
                            event.accepted = true
                        }
                    }
                }

                Button {
                    id: askButton
                    Layout.preferredWidth: root.compactViewport ? 64 : 74
                    Layout.fillHeight: true
                    enabled: !root.busy && input.text.trim().length > 0
                    text: root.busy ? "..." : "发送"
                    onClicked: {
                        var question = input.text.trim()
                        if (question.length > 0) {
                            input.text = ""
                            copilotBackend.ask(question)
                        }
                    }

                    contentItem: Text {
                        text: askButton.text
                        color: askButton.enabled ? "#FFFFFF" : "#94A3B8"
                        font.pixelSize: 13
                        font.bold: true
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                        elide: Text.ElideRight
                        maximumLineCount: 1
                    }

                    background: Rectangle {
                        radius: 16
                        color: askButton.enabled ? "#2563EB" : "#E2E8F0"
                    }
                }
            }

            Rectangle {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                height: 1
                color: "#E2E8F0"
            }
        }
    }
}
