import QtQuick 2.15
import QtQuick.Controls.Basic 2.15
import QtQuick.Layouts 1.15

Rectangle {
    id: root
    color: "#06111F"

    property var selectedProject: ({})
    property string selectedId: ""
    property string statusText: "正在加载任务..."
    property string searchText: ""
    property string activeFilter: "all"
    property bool compactViewport: width < 1500 || height < 820
    property bool tightVertical: height < 900

    ListModel { id: projectModel }
    ListModel { id: filteredProjectModel }
    ListModel { id: stationModel }

    Connections {
        target: projectCenter

        function onProjectsChanged(items) {
            projectModel.clear()
            for (var i = 0; i < items.length; ++i) {
                projectModel.append(items[i])
            }
            root.applyProjectFilters()
        }

        function onSelectedProjectChanged(project) {
            root.selectedProject = project
            root.selectedId = project.id || ""
            stationModel.clear()
            var points = project.stationPoints || []
            for (var i = 0; i < points.length; ++i) {
                stationModel.append(points[i])
            }
            mapCanvas.requestPaint()
            confidenceCanvas.requestPaint()
            eventCanvas.requestPaint()
        }

        function onStatusChanged(text) {
            root.statusText = text
        }
    }

    function riskColor(project) {
        return project.riskColor || "#64748B"
    }

    function num(value) {
        if (value === undefined || value === null || value === "") {
            return 0
        }
        return Number(value)
    }

    function projectAt(index) {
        return projectModel.get(index)
    }

    function statusMatches(project) {
        var status = String(project.status || "").toLowerCase()
        var label = String(project.statusLabel || "")
        if (activeFilter === "all") return true
        if (activeFilter === "running") return status.indexOf("running") >= 0 || label.indexOf("运行") >= 0
        if (activeFilter === "done") return status.indexOf("done") >= 0 || status.indexOf("complete") >= 0 || label.indexOf("完成") >= 0 || label.indexOf("已完成") >= 0
        if (activeFilter === "error") return status.indexOf("error") >= 0 || status.indexOf("fail") >= 0 || label.indexOf("异常") >= 0 || label.indexOf("失败") >= 0
        return true
    }

    function applyProjectFilters() {
        var q = searchText.trim().toLowerCase()
        filteredProjectModel.clear()
        for (var i = 0; i < projectModel.count; ++i) {
            var p = projectModel.get(i)
            var haystack = [
                p.name || "",
                p.id || "",
                p.statusLabel || "",
                p.riskLabel || "",
                p.description || ""
            ].join(" ").toLowerCase()
            if ((!q || haystack.indexOf(q) >= 0) && statusMatches(p)) {
                filteredProjectModel.append(p)
            }
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 70
            color: "#071321"
            border.color: "#123257"

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 20
                anchors.rightMargin: 24
                spacing: 18

                Canvas {
                    Layout.preferredWidth: 44
                    Layout.preferredHeight: 44
                    onPaint: {
                        var ctx = getContext("2d")
                        ctx.clearRect(0, 0, width, height)
                        ctx.strokeStyle = "rgba(56,189,248,0.30)"
                        ctx.lineWidth = 1
                        ctx.beginPath()
                        var logoRadius = Math.min(width, height) / 2
                        ctx.arc(width / 2, height / 2, logoRadius - 3, 0, Math.PI * 2)
                        ctx.stroke()
                        ctx.beginPath()
                        ctx.arc(width / 2, height / 2, logoRadius - 11, 0, Math.PI * 2)
                        ctx.stroke()
                        var g = ctx.createRadialGradient(width / 2, height / 2, 2, width / 2, height / 2, 22)
                        g.addColorStop(0, "#7DD3FC")
                        g.addColorStop(0.45, "#0284C7")
                        g.addColorStop(1, "rgba(14,165,233,0.10)")
                        ctx.fillStyle = g
                        ctx.beginPath()
                        ctx.arc(width / 2, height / 2, Math.max(8, logoRadius - 12), 0, Math.PI * 2)
                        ctx.fill()
                    }
                }

                ColumnLayout {
                    spacing: 3
                    Layout.fillWidth: true
                    Layout.minimumWidth: 480
                    Layout.maximumWidth: root.compactViewport ? 760 : 980

                    Text {
                        text: "苍穹逐电 · GNSS电离层闪烁广域态势感知系统"
                        color: "#EAF4FF"
                        font.pixelSize: 20
                        font.bold: true
                        elide: Text.ElideRight
                        Layout.fillWidth: true
                    }

                    Text {
                        text: "北斗/GNSS 电离层闪烁监测软件平台"
                        color: "#8EA7C4"
                        font.pixelSize: 13
                    }
                }

                Item { Layout.fillWidth: true }

                Badge { text: root.statusText; colorValue: "#0F766E"; borderValue: "#14B8A6" }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.margins: 12
            spacing: 14

            Rectangle {
                Layout.minimumWidth: 280
                Layout.preferredWidth: root.compactViewport ? 300 : 340
                Layout.maximumWidth: 360
                Layout.fillHeight: true
                radius: 18
                color: "#0A1728"
                border.color: "#153B63"

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: root.tightVertical ? 14 : 18
                    spacing: root.tightVertical ? 10 : 14

                    Text {
                        text: "任务列表"
                        color: "#EAF4FF"
                        font.pixelSize: 22
                        font.bold: true
                    }

                    Rectangle {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 38
                        radius: 10
                        color: "#0D1B2E"
                        border.color: "#1B4167"

                        TextInput {
                            id: taskSearchInput
                            anchors.fill: parent
                            anchors.leftMargin: 14
                            anchors.rightMargin: 12
                            color: "#D8E8F7"
                            selectionColor: "#1EA7FF"
                            selectedTextColor: "#FFFFFF"
                            font.pixelSize: 13
                            verticalAlignment: TextInput.AlignVCenter
                            clip: true
                            text: root.searchText
                            onTextChanged: {
                                root.searchText = text
                                root.applyProjectFilters()
                            }
                        }

                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            anchors.left: parent.left
                            anchors.leftMargin: 14
                            visible: taskSearchInput.text.length === 0 && !taskSearchInput.activeFocus
                            text: "搜索任务名称、ID 或关键词"
                            color: "#5E7898"
                            font.pixelSize: 13
                        }
                    }

                Flow {
                    Layout.fillWidth: true
                    spacing: 8
                        FilterChip { text: "全部任务"; active: root.activeFilter === "all"; MouseArea { anchors.fill: parent; onClicked: { root.activeFilter = "all"; root.applyProjectFilters() } } }
                        FilterChip { text: "运行中"; active: root.activeFilter === "running"; MouseArea { anchors.fill: parent; onClicked: { root.activeFilter = "running"; root.applyProjectFilters() } } }
                        FilterChip { text: "已完成"; active: root.activeFilter === "done"; MouseArea { anchors.fill: parent; onClicked: { root.activeFilter = "done"; root.applyProjectFilters() } } }
                        FilterChip { text: "异常"; active: root.activeFilter === "error"; MouseArea { anchors.fill: parent; onClicked: { root.activeFilter = "error"; root.applyProjectFilters() } } }
                    }

                    ListView {
                        id: taskList
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        spacing: 10
                        clip: true
                        model: filteredProjectModel

                        delegate: Rectangle {
                            width: taskList.width
                            height: root.tightVertical ? 118 : 132
                            radius: 14
                            color: model.id === root.selectedId ? "#102F55" : "#0B1A2D"
                            border.color: model.id === root.selectedId ? "#1EA7FF" : "#1B3A5C"
                            border.width: model.id === root.selectedId ? 2 : 1
                            clip: true

                            Rectangle {
                                visible: model.id === root.selectedId
                                anchors.left: parent.left
                                anchors.top: parent.top
                                anchors.bottom: parent.bottom
                                width: 4
                                color: "#22D3EE"
                            }

                            MouseArea {
                                anchors.fill: parent
                                onClicked: projectCenter.selectProject(model.id)
                                onDoubleClicked: projectCenter.openProject(model.id, "open")
                            }

                            ColumnLayout {
                                anchors.fill: parent
                                anchors.leftMargin: root.tightVertical ? 14 : 16
                                anchors.rightMargin: root.tightVertical ? 12 : 14
                                anchors.topMargin: root.tightVertical ? 11 : 14
                                anchors.bottomMargin: root.tightVertical ? 12 : 14
                                spacing: root.tightVertical ? 6 : 8

                                RowLayout {
                                    Layout.fillWidth: true
                                    Text {
                                        Layout.fillWidth: true
                                        text: model.name
                                        color: "#ECF7FF"
                                        font.pixelSize: 16
                                        font.bold: true
                                        elide: Text.ElideRight
                                    }
                                    Badge { text: model.statusLabel; colorValue: model.statusColor; borderValue: model.statusColor }
                                }

                                Text {
                                    Layout.fillWidth: true
                                    text: "站点事件 " + model.stationEventCount + "    区域事件 " + model.regionalEventCount
                                    color: "#AFC4DC"
                                    font.pixelSize: 12
                                    elide: Text.ElideRight
                                }

                                Text {
                                    Layout.fillWidth: true
                                    text: model.riskLabel + " · 置信度 " + model.confidencePercent
                                    color: model.eventCount > 0 ? "#EAF4FF" : "#6F86A3"
                                    font.pixelSize: 12
                                    font.bold: model.eventCount > 0
                                }

                                RowLayout {
                                    Layout.fillWidth: true
                                    Text {
                                        Layout.fillWidth: true
                                        text: "更新：" + model.updatedAt
                                        color: "#7D94AF"
                                        font.pixelSize: 12
                                        elide: Text.ElideRight
                                    }
                                    MiniSpark {
                                        Layout.preferredWidth: 92
                                        Layout.preferredHeight: 28
                                        accent: model.statusColor
                                        statusText: model.statusLabel
                                        eventCount: model.eventCount
                                        confidenceText: model.confidencePercent
                                    }
                                }
                            }
                        }
                    }

                    Button {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 42
                        onClicked: projectCenterHost.createProject()
                        contentItem: Text {
                            text: "+  新建任务"
                            color: "#D8ECFF"
                            font.pixelSize: 14
                            font.bold: true
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                        }
                        background: Rectangle {
                            radius: 10
                            color: "#0E2138"
                            border.color: "#244D74"
                        }
                    }
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: root.tightVertical ? 8 : 12

                RowLayout {
                    Layout.fillWidth: true
                    Layout.preferredHeight: root.tightVertical ? 38 : 48
                    spacing: 12

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 4
                        Text {
                            text: root.selectedProject.name || "暂无任务"
                            color: "#F4FAFF"
                            font.pixelSize: root.tightVertical ? 20 : 22
                            font.bold: true
                        }
                        Text {
                            text: "创建时间：" + (root.selectedProject.createdAt || "-") + "    任务描述：" + (root.selectedProject.description || "-")
                            color: "#8DA4BF"
                            font.pixelSize: 12
                            elide: Text.ElideRight
                            Layout.fillWidth: true
                        }
                    }
                }

                RowLayout {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    spacing: root.tightVertical ? 10 : 14

                    ColumnLayout {
                        Layout.minimumWidth: 640
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        spacing: root.tightVertical ? 8 : 12

                        Rectangle {
                            Layout.fillWidth: true
                            Layout.preferredHeight: root.tightVertical ? 58 : 68
                            radius: 12
                            color: "#0A182A"
                            border.color: "#183A5C"

                    RowLayout {
                        anchors.fill: parent
                        anchors.margins: root.tightVertical ? 10 : 16
                        spacing: 0
                        MetricItem { iconText: "站"; label: "监测站点"; value: num(root.selectedProject.stationCount).toString(); accent: "#22D3EE" }
                        SeparatorLine {}
                        MetricItem { iconText: "事"; label: "站点事件"; value: num(root.selectedProject.stationEventCount).toString(); accent: "#38BDF8" }
                        SeparatorLine {}
                        MetricItem { iconText: "区"; label: "区域事件"; value: num(root.selectedProject.regionalEventCount).toString(); accent: "#0EA5E9" }
                        SeparatorLine {}
                        MetricItem { iconText: "%"; label: "平均置信度"; value: root.selectedProject.confidencePercent || "0%"; accent: "#14B8A6" }
                        SeparatorLine {}
                        MetricItem { iconText: "!"; label: "综合风险等级"; value: root.selectedProject.riskLabel || "暂无"; accent: riskColor(root.selectedProject) }
                    }
                }

                    Rectangle {
                        Layout.minimumWidth: 640
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        radius: 12
                        color: "#081827"
                        border.color: "#183A5C"

                        ColumnLayout {
                            anchors.fill: parent
                            anchors.margins: root.tightVertical ? 12 : 18
                            spacing: root.tightVertical ? 7 : 10

                            RowLayout {
                                Layout.fillWidth: true
                                Text {
                                    text: "区域闪烁态势图"
                                    color: "#EAF4FF"
                                    font.pixelSize: 18
                                    font.bold: true
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: "  i"
                                    color: "#6C83A0"
                                    font.pixelSize: 14
                                }
                                ComboBox {
                                    id: satelliteCombo
                                    Layout.preferredWidth: 160
                                    model: ["全部卫星系统", "GPS", "BDS", "GAL", "GLO"]
                                    font.pixelSize: 12
                                    background: Rectangle {
                                        radius: 9
                                        color: "#0E2136"
                                        border.color: "#244869"
                                    }
                                    contentItem: Text {
                                        text: parent.displayText
                                        color: "#C7D7EA"
                                        font.pixelSize: 12
                                        verticalAlignment: Text.AlignVCenter
                                        leftPadding: 12
                                        elide: Text.ElideRight
                                    }
                                    delegate: ItemDelegate {
                                        width: satelliteCombo.width
                                        height: 38
                                        contentItem: Text {
                                            text: modelData
                                            color: "#D8E8F7"
                                            font.pixelSize: 12
                                            verticalAlignment: Text.AlignVCenter
                                            elide: Text.ElideRight
                                        }
                                        background: Rectangle {
                                            color: highlighted ? "#123A63" : "#0B1829"
                                        }
                                    }
                                    popup: Popup {
                                        y: satelliteCombo.height + 4
                                        width: satelliteCombo.width
                                        implicitHeight: contentItem.implicitHeight
                                        padding: 0
                                        contentItem: ListView {
                                            clip: true
                                            implicitHeight: contentHeight
                                            model: satelliteCombo.popup.visible ? satelliteCombo.delegateModel : null
                                            currentIndex: satelliteCombo.highlightedIndex
                                        }
                                        background: Rectangle {
                                            radius: 8
                                            color: "#0B1829"
                                            border.color: "#1B4167"
                                        }
                                    }
                                }
                            }

                            Item {
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                clip: true

                                Rectangle {
                                    anchors.fill: parent
                                    color: "#07111F"
                                }

                                Image {
                                    id: overviewBasemap
                                    anchors.fill: parent
                                    source: root.selectedProject.basemapSource || ""
                                    fillMode: Image.Stretch
                                    asynchronous: true
                                    cache: true
                                    opacity: 0.96
                                    visible: status === Image.Ready
                                    onStatusChanged: mapCanvas.requestPaint()
                                }

                                Canvas {
                                    id: mapCanvas
                                    anchors.fill: parent
                                    onPaint: {
                                        var ctx = getContext("2d")
                                        ctx.clearRect(0, 0, width, height)
                                        var hasBasemap = overviewBasemap.visible && overviewBasemap.source !== ""

                                        if (!hasBasemap) {
                                            var bg = ctx.createLinearGradient(0, 0, width, height)
                                            bg.addColorStop(0, "#092039")
                                            bg.addColorStop(0.55, "#07182A")
                                            bg.addColorStop(1, "#08111E")
                                            ctx.fillStyle = bg
                                            ctx.fillRect(0, 0, width, height)
                                        } else {
                                            ctx.fillStyle = "rgba(4, 12, 24, 0.18)"
                                            ctx.fillRect(0, 0, width, height)
                                        }

                                        var pts = []
                                        for (var i = 0; i < stationModel.count; ++i) {
                                            var row = stationModel.get(i)
                                            var lon = Number(row.lon)
                                            var lat = Number(row.lat)
                                            if (isFinite(lon) && isFinite(lat)) {
                                                pts.push({
                                                    code: row.code || "",
                                                    lon: lon,
                                                    lat: lat,
                                                    hasEvent: row.hasEvent,
                                                    color: row.color || "#38BDF8"
                                                })
                                            }
                                        }
                                        if (pts.length === 0) {
                                            ctx.fillStyle = "#7B93AF"
                                            ctx.font = "15px sans-serif"
                                            ctx.textAlign = "center"
                                            ctx.fillText("当前任务暂无空间站点数据", width / 2, height / 2)
                                            return
                                        }

                                        var minLon = pts[0].lon
                                        var maxLon = pts[0].lon
                                        var minLat = pts[0].lat
                                        var maxLat = pts[0].lat
                                        for (i = 1; i < pts.length; ++i) {
                                            minLon = Math.min(minLon, pts[i].lon)
                                            maxLon = Math.max(maxLon, pts[i].lon)
                                            minLat = Math.min(minLat, pts[i].lat)
                                            maxLat = Math.max(maxLat, pts[i].lat)
                                        }
                                        if (minLon === maxLon) {
                                            minLon -= 1
                                            maxLon += 1
                                        }
                                        if (minLat === maxLat) {
                                            minLat -= 1
                                            maxLat += 1
                                        }
                                        var lonPad = Math.max((maxLon - minLon) * 0.18, 0.5)
                                        var latPad = Math.max((maxLat - minLat) * 0.18, 0.5)
                                        minLon = Math.max(-180, minLon - lonPad)
                                        maxLon = Math.min(180, maxLon + lonPad)
                                        minLat = Math.max(-90, minLat - latPad)
                                        maxLat = Math.min(90, maxLat + latPad)

                                        function px(lonValue) {
                                            return (lonValue - minLon) / Math.max(maxLon - minLon, 0.001) * width
                                        }
                                        function py(latValue) {
                                            return height - (latValue - minLat) / Math.max(maxLat - minLat, 0.001) * height
                                        }
                                        function niceStep(span, target) {
                                            var raw = Math.max(span / Math.max(target, 1), 0.1)
                                            var steps = [0.5, 1, 2, 5, 10, 15, 20, 30, 45, 60]
                                            for (var s = 0; s < steps.length; ++s) {
                                                if (raw <= steps[s]) return steps[s]
                                            }
                                            return 90
                                        }
                                        function lonLabel(value) {
                                            return Math.abs(value).toString() + "°" + (value < 0 ? "W" : "E")
                                        }
                                        function latLabel(value) {
                                            return Math.abs(value).toString() + "°" + (value < 0 ? "S" : "N")
                                        }

                                        if (!hasBasemap) {
                                            ctx.strokeStyle = "rgba(67, 110, 155, 0.28)"
                                            ctx.fillStyle = "rgba(142, 167, 196, 0.75)"
                                            ctx.font = "11px sans-serif"
                                            ctx.lineWidth = 1
                                            var lonStep = niceStep(maxLon - minLon, 6)
                                            var latStep = niceStep(maxLat - minLat, 5)
                                            var lonValue = Math.ceil(minLon / lonStep) * lonStep
                                            while (lonValue < maxLon) {
                                                var gx = px(lonValue)
                                                ctx.beginPath()
                                                ctx.moveTo(gx, 0)
                                                ctx.lineTo(gx, height)
                                                ctx.stroke()
                                                ctx.fillText(lonLabel(lonValue), gx + 4, height - 8)
                                                lonValue += lonStep
                                            }
                                            var latValue = Math.ceil(minLat / latStep) * latStep
                                            while (latValue < maxLat) {
                                                var gy = py(latValue)
                                                ctx.beginPath()
                                                ctx.moveTo(0, gy)
                                                ctx.lineTo(width, gy)
                                                ctx.stroke()
                                                ctx.fillText(latLabel(latValue), 8, gy - 4)
                                                latValue += latStep
                                            }
                                        }

                                        var eventXs = []
                                        var eventYs = []
                                        for (i = 0; i < pts.length; ++i) {
                                            if (pts[i].hasEvent) {
                                                eventXs.push(px(pts[i].lon))
                                                eventYs.push(py(pts[i].lat))
                                            }
                                        }
                                        if (num(root.selectedProject.regionalEventCount) > 0 && eventXs.length > 1) {
                                            var left = Math.min.apply(Math, eventXs)
                                            var right = Math.max.apply(Math, eventXs)
                                            var top = Math.min.apply(Math, eventYs)
                                            var bottom = Math.max.apply(Math, eventYs)
                                            ctx.strokeStyle = "rgba(249,115,22,0.72)"
                                            ctx.setLineDash([6, 5])
                                            ctx.lineWidth = 1.4
                                            ctx.beginPath()
                                            ctx.ellipse((left + right) / 2, (top + bottom) / 2,
                                                        Math.max((right - left) * 0.65, 34),
                                                        Math.max((bottom - top) * 0.65, 26),
                                                        0, 0, Math.PI * 2)
                                            ctx.stroke()
                                            ctx.setLineDash([])
                                        }

                                        ctx.font = "12px sans-serif"
                                        ctx.textAlign = "left"
                                        var labelBoxes = []
                                        function labelCollides(box) {
                                            for (var b = 0; b < labelBoxes.length; ++b) {
                                                var other = labelBoxes[b]
                                                if (!(box.x2 < other.x1 || box.x1 > other.x2 || box.y2 < other.y1 || box.y1 > other.y2)) {
                                                    return true
                                                }
                                            }
                                            return false
                                        }
                                        for (i = 0; i < pts.length; ++i) {
                                            var p = pts[i]
                                            var x = px(p.lon)
                                            var y = py(p.lat)
                                            var r = p.hasEvent ? 6 : 4
                                            if (p.hasEvent) {
                                                ctx.strokeStyle = p.color
                                                ctx.lineWidth = 2
                                                ctx.globalAlpha = 0.35
                                                ctx.beginPath()
                                                ctx.arc(x, y, 14, 0, Math.PI * 2)
                                                ctx.stroke()
                                                ctx.globalAlpha = 1
                                            }
                                            ctx.shadowColor = "rgba(0,0,0,0.55)"
                                            ctx.shadowBlur = 8
                                            ctx.fillStyle = p.color
                                            ctx.beginPath()
                                            ctx.arc(x, y, r, 0, Math.PI * 2)
                                            ctx.fill()
                                            ctx.shadowBlur = 0
                                            if (p.hasEvent || (!root.compactViewport && i % 2 === 0)) {
                                                var labelText = p.code || ""
                                                var labelW = Math.max(28, ctx.measureText(labelText).width)
                                                var labelBox = {x1: x + 7, y1: y - 20, x2: x + 12 + labelW, y2: y - 3}
                                                if (!labelCollides(labelBox)) {
                                                    ctx.fillStyle = "rgba(5, 13, 25, 0.58)"
                                                    ctx.fillRect(x + 6, y - 21, labelW + 8, 17)
                                                    ctx.fillStyle = "#D9E8F7"
                                                    ctx.fillText(labelText, x + 10, y - 8)
                                                    labelBoxes.push(labelBox)
                                                }
                                            }
                                        }
                                    }
                                }
                            }

                            Flow {
                                Layout.fillWidth: true
                                spacing: 10
                                LegendDot { label: "普通测站"; colorValue: "#38BDF8" }
                                LegendDot { label: "站点事件"; colorValue: "#F97316" }
                                LegendDot { label: "区域事件"; colorValue: "#EF4444" }
                            }
                        }
                    }

                    Rectangle {
                        Layout.fillWidth: true
                        Layout.preferredHeight: root.tightVertical ? 42 : 54
                        radius: 12
                        color: "#0A182A"
                        border.color: "#183A5C"

                        RowLayout {
                            anchors.fill: parent
                            anchors.margins: 16
                            spacing: 14
                            Rectangle {
                                Layout.preferredWidth: 34
                                Layout.preferredHeight: 34
                                radius: 17
                                color: "#0E2136"
                                border.color: "#244869"
                                Text {
                                    anchors.centerIn: parent
                                    text: "T"
                                    color: "#9AE6FF"
                                    font.pixelSize: 14
                                    font.bold: true
                                }
                            }
                            Rectangle {
                                Layout.preferredWidth: 230
                                Layout.preferredHeight: 34
                                radius: 10
                                color: "#0E2136"
                                border.color: "#244869"
                                Text {
                                    anchors.centerIn: parent
                                    width: parent.width - 16
                                    text: "最后更新  " + (root.selectedProject.updatedAt || "-")
                                    color: "#C7D7EA"
                                    font.pixelSize: 13
                                    horizontalAlignment: Text.AlignHCenter
                                    elide: Text.ElideRight
                                }
                            }
                            Rectangle {
                                Layout.fillWidth: true
                                Layout.preferredHeight: 6
                                radius: 3
                                color: "#173252"
                                Rectangle {
                                    width: parent.width * 0.58
                                    height: parent.height
                                    radius: 3
                                    color: "#1EA7FF"
                                }
                            }
                        }
                    }
                }

                    Rectangle {
                        id: overviewSidePanel
                        Layout.minimumWidth: 330
                        Layout.preferredWidth: root.tightVertical ? 350 : 370
                        Layout.maximumWidth: 400
                        Layout.fillHeight: true
                        color: "transparent"
                        clip: true

                        ColumnLayout {
                            anchors.fill: parent
                            spacing: root.tightVertical ? 6 : 9

                            SideCard {
                                Layout.fillWidth: true
                                Layout.preferredHeight: root.tightVertical ? 104 : 176
                            title: "任务概览"
                            Canvas {
                                id: confidenceCanvas
                                anchors.left: parent.left
                                anchors.leftMargin: 18
                                anchors.bottom: parent.bottom
                                anchors.bottomMargin: root.tightVertical ? 12 : 20
                                width: root.tightVertical ? 62 : 104
                                height: root.tightVertical ? 62 : 104
                                onPaint: {
                                    var ctx = getContext("2d")
                                    ctx.clearRect(0, 0, width, height)
                                    var value = Math.max(0, Math.min(1, Number(root.selectedProject.confidence || 0)))
                                    ctx.lineWidth = root.tightVertical ? 7 : 10
                                    ctx.strokeStyle = "rgba(56,189,248,0.18)"
                                    ctx.beginPath()
                                    ctx.arc(width / 2, height / 2, root.tightVertical ? 21 : 38, 0, Math.PI * 2)
                                    ctx.stroke()
                                    ctx.strokeStyle = "#22D3EE"
                                    ctx.beginPath()
                                    ctx.arc(width / 2, height / 2, root.tightVertical ? 21 : 38, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * value)
                                    ctx.stroke()
                                    ctx.fillStyle = "#EAF4FF"
                                    ctx.font = "bold " + (root.tightVertical ? 15 : 24) + "px sans-serif"
                                    ctx.textAlign = "center"
                                    ctx.fillText(root.selectedProject.confidencePercent || "0%", width / 2, height / 2 + 8)
                                }
                            }
                            InfoColumn {
                                anchors.left: parent.left
                                anchors.leftMargin: root.tightVertical ? 90 : 142
                                anchors.right: parent.right
                                anchors.rightMargin: 18
                                anchors.bottom: parent.bottom
                                anchors.bottomMargin: root.tightVertical ? 12 : 24
                                rows: [
                                    "站点总数    " + num(root.selectedProject.stationCount),
                                    "站点事件    " + num(root.selectedProject.stationEventCount),
                                    "区域事件    " + num(root.selectedProject.regionalEventCount),
                                    "风险等级    " + (root.selectedProject.riskLabel || "暂无")
                                ]
                            }
                        }

                            SideCard {
                                Layout.fillWidth: true
                                Layout.preferredHeight: root.tightVertical ? 104 : 176
                            title: "事件分布"
                            Canvas {
                                id: eventCanvas
                                anchors.left: parent.left
                                anchors.leftMargin: 18
                                anchors.bottom: parent.bottom
                                anchors.bottomMargin: root.tightVertical ? 12 : 18
                                width: root.tightVertical ? 62 : 104
                                height: root.tightVertical ? 62 : 104
                                onPaint: {
                                    var ctx = getContext("2d")
                                    ctx.clearRect(0, 0, width, height)
                                    var total = Math.max(1, num(root.selectedProject.eventCount))
                                    var medium = num(root.selectedProject.mediumEventCount)
                                    var high = num(root.selectedProject.highEventCount)
                                    var low = Math.max(0, total - medium - high)
                                    var values = [low, medium, high]
                                    var colors = ["#38BDF8", "#F97316", "#EF4444"]
                                    var start = -Math.PI / 2
                                    ctx.lineWidth = root.tightVertical ? 8 : 12
                                    for (var i = 0; i < values.length; ++i) {
                                        var span = Math.PI * 2 * values[i] / total
                                        ctx.strokeStyle = colors[i]
                                        ctx.beginPath()
                                    ctx.arc(width / 2, height / 2, root.tightVertical ? 21 : 38, start, start + span)
                                        ctx.stroke()
                                        start += span
                                    }
                                    ctx.fillStyle = "#EAF4FF"
                                    ctx.font = "bold " + (root.tightVertical ? 15 : 22) + "px sans-serif"
                                    ctx.textAlign = "center"
                                    ctx.fillText(num(root.selectedProject.eventCount).toString(), width / 2, height / 2 + 7)
                                }
                            }
                            InfoColumn {
                                anchors.left: parent.left
                                anchors.leftMargin: root.tightVertical ? 90 : 142
                                anchors.right: parent.right
                                anchors.rightMargin: 18
                                anchors.bottom: parent.bottom
                                anchors.bottomMargin: root.tightVertical ? 12 : 26
                                rows: [
                                    "中风险事件    " + num(root.selectedProject.mediumEventCount),
                                    "高风险事件    " + num(root.selectedProject.highEventCount),
                                    "总事件数      " + num(root.selectedProject.eventCount)
                                ]
                            }
                        }

                            SideCard {
                                Layout.fillWidth: true
                                Layout.preferredHeight: root.tightVertical ? 96 : 142
                            title: "数据概况"
                            RowLayout {
                                anchors.left: parent.left
                                anchors.right: parent.right
                                anchors.bottom: parent.bottom
                                anchors.leftMargin: 16
                                anchors.rightMargin: 16
                                anchors.bottomMargin: root.tightVertical ? 12 : 18
                                spacing: 8
                                MiniDataBox { label: "观测数据"; value: num(root.selectedProject.obsCount).toString(); suffix: "文件" }
                                MiniDataBox { label: "NAV/CLK/SP3"; value: num(root.selectedProject.navCount) + "/" + num(root.selectedProject.clkCount) + "/" + num(root.selectedProject.sp3Count); suffix: "" }
                                MiniDataBox { label: "结果记录"; value: num(root.selectedProject.resultCount).toString(); suffix: "条" }
                            }
                        }

                            SideCard {
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                Layout.minimumHeight: root.tightVertical ? 108 : 168
                                title: "分析提示"
                            ColumnLayout {
                                anchors.left: parent.left
                                anchors.right: parent.right
                                anchors.top: parent.top
                                anchors.bottom: parent.bottom
                                anchors.leftMargin: 16
                                anchors.rightMargin: 16
                                anchors.topMargin: 48
                                anchors.bottomMargin: 14
                                spacing: root.tightVertical ? 5 : 8
                                Text {
                                    Layout.fillWidth: true
                                    text: root.selectedProject.eventCount > 0
                                          ? "当前任务已经形成事件结果，可打开任务进入地图工作区查看证据链、曲线和报告。"
                                          : "当前任务暂未形成事件结果，请先检查数据条件或进入任务工作区启动分析。"
                                    color: "#B7CAE0"
                                    font.pixelSize: root.tightVertical ? 12 : 13
                                    lineHeight: 1.18
                                    wrapMode: Text.WordWrap
                                    maximumLineCount: root.tightVertical ? 2 : 3
                                    elide: Text.ElideRight
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: "质量等级：" + (root.selectedProject.qualityGrade || "未评估") + "；可用指标：" + (root.selectedProject.metricsText || "暂无")
                                    color: "#8EA7C4"
                                    font.pixelSize: 12
                                    lineHeight: 1.15
                                    wrapMode: Text.WordWrap
                                    maximumLineCount: root.tightVertical ? 2 : 3
                                    elide: Text.ElideRight
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: "限制：" + (root.selectedProject.limitations || "暂无明显阻断项")
                                    color: "#FFB454"
                                    font.pixelSize: 12
                                    lineHeight: 1.15
                                    wrapMode: Text.WordWrap
                                    maximumLineCount: 2
                                    elide: Text.ElideRight
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: "风险等级、区域事件和可信度均来自确定性程序结果；本页仅做任务总览。"
                                    color: "#7F96B2"
                                    font.pixelSize: 12
                                    lineHeight: 1.15
                                    wrapMode: Text.WordWrap
                                    maximumLineCount: root.tightVertical ? 1 : 2
                                    elide: Text.ElideRight
                                }
                            }
                        }
                        }
                    }
                }
            }
        }
    }

    component Badge: Rectangle {
        property string text
        property string colorValue: "#334155"
        property string borderValue: "#475569"
        Layout.preferredHeight: 28
        Layout.preferredWidth: Math.min(126, Math.max(74, label.implicitWidth + 24))
        radius: 14
        color: Qt.rgba(0, 0, 0, 0.16)
        border.color: borderValue
        clip: true
        Text {
            id: label
            anchors.centerIn: parent
            width: parent.width - 16
            text: parent.text
            color: parent.colorValue
            font.pixelSize: 12
            font.bold: true
            horizontalAlignment: Text.AlignHCenter
            elide: Text.ElideRight
            maximumLineCount: 1
        }
    }

    component FilterChip: Rectangle {
        property string text
        property bool active: false
        Layout.preferredWidth: 78
        Layout.preferredHeight: 34
        radius: 10
        color: active ? "#123A63" : "transparent"
        border.color: active ? "#1EA7FF" : "transparent"
        clip: true
        Text {
            anchors.centerIn: parent
            width: parent.width - 10
            text: parent.text
            color: parent.active ? "#DDF2FF" : "#8DA4BF"
            font.pixelSize: 13
            font.bold: parent.active
            horizontalAlignment: Text.AlignHCenter
            elide: Text.ElideRight
        }
    }

    component PrimaryButton: Button {
        Layout.preferredWidth: 124
        Layout.preferredHeight: 42
        clip: true
        contentItem: Text {
            text: parent.text
            color: "#FFFFFF"
            font.pixelSize: 14
            font.bold: true
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
            maximumLineCount: 1
        }
        background: Rectangle {
            radius: 10
            color: "#168BFF"
            border.color: "#38BDF8"
        }
    }

    component SecondaryButton: Button {
        id: secondaryButton
        Layout.preferredWidth: 124
        Layout.preferredHeight: 38
        clip: true
        contentItem: Text {
            text: parent.text
            color: "#D8E8F7"
            font.pixelSize: 13
            font.bold: true
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
            maximumLineCount: 1
        }
        background: Rectangle {
            radius: 10
            color: "#0E2136"
            border.color: "#244869"
        }
    }

    component MetricItem: RowLayout {
        property string iconText: ""
        property string label
        property string value
        property string accent
        Layout.fillWidth: true
        spacing: 10
        Rectangle {
            Layout.preferredWidth: 34
            Layout.preferredHeight: 34
            radius: 10
            color: Qt.rgba(0.05, 0.35, 0.55, 0.32)
            border.color: accent
            Text {
                anchors.centerIn: parent
                text: iconText
                color: accent
                font.pixelSize: iconText === "%" ? 15 : 16
                font.bold: true
            }
        }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 2
            Text { Layout.fillWidth: true; text: value; color: "#EAF4FF"; font.pixelSize: String(value).length > 8 ? 14 : 18; font.bold: true; elide: Text.ElideRight; maximumLineCount: 1 }
            Text { Layout.fillWidth: true; text: label; color: "#8DA4BF"; font.pixelSize: 12; elide: Text.ElideRight; maximumLineCount: 1 }
        }
    }

    component SeparatorLine: Rectangle {
        Layout.preferredWidth: 1
        Layout.fillHeight: true
        color: "#193758"
    }

    component LegendDot: RowLayout {
        property string label
        property string colorValue
        spacing: 7
        Rectangle { Layout.preferredWidth: 8; Layout.preferredHeight: 8; radius: 4; color: colorValue }
        Text { Layout.maximumWidth: 110; text: label; color: "#9CB3CD"; font.pixelSize: 12; elide: Text.ElideRight }
    }

    component SideCard: Rectangle {
        property string title
        radius: 12
        color: "#0A182A"
        border.color: "#183A5C"
        clip: true
        Text {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.leftMargin: 16
            anchors.rightMargin: 16
            anchors.topMargin: 14
            text: parent.title
            color: "#EAF4FF"
            font.pixelSize: 16
            font.bold: true
            elide: Text.ElideRight
            maximumLineCount: 1
        }
    }

    component InfoColumn: Column {
        property var rows: []
        spacing: 10
        Repeater {
            model: parent.rows
            Text {
                width: parent.width
                text: modelData
                color: "#C8D8EA"
                font.pixelSize: 12
                elide: Text.ElideRight
                maximumLineCount: 1
            }
        }
    }

    component MiniDataBox: Rectangle {
        id: miniDataBox
        property string label
        property string value
        property string suffix
        Layout.fillWidth: true
        Layout.preferredHeight: 74
        radius: 10
        color: "#0E2136"
        border.color: "#1B4167"
        clip: true
        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 10
            spacing: 2
            Text { text: miniDataBox.label; color: "#8DA4BF"; font.pixelSize: 11; elide: Text.ElideRight; Layout.fillWidth: true; maximumLineCount: 1 }
            Text { text: miniDataBox.value; color: "#EAF4FF"; font.pixelSize: String(miniDataBox.value).length > 8 ? 13 : 18; font.bold: true; elide: Text.ElideRight; Layout.fillWidth: true; maximumLineCount: 1 }
            Text { text: miniDataBox.suffix; color: "#8DA4BF"; font.pixelSize: 11; elide: Text.ElideRight; Layout.fillWidth: true; maximumLineCount: 1 }
        }
    }

    component MiniSpark: Canvas {
        property string accent: "#38BDF8"
        property string statusText: ""
        property int eventCount: 0
        property string confidenceText: "0%"
        onPaint: {
            var ctx = getContext("2d")
            ctx.clearRect(0, 0, width, height)
            var status = String(statusText || "")
            var confidence = Number(String(confidenceText || "0").replace("%", "")) / 100
            if (isNaN(confidence)) confidence = 0.45
            var values
            if (status.indexOf("运行") >= 0) {
                values = [0.28, 0.42, 0.37, 0.56, 0.51, 0.64, 0.58, 0.72, 0.68, 0.82]
            } else if (status.indexOf("异常") >= 0 || status.indexOf("失败") >= 0) {
                values = [0.58, 0.35, 0.72, 0.28, 0.66, 0.31, 0.74, 0.22, 0.48, 0.30]
            } else if (eventCount <= 0) {
                values = [0.18, 0.22, 0.20, 0.26, 0.24, 0.30, 0.28, 0.34, 0.32, 0.38]
            } else {
                values = [0.24, 0.36, 0.33, 0.50, 0.46, 0.68, 0.58, 0.77, 0.70, Math.max(0.55, Math.min(0.92, confidence + 0.16))]
            }
            var pad = 2
            var points = []
            for (var i = 0; i < values.length; ++i) {
                var x = pad + i / (values.length - 1) * (width - pad * 2)
                var y = height - pad - values[i] * (height - pad * 2)
                points.push({x: x, y: y})
            }

            var fill = ctx.createLinearGradient(0, 0, 0, height)
            fill.addColorStop(0, "rgba(56,189,248,0.22)")
            fill.addColorStop(1, "rgba(56,189,248,0.00)")
            ctx.beginPath()
            ctx.moveTo(points[0].x, height - pad)
            for (i = 0; i < points.length; ++i) ctx.lineTo(points[i].x, points[i].y)
            ctx.lineTo(points[points.length - 1].x, height - pad)
            ctx.closePath()
            ctx.fillStyle = fill
            ctx.fill()

            ctx.strokeStyle = "rgba(255,255,255,0.10)"
            ctx.lineWidth = 1
            ctx.beginPath()
            ctx.moveTo(0, height * 0.72)
            ctx.lineTo(width, height * 0.72)
            ctx.stroke()

            ctx.strokeStyle = accent
            ctx.lineWidth = 1.6
            ctx.beginPath()
            for (i = 0; i < points.length; ++i) {
                if (i === 0) ctx.moveTo(points[i].x, points[i].y)
                else {
                    var prev = points[i - 1]
                    var midX = (prev.x + points[i].x) / 2
                    ctx.quadraticCurveTo(prev.x, prev.y, midX, (prev.y + points[i].y) / 2)
                    ctx.quadraticCurveTo(points[i].x, points[i].y, points[i].x, points[i].y)
                }
            }
            ctx.stroke()

            var last = points[points.length - 1]
            ctx.fillStyle = accent
            ctx.beginPath()
            ctx.arc(last.x, last.y, 2.4, 0, Math.PI * 2)
            ctx.fill()
        }
    }
}
