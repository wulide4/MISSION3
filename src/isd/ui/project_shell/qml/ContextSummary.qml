import QtQuick 2.15
import QtQuick.Controls.Basic 2.15
import QtQuick.Layouts 1.15

Rectangle {
    id: root
    property var contextData: ({})
    property var selectedEvent: ({})
    property var workspaceData: ({})
    property bool expanded: false

    Layout.fillWidth: true
    Layout.preferredHeight: root.expanded ? Math.max(92, detailLayout.implicitHeight + 22) : 86
    radius: 12
    color: "#0B1A2B"
    border.color: "#17314E"
    clip: true

    function titleText() {
        return root.contextData.title || root.selectedEvent.title || "当前任务"
    }

    function metaText() {
        var risk = root.contextData.risk || root.selectedEvent.riskLabel || "暂无风险"
        var confidence = root.contextData.confidence || root.selectedEvent.confidencePercent || "0%"
        var time = root.contextData.time || root.workspaceData.timeLabel || "-"
        return risk + " · 可信度 " + confidence + " · " + time
    }

    function metricText() {
        return root.contextData.metrics || root.selectedEvent.metricText || "ROTI / S4C / SIGMA_PHI_F"
    }

    ColumnLayout {
        id: detailLayout
        anchors.fill: parent
        anchors.margins: 11
        spacing: 6

        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Rectangle {
                Layout.preferredWidth: 28
                Layout.preferredHeight: 28
                radius: 10
                color: "#0A2A3C"
                Text {
                    anchors.centerIn: parent
                    text: root.contextData.scope === "区域事件" ? "R" : (root.contextData.scope === "站点事件" ? "S" : "T")
                    color: "#67E8F9"
                    font.pixelSize: 12
                    font.bold: true
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2
                Text {
                    Layout.fillWidth: true
                    text: root.titleText()
                    color: root.selectedEvent.riskColor || "#EAF4FF"
                    font.pixelSize: 14
                    font.weight: Font.DemiBold
                    elide: Text.ElideRight
                }
                Text {
                    Layout.fillWidth: true
                    text: root.metaText()
                    color: "#9CB3CD"
                    font.pixelSize: 11
                    elide: Text.ElideRight
                }
            }
            Button {
                Layout.preferredWidth: 30
                Layout.preferredHeight: 30
                hoverEnabled: true
                onClicked: root.expanded = !root.expanded
                contentItem: Text {
                    text: root.expanded ? "^" : "v"
                    color: "#8FD3FF"
                    font.pixelSize: 13
                    font.bold: true
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                }
                background: Rectangle {
                    radius: 9
                    color: parent.hovered ? "#102A42" : "#071522"
                    border.color: "#17314E"
                }
            }
        }

        Text {
            Layout.fillWidth: true
            text: root.metricText()
            color: "#BFD2E6"
            font.pixelSize: 12
            elide: Text.ElideRight
        }

        Text {
            Layout.fillWidth: true
            visible: root.expanded
            text: root.contextData.summary || root.selectedEvent.summary || root.workspaceData.hint || "选择站点事件或区域事件后，可基于证据包进行只读研判。"
            color: "#7890AB"
            font.pixelSize: 11
            lineHeight: 1.35
            wrapMode: Text.WordWrap
        }
    }
}
