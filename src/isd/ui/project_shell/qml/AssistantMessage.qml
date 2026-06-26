import QtQuick 2.15
import QtQuick.Controls.Basic 2.15
import QtQuick.Layouts 1.15

Rectangle {
    id: root
    property string body: ""
    property var actionModel
    signal actionTriggered(string actionId)

    width: parent ? parent.width : implicitWidth
    implicitHeight: messageLayout.implicitHeight + 28
    radius: 12
    color: "#0C1D30"
    border.color: "#17314E"
    clip: true
    opacity: 0

    Component.onCompleted: {
        opacity = 1
    }

    Behavior on opacity { NumberAnimation { duration: 150; easing.type: Easing.OutCubic } }

    function decodeEntities(text) {
        var s = String(text || "")
        return s.replace(/&nbsp;/g, " ")
                .replace(/&lt;/g, "<")
                .replace(/&gt;/g, ">")
                .replace(/&amp;/g, "&")
                .replace(/&quot;/g, "\"")
                .replace(/&#39;/g, "'")
    }

    function plainText() {
        var s = String(root.body || "")
        s = s.replace(/<br\s*\/?>/gi, "\n")
        s = s.replace(/<\/div>/gi, "\n")
        s = s.replace(/<[^>]*>/g, "")
        s = decodeEntities(s)
        s = s.replace(/```(?:json|text|markdown|md)?/gi, "")
        s = s.replace(/```/g, "")
        s = s.replace(/`{1,3}/g, "")
        s = s.replace(/\b(?:UI|EV|KB|SAFE|HELP)-[A-Za-z0-9_-]+\b/g, "")
        s = s.replace(/[、，,]\s*([、，,])/g, "$1")
        return s.replace(/\n{3,}/g, "\n\n").trim()
    }

    function metaText() {
        var s = String(root.body || "")
        s = s.replace(/<br\s*\/?>/gi, "\n")
        s = s.replace(/<\/div>/gi, "\n")
        s = s.replace(/<[^>]*>/g, "")
        return decodeEntities(s)
    }

    function firstLine(text) {
        var lines = String(text || "").split(/\n+/)
        for (var i = 0; i < lines.length; ++i) {
            var item = lines[i].trim()
            if (item.length > 0 && item.indexOf("云端 AI 研判") < 0 && item.indexOf("已校验") < 0 && item.indexOf("缓存命中") < 0)
                return item
        }
        return "当前暂无可展示的研判内容。"
    }

    function sectionAfter(text, names, stopNames) {
        var source = String(text || "")
        var lowerStop = stopNames || []
        for (var i = 0; i < names.length; ++i) {
            var name = names[i]
            var idx = source.indexOf(name)
            if (idx < 0)
                continue
            var start = idx + name.length
            var end = source.length
            for (var j = 0; j < lowerStop.length; ++j) {
                var stop = source.indexOf(lowerStop[j], start)
                if (stop >= 0 && stop < end)
                    end = stop
            }
            return source.slice(start, end).replace(/^[:：\s]+/, "").trim()
        }
        return ""
    }

    function cleanSection(value) {
        var s = String(value || "")
        s = s.replace(/```(?:json|text|markdown|md)?/gi, "")
        s = s.replace(/```/g, "")
        s = s.replace(/`{1,3}/g, "")
        s = s.replace(/^[\s:：、，,。；;·•\-\n]+/, "")
        s = s.replace(/[\s:：、，,。；;·•\-\n]+$/, "")
        s = s.replace(/\n{3,}/g, "\n\n").trim()
        if (!/[A-Za-z0-9\u4e00-\u9fa5]/.test(s))
            return ""
        return s
    }

    function judgmentText() {
        var text = plainText()
        return cleanSection(sectionAfter(text, ["当前判断", "判断", "结论"], ["关键依据", "科学限制", "建议操作", "依据", "边界", "可继续问"])) || firstLine(text)
    }

    function evidenceText() {
        var text = plainText()
        return cleanSection(sectionAfter(text, ["关键依据", "依据"], ["科学限制", "建议操作", "边界", "可继续问"])) || "基于当前选中事件、证据包与界面上下文生成。"
    }

    function limitationText() {
        var text = plainText()
        return cleanSection(sectionAfter(text, ["科学限制", "边界"], ["建议操作", "可继续问"])) || "AI 只读解释已有证据，不修改风险等级、可信度或分析结论。"
    }

    function suggestionText() {
        var text = plainText()
        return cleanSection(sectionAfter(text, ["建议操作", "建议", "可继续问"], ["依据", "边界"])) || "建议查看证据链和指标曲线，并结合相邻站点同一时间窗口表现复核。"
    }

    function sourceCount() {
        var text = metaText()
        var match = text.match(/\b(?:UI|EV|KB|SAFE|HELP)-[A-Za-z0-9_-]+\b/g)
        return match ? match.length : 4
    }

    function sourceLabel(token) {
        if (token.indexOf("UI-TASK") === 0) return "当前任务上下文"
        if (token.indexOf("UI-SELECTED") === 0) return "当前选中事件"
        if (token.indexOf("UI-ACTIVE") === 0) return "当前活动图层"
        if (token.indexOf("UI-TIME") === 0) return "当前时间范围"
        if (token.indexOf("UI-CONTEXT") === 0) return "当前界面上下文"
        if (token.indexOf("EV-") === 0) return "事件证据 " + token
        if (token.indexOf("KB-") === 0) return "知识库说明"
        if (token.indexOf("SAFE-") === 0) return "安全边界说明"
        if (token.indexOf("HELP-") === 0) return "操作帮助"
        return token
    }

    function sources() {
        var text = metaText()
        var match = text.match(/\b(?:UI|EV|KB|SAFE|HELP)-[A-Za-z0-9_-]+\b/g)
        var seen = {}
        var output = []
        if (match) {
            for (var i = 0; i < match.length; ++i) {
                if (!seen[match[i]]) {
                    seen[match[i]] = true
                    output.push(sourceLabel(match[i]))
                }
            }
        }
        if (output.length === 0)
            output = ["当前任务上下文", "当前选中事件", "当前活动图层", "当前时间范围"]
        return output
    }

    function actionAt(index) {
        if (!root.actionModel || index >= root.actionModel.count)
            return ({ id: "", title: "", enabled: false })
        return root.actionModel.get(index)
    }

    ColumnLayout {
        id: messageLayout
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: 14
        spacing: 13

        RowLayout {
            Layout.fillWidth: true
            spacing: 9
            Rectangle {
                Layout.preferredWidth: 26
                Layout.preferredHeight: 26
                radius: 13
                color: "#0A2A3C"
                Text {
                    anchors.centerIn: parent
                    text: "AI"
                    color: "#67E8F9"
                    font.pixelSize: 10
                    font.bold: true
                }
            }
            Text {
                Layout.fillWidth: true
                text: "云端研判"
                color: "#EAF4FF"
                font.pixelSize: 13
                font.weight: Font.DemiBold
            }
        }

        AnswerSection { title: "当前判断"; body: root.judgmentText(); revealDelay: 0 }
        AnswerSection { title: "关键依据"; body: root.evidenceText(); titleColor: "#8FD3FF"; revealDelay: 120 }
        AnswerSection { title: "科学限制"; body: root.limitationText(); titleColor: "#FBBF24"; bodyColor: "#D8CBA5"; revealDelay: 240 }
        AnswerSection { title: "建议操作"; body: root.suggestionText(); titleColor: "#A7F3D0"; revealDelay: 360 }

        RowLayout {
            Layout.fillWidth: true
            Layout.topMargin: 2
            spacing: 8
            SuggestedAction {
                visible: root.actionModel && root.actionModel.count > 0
                text: root.actionAt(0).title || "查看证据链"
                primary: true
                enabled: root.actionAt(0).enabled !== false
                onClicked: root.actionTriggered(root.actionAt(0).id || "workspace.evidence.open_table")
            }
            SuggestedAction {
                visible: root.actionModel && root.actionModel.count > 1
                text: root.actionAt(1).title || "打开指标曲线"
                enabled: root.actionAt(1).enabled !== false
                onClicked: root.actionTriggered(root.actionAt(1).id || "workspace.evidence.open_chart")
            }
            SuggestedAction {
                visible: root.actionModel && root.actionModel.count > 2
                text: "更多操作"
                onClicked: root.actionTriggered(root.actionAt(2).id || "")
            }
        }

        EvidenceSources {
            Layout.fillWidth: true
            countText: "证据来源 · " + root.sourceCount() + " 项"
            sources: root.sources()
        }
    }
}
