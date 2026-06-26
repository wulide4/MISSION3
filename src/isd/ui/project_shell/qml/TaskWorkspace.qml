import QtQuick 2.15
import QtQuick.Controls.Basic 2.15
import QtQuick.Layouts 1.15

Rectangle {
    id: root
    color: "#07111F"

    property var workspaceData: ({})
    property string statusText: ""
    property bool showStations: true
    property bool showLabels: true
    property bool showStationEvents: true
    property bool showRegionalBoundary: true
    property bool showRotiContour: false
    property bool showResultSpatial: false
    property string mapMode: "event"
    property real resultGridOpacity: 0.44
    property bool resultGridSmoothDisplay: true
    property var selectedEvent: ({})
    property var conditionData: ({})
    property var settingsData: ({})
    property var analysisData: ({})
    property var reportPreviewData: ({})
    property var reportExportData: ({})
    property var dataActionData: ({})
    property var downloadPlannerData: ({})
    property var preprocessPlannerData: ({})
    property var preprocessStateData: ({})
    property var selectedFileData: ({})
    property var taskDetailData: ({})
    property var taskLogStateData: ({})
    property var runActionData: ({})
    property var settingsActionData: ({})
    property var evidencePackageData: ({})
    property var evidenceExportData: ({})
    property var eventSummaryData: ({})
    property var resultDetailData: ({})
    property var resultSummaryData: ({})
    property var resultExportData: ({})
    property var resultIntermediateStateData: ({})
    property var resultGridData: ({})
    property var resultGridStateData: ({})
    property var resultIppData: ({})
    property var resultIppStateData: ({})
    property string selectedStationCode: ""
    property var copilotContextData: ({})
    property bool copilotBusy: false
    property bool analysisBusy: false
    property bool reportBusy: false
    property bool reportExportBusy: false
    property bool dataBusy: false
    property bool runBusy: false
    property bool settingsBusy: false
    property bool evidenceExportBusy: false
    property bool eventSummaryBusy: false
    property bool resultBusy: false
    property bool resultExportBusy: false
    property bool resultCenterOpen: false
    property bool resultInspectorOpen: false
    property bool compactViewport: width < 1500 || height < 820
    property bool mediumViewport: width < 1700
    property bool tightVertical: height < 900
    property int leftPanelWidth: Math.max(240, Math.min(300, compactViewport ? 240 : 270))
    property int rightPanelWidth: Math.max(340, Math.min(420, compactViewport ? 340 : 380))
    property int drawerWidth: Math.max(440, Math.min(540, compactViewport ? 440 : 500))
    property bool settingsNavEnabled: false
    property bool settingsNonGpsEnabled: false
    property bool settingsEarthdataEnabled: false
    property bool settingsAgentEnabled: false
    property bool settingsDixsgOpen: false
    property bool settingsThresholdOpen: false
    property string settingsDownloadMode: "PUBLIC_FAST"
    property string settingsRinexPolicy: "WARNING"
    property bool aiInspectorOpen: false
    property bool downloadUseObs: true
    property bool downloadUseSp3: true
    property bool downloadUseClk: true
    property bool downloadUseAtx: false
    property bool downloadUseNav: false
    property string preprocessSystem: "GPS"
    property bool opsOpen: false
    property bool deleteTaskConfirmOpen: false
    property string deleteTaskId: ""
    property string deleteTaskName: ""
    property string opsMode: "data"
    property string dataMode: "overview"
    property bool dataOverviewExpanded: false
    property bool dataDownloadAdvancedOpen: false
    property bool dataDownloadRegionOpen: false
    property bool runSubTaskOpen: false
    property bool runDetailOpen: false
    property bool runLogOpen: false
    property bool eventListOpen: false
    property bool eventEvidenceDetailOpen: false
    property string fileFilter: "ALL"
    property string opsPlan: "standard"
    property int analysisStep: 1
    property bool analysisUseRoti: true
    property bool analysisUseAatr: true
    property bool analysisUseIaatr: true
    property bool analysisUseS4c: true
    property bool analysisUseDixsg: true
    property bool analysisUseSigmaPhi: false
    property string selectedResultStation: ""
    property string selectedResultMetric: ""

    ListModel { id: stationModel }
    ListModel { id: eventModel }
    ListModel { id: chatModel }
    ListModel { id: fileModel }
    ListModel { id: downloadRegionModel }
    ListModel { id: downloadStationModel }
    ListModel { id: downloadCandidateModel }
    ListModel { id: preprocessStationModel }
    ListModel {
        id: preprocessSystemChoiceModel
        ListElement { text: "GPS" }
        ListElement { text: "GLO" }
        ListElement { text: "GAL" }
        ListElement { text: "BDS" }
    }
    ListModel { id: preprocessProductModel }
    ListModel { id: preprocessLogModel }
    ListModel { id: taskModel }
    ListModel { id: resultModel }
    ListModel { id: templateModel }
    ListModel { id: reportCardModel }
    ListModel { id: subTaskModel }
    ListModel { id: taskLogModel }
    ListModel { id: evidenceRowModel }
    ListModel { id: resultSeriesModel }
    ListModel { id: resultMetricModel }
    ListModel { id: resultStationChoiceModel }
    ListModel { id: resultMetricChoiceModel }
    ListModel { id: intermediateModel }
    ListModel { id: copilotActionModel }

    onDataModeChanged: {
        if (dataMode === "preprocess") {
            requestPreprocessPreview()
        }
    }

    Connections {
        target: workspace

        function onWorkspaceChanged(payload) {
            root.workspaceData = payload
            mapCanvas.requestPaint()
        }

        function onStationsChanged(items) {
            stationModel.clear()
            for (var i = 0; i < items.length; ++i) {
                stationModel.append(items[i])
            }
            mapCanvas.requestPaint()
        }

        function onEventsChanged(items) {
            eventModel.clear()
            for (var i = 0; i < items.length; ++i) {
                eventModel.append(items[i])
            }
            mapCanvas.requestPaint()
        }

        function onFilesChanged(items) {
            fileModel.clear()
            for (var i = 0; i < items.length; ++i) {
                fileModel.append(items[i])
            }
            root.selectedFileData = items.length > 0 ? items[0] : ({})
        }

        function onDownloadRegionsChanged(items) {
            downloadRegionModel.clear()
            for (var i = 0; i < items.length; ++i) {
                downloadRegionModel.append(items[i])
            }
        }

        function onDownloadPlannerChanged(payload) {
            root.downloadPlannerData = payload
            root.downloadUseObs = (payload.productList || []).indexOf("OBS") >= 0
            root.downloadUseSp3 = (payload.productList || []).indexOf("SP3") >= 0
            root.downloadUseClk = (payload.productList || []).indexOf("CLK") >= 0
            root.downloadUseAtx = (payload.productList || []).indexOf("ATX") >= 0
            root.downloadUseNav = (payload.productList || []).indexOf("NAV") >= 0
        }

        function onDownloadStationsChanged(items) {
            downloadStationModel.clear()
            for (var i = 0; i < items.length; ++i) {
                downloadStationModel.append(items[i])
            }
        }

        function onDownloadCandidatesChanged(items) {
            downloadCandidateModel.clear()
            for (var i = 0; i < items.length; ++i) {
                downloadCandidateModel.append(items[i])
            }
        }

        function onPreprocessPlannerChanged(payload) {
            root.preprocessPlannerData = payload
            root.preprocessSystem = payload.system || "GPS"
        }

        function onPreprocessStationsChanged(items) {
            preprocessStationModel.clear()
            for (var i = 0; i < items.length; ++i) {
                preprocessStationModel.append(items[i])
            }
        }

        function onPreprocessStateChanged(payload) {
            root.preprocessStateData = payload
        }

        function onPreprocessProductsChanged(items) {
            preprocessProductModel.clear()
            for (var i = 0; i < items.length; ++i) {
                preprocessProductModel.append(items[i])
            }
        }

        function onPreprocessLogsChanged(items) {
            preprocessLogModel.clear()
            for (var i = 0; i < items.length; ++i) {
                preprocessLogModel.append(items[i])
            }
        }

        function onTasksChanged(items) {
            taskModel.clear()
            for (var i = 0; i < items.length; ++i) {
                taskModel.append(items[i])
            }
        }

        function onResultsChanged(items) {
            resultModel.clear()
            for (var i = 0; i < items.length; ++i) {
                resultModel.append(items[i])
            }
            root.rebuildResultChoices()
            mapCanvas.requestPaint()
        }

        function onTemplatesChanged(items) {
            templateModel.clear()
            for (var i = 0; i < items.length; ++i) {
                templateModel.append(items[i])
            }
        }

        function onConditionChanged(payload) {
            root.conditionData = payload
        }

        function onSettingsChanged(payload) {
            root.settingsData = payload
            root.settingsNavEnabled = !!payload.navEnabled
            root.settingsNonGpsEnabled = !!payload.nonGpsEnabled
            root.settingsEarthdataEnabled = !!payload.earthdataEnabled
            root.settingsAgentEnabled = !!payload.agentEnabled
            root.settingsDownloadMode = payload.downloadMode || "PUBLIC_FAST"
            root.settingsRinexPolicy = payload.rinexPolicy || "WARNING"
            settingsOutputInput.text = payload.outputPath || "workspace/outputs"
            settingsCutoffInput.text = payload.cutoff || "30"
            settingsRotiWindowInput.text = payload.rotiWindow || "5"
            settingsSigmaWindowInput.text = payload.sigmaWindow || "5"
            settingsBwOrderInput.text = payload.butterworthOrder || "6"
            settingsBwLowInput.text = payload.butterworthLow || "0.001"
            settingsBwHighInput.text = payload.butterworthHigh || "0.015"
            settingsMinArcInput.text = payload.minArcEpochs || "10"
            settingsDixsgLevelsInput.text = payload.dixsgLevels || "8"
            settingsDixsgFirstInput.text = payload.dixsgFirst || "50"
            settingsDixsgStepInput.text = payload.dixsgStep || "50"
            settingsDixsgMaxDistanceInput.text = payload.dixsgMaxDistance || "1000"
            settingsDixsgGridInput.text = payload.dixsgGridSize || "1.0"
            settingsDixsgLatInput.text = payload.dixsgLatRange || "-90,90"
            settingsDixsgLonInput.text = payload.dixsgLonRange || "-180,180"
            settingsCsWindowInput.text = payload.cycleSlipWindow || "30"
            settingsCsGfInput.text = payload.cycleSlipGf || "4.0"
            settingsCsHmwInput.text = payload.cycleSlipHmw || "5.0"
            settingsCsMinObsInput.text = payload.cycleSlipMinObs || "5"
            settingsThresholdInput.text = payload.thresholdPresetsText || "{}"
            settingsEarthdataUsernameInput.text = payload.earthdataUsername || ""
            settingsEarthdataPasswordInput.text = ""
            settingsProviderInput.text = payload.provider || "DeepSeek"
            settingsBaseUrlInput.text = payload.baseUrl || "https://api.deepseek.com"
            settingsModelInput.text = payload.model || "deepseek-v4-flash"
            settingsTimeoutInput.text = payload.timeout || "10"
            settingsApiKeyInput.text = ""
        }

        function onAnalysisChanged(payload) {
            root.analysisData = payload
        }

        function onAnalysisBusyChanged(value) {
            root.analysisBusy = value
        }

        function onReportPreviewChanged(payload) {
            root.reportPreviewData = payload
            reportCardModel.clear()
            var cards = payload.cards || []
            for (var i = 0; i < cards.length; ++i) {
                reportCardModel.append(cards[i])
            }
        }

        function onReportBusyChanged(value) {
            root.reportBusy = value
        }

        function onReportExportChanged(payload) {
            root.reportExportData = payload
        }

        function onReportExportBusyChanged(value) {
            root.reportExportBusy = value
        }

        function onDataActionChanged(payload) {
            root.dataActionData = payload
        }

        function onDataBusyChanged(value) {
            root.dataBusy = value
        }

        function onTaskDetailChanged(payload) {
            root.taskDetailData = payload
        }

        function onSubTasksChanged(items) {
            subTaskModel.clear()
            for (var i = 0; i < items.length; ++i) {
                subTaskModel.append(items[i])
            }
        }

        function onTaskLogsChanged(items) {
            taskLogModel.clear()
            for (var i = 0; i < items.length; ++i) {
                taskLogModel.append(items[i])
            }
        }

        function onTaskLogStateChanged(payload) {
            root.taskLogStateData = payload
        }

        function onRunActionChanged(payload) {
            root.runActionData = payload
        }

        function onRunBusyChanged(value) {
            root.runBusy = value
        }

        function onSettingsActionChanged(payload) {
            root.settingsActionData = payload
        }

        function onSettingsBusyChanged(value) {
            root.settingsBusy = value
        }

        function onEvidencePackageChanged(payload) {
            root.evidencePackageData = payload
        }

        function onEvidenceExportChanged(payload) {
            root.evidenceExportData = payload
        }

        function onEvidenceExportBusyChanged(value) {
            root.evidenceExportBusy = value
        }

        function onEventSummaryChanged(payload) {
            root.eventSummaryData = payload
        }

        function onEventSummaryBusyChanged(value) {
            root.eventSummaryBusy = value
        }

        function onEvidenceRowsChanged(items) {
            evidenceRowModel.clear()
            for (var i = 0; i < items.length; ++i) {
                evidenceRowModel.append(items[i])
            }
        }

        function onResultDetailChanged(payload) {
            root.resultDetailData = payload
            root.syncResultChoicesFromDetail()
            if (payload && payload.id) {
                root.showResultSpatial = true
                if (String(payload.metric || "").toUpperCase() !== "ROTI") {
                    root.showRotiContour = false
                }
            }
            if (payload && payload.id && (root.resultCenterOpen || root.resultInspectorOpen)) {
                root.showResultInspector()
            }
            resultInspectorSparkline.requestPaint()
            mapCanvas.requestPaint()
        }

        function onResultSummaryChanged(payload) {
            root.resultSummaryData = payload
        }

        function onResultMetricsChanged(items) {
            resultMetricModel.clear()
            for (var i = 0; i < items.length; ++i) {
                resultMetricModel.append(items[i])
            }
        }

        function onResultExportChanged(payload) {
            root.resultExportData = payload
        }

        function onResultExportBusyChanged(value) {
            root.resultExportBusy = value
        }

        function onResultIntermediateChanged(items) {
            intermediateModel.clear()
            for (var i = 0; i < items.length; ++i) {
                intermediateModel.append(items[i])
            }
        }

        function onResultIntermediateStateChanged(payload) {
            root.resultIntermediateStateData = payload
        }

        function onResultGridChanged(payload) {
            root.resultGridData = payload || ({})
            mapCanvas.requestPaint()
        }

        function onResultGridStateChanged(payload) {
            root.resultGridStateData = payload || ({})
        }

        function onResultIppChanged(payload) {
            root.resultIppData = payload || ({})
            mapCanvas.requestPaint()
        }

        function onResultIppStateChanged(payload) {
            root.resultIppStateData = payload || ({})
        }

        function onResultSeriesChanged(items) {
            resultSeriesModel.clear()
            for (var i = 0; i < items.length; ++i) {
                resultSeriesModel.append(items[i])
            }
            resultInspectorSparkline.requestPaint()
        }

        function onResultBusyChanged(value) {
            root.resultBusy = value
        }

        function onSelectedEventChanged(event) {
            root.selectedEvent = event
            root.selectedStationCode = firstToken(event.stationText || "")
            mapCanvas.requestPaint()
        }

        function onCopilotReset() {
            chatModel.clear()
        }

        function onCopilotMessageAdded(role, text) {
            if (role !== "status") {
                for (var i = chatModel.count - 1; i >= 0; --i) {
                    if (chatModel.get(i).roleName === "status") {
                        chatModel.remove(i)
                    }
                }
            }
            chatModel.append({ roleName: role, body: text })
        }

        function onCopilotBusyChanged(value) {
            root.copilotBusy = value
        }

        function onCopilotContextChanged(payload) {
            root.copilotContextData = payload
        }

        function onCopilotActionsChanged(items) {
            copilotActionModel.clear()
            for (var i = 0; i < items.length; ++i) {
                copilotActionModel.append(items[i])
            }
        }

        function onPanelRequested(panel) {
            if (panel && panel.length > 0) {
                var parts = panel.split(":")
                root.opsMode = parts[0]
                if (root.opsMode === "start_analysis") {
                    root.opsMode = "analysis"
                }
                if (parts[0] === "data" && parts.length > 1) {
                    root.dataMode = parts[1]
                    if (root.dataMode === "preprocess") {
                        root.requestPreprocessPreview()
                    }
                }
                root.opsOpen = true
            }
        }

        function onStatusChanged(text) {
            root.statusText = text
        }
    }

    function requestPreprocessPreview() {
        if (root.dataBusy) {
            return
        }
        workspace.runPreprocessPlan()
    }

    function openPreprocessData() {
        root.dataMode = "preprocess"
        root.requestPreprocessPreview()
    }

    function selectPreprocessAndPreview(station, system) {
        var nextSystem = system || root.preprocessSystem || "GPS"
        root.preprocessSystem = nextSystem
        workspace.selectPreprocessTarget(station || root.preprocessPlannerData.station || "", nextSystem)
        root.requestPreprocessPreview()
    }

    function num(value) {
        if (value === undefined || value === null || value === "") {
            return 0
        }
        return Number(value)
    }

    function taskStatusUpper() {
        return (root.taskDetailData.rawStatus || "").toString().toUpperCase()
    }

    function progressRatio(value) {
        var text = (value || "0").toString().replace("%", "")
        var ratio = Number(text) / 100.0
        if (isNaN(ratio)) {
            return 0
        }
        return Math.max(0, Math.min(1, ratio))
    }

    function canPauseTask() {
        return taskStatusUpper() === "RUNNING"
    }

    function canResumeTask() {
        return taskStatusUpper() === "PAUSED"
    }

    function canStopTask() {
        var status = taskStatusUpper()
        return status === "RUNNING" || status === "PAUSED" || status === "STOPPING"
    }

    function canRetryTask() {
        var status = taskStatusUpper()
        return status === "FAILED" || status === "CANCELLED" || status === "PARTIAL_COMPLETED"
    }

    function taskFinished() {
        var status = taskStatusUpper()
        return status === "COMPLETED" || status === "SUCCESS" || status === "PARTIAL_COMPLETED"
    }

    function runProgressAccent() {
        if (root.canRetryTask()) {
            return "#FFB454"
        }
        if (root.canPauseTask()) {
            return "#38BDF8"
        }
        if (root.taskFinished()) {
            return "#2DD4BF"
        }
        return "#14B8A6"
    }

    function subTaskProblemCount() {
        var count = 0
        for (var i = 0; i < subTaskModel.count; ++i) {
            var row = subTaskModel.get(i)
            var status = (row.status || "").toString()
            var error = (row.error || "").toString()
            if (error.length > 0 || status.indexOf("失败") >= 0 || status.toUpperCase().indexOf("FAIL") >= 0) {
                count += 1
            }
        }
        return count
    }

    function runPrimaryHint() {
        if (!root.taskDetailData.id) {
            return "选择一条运行记录后查看进度。"
        }
        if (root.canRetryTask()) {
            return root.taskDetailData.error && root.taskDetailData.error !== "-" ? root.taskDetailData.error : "任务未完整完成，可查看子任务或日志后重试。"
        }
        if (root.canPauseTask()) {
            return "任务正在运行，请关注总进度和问题数量。"
        }
        if (root.taskFinished()) {
            return "任务已完成，结果与事件已写入当前任务。"
        }
        return root.taskDetailData.summary || "暂无摘要。"
    }

    function fileMatches(row) {
        if (!row) {
            return false
        }
        if (root.fileFilter === "ALL") {
            return true
        }
        if (root.fileFilter === "OTHER") {
            return ["OBS", "NAV", "SP3", "CLK", "ATX"].indexOf((row.kind || "").toString().toUpperCase()) < 0
        }
        return (row.kind || "").toString().toUpperCase() === root.fileFilter
    }

    function fileKindCount(kind) {
        var count = 0
        for (var i = 0; i < fileModel.count; ++i) {
            if (fileMatchesForKind(fileModel.get(i), kind)) {
                count += 1
            }
        }
        return count
    }

    function fileMatchesForKind(row, kind) {
        if (kind === "ALL") {
            return true
        }
        if (kind === "OTHER") {
            return ["OBS", "NAV", "SP3", "CLK", "ATX"].indexOf((row.kind || "").toString().toUpperCase()) < 0
        }
        return (row.kind || "").toString().toUpperCase() === kind
    }

    function requestDeleteTask() {
        if (!root.taskDetailData.id) {
            return
        }
        root.deleteTaskId = root.taskDetailData.id
        root.deleteTaskName = root.taskDetailData.name || root.taskDetailData.id
        root.deleteTaskConfirmOpen = true
    }

    function selectedAnalysisMetrics() {
        var metrics = []
        if (root.analysisUseRoti) metrics.push("ROTI")
        if (root.analysisUseAatr) metrics.push("AATR")
        if (root.analysisUseIaatr) metrics.push("IAATR")
        if (root.analysisUseS4c) metrics.push("S4C")
        if (root.analysisUseDixsg) metrics.push("DIXSG")
        if (root.analysisUseSigmaPhi) metrics.push("SIGMA_PHI_F")
        return metrics
    }

    function analysisPlanKey() {
        return root.opsPlan === "custom" ? ("custom:" + selectedAnalysisMetrics().join(",")) : root.opsPlan
    }

    function applyAnalysisPreset(plan) {
        root.opsPlan = plan
        if (plan === "quick") {
            root.analysisUseRoti = true
            root.analysisUseAatr = true
            root.analysisUseIaatr = true
            root.analysisUseS4c = false
            root.analysisUseDixsg = false
            root.analysisUseSigmaPhi = false
        } else if (plan === "all") {
            root.analysisUseRoti = true
            root.analysisUseAatr = true
            root.analysisUseIaatr = true
            root.analysisUseS4c = true
            root.analysisUseDixsg = true
            root.analysisUseSigmaPhi = true
        } else if (plan === "standard") {
            root.analysisUseRoti = true
            root.analysisUseAatr = true
            root.analysisUseIaatr = true
            root.analysisUseS4c = true
            root.analysisUseDixsg = true
            root.analysisUseSigmaPhi = false
        }
    }

    function showAiInspector() {
        root.aiInspectorOpen = true
        root.resultInspectorOpen = false
    }

    function hideAiInspector() {
        root.aiInspectorOpen = false
    }

    function showResultCenter() {
        root.resultCenterOpen = false
        root.opsOpen = false
        root.showResultInspector()
    }

    function hideResultCenter() {
        root.resultCenterOpen = false
    }

    function showResultInspector() {
        root.resultInspectorOpen = true
        root.aiInspectorOpen = false
        root.mapMode = "grid"
        root.showStationEvents = false
        root.showRegionalBoundary = false
        root.showResultSpatial = true
        mapCanvas.requestPaint()
    }

    function hideResultInspector() {
        root.resultInspectorOpen = false
    }

    function resultSpatialActive() {
        return root.showResultSpatial
                && root.mapMode === "grid"
                && !!root.resultDetailData.id
                && !!root.resultDetailData.metric
                && root.resultDetailData.metric !== "-"
    }

    function stationEventCount() {
        var count = 0
        for (var i = 0; i < stationModel.count; ++i) {
            if (stationModel.get(i).hasEvent) {
                count += 1
            }
        }
        return count
    }

    function regionalEventCount() {
        var count = 0
        for (var i = 0; i < eventModel.count; ++i) {
            if (String(eventModel.get(i).eventType || "") === "regional_event") {
                count += 1
            }
        }
        return count
    }

    function rotiResultAvailable() {
        return root.resultIdForMetric("ROTI") !== ""
    }

    function currentResultSpatialAvailable() {
        return !!root.resultDetailData.id && !!root.resultDetailData.metric && root.resultDetailData.metric !== "-"
    }

    function setMapMode(mode) {
        root.mapMode = mode === "grid" ? "grid" : "event"
        if (root.mapMode === "event") {
            root.resultInspectorOpen = false
            root.aiInspectorOpen = false
            root.showResultSpatial = false
            root.showRotiContour = false
            root.showStations = true
            root.showStationEvents = true
            root.showRegionalBoundary = true
        } else {
            root.resultInspectorOpen = true
            root.aiInspectorOpen = false
            root.showStations = true
            root.showStationEvents = false
            root.showRegionalBoundary = false
            if (!root.showRotiContour && !root.showResultSpatial) {
                root.showResultSpatial = root.currentResultSpatialAvailable()
            }
        }
        if (!root.showStations) {
            root.showLabels = false
            root.showStationEvents = false
            root.showRegionalBoundary = false
        }
        mapCanvas.requestPaint()
    }

    function setShowStations(checked) {
        root.showStations = checked
        if (!checked) {
            root.showLabels = false
            root.showStationEvents = false
            root.showRegionalBoundary = false
        }
        mapCanvas.requestPaint()
    }

    function setShowLabels(checked) {
        if (checked) {
            root.showStations = true
        }
        root.showLabels = checked && root.showStations
        mapCanvas.requestPaint()
    }

    function setShowStationEvents(checked) {
        if (checked) {
            root.showStations = true
            if (root.stationEventCount() === 0) {
                root.statusText = "当前时间窗口未发现站点事件"
            }
        }
        root.showStationEvents = checked && root.showStations
        mapCanvas.requestPaint()
    }

    function setShowRegionalBoundary(checked) {
        if (checked) {
            root.showStations = true
            root.showStationEvents = true
            if (root.regionalEventCount() === 0) {
                root.statusText = "当前时间窗口未满足区域融合条件"
            }
        }
        root.showRegionalBoundary = checked && root.showStations
        mapCanvas.requestPaint()
    }

    function resultGridActive() {
        return root.resultSpatialActive() && root.resultGridData && root.resultGridData.valid && root.resultGridData.grid
    }

    function currentBasemapSource() {
        if (root.resultGridActive() && root.resultGridData.basemapSource) {
            return root.resultGridData.basemapSource
        }
        if (root.workspaceData && root.workspaceData.basemapSource) {
            return root.workspaceData.basemapSource
        }
        return ""
    }

    function resultIppActive() {
        return root.resultSpatialActive()
                && !root.resultGridActive()
                && root.resultIppData
                && root.resultIppData.valid
                && root.resultIppData.points
                && root.resultIppData.points.length > 0
    }

    function resultStationIntensityAllowed() {
        return root.resultSpatialActive() && String(root.resultDetailData.metric || "").toUpperCase() !== "DIXSG"
    }

    function resultValueForStation(stationCode) {
        if (!root.resultSpatialActive()) {
            return null
        }
        var targetMetric = String(root.resultDetailData.metric || "").toUpperCase()
        var targetStation = String(stationCode || "").toUpperCase()
        var best = null
        for (var i = 0; i < resultModel.count; ++i) {
            var row = resultModel.get(i)
            if (String(row.metric || "").toUpperCase() !== targetMetric) {
                continue
            }
            if (String(row.station || "").toUpperCase() !== targetStation) {
                continue
            }
            var value = row.p95Value
            if (value === undefined || value === null || isNaN(value)) {
                value = row.maxValue
            }
            if (value === undefined || value === null || isNaN(value)) {
                value = row.meanValue
            }
            if (value !== undefined && value !== null && !isNaN(value)) {
                best = best === null ? value : Math.max(best, value)
            }
        }
        return best
    }

    function resultSpatialRange() {
        if (!root.resultSpatialActive()) {
            return {valid: false, min: 0, max: 0, count: 0}
        }
        var minValue = 0
        var maxValue = 0
        var count = 0
        for (var i = 0; i < stationModel.count; ++i) {
            var station = stationModel.get(i)
            var value = root.resultValueForStation(station.code)
            if (value === null) {
                continue
            }
            if (count === 0) {
                minValue = value
                maxValue = value
            } else {
                minValue = Math.min(minValue, value)
                maxValue = Math.max(maxValue, value)
            }
            count += 1
        }
        return {valid: count > 0, min: minValue, max: maxValue, count: count}
    }

    function resultSpatialRatio(value, range) {
        if (!range || !range.valid || value === null) {
            return 0
        }
        var span = Math.max(range.max - range.min, 0.000001)
        return Math.max(0, Math.min(1, (value - range.min) / span))
    }

    function resultSpatialColor(ratio) {
        if (ratio >= 0.76) return "#EF4444"
        if (ratio >= 0.46) return "#F97316"
        if (ratio >= 0.22) return "#FBBF24"
        return "#22D3EE"
    }

    function resultGridColorStop(ratio) {
        if (ratio <= 0.45) {
            var lowMix = Math.max(0, Math.min(1, ratio / 0.45))
            return root.mixRgb(34, 211, 238, 251, 191, 36, lowMix)
        }
        if (ratio <= 0.72) {
            var midMix = Math.max(0, Math.min(1, (ratio - 0.45) / 0.27))
            return root.mixRgb(251, 191, 36, 249, 115, 22, midMix)
        }
        var highMix = Math.max(0, Math.min(1, (ratio - 0.72) / 0.28))
        return root.mixRgb(249, 115, 22, 239, 68, 68, highMix)
    }

    function mixRgb(r1, g1, b1, r2, g2, b2, ratio) {
        return {
            r: Math.round(r1 + (r2 - r1) * ratio),
            g: Math.round(g1 + (g2 - g1) * ratio),
            b: Math.round(b1 + (b2 - b1) * ratio)
        }
    }

    function resultGridColor(ratio, alpha) {
        var color = root.resultGridColorStop(Math.max(0, Math.min(1, ratio)))
        return "rgba(" + color.r + "," + color.g + "," + color.b + "," + alpha + ")"
    }

    function resultGridDisplayValue(gridRows, rowIndex, colIndex) {
        var row = gridRows[rowIndex]
        if (!row) {
            return null
        }
        var center = row[colIndex]
        if (center === null || center === undefined || isNaN(center)) {
            return null
        }
        if (!root.resultGridSmoothDisplay) {
            return center
        }
        var weightedSum = 0
        var weightTotal = 0
        for (var dy = -1; dy <= 1; ++dy) {
            var sampleRow = gridRows[rowIndex + dy]
            if (!sampleRow) {
                continue
            }
            for (var dx = -1; dx <= 1; ++dx) {
                var sample = sampleRow[colIndex + dx]
                if (sample === null || sample === undefined || isNaN(sample)) {
                    continue
                }
                var weight = (dx === 0 && dy === 0) ? 4 : ((dx === 0 || dy === 0) ? 2 : 1)
                weightedSum += sample * weight
                weightTotal += weight
            }
        }
        return weightTotal > 0 ? weightedSum / weightTotal : center
    }

    function formatGridValue(value) {
        var numberValue = Number(value)
        if (!isFinite(numberValue)) {
            return "-"
        }
        var absValue = Math.abs(numberValue)
        if (absValue >= 100) {
            return numberValue.toFixed(0)
        }
        if (absValue >= 10) {
            return numberValue.toFixed(1)
        }
        if (absValue >= 1) {
            return numberValue.toFixed(2)
        }
        return numberValue.toFixed(3)
    }

    function resultGridMidValue() {
        var minValue = Number(root.resultGridData.min || 0)
        var maxValue = Number(root.resultGridData.max || 0)
        return (minValue + maxValue) / 2
    }

    function rebuildResultChoices() {
        var stations = {}
        var metrics = {}
        resultStationChoiceModel.clear()
        resultMetricChoiceModel.clear()
        for (var i = 0; i < resultModel.count; ++i) {
            var row = resultModel.get(i)
            var station = row.station || "区域"
            var metric = row.metric || "-"
            if (!stations[station]) {
                stations[station] = true
                resultStationChoiceModel.append({text: station})
            }
            if (!metrics[metric]) {
                metrics[metric] = true
                resultMetricChoiceModel.append({text: metric})
            }
        }
        if (!root.selectedResultStation && resultStationChoiceModel.count > 0) {
            root.selectedResultStation = resultStationChoiceModel.get(0).text
        }
        if (!root.selectedResultMetric && resultMetricChoiceModel.count > 0) {
            root.selectedResultMetric = resultMetricChoiceModel.get(0).text
        }
    }

    function syncResultChoicesFromDetail() {
        if (root.resultDetailData.station && root.resultDetailData.station !== "-") {
            root.selectedResultStation = root.resultDetailData.station
        }
        if (root.resultDetailData.metric && root.resultDetailData.metric !== "-") {
            root.selectedResultMetric = root.resultDetailData.metric
        }
    }

    function chooseResultByFilters() {
        var fallbackId = ""
        for (var i = 0; i < resultModel.count; ++i) {
            var row = resultModel.get(i)
            if (!fallbackId && row.metric === root.selectedResultMetric) {
                fallbackId = row.id
            }
            if (row.station === root.selectedResultStation && row.metric === root.selectedResultMetric) {
                workspace.selectResult(row.id)
                return
            }
        }
        if (fallbackId) {
            workspace.selectResult(fallbackId)
        }
    }

    function resultMatchForStation(stationCode, preferredMetric) {
        var targetStation = String(stationCode || "").toUpperCase()
        var metricHint = String(preferredMetric || root.selectedResultMetric || root.resultDetailData.metric || "").toUpperCase()
        var fallback = {id: "", station: stationCode || "", metric: ""}
        for (var i = 0; i < resultModel.count; ++i) {
            var row = resultModel.get(i)
            if (String(row.station || "").toUpperCase() !== targetStation) {
                continue
            }
            if (!fallback.id) {
                fallback = {id: row.id || "", station: row.station || stationCode || "", metric: row.metric || ""}
            }
            if (metricHint && String(row.metric || "").toUpperCase() === metricHint) {
                return {id: row.id || "", station: row.station || stationCode || "", metric: row.metric || ""}
            }
        }
        return fallback
    }

    function showResultOnMap(resultId, stationCode, metricName, openInspector) {
        if (!resultId) {
            return false
        }
        if (stationCode && String(stationCode).toUpperCase() !== "区域") {
            root.selectedStationCode = String(stationCode).toUpperCase()
            root.selectedResultStation = stationCode
        }
        if (metricName) {
            root.selectedResultMetric = metricName
        }
        workspace.selectResult(resultId)
        root.mapMode = "grid"
        root.showResultSpatial = true
        root.showRotiContour = false
        root.showStationEvents = false
        root.showRegionalBoundary = false
        root.aiInspectorOpen = false
        root.resultInspectorOpen = openInspector === true
        mapCanvas.requestPaint()
        return true
    }

    function selectStationResult(stationCode, preferredMetric, openInspector) {
        var match = root.resultMatchForStation(stationCode, preferredMetric)
        if (!match.id) {
            root.statusText = "已选中站点 " + (stationCode || "-") + "，暂无对应成果。"
            mapCanvas.requestPaint()
            return false
        }
        root.statusText = "已选中站点 " + (stationCode || "-")
        return root.showResultOnMap(match.id, match.station || stationCode, match.metric || preferredMetric, openInspector)
    }

    function selectEventOnMap(eventId, eventType) {
        root.mapMode = "event"
        root.resultInspectorOpen = false
        root.aiInspectorOpen = false
        root.showStations = true
        root.showStationEvents = true
        root.showRegionalBoundary = true
        workspace.selectEvent(eventId, eventType)
        mapCanvas.requestPaint()
    }

    function resultIdForMetric(metricName) {
        var target = String(metricName || "").toUpperCase()
        var fallbackId = ""
        for (var i = 0; i < resultModel.count; ++i) {
            var row = resultModel.get(i)
            if (String(row.metric || "").toUpperCase() !== target) {
                continue
            }
            if (!fallbackId) {
                fallbackId = row.id
            }
            if (root.selectedEvent && root.selectedEvent.stationText
                    && String(row.station || "").toUpperCase() === firstToken(root.selectedEvent.stationText).toUpperCase()) {
                return row.id
            }
        }
        return fallbackId
    }

    function activateRotiLayer() {
        root.mapMode = "grid"
        root.resultInspectorOpen = true
        root.aiInspectorOpen = false
        root.showRotiContour = true
        root.showResultSpatial = true
        root.showStationEvents = false
        root.showRegionalBoundary = false
        var rotiId = resultIdForMetric("ROTI")
        if (rotiId) {
            workspace.selectResult(rotiId)
        } else {
            root.statusText = "当前任务没有可显示的 ROTI 结果。"
        }
        mapCanvas.requestPaint()
    }

    function activateResultSpatialLayer() {
        root.mapMode = "grid"
        root.resultInspectorOpen = true
        root.aiInspectorOpen = false
        root.showResultSpatial = true
        root.showRotiContour = false
        root.showStationEvents = false
        root.showRegionalBoundary = false
        mapCanvas.requestPaint()
    }

    function mapBoundsForCurrentView() {
        if (stationModel.count <= 0) {
            return null
        }
        var first = stationModel.get(0)
        var minLon = Number(first.lon)
        var maxLon = Number(first.lon)
        var minLat = Number(first.lat)
        var maxLat = Number(first.lat)
        for (var i = 1; i < stationModel.count; ++i) {
            var station = stationModel.get(i)
            minLon = Math.min(minLon, Number(station.lon))
            maxLon = Math.max(maxLon, Number(station.lon))
            minLat = Math.min(minLat, Number(station.lat))
            maxLat = Math.max(maxLat, Number(station.lat))
        }
        if (root.resultGridActive()) {
            minLon = Math.min(minLon, Number(root.resultGridData.lonMin))
            maxLon = Math.max(maxLon, Number(root.resultGridData.lonMax))
            minLat = Math.min(minLat, Number(root.resultGridData.latMin))
            maxLat = Math.max(maxLat, Number(root.resultGridData.latMax))
        }
        if (root.resultIppActive()) {
            var ippPoints = root.resultIppData.points || []
            for (var ip = 0; ip < ippPoints.length; ++ip) {
                var ipp = ippPoints[ip]
                minLon = Math.min(minLon, Number(ipp.lon))
                maxLon = Math.max(maxLon, Number(ipp.lon))
                minLat = Math.min(minLat, Number(ipp.lat))
                maxLat = Math.max(maxLat, Number(ipp.lat))
            }
        }
        var lonPad = Math.max((maxLon - minLon) * 0.18, 0.5)
        var latPad = Math.max((maxLat - minLat) * 0.18, 0.5)
        return {
            minLon: minLon - lonPad,
            maxLon: maxLon + lonPad,
            minLat: minLat - latPad,
            maxLat: maxLat + latPad
        }
    }

    function mapPointForStation(station, bounds, canvasWidth, canvasHeight) {
        var lon = Number(station.lon)
        var lat = Number(station.lat)
        if (!isFinite(lon) || !isFinite(lat) || !bounds) {
            return null
        }
        return {
            x: 36 + (lon - bounds.minLon) / Math.max(bounds.maxLon - bounds.minLon, 0.001) * (canvasWidth - 72),
            y: canvasHeight - 36 - (lat - bounds.minLat) / Math.max(bounds.maxLat - bounds.minLat, 0.001) * (canvasHeight - 72)
        }
    }

    function mapStationAt(mouseX, mouseY) {
        if (!root.showStations) {
            return null
        }
        var bounds = root.mapBoundsForCurrentView()
        if (!bounds) {
            return null
        }
        var best = null
        var bestDistance = 999999
        for (var i = 0; i < stationModel.count; ++i) {
            var station = stationModel.get(i)
            var point = root.mapPointForStation(station, bounds, mapCanvas.width, mapCanvas.height)
            if (!point) {
                continue
            }
            var dx = mouseX - point.x
            var dy = mouseY - point.y
            var distance = Math.sqrt(dx * dx + dy * dy)
            var hitRadius = station.hasEvent ? 18 : 13
            if (distance <= hitRadius && distance < bestDistance) {
                best = station
                bestDistance = distance
            }
        }
        return best
    }

    function selectMapStation(mouseX, mouseY) {
        var station = root.mapStationAt(mouseX, mouseY)
        if (!station) {
            return
        }
        var stationCode = String(station.code || "").toUpperCase()
        if (root.selectedStationCode === stationCode) {
            if (!root.resultInspectorOpen && root.selectStationResult(station.code || stationCode, "", true)) {
                return
            }
            root.selectedStationCode = ""
            root.statusText = "已取消选择站点 " + (station.code || "-")
            mapCanvas.requestPaint()
            return
        }
        root.selectedStationCode = stationCode
        if (root.mapMode === "event" && station.eventId) {
            workspace.selectEvent(station.eventId, station.eventType || "station_event")
            if (!root.selectStationResult(station.code || stationCode, "", true)) {
                root.statusText = "已选中站点事件 " + (station.code || "-")
            }
        } else if (!root.selectStationResult(station.code || stationCode, "", true)) {
            root.selectedResultStation = station.code || root.selectedResultStation
        }
        mapCanvas.requestPaint()
    }

    function firstToken(text) {
        var value = String(text || "").split("/")[0].split(",")[0].split("，")[0].trim()
        return value
    }

    function selectResultForEvent(stationText, metricText, openInspector) {
        var station = firstToken(stationText)
        var metric = firstToken(metricText)
        var fallbackId = ""
        var fallbackStation = ""
        var fallbackMetric = ""
        for (var i = 0; i < resultModel.count; ++i) {
            var row = resultModel.get(i)
            if (metric && !fallbackId && String(row.metric).toUpperCase() === metric.toUpperCase()) {
                fallbackId = row.id
                fallbackStation = row.station || station
                fallbackMetric = row.metric || metric
            }
            if (station && metric
                    && String(row.station).toUpperCase() === station.toUpperCase()
                    && String(row.metric).toUpperCase() === metric.toUpperCase()) {
                return root.showResultOnMap(row.id, row.station || station, row.metric || metric, openInspector === true)
            }
        }
        if (fallbackId) {
            return root.showResultOnMap(fallbackId, fallbackStation || station, fallbackMetric || metric, openInspector === true)
        }
        root.statusText = "当前事件暂无对应成果。"
        return false
    }

    function selectResultForCurrentEvent(openInspector) {
        return root.selectResultForEvent(root.selectedEvent.stationText, root.selectedEvent.metricText, openInspector === true)
    }

    function numericValue(value, fallbackValue) {
        var numberValue = Number(value)
        if (isFinite(numberValue)) {
            return numberValue
        }
        return fallbackValue
    }

    function resultPlotRange() {
        var minValue = numericValue(root.resultDetailData.seriesMinValue, NaN)
        var maxValue = numericValue(root.resultDetailData.seriesMaxValue, NaN)
        if (!isFinite(minValue) || !isFinite(maxValue)) {
            minValue = numericValue(root.resultDetailData.minValue, 0)
            maxValue = numericValue(root.resultDetailData.maxValue, 1)
        }
        var refs = [
            numericValue(root.resultDetailData.meanValue, NaN),
            numericValue(root.resultDetailData.p95Value, NaN),
            numericValue(root.resultDetailData.thresholdValue, NaN)
        ]
        for (var i = 0; i < refs.length; ++i) {
            if (isFinite(refs[i])) {
                minValue = Math.min(minValue, refs[i])
                maxValue = Math.max(maxValue, refs[i])
            }
        }
        if (Math.abs(maxValue - minValue) < 1e-9) {
            maxValue = minValue + 1
        }
        return { min: minValue, max: maxValue, span: maxValue - minValue }
    }

    function resultValueY(value, top, height) {
        var range = resultPlotRange()
        var numberValue = numericValue(value, range.min)
        return top + (1 - (numberValue - range.min) / range.span) * height
    }

    function resultPointAtRatio(ratio) {
        if (resultSeriesModel.count <= 0) {
            return ({ label: "-", value: "-", x: 0, y: 0 })
        }
        var index = Math.max(0, Math.min(resultSeriesModel.count - 1, Math.round(ratio * (resultSeriesModel.count - 1))))
        return resultSeriesModel.get(index)
    }

    function opsModeHint() {
        if (root.opsMode === "data") {
            return "下载、扫描与预处理结果将同步更新至当前任务流程。"
        }
        if (root.opsMode === "run") {
            return "运行操作通过现有任务服务执行；页面只负责状态展示、确认和进度反馈。"
        }
        if (root.opsMode === "analysis") {
            return "分析启动沿用现有预检和任务创建逻辑，不修改算法与风险规则。"
        }
        if (root.opsMode === "event") {
            return "事件研判只读展示确定性事件结论、证据链和关键证据。"
        }
        if (root.opsMode === "report") {
            return "报告与成果导出基于当前任务结果、事件和证据生成。"
        }
        if (root.opsMode === "settings") {
            return "系统管理只开放常用设置；算法阈值、数据库和高级规则保留在既有边界内。"
        }
        return "当前界面只组织任务流程；算法、数据库和风险规则保持原有边界。"
    }

    function dataConclusionTitle() {
        if (root.conditionData.canRun === true) {
            return "当前数据可进行标准扰动分析"
        }
        if (root.conditionData.canRun === false) {
            return "当前数据仍需补充后再分析"
        }
        if (num(root.workspaceData.fileCount) > 0 || num(root.workspaceData.obsCount) > 0) {
            return "已识别项目数据，建议完成质量检查"
        }
        return "尚未识别到可用项目数据"
    }

    function dataConclusionBody() {
        var stationCount = num(root.workspaceData.stationCount)
        var obsCount = root.conditionData.validObsFileCount || root.workspaceData.obsCount || root.workspaceData.fileCount || 0
        var metrics = root.conditionData.availableMetrics || ""
        var prefix = "已识别 " + stationCount + " 个测站，" + num(obsCount) + " 个 OBS 文件。"
        if (root.conditionData.canRun === true) {
            return metrics.length > 0 ? prefix + "可用指标：" + metrics + "。" : prefix + "可继续分析。"
        }
        if (root.conditionData.canRun === false) {
            return root.conditionData.recommendations || "请先补充数据文件或重新执行质量检查。"
        }
        return "请先扫描项目数据并刷新质量检查，以确认文件覆盖、可用指标和科学限制。"
    }

    function dataCheckTitle() {
        if (root.conditionData.canRun === true) {
            return "数据检查通过"
        }
        if (root.conditionData.canRun === false) {
            return "数据检查未通过"
        }
        if (root.conditionData.grade) {
            return root.conditionData.grade
        }
        return "等待数据检查"
    }

    function dataCheckBody() {
        if (root.conditionData.canRun === true) {
            return "已更新文件覆盖、可用指标与科学限制说明。"
        }
        if (root.conditionData.canRun === false) {
            return root.conditionData.recommendations || "当前数据暂不建议启动标准分析。"
        }
        return "执行质量检查后将给出可分析性结论。"
    }

    function currentDownloadRegionLabel() {
        for (var i = 0; i < downloadRegionModel.count; ++i) {
            var row = downloadRegionModel.get(i)
            if (row.active) {
                return row.label + " " + row.count
            }
        }
        return root.downloadPlannerData.regionLabel || root.downloadPlannerData.regionKey || "未选择"
    }

    function downloadStepIndex() {
        var status = (root.dataActionData.status || "").toString()
        var title = (root.dataActionData.title || "").toString()
        if (status === "done") {
            return 4
        }
        if (root.dataBusy && title.indexOf("下载") >= 0) {
            return 3
        }
        if (status === "download_ready" || downloadCandidateModel.count > 0) {
            return 2
        }
        if (root.dataBusy) {
            return 2
        }
        return 1
    }

    function downloadProgressRatio() {
        var summary = (root.dataActionData.summary || "").toString()
        var match = summary.match(/([0-9]+)%/)
        if (match && match.length > 1) {
            return Math.max(0, Math.min(1, Number(match[1]) / 100.0))
        }
        if (root.downloadStepIndex() >= 4) {
            return 1
        }
        if (root.dataBusy) {
            return 0.35
        }
        return root.downloadStepIndex() > 1 ? 0.66 : 0
    }

    function saveAllSettings() {
        workspace.saveSettingsPayload({
            defaultOutputPath: settingsOutputInput.text,
            enableNavDegradedMode: root.settingsNavEnabled,
            enableNonGpsSigmaPhiF: root.settingsNonGpsEnabled,
            rinexApproxSigmaPhiFPolicy: root.settingsRinexPolicy,
            defaultAlgorithmConfig: {
                cutoffElevationDeg: settingsCutoffInput.text,
                rotiWindowMin: settingsRotiWindowInput.text,
                sigmaPhiFWindowMin: settingsSigmaWindowInput.text,
                butterworthOrder: settingsBwOrderInput.text,
                butterworthLowHz: settingsBwLowInput.text,
                butterworthHighHz: settingsBwHighInput.text,
                minArcEpochs: settingsMinArcInput.text,
                dixsgConfig: {
                    sensitivityLevels: settingsDixsgLevelsInput.text,
                    sensitivityFirst: settingsDixsgFirstInput.text,
                    sensitivityStep: settingsDixsgStepInput.text,
                    maxDistanceKm: settingsDixsgMaxDistanceInput.text,
                    gridSizeDeg: settingsDixsgGridInput.text,
                    latRange: settingsDixsgLatInput.text,
                    lonRange: settingsDixsgLonInput.text
                },
                cycleSlipConfig: {
                    windowSize: settingsCsWindowInput.text,
                    gfThresholdFactor: settingsCsGfInput.text,
                    hmwThresholdFactor: settingsCsHmwInput.text,
                    minObsForStats: settingsCsMinObsInput.text
                }
            },
            thresholdPresetsText: settingsThresholdInput.text,
            download: {
                preferredMode: root.settingsDownloadMode,
                earthdata: {
                    enabled: root.settingsEarthdataEnabled,
                    username: settingsEarthdataUsernameInput.text,
                    password: settingsEarthdataPasswordInput.text
                }
            },
            agent: {
                enabled: root.settingsAgentEnabled,
                provider: settingsProviderInput.text,
                base_url: settingsBaseUrlInput.text,
                model: settingsModelInput.text,
                api_key: settingsApiKeyInput.text,
                timeout_sec: settingsTimeoutInput.text
            }
        })
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: root.compactViewport ? 82 : 88
            color: "#081321"
            border.color: "#172B46"

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: root.compactViewport ? 14 : 24
                anchors.rightMargin: root.compactViewport ? 14 : 24
                spacing: root.compactViewport ? 10 : 16

                HeaderButton {
                    text: "<  \u8FD4\u56DE\u4EFB\u52A1\u5217\u8868"
                    widthValue: 150
                    onClicked: workspace.backToTaskCenter()
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 4
                    RowLayout {
                        spacing: 12
                        Text {
                            Layout.fillWidth: true
                            text: root.workspaceData.name || "\u6682\u65E0\u4EFB\u52A1"
                            color: "#EAF4FF"
                            font.pixelSize: root.compactViewport ? 19 : 22
                            font.bold: true
                            wrapMode: Text.WordWrap
                        }
                    }
                    Text {
                        Layout.fillWidth: true
                        text: "完成于 " + (root.workspaceData.updatedAt || "-") + "    " + num(root.workspaceData.stationCount) + " 个站点 · " + num(root.workspaceData.fileCount) + " 个数据文件"
                        color: "#8EA7C4"
                        font.pixelSize: 12
                        wrapMode: Text.WordWrap
                    }
                }

                Badge { text: root.workspaceData.statusLabel || "\u672A\u6253\u5F00"; colorValue: "#14B8A6"; borderValue: "#0F766E" }
                HeaderButton { text: "功能中心"; widthValue: 120; onClicked: root.opsOpen = true }
                HeaderButton { text: "重新分析"; widthValue: 120; onClicked: workspace.openPanel("start_analysis") }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.margins: root.compactViewport ? 10 : 14
            spacing: root.compactViewport ? 10 : 14

            Rectangle {
                Layout.minimumWidth: 240
                Layout.preferredWidth: root.leftPanelWidth
                Layout.maximumWidth: 300
                Layout.fillHeight: true
                radius: 12
                color: "#0A1727"
                border.color: "#173759"

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: root.compactViewport ? 12 : 16
                    spacing: root.compactViewport ? 10 : 14

                    Text { text: "地图图层"; color: "#EAF4FF"; font.pixelSize: 18; font.bold: true }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        ModeButton {
                            text: "事件态势"
                            active: root.mapMode === "event"
                            onClicked: root.setMapMode("event")
                        }
                        ModeButton {
                            text: "栅格分析"
                            active: root.mapMode === "grid"
                            onClicked: root.setMapMode("grid")
                        }
                    }

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        Text { text: "基础图层"; color: "#AFC4DC"; font.pixelSize: 13; font.bold: true }
                        LayerToggle {
                            label: "深色底图"
                            checked: true
                            enabled: false
                        }
                        LayerToggle {
                            label: "站点分布"
                            checked: root.showStations
                            onToggled: root.setShowStations(checked)
                        }
                        LayerToggle {
                            label: "站点标签"
                            checked: root.showLabels
                            enabled: root.showStations
                            onToggled: root.setShowLabels(checked)
                        }
                    }

                    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: "#173759" }

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        Text { text: "事件图层"; color: "#AFC4DC"; font.pixelSize: 13; font.bold: true }
                        LayerToggle {
                            label: "区域扰动事件"
                            checked: root.showRegionalBoundary
                            enabled: root.showStations && root.mapMode === "event"
                            onToggled: root.setShowRegionalBoundary(checked)
                        }
                        LayerToggle {
                            label: "站点事件"
                            checked: root.showStationEvents
                            enabled: root.showStations && root.mapMode === "event"
                            onToggled: root.setShowStationEvents(checked)
                        }
                    }

                    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: "#173759" }

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        Text { text: "栅格图层"; color: "#AFC4DC"; font.pixelSize: 13; font.bold: true }
                        LayerToggle {
                            label: "ROTI 空间分布"
                            checked: root.showRotiContour
                            enabled: root.mapMode === "grid" && root.rotiResultAvailable()
                            onToggled: {
                                if (checked) {
                                    root.activateRotiLayer()
                                } else {
                                    root.showRotiContour = false
                                    root.showResultSpatial = false
                                    mapCanvas.requestPaint()
                                }
                            }
                        }
                        LayerToggle {
                            label: "成果空间分布"
                            checked: root.showResultSpatial && !root.showRotiContour
                            enabled: root.mapMode === "grid" && root.currentResultSpatialAvailable()
                            onToggled: {
                                if (checked) {
                                    root.activateResultSpatialLayer()
                                } else {
                                    root.showResultSpatial = false
                                    mapCanvas.requestPaint()
                                }
                            }
                        }
                        Text {
                            visible: root.mapMode === "grid" && (!root.rotiResultAvailable() || !root.currentResultSpatialAvailable())
                            Layout.fillWidth: true
                            text: !root.rotiResultAvailable()
                                  ? "当前任务暂无 ROTI 栅格结果。"
                                  : "选择一个带空间数据的成果后可显示栅格。"
                            color: "#7D94AF"
                            font.pixelSize: 11
                            wrapMode: Text.WordWrap
                        }
                    }

                    Item { Layout.fillHeight: true }
                }
            }

            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumWidth: 640
                radius: 12
                color: "#091827"
                border.color: "#173759"

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 12
                    spacing: 10

                    RowLayout {
                        Layout.fillWidth: true
                        Item { Layout.fillWidth: true }
                        Text {
                            Layout.preferredWidth: 300
                            text: "数据时间  " + (root.workspaceData.timeLabel || "-")
                            color: "#8EA7C4"
                            font.pixelSize: 12
                            horizontalAlignment: Text.AlignRight
                            elide: Text.ElideRight
                            maximumLineCount: 1
                        }
                    }

                    Item {
                        Layout.fillWidth: true
                        Layout.fillHeight: true

                        Image {
                            anchors.fill: parent
                            anchors.margins: 36
                            source: root.currentBasemapSource()
                            visible: source !== ""
                            fillMode: Image.Stretch
                            smooth: true
                            cache: true
                        }

                        Canvas {
                        id: mapCanvas
                        anchors.fill: parent
                        onPaint: {
                            var ctx = getContext("2d")
                            ctx.clearRect(0, 0, width, height)
                            var hasBasemap = root.currentBasemapSource() !== ""
                            if (hasBasemap) {
                                ctx.fillStyle = "rgba(5,13,24,0.34)"
                            } else {
                                var bg = ctx.createLinearGradient(0, 0, width, height)
                                bg.addColorStop(0, "#0B2138")
                                bg.addColorStop(0.5, "#081728")
                                bg.addColorStop(1, "#050D18")
                                ctx.fillStyle = bg
                            }
                            ctx.fillRect(0, 0, width, height)

                            ctx.strokeStyle = hasBasemap ? "rgba(80,120,166,0.10)" : "rgba(80,120,166,0.18)"
                            ctx.lineWidth = 1
                            for (var x = width / 6; x < width; x += width / 6) {
                                ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, height); ctx.stroke()
                            }
                            for (var y = height / 5; y < height; y += height / 5) {
                                ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(width, y); ctx.stroke()
                            }

                            var points = []
                            for (var i = 0; i < stationModel.count; ++i) points.push(stationModel.get(i))
                            if (points.length === 0) {
                                ctx.fillStyle = "#7B93AF"
                                ctx.font = "15px sans-serif"
                                ctx.textAlign = "center"
                                ctx.fillText("当前任务暂无可展示的空间数据", width / 2, height / 2)
                                return
                            }

                            var minLon = points[0].lon, maxLon = points[0].lon
                            var minLat = points[0].lat, maxLat = points[0].lat
                            for (i = 1; i < points.length; ++i) {
                                minLon = Math.min(minLon, points[i].lon)
                                maxLon = Math.max(maxLon, points[i].lon)
                                minLat = Math.min(minLat, points[i].lat)
                                maxLat = Math.max(maxLat, points[i].lat)
                            }
                            var gridActiveForBounds = root.resultGridActive()
                            if (gridActiveForBounds) {
                                minLon = Math.min(minLon, root.resultGridData.lonMin)
                                maxLon = Math.max(maxLon, root.resultGridData.lonMax)
                                minLat = Math.min(minLat, root.resultGridData.latMin)
                                maxLat = Math.max(maxLat, root.resultGridData.latMax)
                            }
                            var ippActiveForBounds = root.resultIppActive()
                            if (ippActiveForBounds) {
                                var ippPointsForBounds = root.resultIppData.points || []
                                for (var ipb = 0; ipb < ippPointsForBounds.length; ++ipb) {
                                    var bp = ippPointsForBounds[ipb]
                                    minLon = Math.min(minLon, bp.lon)
                                    maxLon = Math.max(maxLon, bp.lon)
                                    minLat = Math.min(minLat, bp.lat)
                                    maxLat = Math.max(maxLat, bp.lat)
                                }
                            }
                            var lonPad = Math.max((maxLon - minLon) * 0.18, 0.5)
                            var latPad = Math.max((maxLat - minLat) * 0.18, 0.5)
                            minLon -= lonPad; maxLon += lonPad; minLat -= latPad; maxLat += latPad
                            ctx.font = "12px sans-serif"
                            ctx.textAlign = "left"
                            var labelBoxes = []
                            var spatialRange = root.resultSpatialRange()
                            var gridActive = gridActiveForBounds
                            if (gridActive) {
                                var gridRows = root.resultGridData.grid || []
                                var gridLatMin = root.resultGridData.latMin
                                var gridLatMax = root.resultGridData.latMax
                                var gridLonMin = root.resultGridData.lonMin
                                var gridLonMax = root.resultGridData.lonMax
                                var gridMin = root.resultGridData.min || 0
                                var gridMax = root.resultGridData.max || 1
                                var gridSpan = Math.max(gridMax - gridMin, 0.000001)
                                var nlat = gridRows.length
                                var nlon = 0
                                for (var gr = 0; gr < nlat; ++gr) {
                                    if (gridRows[gr] && gridRows[gr].length > nlon) nlon = gridRows[gr].length
                                }
                                var latStep = (gridLatMax - gridLatMin) / Math.max(nlat, 1)
                                var lonStep = (gridLonMax - gridLonMin) / Math.max(nlon, 1)
                                for (gr = 0; gr < nlat; ++gr) {
                                    var gridRow = gridRows[gr]
                                    if (!gridRow) continue
                                    var lat0 = gridLatMin + gr * latStep
                                    var lat1 = lat0 + latStep
                                    for (var gc = 0; gc < gridRow.length; ++gc) {
                                        var cellValue = gridRow[gc]
                                        if (cellValue === null || cellValue === undefined || isNaN(cellValue)) continue
                                        var displayValue = root.resultGridDisplayValue(gridRows, gr, gc)
                                        if (displayValue === null || displayValue === undefined || isNaN(displayValue)) continue
                                        var lon0 = gridLonMin + gc * lonStep
                                        var lon1 = lon0 + lonStep
                                        var gx0 = 36 + (lon0 - minLon) / Math.max(maxLon - minLon, 0.001) * (width - 72)
                                        var gx1 = 36 + (lon1 - minLon) / Math.max(maxLon - minLon, 0.001) * (width - 72)
                                        var gy0 = height - 36 - (lat0 - minLat) / Math.max(maxLat - minLat, 0.001) * (height - 72)
                                        var gy1 = height - 36 - (lat1 - minLat) / Math.max(maxLat - minLat, 0.001) * (height - 72)
                                        var ratio = Math.max(0, Math.min(1, (displayValue - gridMin) / gridSpan))
                                        ctx.fillStyle = root.resultGridColor(ratio, root.resultGridOpacity)
                                        ctx.fillRect(Math.min(gx0, gx1), Math.min(gy0, gy1), Math.max(Math.abs(gx1 - gx0), 1), Math.max(Math.abs(gy1 - gy0), 1))
                                    }
                                }
                            }
                            var ippActive = ippActiveForBounds
                            if (ippActive) {
                                var ippPoints = root.resultIppData.points || []
                                ctx.save()
                                ctx.fillStyle = gridActive ? "rgba(56,189,248,0.18)" : "rgba(56,189,248,0.34)"
                                ctx.strokeStyle = gridActive ? "rgba(14,116,144,0.24)" : "rgba(14,116,144,0.42)"
                                ctx.lineWidth = 1
                                for (var ip = 0; ip < ippPoints.length; ++ip) {
                                    var ipp = ippPoints[ip]
                                    var ix = 36 + (ipp.lon - minLon) / Math.max(maxLon - minLon, 0.001) * (width - 72)
                                    var iy = height - 36 - (ipp.lat - minLat) / Math.max(maxLat - minLat, 0.001) * (height - 72)
                                    ctx.beginPath()
                                    ctx.arc(ix, iy, 1.8, 0, Math.PI * 2)
                                    ctx.fill()
                                }
                                ctx.restore()
                            }
                            function projectedStationByCode(codeValue) {
                                var codeText = String(codeValue || "").toUpperCase()
                                for (var sp = 0; sp < points.length; ++sp) {
                                    var stationPoint = points[sp]
                                    if (String(stationPoint.code || "").toUpperCase() !== codeText) {
                                        continue
                                    }
                                    return {
                                        code: stationPoint.code,
                                        x: 36 + (stationPoint.lon - minLon) / Math.max(maxLon - minLon, 0.001) * (width - 72),
                                        y: height - 36 - (stationPoint.lat - minLat) / Math.max(maxLat - minLat, 0.001) * (height - 72)
                                    }
                                }
                                return null
                            }
                            if (root.mapMode === "event" && root.showRegionalBoundary && root.regionalEventCount() > 0) {
                                ctx.save()
                                for (var ev = 0; ev < eventModel.count; ++ev) {
                                    var eventRow = eventModel.get(ev)
                                    if (String(eventRow.eventType || "") !== "regional_event") {
                                        continue
                                    }
                                    var stationNames = eventRow.supportStations || String(eventRow.stationText || "").split("/")
                                    var supportPoints = []
                                    for (var sn = 0; sn < stationNames.length; ++sn) {
                                        var supportPoint = projectedStationByCode(stationNames[sn].trim())
                                        if (supportPoint) {
                                            supportPoints.push(supportPoint)
                                        }
                                    }
                                    if (supportPoints.length === 0) {
                                        continue
                                    }
                                    var riskColor = eventRow.riskColor || "#7C3AED"
                                    var cx = 0
                                    var cy = 0
                                    var minX = supportPoints[0].x
                                    var maxX = supportPoints[0].x
                                    var minY = supportPoints[0].y
                                    var maxY = supportPoints[0].y
                                    for (var rp = 0; rp < supportPoints.length; ++rp) {
                                        cx += supportPoints[rp].x
                                        cy += supportPoints[rp].y
                                        minX = Math.min(minX, supportPoints[rp].x)
                                        maxX = Math.max(maxX, supportPoints[rp].x)
                                        minY = Math.min(minY, supportPoints[rp].y)
                                        maxY = Math.max(maxY, supportPoints[rp].y)
                                    }
                                    cx /= supportPoints.length
                                    cy /= supportPoints.length
                                    if (supportPoints.length >= 2) {
                                        ctx.strokeStyle = riskColor
                                        ctx.globalAlpha = 0.34
                                        ctx.lineWidth = 1.2
                                        ctx.setLineDash([5, 6])
                                        ctx.beginPath()
                                        ctx.moveTo(supportPoints[0].x, supportPoints[0].y)
                                        for (rp = 1; rp < supportPoints.length; ++rp) {
                                            ctx.lineTo(supportPoints[rp].x, supportPoints[rp].y)
                                        }
                                        if (supportPoints.length > 2) {
                                            ctx.lineTo(supportPoints[0].x, supportPoints[0].y)
                                        }
                                        ctx.stroke()

                                        ctx.globalAlpha = 0.18
                                        ctx.beginPath()
                                        ctx.ellipse(cx, cy, Math.max((maxX - minX) * 0.58, 28), Math.max((maxY - minY) * 0.58, 22), 0, 0, Math.PI * 2)
                                        ctx.stroke()
                                        ctx.setLineDash([])
                                    }
                                    ctx.globalAlpha = 0.92
                                    ctx.fillStyle = riskColor
                                    ctx.beginPath()
                                    ctx.arc(cx, cy, 4.5, 0, Math.PI * 2)
                                    ctx.fill()
                                    ctx.globalAlpha = 1
                                }
                                ctx.restore()
                            }
                            function labelCollides(box) {
                                for (var b = 0; b < labelBoxes.length; ++b) {
                                    var other = labelBoxes[b]
                                    if (!(box.x2 < other.x1 || box.x1 > other.x2 || box.y2 < other.y1 || box.y1 > other.y2)) {
                                        return true
                                    }
                                }
                                return false
                            }
                            for (i = 0; i < points.length; ++i) {
                                var p = points[i]
                                var px = 36 + (p.lon - minLon) / Math.max(maxLon - minLon, 0.001) * (width - 72)
                                var py = height - 36 - (p.lat - minLat) / Math.max(maxLat - minLat, 0.001) * (height - 72)
                                if (!root.showStations) {
                                    continue
                                }
                                var stationSelected = root.selectedStationCode !== "" && String(p.code || "").toUpperCase() === root.selectedStationCode.toUpperCase()
                                ctx.save()
                                ctx.fillStyle = "#22D3EE"
                                ctx.globalAlpha = 0.92
                                ctx.beginPath()
                                ctx.arc(px, py, 4.2, 0, Math.PI * 2)
                                ctx.fill()
                                ctx.strokeStyle = "rgba(216,232,247,0.32)"
                                ctx.lineWidth = 1
                                ctx.stroke()
                                ctx.restore()
                                if (root.mapMode === "event" && root.showStationEvents && p.hasEvent) {
                                    ctx.save()
                                    ctx.strokeStyle = p.color || "#38BDF8"
                                    ctx.globalAlpha = 0.82
                                    ctx.lineWidth = 2.4
                                    ctx.beginPath()
                                    ctx.arc(px, py, 12.5, 0, Math.PI * 2)
                                    ctx.stroke()
                                    ctx.globalAlpha = 0.20
                                    ctx.lineWidth = 5
                                    ctx.beginPath()
                                    ctx.arc(px, py, 17, 0, Math.PI * 2)
                                    ctx.stroke()
                                    ctx.restore()
                                }
                                var showPriorityLabel = stationSelected || (p.hasEvent && root.mapMode === "event") || (!root.compactViewport || i % 2 === 0)
                                if (root.showLabels && showPriorityLabel) {
                                    var labelText = p.code || ""
                                    var labelW = Math.max(28, ctx.measureText(labelText).width)
                                    var labelBox = {x1: px + 8, y1: py - 20, x2: px + 12 + labelW, y2: py - 3}
                                    if (!labelCollides(labelBox)) {
                                        ctx.fillStyle = "rgba(5,13,24,0.58)"
                                        ctx.fillRect(px + 6, py - 22, labelW + 8, 17)
                                        ctx.fillStyle = "#DCEEFF"
                                        ctx.fillText(labelText, px + 10, py - 9)
                                        labelBoxes.push(labelBox)
                                    }
                                }
                                if (stationSelected) {
                                    ctx.save()
                                    ctx.strokeStyle = "#EAF4FF"
                                    ctx.lineWidth = 1.6
                                    ctx.globalAlpha = 0.95
                                    ctx.beginPath()
                                    ctx.arc(px, py, 8.5, 0, Math.PI * 2)
                                    ctx.stroke()
                                    ctx.strokeStyle = "#38BDF8"
                                    ctx.globalAlpha = 0.38
                                    ctx.lineWidth = 2.2
                                    ctx.beginPath()
                                    ctx.arc(px, py, 12.5, 0, Math.PI * 2)
                                    ctx.stroke()
                                    ctx.restore()
                                }
                            }
                            if (root.resultSpatialActive()) {
                                ctx.save()
                                ctx.font = "12px sans-serif"
                                ctx.textAlign = "left"
                                var spatialText = gridActive
                                    ? ((root.resultGridData.metric || "-") + " 空间分布 · " + (root.resultGridData.validCount || 0) + " 格元")
                                    : (String(root.resultDetailData.metric || "").toUpperCase() === "DIXSG"
                                       ? "DIXSG 暂无可绘制网格"
                                       : ((root.resultDetailData.metric || "-") + " 暂无真实栅格"))
                                if (root.resultIppActive()) {
                                    spatialText += " · IPP " + (root.resultIppData.displayCount || 0) + " 点"
                                }
                                var panelW = Math.min(width * 0.42, Math.max(190, ctx.measureText(spatialText).width + 24))
                                ctx.fillStyle = "rgba(8,19,33,0.62)"
                                ctx.strokeStyle = gridActive ? "rgba(56,189,248,0.46)" : "rgba(251,191,36,0.46)"
                                ctx.lineWidth = 1
                                ctx.fillRect(18, 18, panelW, 30)
                                ctx.strokeRect(18, 18, panelW, 30)
                                ctx.fillStyle = gridActive ? "#DFF2FF" : "#FFE7A3"
                                ctx.fillText(spatialText, 30, 38)
                                if (gridActive) {
                                    var scaleW = Math.min(210, Math.max(150, width * 0.17))
                                    var scaleH = 8
                                    var scaleX = Math.max(16, width - scaleW - 28)
                                    var scaleY = 24
                                    var scaleGradient = ctx.createLinearGradient(scaleX, 0, scaleX + scaleW, 0)
                                    scaleGradient.addColorStop(0.00, "#22D3EE")
                                    scaleGradient.addColorStop(0.45, "#FBBF24")
                                    scaleGradient.addColorStop(0.72, "#F97316")
                                    scaleGradient.addColorStop(1.00, "#EF4444")
                                    ctx.fillStyle = "rgba(8,19,33,0.58)"
                                    ctx.fillRect(scaleX - 8, scaleY - 19, scaleW + 16, 43)
                                    ctx.strokeStyle = "rgba(56,189,248,0.34)"
                                    ctx.strokeRect(scaleX - 8, scaleY - 19, scaleW + 16, 43)
                                    ctx.fillStyle = "#DFF2FF"
                                    ctx.font = "10px sans-serif"
                                    ctx.textAlign = "left"
                                    ctx.fillText((root.resultGridData.metric || "-") + " 值", scaleX, scaleY - 5)
                                    ctx.fillStyle = scaleGradient
                                    ctx.fillRect(scaleX, scaleY, scaleW, scaleH)
                                    ctx.strokeStyle = "rgba(216,232,247,0.30)"
                                    ctx.strokeRect(scaleX, scaleY, scaleW, scaleH)
                                    ctx.fillStyle = "#9CB3CD"
                                    ctx.font = "10px sans-serif"
                                    ctx.textAlign = "left"
                                    ctx.fillText(root.formatGridValue(root.resultGridData.min), scaleX, scaleY + 21)
                                    ctx.textAlign = "center"
                                    ctx.fillText(root.formatGridValue(root.resultGridMidValue()), scaleX + scaleW / 2, scaleY + 21)
                                    ctx.textAlign = "right"
                                    ctx.fillText(root.formatGridValue(root.resultGridData.max), scaleX + scaleW, scaleY + 21)
                                    ctx.textAlign = "left"
                                }
                                ctx.restore()
                            }
                            var mapNotice = ""
                            if (root.mapMode === "event" && root.showStationEvents && root.stationEventCount() === 0) {
                                mapNotice = "当前时间窗口未发现站点事件"
                            } else if (root.mapMode === "event" && root.showRegionalBoundary && root.regionalEventCount() === 0) {
                                mapNotice = "当前时间窗口未满足区域融合条件"
                            } else if (root.mapMode === "event" && root.showRegionalBoundary && root.regionalEventCount() > 0) {
                                mapNotice = "区域范围表示支持站点的空间聚合关系，不代表精确扰动边界"
                            } else if (root.mapMode === "grid" && root.showResultSpatial && !root.resultGridActive()) {
                                mapNotice = "当前图层为分析结果图层，不等同于事件风险判定"
                            }
                            if (mapNotice !== "") {
                                ctx.save()
                                ctx.font = "11px sans-serif"
                                ctx.textAlign = "left"
                                var noticeW = Math.min(width - 36, Math.max(280, ctx.measureText(mapNotice).width + 24))
                                var noticeX = 18
                                var noticeY = height - 44
                                ctx.fillStyle = "rgba(8,19,33,0.66)"
                                ctx.strokeStyle = "rgba(142,167,196,0.28)"
                                ctx.fillRect(noticeX, noticeY, noticeW, 28)
                                ctx.strokeRect(noticeX, noticeY, noticeW, 28)
                                ctx.fillStyle = "#AFC4DC"
                                ctx.fillText(mapNotice, noticeX + 12, noticeY + 18)
                                ctx.restore()
                            }
                        }
                        }

                        MouseArea {
                            id: mapHitArea
                            property real hoverX: -9999
                            property real hoverY: -9999
                            anchors.fill: mapCanvas
                            acceptedButtons: Qt.LeftButton
                            cursorShape: root.mapStationAt(hoverX, hoverY) ? Qt.PointingHandCursor : Qt.ArrowCursor
                            hoverEnabled: true
                            onPositionChanged: {
                                hoverX = mouse.x
                                hoverY = mouse.y
                            }
                            onExited: {
                                hoverX = -9999
                                hoverY = -9999
                            }
                            onClicked: root.selectMapStation(mouse.x, mouse.y)
                        }
                    }

                    Flow {
                        Layout.fillWidth: true
                        spacing: root.compactViewport ? 8 : 14
                        LegendDot { visible: root.showStations; label: "正常站点"; colorValue: "#22D3EE" }
                        LegendDot { visible: root.showStationEvents; label: "低风险环"; colorValue: "#38BDF8" }
                        LegendDot { visible: root.showStationEvents; label: "中风险环"; colorValue: "#F97316" }
                        LegendDot { visible: root.showStationEvents; label: "高风险环"; colorValue: "#EF4444" }
                        LegendDot { visible: root.showStationEvents; label: "严重风险环"; colorValue: "#DC2626" }
                        LegendDot { visible: root.showRegionalBoundary && root.regionalEventCount() > 0; label: "区域支持关系"; colorValue: "#7C3AED" }
                        LegendDot { visible: root.resultIppActive(); label: "IPP 覆盖点"; colorValue: "#38BDF8" }
                    }
                }


            }

            Rectangle {
                Layout.minimumWidth: 340
                Layout.preferredWidth: root.rightPanelWidth
                Layout.maximumWidth: 420
                Layout.fillHeight: true
                radius: 12
                color: "#0A1727"
                border.color: "#173759"
                clip: true

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: root.tightVertical ? 10 : 14
                    spacing: root.tightVertical ? 8 : 10
                    visible: !root.aiInspectorOpen && !root.resultInspectorOpen

                    RowLayout {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 32
                        Text {
                            Layout.fillWidth: true
                            text: "分析结果概览"
                            color: "#EAF4FF"
                            font.pixelSize: 18
                            font.bold: true
                            elide: Text.ElideRight
                        }
                        InspectorModeButton {
                            text: "成果"
                            active: false
                            onClicked: root.showResultCenter()
                        }
                        InspectorModeButton {
                            text: "AI 研判"
                            active: true
                            onClicked: root.showAiInspector()
                        }
                    }

                    ScrollView {
                        visible: false
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true

                        ColumnLayout {
                            width: parent.width
                            spacing: root.tightVertical ? 8 : 10

                            Rectangle {
                                Layout.fillWidth: true
                                Layout.preferredHeight: root.tightVertical ? 198 : 216
                                radius: 12
                                color: "#0B1829"
                                border.color: root.selectedEvent.riskColor || "#1B5282"
                                clip: true

                                ColumnLayout {
                                    anchors.fill: parent
                                    anchors.margins: 13
                                    spacing: 9

                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: 10
                                        Rectangle {
                                            Layout.preferredWidth: 42
                                            Layout.preferredHeight: 42
                                            radius: 12
                                            color: "#0E2A46"
                                            border.color: root.selectedEvent.riskColor || "#1EA7FF"
                                            Text {
                                                anchors.centerIn: parent
                                                text: root.selectedEvent.eventType === "regional_event" ? "R" : (root.selectedEvent.eventType === "station_event" ? "S" : "-")
                                                color: "#EAF4FF"
                                                font.pixelSize: 17
                                                font.bold: true
                                            }
                                        }
                                        ColumnLayout {
                                            Layout.fillWidth: true
                                            spacing: 3
                                            Text {
                                                Layout.fillWidth: true
                                                text: root.selectedEvent.title || "未选择事件"
                                                color: "#EAF4FF"
                                                font.pixelSize: 17
                                                font.bold: true
                                                elide: Text.ElideRight
                                            }
                                            Text {
                                                Layout.fillWidth: true
                                                text: (root.selectedEvent.typeLabel || "事件") + " · " + (root.selectedEvent.time || "-")
                                                color: "#8EA7C4"
                                                font.pixelSize: 12
                                                elide: Text.ElideRight
                                            }
                                        }
                                        Badge {
                                            text: root.selectedEvent.riskLabel || "暂无"
                                            colorValue: root.selectedEvent.riskColor || "#64748B"
                                            borderValue: root.selectedEvent.riskColor || "#1B5282"
                                        }
                                    }

                                    GridLayout {
                                        Layout.fillWidth: true
                                        columns: 2
                                        rowSpacing: 8
                                        columnSpacing: 8
                                        MiniBox { label: "可信度"; value: root.selectedEvent.confidencePercent || "0%"; accent: "#38BDF8" }
                                        MiniBox { label: "影响站点"; value: String(root.selectedEvent.stationCount || 0); accent: "#22D3EE" }
                                        MiniBox { label: "触发指标"; value: root.selectedEvent.metricText || "-"; accent: "#EAF4FF" }
                                        MiniBox { label: "证据/成员"; value: root.selectedEvent.evidenceText || "-"; accent: "#FBBF24" }
                                    }

                                    Text {
                                        Layout.fillWidth: true
                                        text: root.selectedEvent.summary || "从地图或事件队列选择一个事件后，这里显示确定性结论和证据链。"
                                        color: "#BFD2E6"
                                        font.pixelSize: 12
                                        wrapMode: Text.WordWrap
                                        maximumLineCount: 3
                                        elide: Text.ElideRight
                                        lineHeight: 1.22
                                    }
                                }
                            }

                            SectionHeader { title: "证据链"; actionText: root.evidenceExportBusy ? "导出中" : "导出"; onActionClicked: workspace.exportEvidencePackage() }

                            StepCard {
                                indexText: "1"
                                title: "指标异常"
                                body: "触发指标：" + (root.evidencePackageData.metrics || root.selectedEvent.metricText || "-") + "；证据项 " + (root.evidencePackageData.evidenceCount || "0") + " 条。"
                                good: true
                            }
                            StepCard {
                                indexText: "2"
                                title: "多站点支持"
                                body: "影响站点：" + (root.selectedEvent.stationText || (String(root.selectedEvent.stationCount || 0) + " 个站点")) + "。"
                                good: true
                            }
                            StepCard {
                                indexText: "3"
                                title: "区域一致性"
                                body: root.selectedEvent.eventType === "regional_event"
                                      ? "该事件由成员站点事件融合形成，说明扰动具有区域一致性。"
                                      : "当前为站点事件，可结合周边站点和区域事件继续复核。"
                            }
                            StepCard {
                                indexText: "4"
                                title: "风险结论"
                                body: "确定性规则给出：" + (root.selectedEvent.riskLabel || "-") + "；可信度 " + (root.selectedEvent.confidencePercent || "0%") + "。"
                                good: true
                            }
                            StepCard {
                                indexText: "5"
                                title: "AI 摘要"
                                body: root.eventSummaryData.text || root.eventSummaryData.summary || "点击下方按钮可让 AI 基于当前证据链做只读解释。"
                            }

                            SectionHeader { title: "关键证据"; actionText: "更多"; onActionClicked: root.opsMode = "event" }
                            EmptyHint { visible: evidenceRowModel.count === 0; text: "当前事件暂无证据项。" }
                            Repeater {
                                model: evidenceRowModel
                                delegate: EvidenceMiniRow {
                                    visible: index < 5
                                    title: model.title
                                    meta: model.meta
                                    tag: model.tag || model.id
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 9
                                OpsAction {
                                    text: root.eventSummaryBusy ? "生成中..." : "生成摘要"
                                    enabled: !root.eventSummaryBusy
                                    onClicked: workspace.previewEventSummary()
                                }
                                OpsAction {
                                    text: "AI解释"
                                    onClicked: workspace.askCopilot("用结论、主要证据、不确定性、建议关注四段解释当前选中事件")
                                }
                            }

                            SectionHeader { title: "事件队列"; actionText: "刷新"; onActionClicked: workspace.refresh() }
                            EmptyHint { visible: eventModel.count === 0; text: "当前任务暂无事件。" }
                            Repeater {
                                model: eventModel
                                delegate: ClickableRecordRow {
                                    visible: index < 4
                                    title: model.title
                                    meta: (model.typeLabel || "事件") + " · " + model.time
                                    tag: model.riskLabel
                                    subtag: model.confidencePercent
                                    selected: root.selectedEvent.eventId === model.eventId
                                    onClicked: root.selectEventOnMap(model.eventId, model.eventType)
                                    onDoubleClicked: {
                                        workspace.selectEvent(model.eventId, model.eventType)
                                        root.selectResultForEvent(model.stationText, model.metricText, true)
                                    }
                                }
                            }
                        }
                    }

                    GridLayout {
                        Layout.fillWidth: true
                        columns: 2
                        rowSpacing: 8
                        columnSpacing: 8
                        StatBox { label: "站点事件"; value: num(root.workspaceData.stationEventCount).toString(); accent: "#38BDF8" }
                        StatBox { label: "区域事件"; value: num(root.workspaceData.regionalEventCount).toString(); accent: "#3B82F6" }
                        StatBox { label: "综合风险"; value: root.workspaceData.riskLabel || "暂无"; accent: root.workspaceData.riskColor || "#64748B" }
                        StatBox { label: "平均可信度"; value: root.workspaceData.confidencePercent || "0%"; accent: "#14B8A6" }
                    }

                    Text { Layout.fillWidth: true; text: "区域事件列表"; color: "#EAF4FF"; font.pixelSize: 16; font.bold: true; wrapMode: Text.WordWrap }

                    ListView {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.minimumHeight: 140
                        spacing: 8
                        clip: true
                        model: eventModel
                        Text { anchors.centerIn: parent; visible: eventModel.count === 0; text: "暂无区域事件"; color: "#7890AB"; font.pixelSize: 13 }
                        delegate: Rectangle {
                            width: parent.width
                            height: Math.max(root.tightVertical ? 58 : 68, eventListRow.implicitHeight + 24)
                            radius: 10
                            color: model.eventId === root.selectedEvent.eventId ? "#123A63" : "#0E2136"
                            border.color: model.eventId === root.selectedEvent.eventId ? "#1EA7FF" : "#1B5282"
                            clip: true
                            MouseArea {
                                anchors.fill: parent
                                cursorShape: Qt.PointingHandCursor
                                onClicked: root.selectEventOnMap(model.eventId, model.eventType)
                                onDoubleClicked: {
                                    workspace.selectEvent(model.eventId, model.eventType)
                                    root.selectResultForEvent(model.stationText, model.metricText, true)
                                }
                            }
                            RowLayout {
                                id: eventListRow
                                anchors.fill: parent
                                anchors.margins: 12
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: 4
                                    Text { Layout.fillWidth: true; text: model.title; color: "#DFF2FF"; font.pixelSize: 13; font.bold: true; wrapMode: Text.WordWrap }
                                    Text { Layout.fillWidth: true; text: "影响站点：" + model.stationCount + " 个  ·  " + model.time; color: "#8EA7C4"; font.pixelSize: 11; wrapMode: Text.WordWrap }
                                }
                                Badge { text: model.riskLabel; colorValue: model.riskColor; borderValue: model.riskColor }
                            }
                        }
                    }

                    Text { Layout.fillWidth: true; text: "数据条件"; color: "#EAF4FF"; font.pixelSize: 16; font.bold: true; wrapMode: Text.WordWrap }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        MiniBox { label: "OBS 文件"; value: num(root.workspaceData.obsCount).toString() }
                        MiniBox { label: "结果记录"; value: num(root.workspaceData.resultCount).toString() }
                        MiniBox { label: "站点总数"; value: num(root.workspaceData.stationCount).toString() }
                    }
                }

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: root.tightVertical ? 10 : 14
                    spacing: root.tightVertical ? 8 : 10
                    visible: root.resultInspectorOpen
                    z: 9

                    RowLayout {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 34
                        Text {
                            Layout.fillWidth: true
                            text: "成果检查器"
                            color: "#EAF4FF"
                            font.pixelSize: 18
                            font.bold: true
                            elide: Text.ElideRight
                        }
                        Badge { text: root.resultDetailData.metric || "结果"; colorValue: "#38BDF8"; borderValue: "#1B5282" }
                        Button {
                            Layout.preferredWidth: 58
                            Layout.preferredHeight: 30
                            onClicked: root.hideResultInspector()
                            contentItem: Text { text: "返回"; color: "#D8E8F7"; font.pixelSize: 12; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                            background: Rectangle { radius: 9; color: "#0E2136"; border.color: "#244869" }
                        }
                    }

                    Text { Layout.fillWidth: true; text: "选择站点与指标"; color: "#AFC4DC"; font.pixelSize: 13; font.bold: true; wrapMode: Text.WordWrap }
                    RowLayout {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 42
                        spacing: 8
                        ResultComboBox {
                            Layout.fillWidth: true
                            model: resultStationChoiceModel
                            currentTextValue: root.selectedResultStation
                            placeholder: "选择站点"
                            onPicked: function(value) {
                                root.selectedResultStation = value
                                root.chooseResultByFilters()
                            }
                        }
                        ResultComboBox {
                            Layout.fillWidth: true
                            model: resultMetricChoiceModel
                            currentTextValue: root.selectedResultMetric
                            placeholder: "选择指标"
                            onPicked: function(value) {
                                root.selectedResultMetric = value
                                root.chooseResultByFilters()
                            }
                        }
                    }
                    EmptyHint { visible: resultModel.count === 0; text: "暂无成果结果。" }

                    Rectangle {
                        Layout.fillWidth: true
                        Layout.preferredHeight: eventResultLayout.implicitHeight + 22
                        radius: 12
                        color: "#0B2430"
                        border.color: "#146B68"
                        clip: true
                        ColumnLayout {
                            id: eventResultLayout
                            anchors.fill: parent
                            anchors.margins: 11
                            spacing: 7
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 8
                                Text {
                                    Layout.fillWidth: true
                                    text: root.selectedEvent.title || "当前事件关联成果"
                                    color: "#EAF4FF"
                                    font.pixelSize: 14
                                    font.bold: true
                                    wrapMode: Text.WordWrap
                                }
                                Badge {
                                    text: root.selectedEvent.riskLabel || "事件"
                                    colorValue: root.selectedEvent.riskColor || "#38BDF8"
                                    borderValue: root.selectedEvent.riskColor || "#1B5282"
                                }
                            }
                            Text {
                                Layout.fillWidth: true
                                text: "时间窗：" + (root.selectedEvent.time || "-")
                                      + "；触发指标：" + (root.selectedEvent.metricText || "-")
                                      + "；当前曲线：" + (root.resultDetailData.metric || "-") + " / " + (root.resultDetailData.station || "-")
                                color: "#AFC5DE"
                                font.pixelSize: 12
                                lineHeight: 1.25
                                wrapMode: Text.WordWrap
                            }
                            Text {
                                Layout.fillWidth: true
                                text: root.resultDetailData.eventRangeNote || "选择事件和成果后，系统会尝试把事件时间窗映射到曲线。"
                                color: root.resultDetailData.eventRangeMapped ? "#5EEAD4" : "#FBBF24"
                                font.pixelSize: 11
                                wrapMode: Text.WordWrap
                            }
                            OpsAction {
                                text: "查看触发指标曲线"
                                primary: true
                                enabled: resultModel.count > 0 && !!root.selectedEvent.eventId
                                onClicked: root.selectResultForCurrentEvent()
                            }
                        }
                    }

                    Rectangle {
                        Layout.fillWidth: true
                        Layout.preferredHeight: resultDetailCardLayout.implicitHeight + 24
                        radius: 12
                        color: "#0E2136"
                        border.color: "#1B4167"
                        clip: true
                        ColumnLayout {
                            id: resultDetailCardLayout
                            anchors.fill: parent
                            anchors.margins: 12
                            spacing: 8
                            Text { Layout.fillWidth: true; text: root.resultDetailData.title || "未选择结果"; color: "#EAF4FF"; font.pixelSize: 15; font.bold: true; wrapMode: Text.WordWrap }
                            Text { Layout.fillWidth: true; text: (root.resultDetailData.system || "-") + " · " + (root.resultDetailData.chain || "-") + " · " + (root.resultDetailData.sampling || "-"); color: "#8EA7C4"; font.pixelSize: 11; wrapMode: Text.WordWrap }
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 8
                                ResultStatBox { label: "均值"; value: root.resultDetailData.mean || "-"; accent: "#38BDF8" }
                                ResultStatBox { label: "P95"; value: root.resultDetailData.p95 || "-"; accent: "#22D3EE" }
                            }
                        }
                    }

                    Rectangle {
                        Layout.fillWidth: true
                        Layout.preferredHeight: root.tightVertical ? 230 : 270
                        radius: 12
                        color: "#0A1727"
                        border.color: "#173759"
                        clip: true
                        ColumnLayout {
                            anchors.fill: parent
                            anchors.margins: 12
                            spacing: 8
                            RowLayout {
                                Layout.fillWidth: true
                                Layout.preferredHeight: 22
                                Text {
                                    Layout.fillWidth: true
                                    text: (root.resultDetailData.metric || "指标") + " 时间曲线"
                                    color: "#EAF4FF"
                                    font.pixelSize: 14
                                    font.bold: true
                                    elide: Text.ElideRight
                                }
                                Text {
                                    text: "样本 " + (root.resultDetailData.seriesCount || resultSeriesModel.count || "0")
                                    color: "#8EA7C4"
                                    font.pixelSize: 11
                                    elide: Text.ElideRight
                                }
                            }
                            Rectangle {
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                radius: 9
                                color: "#071321"
                                border.color: "#102A44"
                                clip: true
                        Canvas {
                            id: resultInspectorSparkline
                            anchors.fill: parent
                                    anchors.margins: 10
                            onPaint: {
                                var ctx = getContext("2d")
                                ctx.clearRect(0, 0, width, height)
                                        var left = 42
                                        var right = 12
                                        var top = 14
                                        var bottom = 30
                                        var plotW = Math.max(1, width - left - right)
                                        var plotH = Math.max(1, height - top - bottom)
                                        var plotL = left
                                        var plotT = top
                                        var plotB = top + plotH
                                        var plotR = left + plotW

                                ctx.strokeStyle = "#1B4167"
                                ctx.lineWidth = 1
                                        ctx.fillStyle = "#071321"
                                        ctx.fillRect(0, 0, width, height)

                                        for (var g = 0; g <= 4; g++) {
                                            var gy = plotT + plotH * g / 4
                                    ctx.beginPath()
                                            ctx.moveTo(plotL, gy)
                                            ctx.lineTo(plotR, gy)
                                            ctx.stroke()
                                        }
                                        for (var vg = 0; vg <= 4; vg++) {
                                            var gx = plotL + plotW * vg / 4
                                            ctx.beginPath()
                                            ctx.moveTo(gx, plotT)
                                            ctx.lineTo(gx, plotB)
                                    ctx.stroke()
                                }

                                        ctx.fillStyle = "#7F99B6"
                                        ctx.font = "10px sans-serif"
                                        var range = root.resultPlotRange()
                                        ctx.fillText(root.formatGridValue(range.max), 2, plotT + 8)
                                        ctx.fillText(root.formatGridValue((range.min + range.max) / 2), 2, plotT + plotH / 2 + 4)
                                        ctx.fillText(root.formatGridValue(range.min), 2, plotB)
                                        ctx.fillText(root.resultDetailData.seriesStart || "-", plotL, height - 8)
                                        var endLabel = root.resultDetailData.seriesEnd || "-"
                                        ctx.fillText(endLabel, Math.max(plotL, plotR - ctx.measureText(endLabel).width), height - 8)

                                if (resultSeriesModel.count < 2) {
                                    ctx.fillStyle = "#7F99B6"
                                    ctx.font = "12px sans-serif"
                                            ctx.fillText(root.resultDetailData.note || "在成果中心选择一条结果后加载曲线", plotL + 8, plotT + plotH / 2)
                                    return
                                }

                                        if (root.resultDetailData.eventRangeMapped) {
                                            var es = Math.max(0, Math.min(1, Number(root.resultDetailData.eventRangeStart || 0)))
                                            var ee = Math.max(es, Math.min(1, Number(root.resultDetailData.eventRangeEnd || es)))
                                            ctx.fillStyle = "rgba(251, 191, 36, 0.16)"
                                            ctx.fillRect(plotL + plotW * es, plotT, Math.max(3, plotW * (ee - es)), plotH)
                                        }

                                        function drawRef(label, value, color, dash) {
                                            var n = Number(value)
                                            if (!isFinite(n)) return
                                            var y = root.resultValueY(n, plotT, plotH)
                                            ctx.save()
                                            ctx.strokeStyle = color
                                            ctx.lineWidth = 1
                                            if (dash) ctx.setLineDash([5, 4])
                                            ctx.beginPath()
                                            ctx.moveTo(plotL, y)
                                            ctx.lineTo(plotR, y)
                                            ctx.stroke()
                                            ctx.setLineDash([])
                                            ctx.fillStyle = color
                                            ctx.font = "10px sans-serif"
                                            ctx.fillText(label, plotL + 4, Math.max(plotT + 10, y - 3))
                                            ctx.restore()
                                        }
                                        drawRef("阈值", root.resultDetailData.thresholdValue, "#F97316", true)
                                        drawRef("均值", root.resultDetailData.meanValue, "#38BDF8", true)
                                        drawRef("P95", root.resultDetailData.p95Value, "#22D3EE", true)

                                        var fillStarted = false
                                        ctx.beginPath()
                                        for (var fi = 0; fi < resultSeriesModel.count; ++fi) {
                                            var fp = resultSeriesModel.get(fi)
                                            var fx = plotL + fp.x * plotW
                                            var fy = root.resultValueY(fp.value, plotT, plotH)
                                            if (!fillStarted) {
                                                ctx.moveTo(fx, plotB)
                                                ctx.lineTo(fx, fy)
                                                fillStarted = true
                                            } else {
                                                ctx.lineTo(fx, fy)
                                            }
                                        }
                                        var lastPoint = resultSeriesModel.get(resultSeriesModel.count - 1)
                                        ctx.lineTo(plotL + lastPoint.x * plotW, plotB)
                                        ctx.closePath()
                                        ctx.fillStyle = "rgba(56, 189, 248, 0.12)"
                                        ctx.fill()

                                ctx.strokeStyle = "#38BDF8"
                                ctx.lineWidth = 2
                                ctx.beginPath()
                                        var maxPoint = null
                                        var maxValue = -Infinity
                                for (var i = 0; i < resultSeriesModel.count; ++i) {
                                    var point = resultSeriesModel.get(i)
                                            var x = plotL + point.x * plotW
                                            var y = root.resultValueY(point.value, plotT, plotH)
                                    if (i === 0) ctx.moveTo(x, y)
                                    else ctx.lineTo(x, y)
                                            var pointValue = Number(point.value)
                                            if (isFinite(pointValue) && pointValue > maxValue) {
                                                maxValue = pointValue
                                                maxPoint = { x: x, y: y, value: pointValue }
                                            }
                                }
                                ctx.stroke()
                                        if (maxPoint) {
                                            ctx.fillStyle = "#FBBF24"
                                            ctx.beginPath()
                                            ctx.arc(maxPoint.x, maxPoint.y, 4, 0, Math.PI * 2)
                                            ctx.fill()
                                            ctx.font = "10px sans-serif"
                                            ctx.fillText("峰值 " + root.formatGridValue(maxPoint.value), Math.min(plotR - 74, maxPoint.x + 6), Math.max(plotT + 10, maxPoint.y - 6))
                                        }

                                        if (chartHover.containsMouse && resultSeriesModel.count > 0) {
                                            var ratio = Math.max(0, Math.min(1, (chartHover.mouseX - plotL) / plotW))
                                            var hp = root.resultPointAtRatio(ratio)
                                            var hx = plotL + hp.x * plotW
                                            var hy = root.resultValueY(hp.value, plotT, plotH)
                                            ctx.strokeStyle = "rgba(234,244,255,0.42)"
                                            ctx.lineWidth = 1
                                            ctx.beginPath()
                                            ctx.moveTo(hx, plotT)
                                            ctx.lineTo(hx, plotB)
                                            ctx.stroke()
                                            ctx.fillStyle = "#EAF4FF"
                                            ctx.beginPath()
                                            ctx.arc(hx, hy, 3.5, 0, Math.PI * 2)
                                            ctx.fill()
                                        }
                            }
                        }
                                MouseArea {
                                    id: chartHover
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    acceptedButtons: Qt.NoButton
                                    onPositionChanged: resultInspectorSparkline.requestPaint()
                                    onExited: resultInspectorSparkline.requestPaint()
                                }
                                Rectangle {
                                    visible: chartHover.containsMouse && resultSeriesModel.count > 0
                                    width: Math.min(parent.width - 28, tooltipLayout.implicitWidth + 20)
                                    height: tooltipLayout.implicitHeight + 14
                                    x: Math.min(parent.width - width - 8, Math.max(8, chartHover.mouseX + 12))
                                    y: Math.min(parent.height - height - 8, Math.max(8, chartHover.mouseY + 10))
                                    radius: 8
                                    color: "#0E2136"
                                    border.color: "#38BDF8"
                                    ColumnLayout {
                                        id: tooltipLayout
                                        anchors.fill: parent
                                        anchors.margins: 7
                                        spacing: 2
                                        property var point: root.resultPointAtRatio(Math.max(0, Math.min(1, (chartHover.mouseX - 42) / Math.max(1, resultInspectorSparkline.width - 54))))
                                        Text { text: tooltipLayout.point.label || "-"; color: "#8EA7C4"; font.pixelSize: 10 }
                                        Text { text: root.formatGridValue(tooltipLayout.point.value); color: "#EAF4FF"; font.pixelSize: 13; font.bold: true }
                                    }
                                }
                            }
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 8
                                Text {
                                    Layout.fillWidth: true
                                    text: "阈值 " + (root.resultDetailData.threshold || "-")
                                          + " · 均值 " + (root.resultDetailData.mean || "-")
                                          + " · P95 " + (root.resultDetailData.p95 || "-")
                                          + " · 最大 " + (root.resultDetailData.max || "-")
                                    color: "#8EA7C4"
                                    font.pixelSize: 11
                                    elide: Text.ElideRight
                                }
                                Text {
                                    text: root.resultBusy ? "读取中" : "已同步"
                                    color: root.resultBusy ? "#FBBF24" : "#5EEAD4"
                                    font.pixelSize: 11
                                    font.bold: true
                                }
                            }
                        }
                    }

                    Text {
                        Layout.fillWidth: true
                        text: root.resultDetailData.note || "选择结果后，中央地图同步显示该指标的空间分布，折线图同步显示该站点曲线。"
                        color: "#8EA7C4"
                        font.pixelSize: 11
                        wrapMode: Text.WordWrap
                        lineHeight: 1.2
                    }
                    GridLayout {
                        Layout.fillWidth: true
                        columns: 2
                        rowSpacing: 7
                        columnSpacing: 7
                        CompactResultMeta { label: "缺失率"; value: root.resultDetailData.missing || "-"; accent: "#FBBF24" }
                        CompactResultMeta { label: "采样"; value: root.resultDetailData.sampling || "-"; accent: "#8FD3FF" }
                        CompactResultMeta { label: "处理链"; value: root.resultDetailData.chain || "-"; accent: "#EAF4FF" }
                        CompactResultMeta { label: "阈值"; value: root.resultDetailData.thresholdShort || root.resultDetailData.threshold || "-"; accent: "#F97316" }
                    }
                }

                ModernCopilotPanel {
                    anchors.fill: parent
                    visible: root.aiInspectorOpen
                    z: 10
                    chatModel: chatModel
                    actionModel: copilotActionModel
                    contextData: root.copilotContextData
                    selectedEvent: root.selectedEvent
                    workspaceData: root.workspaceData
                    busy: root.copilotBusy
                    onCloseRequested: root.hideAiInspector()
                    onQuestionRequested: function(question) { workspace.askCopilot(question) }
                    onActionRequested: function(actionId) { workspace.performCopilotAction(actionId) }
                }
            }
    }
    }

    Rectangle {
        visible: root.resultCenterOpen
        anchors.fill: parent
        color: Qt.rgba(0, 0, 0, 0.18)
        z: 18
        MouseArea { anchors.fill: parent; onClicked: root.hideResultCenter() }

        Rectangle {
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            anchors.right: parent.right
            width: Math.max(460, Math.min(560, root.compactViewport ? 460 : 520))
            color: "#081321"
            border.color: "#1B4167"
            MouseArea { anchors.fill: parent }

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: root.compactViewport ? 14 : 20
                spacing: root.compactViewport ? 10 : 14

                RowLayout {
                    Layout.fillWidth: true
                    Text {
                        Layout.fillWidth: true
                        text: "成果中心"
                        color: "#EAF4FF"
                        font.pixelSize: root.compactViewport ? 19 : 22
                        font.bold: true
                    }
                    HeaderButton {
                        text: "关闭"
                        widthValue: 76
                        onClicked: root.hideResultCenter()
                    }
                }

                Text {
                    Layout.fillWidth: true
                    text: "选择成果以调控中央地图的成果展示；右侧检查器只显示当前成果曲线与核心统计。"
                    color: "#8EA7C4"
                    font.pixelSize: 12
                    lineHeight: 1.25
                    wrapMode: Text.WordWrap
                }

                ScrollView {
                    id: resultCenterScroll
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

                    Rectangle {
                        width: resultCenterScroll.availableWidth
                        implicitHeight: resultCenterContent.implicitHeight + 32
                        radius: 12
                        color: "#0A1727"
                        border.color: "#173759"

                        ColumnLayout {
                            id: resultCenterContent
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.top: parent.top
                            anchors.margins: 16
                            spacing: 12

                            SectionHeader { title: "成果概览"; actionText: ""; onActionClicked: {} }
                            GridLayout {
                                Layout.fillWidth: true
                                columns: 2
                                rowSpacing: 8
                                columnSpacing: 8
                                MiniBox { label: "结果记录"; value: root.resultSummaryData.resultCount || "0"; accent: "#38BDF8" }
                                MiniBox { label: "指标类型"; value: root.resultSummaryData.metricCount || "0"; accent: "#22D3EE" }
                                MiniBox { label: "测站覆盖"; value: root.resultSummaryData.stationCount || "0"; accent: "#EAF4FF" }
                                MiniBox { label: "平均缺失"; value: root.resultSummaryData.averageMissing || "-"; accent: "#FBBF24" }
                            }
                            Text {
                                Layout.fillWidth: true
                                text: root.resultSummaryData.summary || "当前任务暂无可展示的分析结果。"
                                color: "#AFC5DE"
                                font.pixelSize: 12
                                wrapMode: Text.WordWrap
                                lineHeight: 1.25
                            }

                            SectionHeader { title: "事件关联成果"; actionText: ""; onActionClicked: {} }
                            StepCard {
                                indexText: "E"
                                title: root.selectedEvent.title || "未选择事件"
                                body: "时间窗：" + (root.selectedEvent.time || "-")
                                      + "；触发指标：" + (root.selectedEvent.metricText || "-")
                                      + "；当前曲线：" + (root.resultDetailData.title || "未选择结果")
                            }
                            OpsAction {
                                text: "查看触发指标曲线"
                                primary: true
                                enabled: resultModel.count > 0 && !!root.selectedEvent.eventId
                                onClicked: {
                                    root.selectResultForCurrentEvent()
                                    root.showResultInspector()
                                }
                            }

                            SectionHeader { title: "指标分布"; actionText: ""; onActionClicked: {} }
                            EmptyHint { visible: resultMetricModel.count === 0; text: "暂无指标分布，请先完成分析或刷新当前任务。" }
                            Repeater {
                                model: resultMetricModel
                                delegate: MetricDistributionRow {
                                    metric: model.metric
                                    countText: model.count
                                    ratio: model.ratio
                                }
                            }

                            SectionHeader { title: "可用结果"; actionText: ""; onActionClicked: {} }
                            EmptyHint { visible: resultModel.count === 0; text: "暂无可用分析结果。" }
                            Repeater {
                                model: resultModel
                                delegate: ResultRecordRow {
                                    metric: model.metric
                                    station: model.station
                                    system: model.system
                                    sampling: model.sampling
                                    chain: model.chain
                                    statusText: model.status
                                    missing: model.missing
                                    mean: model.mean
                                    p95: model.p95
                                    quality: model.quality
                                    selected: root.resultDetailData.id === model.id
                                    onClicked: {
                                        root.showResultOnMap(model.id, model.station, model.metric, false)
                                    }
                                    onDoubleClicked: {
                                        root.showResultOnMap(model.id, model.station, model.metric, true)
                                    }
                                }
                            }

                            SectionHeader { title: "当前成果操作"; actionText: ""; onActionClicked: {} }
                            StepCard {
                                indexText: "M"
                                title: root.resultIntermediateStateData.title || "中间产物"
                                body: root.resultIntermediateStateData.summary || "选择结果后可读取对应任务的中间产物清单。"
                            }
                            StepCard {
                                indexText: "G"
                                title: root.resultGridStateData.title || "网格空间分布"
                                body: root.resultGridStateData.summary || "选择提供 grid 的成果后，中央地图会叠加真实网格热力层。"
                            }
                            StepCard {
                                indexText: "I"
                                title: root.resultIppStateData.title || "IPP 覆盖点"
                                body: root.resultIppStateData.summary || "选择保存 ipp_b/ipp_l 的成果后，中央地图会叠加已保存 IPP 覆盖点。"
                            }
                            StepCard {
                                indexText: "X"
                                title: root.resultExportData.title || "等待选择成果"
                                body: root.resultExportData.summary || "选择一条结果后可导出。"
                            }
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 9
                                OpsAction {
                                    text: root.resultExportBusy ? "导出中..." : "导出成果"
                                    enabled: !root.resultExportBusy
                                    onClicked: workspace.exportSelectedResult()
                                }
                                OpsAction {
                                    text: "刷新中间产物"
                                    enabled: !!root.resultDetailData.id
                                    onClicked: workspace.refreshResultIntermediate(root.resultDetailData.id || "")
                                }
                            }

                            SectionHeader { title: "空间展示状态"; actionText: ""; onActionClicked: {} }
                            Text {
                                Layout.fillWidth: true
                                text: "中央地图按真实站点统计、DIXSG 网格和已保存 IPP 点位展示空间分布；IPP 点只表示观测覆盖位置，不代表扰动强度。"
                                color: "#8EA7C4"
                                font.pixelSize: 12
                                wrapMode: Text.WordWrap
                                lineHeight: 1.25
                            }
                        }
                    }
                }
            }
        }
    }

    Rectangle {
        visible: root.opsOpen
        anchors.fill: parent
        color: Qt.rgba(0, 0, 0, 0.32)
        z: 20
        MouseArea { anchors.fill: parent; onClicked: root.opsOpen = false }

        Rectangle {
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            anchors.right: parent.right
            width: root.drawerWidth
            color: "#081321"
            border.color: "#1B4167"
            MouseArea { anchors.fill: parent }

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: root.compactViewport ? 14 : 20
                spacing: root.compactViewport ? 10 : 14

                RowLayout {
                    Layout.fillWidth: true
                    Text {
                        Layout.fillWidth: true
                        text: "功能中心"
                        color: "#EAF4FF"
                        font.pixelSize: root.compactViewport ? 19 : 22
                        font.bold: true
                    }
                    HeaderButton {
                        text: "关闭"
                        widthValue: 76
                        onClicked: root.opsOpen = false
                    }
                }

                Text {
                    Layout.fillWidth: true
                    text: "按任务阶段进入对应工具；蓝色按钮为可执行操作，深色信息块仅用于查看。"
                    color: "#8EA7C4"
                    font.pixelSize: 12
                    lineHeight: 1.25
                    wrapMode: Text.WordWrap
                }

                Flow {
                    Layout.fillWidth: true
                    spacing: 8
                    OpsTab { text: "数据"; active: root.opsMode === "data"; onClicked: { root.opsMode = "data"; root.dataMode = "overview" } }
                    OpsTab { text: "运行"; active: root.opsMode === "run"; onClicked: root.opsMode = "run" }
                    OpsTab { text: "分析"; active: root.opsMode === "analysis"; onClicked: root.opsMode = "analysis" }
                    OpsTab { text: "事件"; active: root.opsMode === "event"; onClicked: root.opsMode = "event" }
                    OpsTab { text: "报告"; active: root.opsMode === "report"; onClicked: root.opsMode = "report" }
                    OpsTab { text: "设置"; active: root.opsMode === "settings"; onClicked: root.opsMode = "settings" }
                }

                ScrollView {
                    id: opsScroll
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

                    Rectangle {
                        width: opsScroll.availableWidth
                        implicitHeight: opsContent.implicitHeight + 32
                        radius: 12
                        color: "#0A1727"
                        border.color: "#173759"

                    ColumnLayout {
                        id: opsContent
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.top: parent.top
                        anchors.margins: 16
                        spacing: 12

                        Text {
                            text: root.opsMode === "data" ? "数据中心"
                                  : root.opsMode === "run" ? "运行中心"
                                  : root.opsMode === "analysis" ? "分析启动"
                                  : root.opsMode === "event" ? "事件研判"
                                  : root.opsMode === "report" ? "报告中心"
                                  : "系统设置"
                            color: "#EAF4FF"
                            font.pixelSize: 18
                            font.bold: true
                        }

                        GridLayout {
                            Layout.fillWidth: true
                            visible: root.opsMode !== "data"
                            columns: 3
                            rowSpacing: 8
                            columnSpacing: 8
                            MiniBox {
                                label: root.opsMode === "data" ? "文件"
                                      : root.opsMode === "run" ? "任务"
                                      : root.opsMode === "analysis" ? "站点"
                                      : root.opsMode === "event" ? "事件"
                                      : root.opsMode === "report" ? "结果"
                                      : "模式"
                                value: root.opsMode === "data" ? num(root.workspaceData.fileCount).toString()
                                      : root.opsMode === "run" ? num(root.workspaceData.taskCount).toString()
                                      : root.opsMode === "analysis" ? num(root.workspaceData.stationCount).toString()
                                      : root.opsMode === "event" ? num(root.workspaceData.eventCount).toString()
                                      : root.opsMode === "report" ? num(root.workspaceData.resultCount).toString()
                                      : "本地"
                            }
                            MiniBox {
                                label: root.opsMode === "data" ? "OBS"
                                      : root.opsMode === "run" ? "运行中"
                                      : root.opsMode === "analysis" ? "OBS"
                                      : root.opsMode === "event" ? "证据"
                                      : root.opsMode === "report" ? "模板"
                                      : "权限"
                                value: root.opsMode === "data" ? num(root.workspaceData.obsCount).toString()
                                      : root.opsMode === "run" ? num(root.workspaceData.runningTaskCount).toString()
                                      : root.opsMode === "analysis" ? num(root.workspaceData.obsCount).toString()
                                      : root.opsMode === "event" ? (root.evidencePackageData.evidenceCount || "0")
                                      : root.opsMode === "report" ? num(root.workspaceData.reportTemplateCount).toString()
                                      : "只读"
                            }
                            MiniBox {
                                label: root.opsMode === "data" ? "SP3"
                                      : root.opsMode === "run" ? "异常"
                                      : root.opsMode === "analysis" ? "状态"
                                      : root.opsMode === "event" ? "风险"
                                      : root.opsMode === "report" ? "事件"
                                      : "入口"
                                value: root.opsMode === "data" ? num(root.workspaceData.sp3Count).toString()
                                      : root.opsMode === "run" ? num(root.workspaceData.failedTaskCount).toString()
                                      : root.opsMode === "analysis" ? (root.workspaceData.latestTaskStatusLabel || "-")
                                      : root.opsMode === "event" ? (root.selectedEvent.riskLabel || "-")
                                      : root.opsMode === "report" ? num(root.workspaceData.eventCount).toString()
                                      : "设置"
                            }
                        }

                        Text {
                            Layout.fillWidth: true
                            visible: root.opsMode !== "data"
                            text: root.opsMode === "data"
                                  ? "查看项目文件、扫描数据、在线下载和质量检查。"
                                  : root.opsMode === "run"
                                  ? "查看分析运行记录、子任务进度和失败信息。"
                                  : root.opsMode === "analysis"
                                  ? "按数据检查、指标选择、预检启动的顺序进入分析流程。"
                                  : root.opsMode === "event"
                                  ? "查看当前选中事件、确定性证据包和只读研判边界。"
                                  : root.opsMode === "report"
                                  ? "基于当前结果、事件和证据生成任务报告。"
                                  : "查看软件参数、Agent/云端配置和运行环境设置。"
                            color: "#BFD2E6"
                            font.pixelSize: 13
                            lineHeight: 1.25
                            wrapMode: Text.WordWrap
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 12
                            visible: root.opsMode === "data"

                            RowLayout {
                                Layout.fillWidth: true
                                visible: root.dataMode !== "overview"
                                spacing: 8
                                Text {
                                    Layout.fillWidth: true
                                    text: root.dataMode === "files" ? "文件清单"
                                          : root.dataMode === "download" ? "在线下载"
                                          : root.dataMode === "preprocess" ? "预处理"
                                          : "数据中心"
                                    color: "#8EA7C4"
                                    font.pixelSize: 12
                                    elide: Text.ElideRight
                                    verticalAlignment: Text.AlignVCenter
                                }
                                HeaderButton {
                                    text: "返回"
                                    widthValue: 72
                                    onClicked: root.dataMode = "overview"
                                }
                            }

                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 12
                                visible: root.dataMode === "overview"

                                ConclusionCard {
                                    title: root.dataConclusionTitle()
                                    body: root.dataConclusionBody()
                                    ok: root.conditionData.canRun === true
                                }

                                GridLayout {
                                    Layout.fillWidth: true
                                    columns: 3
                                    rowSpacing: 8
                                    columnSpacing: 8
                                    MiniBox { label: "项目文件"; value: num(root.workspaceData.fileCount).toString(); accent: "#EAF4FF" }
                                    MiniBox { label: "OBS 文件"; value: num(root.workspaceData.obsCount || root.conditionData.validObsFileCount).toString(); accent: "#38BDF8" }
                                    MiniBox { label: "SP3 文件"; value: num(root.workspaceData.sp3Count).toString(); accent: "#22D3EE" }
                                }

                                SectionHeader { title: "数据流程"; actionText: ""; onActionClicked: {} }
                                StepCard {
                                    indexText: root.conditionData.canRun === true ? "✓" : "!"
                                    title: root.dataCheckTitle()
                                    body: root.dataCheckBody()
                                    good: root.conditionData.canRun === true
                                }

                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: 8
                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: 8
                                        OpsAction { text: "在线下载数据"; onClicked: root.dataMode = "download" }
                                        OpsAction { text: "查看文件清单"; onClicked: root.dataMode = "files" }
                                    }
                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: 8
                                        OpsAction { text: "预处理数据"; onClicked: root.openPreprocessData() }
                                        OpsAction {
                                            text: root.dataBusy ? "正在扫描..." : "扫描项目数据"
                                            enabled: !root.dataBusy
                                            onClicked: workspace.scanProjectFiles()
                                        }
                                    }
                                }

                                SectionHeader { title: "数据状态"; actionText: ""; onActionClicked: {} }
                                GridLayout {
                                    Layout.fillWidth: true
                                    columns: 3
                                    rowSpacing: 8
                                    columnSpacing: 8
                                    MiniBox { label: "有效 OBS"; value: (root.conditionData.validObsFileCount || num(root.workspaceData.fileCount)).toString() }
                                    MiniBox { label: "NAV 文件"; value: num(root.workspaceData.navCount).toString() }
                                    MiniBox { label: "SP3 文件"; value: num(root.workspaceData.sp3Count).toString() }
                                }

                                DisclosureHeader {
                                    title: "更多数据细节"
                                    expanded: root.dataOverviewExpanded
                                    onClicked: root.dataOverviewExpanded = !root.dataOverviewExpanded
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: 8
                                    visible: root.dataOverviewExpanded
                                    KeyValue { label: "项目目录"; value: root.workspaceData.projectPath || "-" }
                                    KeyValue { label: "输出目录"; value: root.settingsData.outputPath || "workspace/outputs" }
                                    KeyValue { label: "下载模式"; value: root.settingsData.downloadSummary || root.settingsData.downloadMode || "-" }
                                    SectionHeader { title: "最近文件"; actionText: ""; onActionClicked: {} }
                                    EmptyHint { visible: fileModel.count === 0; text: "暂无已扫描文件，进入数据中心扫描或下载。" }
                                    Repeater {
                                        model: Math.min(fileModel.count, 3)
                                        delegate: RecordRow {
                                            title: fileModel.get(index).kind + " · " + fileModel.get(index).name
                                            meta: fileModel.get(index).station + " · " + fileModel.get(index).date
                                            tag: fileModel.get(index).status
                                            subtag: fileModel.get(index).matched
                                        }
                                    }
                                }
                            }

                            ColumnLayout {
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                spacing: 9
                                visible: root.dataMode === "files"

                                StepCard {
                                    indexText: "F"
                                    title: "文件清单"
                                    body: "按数据类型查看项目已扫描文件、匹配状态和路径信息。"
                                }
                                GridLayout {
                                    Layout.fillWidth: true
                                    columns: 3
                                    rowSpacing: 8
                                    columnSpacing: 8
                                    MiniBox { label: "全部"; value: fileModel.count.toString() }
                                    MiniBox { label: "VALID"; value: root.conditionData.validFiles || "0 / 0" }
                                    MiniBox { label: "采样"; value: root.conditionData.sampling || "-" }
                                }
                                Flow {
                                    Layout.fillWidth: true
                                    spacing: 8
                                    ChoicePill { text: "全部 " + root.fileKindCount("ALL"); active: root.fileFilter === "ALL"; onPicked: root.fileFilter = "ALL" }
                                    ChoicePill { text: "OBS " + root.fileKindCount("OBS"); active: root.fileFilter === "OBS"; onPicked: root.fileFilter = "OBS" }
                                    ChoicePill { text: "NAV " + root.fileKindCount("NAV"); active: root.fileFilter === "NAV"; onPicked: root.fileFilter = "NAV" }
                                    ChoicePill { text: "SP3 " + root.fileKindCount("SP3"); active: root.fileFilter === "SP3"; onPicked: root.fileFilter = "SP3" }
                                    ChoicePill { text: "CLK " + root.fileKindCount("CLK"); active: root.fileFilter === "CLK"; onPicked: root.fileFilter = "CLK" }
                                    ChoicePill { text: "ATX " + root.fileKindCount("ATX"); active: root.fileFilter === "ATX"; onPicked: root.fileFilter = "ATX" }
                                    ChoicePill { text: "其他 " + root.fileKindCount("OTHER"); active: root.fileFilter === "OTHER"; onPicked: root.fileFilter = "OTHER" }
                                }
                                Rectangle {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 188
                                    radius: 10
                                    color: "#07111F"
                                    border.color: "#173759"
                                    clip: true
                                    ListView {
                                        id: fileListView
                                        anchors.fill: parent
                                        anchors.margins: 8
                                        clip: true
                                        spacing: 6
                                        model: fileModel
                                        delegate: Rectangle {
                                            width: fileListView.width
                                            height: root.fileMatches(model) ? 54 : 0
                                            visible: root.fileMatches(model)
                                            radius: 9
                                            color: root.selectedFileData.id === model.id ? "#123A63" : "#0E2136"
                                            border.color: root.selectedFileData.id === model.id ? "#1EA7FF" : "#1B4167"
                                            RowLayout {
                                                anchors.fill: parent
                                                anchors.leftMargin: 10
                                                anchors.rightMargin: 10
                                                spacing: 9
                                                Text { Layout.preferredWidth: 44; text: model.kind; color: "#38BDF8"; font.pixelSize: 12; font.bold: true; elide: Text.ElideRight }
                                                ColumnLayout {
                                                    Layout.fillWidth: true
                                                    spacing: 2
                                                    Text { Layout.fillWidth: true; text: model.name; color: "#EAF4FF"; font.pixelSize: 12; font.bold: true; elide: Text.ElideRight }
                                                    Text { Layout.fillWidth: true; text: model.station + " · " + model.date + " · " + model.systems; color: "#8EA7C4"; font.pixelSize: 11; elide: Text.ElideRight }
                                                }
                                                Text { Layout.preferredWidth: 58; text: model.status; color: model.status === "VALID" ? "#2DD4BF" : "#FFB454"; font.pixelSize: 11; font.bold: true; horizontalAlignment: Text.AlignRight; elide: Text.ElideRight }
                                                Text { Layout.preferredWidth: 54; text: model.matched; color: model.matched === "已匹配" ? "#9EE6B8" : "#8EA7C4"; font.pixelSize: 11; horizontalAlignment: Text.AlignRight; elide: Text.ElideRight }
                                            }
                                            MouseArea {
                                                anchors.fill: parent
                                                cursorShape: Qt.PointingHandCursor
                                                onClicked: root.selectedFileData = model
                                            }
                                        }
                                    }
                                }
                                SectionHeader { title: "文件详情"; actionText: "重新扫描"; onActionClicked: workspace.scanProjectFiles() }
                                EmptyHint { visible: !root.selectedFileData.id; text: "请选择一条文件记录。" }
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: 7
                                    visible: !!root.selectedFileData.id
                                    KeyValue { label: "文件名"; value: root.selectedFileData.name || "-" }
                                    KeyValue { label: "类型/状态"; value: (root.selectedFileData.kind || "-") + " · " + (root.selectedFileData.status || "-") + " · " + (root.selectedFileData.matched || "-") }
                                    KeyValue { label: "站点/日期"; value: (root.selectedFileData.station || "-") + " · " + (root.selectedFileData.date || "-") }
                                    KeyValue { label: "系统/采样"; value: (root.selectedFileData.systems || "-") + " · " + (root.selectedFileData.sampling || "-") }
                                    KeyValue { label: "路径"; value: root.selectedFileData.path || "-" }
                                    Text {
                                        Layout.fillWidth: true
                                        text: "提示：" + (root.selectedFileData.issues || "暂无文件级问题。")
                                        color: "#8EA7C4"
                                        font.pixelSize: 12
                                        wrapMode: Text.WordWrap
                                        lineHeight: 1.25
                                    }
                                }
                            }

                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 9
                                visible: root.dataMode === "download"

                                StepCard {
                                    indexText: root.downloadStepIndex().toString()
                                    title: root.dataActionData.title || root.downloadPlannerData.summary || "在线下载"
                                    body: root.dataActionData.detail || root.dataActionData.summary || "选择日期和产品后先查询候选文件，再确认下载并自动扫描导入。"
                                }

                                GridLayout {
                                    Layout.fillWidth: true
                                    columns: 3
                                    rowSpacing: 8
                                    columnSpacing: 8
                                    MiniBox { label: "候选站点"; value: (root.downloadPlannerData.stationCount || "0").toString() }
                                    MiniBox { label: "候选文件"; value: downloadCandidateModel.count.toString(); accent: downloadCandidateModel.count > 0 ? "#2DD4BF" : "#EAF4FF" }
                                    MiniBox { label: "当前区域"; value: root.currentDownloadRegionLabel() }
                                }

                                Rectangle {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 82
                                    radius: 10
                                    color: "#07111F"
                                    border.color: "#173759"
                                    ColumnLayout {
                                        anchors.fill: parent
                                        anchors.margins: 10
                                        spacing: 8
                                        RowLayout {
                                            Layout.fillWidth: true
                                            spacing: 6
                                            Repeater {
                                                model: ["选择范围", "查询结果", "下载进度", "导入完成"]
                                                delegate: Rectangle {
                                                    Layout.fillWidth: true
                                                    Layout.preferredHeight: 30
                                                    radius: 8
                                                    color: root.downloadStepIndex() >= index + 1 ? "#123A63" : "#0B1829"
                                                    border.color: root.downloadStepIndex() >= index + 1 ? "#1EA7FF" : "#1B4167"
                                                    Text {
                                                        anchors.centerIn: parent
                                                        width: parent.width - 8
                                                        text: modelData
                                                        color: root.downloadStepIndex() >= index + 1 ? "#EAF4FF" : "#7F99B6"
                                                        font.pixelSize: 11
                                                        font.bold: root.downloadStepIndex() >= index + 1
                                                        horizontalAlignment: Text.AlignHCenter
                                                        elide: Text.ElideRight
                                                    }
                                                }
                                            }
                                        }
                                        Rectangle {
                                            Layout.fillWidth: true
                                            Layout.preferredHeight: 8
                                            radius: 4
                                            color: "#102033"
                                            Rectangle {
                                                anchors.left: parent.left
                                                anchors.top: parent.top
                                                anchors.bottom: parent.bottom
                                                width: parent.width * root.downloadProgressRatio()
                                                radius: 4
                                                color: root.dataBusy ? "#38BDF8" : (root.downloadStepIndex() >= 4 ? "#2DD4BF" : "#1EA7FF")
                                            }
                                        }
                                    }
                                }

                                SectionHeader { title: "下载参数"; actionText: "应用"; onActionClicked: workspace.updateDownloadPlan(downloadStartInput.text, downloadEndInput.text, root.downloadUseObs, root.downloadUseSp3, root.downloadUseClk, root.downloadUseAtx, root.downloadUseNav) }
                                GridLayout {
                                    Layout.fillWidth: true
                                    columns: 2
                                    rowSpacing: 8
                                    columnSpacing: 8
                                    PlannerInput { id: downloadStartInput; label: "开始日期"; text: root.downloadPlannerData.startDate || "2024-01-01" }
                                    PlannerInput { id: downloadEndInput; label: "结束日期"; text: root.downloadPlannerData.endDate || "2024-01-01" }
                                }
                                Flow {
                                    Layout.fillWidth: true
                                    spacing: 8
                                    ProductPill { text: "OBS"; checked: root.downloadUseObs; onToggled: root.downloadUseObs = checked }
                                    ProductPill { text: "SP3"; checked: root.downloadUseSp3; onToggled: root.downloadUseSp3 = checked }
                                    ProductPill { text: "CLK"; checked: root.downloadUseClk; onToggled: root.downloadUseClk = checked }
                                    ProductPill { text: "ATX"; checked: root.downloadUseAtx; onToggled: root.downloadUseAtx = checked }
                                    ProductPill { text: "NAV"; checked: root.downloadUseNav; onToggled: root.downloadUseNav = checked }
                                }

                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 9
                                    OpsAction {
                                        text: root.dataBusy ? "查询中..." : "查询候选"
                                        hintText: "查询"
                                        primary: true
                                        enabled: !root.dataBusy
                                        onClicked: {
                                            workspace.updateDownloadPlan(downloadStartInput.text, downloadEndInput.text, root.downloadUseObs, root.downloadUseSp3, root.downloadUseClk, root.downloadUseAtx, root.downloadUseNav)
                                            workspace.queryDownloadPlan()
                                        }
                                    }
                                    OpsAction {
                                        visible: root.dataActionData.status === "download_ready"
                                        text: root.dataBusy ? "下载中..." : "下载候选"
                                        hintText: "确认"
                                        enabled: !root.dataBusy
                                        onClicked: workspace.downloadQueriedFiles()
                                    }
                                    OpsAction { text: root.dataBusy ? "扫描中..." : "下载后扫描"; enabled: !root.dataBusy; onClicked: workspace.scanProjectFiles() }
                                }

                                Rectangle {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: downloadCandidateModel.count > 0 ? Math.min(188, 50 + downloadCandidateModel.count * 42) : 86
                                    radius: 10
                                    color: "#07111F"
                                    border.color: downloadCandidateModel.count > 0 ? "#1B5282" : "#173759"
                                    clip: true
                                    ColumnLayout {
                                        anchors.fill: parent
                                        anchors.margins: 8
                                        spacing: 6
                                        RowLayout {
                                            Layout.fillWidth: true
                                            Text {
                                                Layout.fillWidth: true
                                                text: downloadCandidateModel.count > 0 ? ("查询结果 · " + downloadCandidateModel.count + " 个文件") : "查询结果"
                                                color: "#EAF4FF"
                                                font.pixelSize: 13
                                                font.bold: true
                                                elide: Text.ElideRight
                                            }
                                            Text {
                                                text: root.dataActionData.summary || "等待查询"
                                                color: "#7F99B6"
                                                font.pixelSize: 11
                                                elide: Text.ElideRight
                                                Layout.maximumWidth: 160
                                            }
                                        }
                                        EmptyHint {
                                            visible: downloadCandidateModel.count === 0
                                            text: root.dataBusy ? "正在查询候选文件..." : "还没有查询结果，设置日期和产品后点击查询候选。"
                                        }
                                        ListView {
                                            id: downloadCandidateList
                                            visible: downloadCandidateModel.count > 0
                                            Layout.fillWidth: true
                                            Layout.fillHeight: true
                                            clip: true
                                            spacing: 5
                                            model: downloadCandidateModel
                                            delegate: Rectangle {
                                                width: downloadCandidateList.width
                                                height: 36
                                                radius: 8
                                                color: "#0E2136"
                                                border.color: "#1B4167"
                                                RowLayout {
                                                    anchors.fill: parent
                                                    anchors.leftMargin: 8
                                                    anchors.rightMargin: 8
                                                    spacing: 8
                                                    Text { Layout.preferredWidth: 42; text: model.kind; color: "#38BDF8"; font.pixelSize: 11; font.bold: true; elide: Text.ElideRight }
                                                    ColumnLayout {
                                                        Layout.fillWidth: true
                                                        spacing: 1
                                                        Text { Layout.fillWidth: true; text: model.filename; color: "#EAF4FF"; font.pixelSize: 11; font.bold: true; elide: Text.ElideRight }
                                                        Text { Layout.fillWidth: true; text: model.meta + " · " + model.source; color: "#8EA7C4"; font.pixelSize: 10; elide: Text.ElideRight }
                                                    }
                                                    Text { Layout.preferredWidth: 62; text: model.size; color: "#BFD2E6"; font.pixelSize: 10; horizontalAlignment: Text.AlignRight; elide: Text.ElideRight }
                                                }
                                            }
                                        }
                                    }
                                }

                                DisclosureHeader {
                                    title: "区域与站点 · " + root.currentDownloadRegionLabel()
                                    expanded: root.dataDownloadRegionOpen
                                    onClicked: root.dataDownloadRegionOpen = !root.dataDownloadRegionOpen
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: 8
                                    visible: root.dataDownloadRegionOpen
                                    SectionHeader { title: "区域选择"; actionText: "刷新"; onActionClicked: workspace.selectDownloadRegion(root.downloadPlannerData.regionKey || "") }
                                    Flow {
                                        Layout.fillWidth: true
                                        spacing: 8
                                        Repeater {
                                            model: downloadRegionModel
                                            delegate: Rectangle {
                                                width: Math.min(150, Math.max(74, labelText.implicitWidth + 28))
                                                height: 34
                                                radius: 9
                                                color: model.active ? "#123A63" : "#0B1829"
                                                border.color: model.active ? "#1EA7FF" : "#1B4167"
                                                clip: true
                                                Text {
                                                    id: labelText
                                                    anchors.centerIn: parent
                                                    width: parent.width - 16
                                                    text: model.label + " " + model.count
                                                    color: model.active ? "#EAF4FF" : "#8EA7C4"
                                                    font.pixelSize: 12
                                                    font.bold: model.active
                                                    horizontalAlignment: Text.AlignHCenter
                                                    elide: Text.ElideRight
                                                }
                                                MouseArea {
                                                    anchors.fill: parent
                                                    cursorShape: Qt.PointingHandCursor
                                                    onClicked: workspace.selectDownloadRegion(model.key)
                                                }
                                            }
                                        }
                                    }
                                    Flow {
                                        Layout.fillWidth: true
                                        spacing: 6
                                        Repeater {
                                            model: Math.min(downloadStationModel.count, 16)
                                            delegate: Rectangle {
                                                width: 52
                                                height: 24
                                                radius: 7
                                                color: "#0E2136"
                                                border.color: "#1B4167"
                                                Text {
                                                    anchors.centerIn: parent
                                                    text: downloadStationModel.get(index).code
                                                    color: "#BFD2E6"
                                                    font.pixelSize: 11
                                                    font.bold: true
                                                }
                                            }
                                        }
                                    }
                                }

                                DisclosureHeader {
                                    title: "高级设置与路径"
                                    expanded: root.dataDownloadAdvancedOpen
                                    onClicked: root.dataDownloadAdvancedOpen = !root.dataDownloadAdvancedOpen
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: 7
                                    visible: root.dataDownloadAdvancedOpen
                                    KeyValue { label: "目标任务"; value: root.workspaceData.name || "-" }
                                    KeyValue { label: "日期范围"; value: root.downloadPlannerData.dateRange || "2024-01-01 ~ 2024-01-01" }
                                    KeyValue { label: "产品组合"; value: root.downloadPlannerData.products || "OBS / SP3 / CLK" }
                                    KeyValue { label: "输出位置"; value: root.downloadPlannerData.outputDir || root.workspaceData.projectPath || "-" }
                                    KeyValue { label: "下载模式"; value: root.settingsData.downloadSummary || root.settingsData.downloadMode || "PUBLIC_FAST" }
                                    KeyValue { label: "Earthdata"; value: root.settingsData.earthdataStatus || "按设置页配置读取" }
                                    KeyValue { label: "执行方式"; value: root.downloadPlannerData.mode || "稳定下载流程" }
                                }
                            }

                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 7
                                visible: root.dataMode === "preprocess"

                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 9
                                    ColumnLayout {
                                        Layout.fillWidth: true
                                        spacing: 5
                                        Text {
                                            Layout.fillWidth: true
                                            text: "站点"
                                            color: "#8EA7C4"
                                            font.pixelSize: 11
                                        }
                                        ResultComboBox {
                                            Layout.fillWidth: true
                                            model: preprocessStationModel
                                            currentTextValue: root.preprocessPlannerData.station || ""
                                            defaultToFirst: true
                                            placeholder: "选择站点"
                                            onPicked: function(value) {
                                                root.selectPreprocessAndPreview(value, root.preprocessSystem)
                                            }
                                        }
                                    }
                                    ColumnLayout {
                                        Layout.fillWidth: true
                                        spacing: 5
                                        Text {
                                            Layout.fillWidth: true
                                            text: "系统"
                                            color: "#8EA7C4"
                                            font.pixelSize: 11
                                        }
                                        ResultComboBox {
                                            Layout.fillWidth: true
                                            model: preprocessSystemChoiceModel
                                            currentTextValue: root.preprocessSystem
                                            defaultToFirst: true
                                            placeholder: "选择系统"
                                            onPicked: function(value) {
                                                root.selectPreprocessAndPreview(root.preprocessPlannerData.station || "", value)
                                            }
                                        }
                                    }
                                }
                                PreprocessSkyPreview {
                                    Layout.fillWidth: true
                                    station: root.preprocessPlannerData.station || "-"
                                    systemName: root.preprocessPlannerData.system || root.preprocessSystem
                                    supportRatio: Number(root.preprocessPlannerData.supportRatio || 0)
                                    orbitLabel: root.preprocessPlannerData.orbitSupport || "-"
                                    realSkyAvailable: root.preprocessStateData.realSkyAvailable === true
                                    skyPoints: root.preprocessStateData.skyPoints || []
                                    skyTracks: root.preprocessStateData.skyTracks || []
                                }
                                PreprocessGeometryChart {
                                    Layout.fillWidth: true
                                    satCountSeries: root.preprocessStateData.satCountSeries || []
                                    elevationSeries: root.preprocessStateData.elevationSeries || []
                                    elevationTracks: root.preprocessStateData.elevationTracks || []
                                    realSkyAvailable: root.preprocessStateData.realSkyAvailable === true
                                }
                                GridLayout {
                                    Layout.fillWidth: true
                                    columns: 2
                                    rowSpacing: 7
                                    columnSpacing: 7
                                    KeyValue { label: "当前选择"; value: (root.preprocessPlannerData.station || "-") + " · " + (root.preprocessPlannerData.system || "GPS") }
                                    KeyValue { label: "轨道来源"; value: root.preprocessStateData.orbitSource || root.preprocessPlannerData.orbitSupport || "-" }
                                    KeyValue { label: "卫星/历元"; value: root.preprocessStateData.serviceReady ? ((root.preprocessStateData.visibleSatellites || 0) + " 可见 · " + (root.preprocessStateData.epochs || 0) + " 历元") : "生成后显示" }
                                    KeyValue { label: "文件/采样"; value: (root.preprocessPlannerData.fileSupport || "-") + " · " + (root.conditionData.sampling || "采样未识别") }
                                }
                            }
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 9
                            visible: root.opsMode === "run"

                            SectionHeader { title: "任务进度"; actionText: ""; onActionClicked: {} }
                            ProgressMeter {
                                title: root.taskDetailData.name || "未选择运行"
                                statusText: (root.taskDetailData.status || "-") + " · " + (root.taskDetailData.progress || "0%")
                                ratio: root.progressRatio(root.taskDetailData.progress)
                                accent: root.runProgressAccent()
                            }

                            Text {
                                Layout.fillWidth: true
                                text: root.runPrimaryHint()
                                color: root.canRetryTask() ? "#FFB454" : "#8EA7C4"
                                font.pixelSize: 12
                                wrapMode: Text.WordWrap
                                lineHeight: 1.25
                            }

                            GridLayout {
                                Layout.fillWidth: true
                                columns: 3
                                rowSpacing: 8
                                columnSpacing: 8
                                MiniBox { label: "总进度"; value: root.taskDetailData.progress || "0%"; accent: root.runProgressAccent() }
                                MiniBox { label: "子任务"; value: subTaskModel.count.toString() }
                                MiniBox { label: "问题"; value: root.subTaskProblemCount().toString(); accent: root.subTaskProblemCount() > 0 ? "#FFB454" : "#2DD4BF" }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 9
                                OpsAction { text: root.runBusy ? "处理中..." : "暂停"; enabled: !root.runBusy && root.canPauseTask(); onClicked: workspace.pauseTask(root.taskDetailData.id || "") }
                                OpsAction { text: "删除任务"; enabled: !root.runBusy && !!root.taskDetailData.id; onClicked: root.requestDeleteTask() }
                            }

                            SectionHeader { title: "运行记录"; actionText: ""; onActionClicked: {} }
                            EmptyHint { visible: taskModel.count === 0; text: "暂无分析运行记录。" }
                            Repeater {
                                model: taskModel
                                delegate: ClickableRecordRow {
                                    title: model.name
                                    meta: model.createdAt + " · " + model.stationCount + " 站 · " + model.metrics
                                    tag: model.status
                                    subtag: model.systems
                                    selected: root.taskDetailData.id === model.id
                                    onClicked: workspace.selectTask(model.id)
                                }
                            }

                            DisclosureHeader {
                                title: "子任务状态 · " + subTaskModel.count + " 条"
                                expanded: root.runSubTaskOpen
                                onClicked: root.runSubTaskOpen = !root.runSubTaskOpen
                            }
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 8
                                visible: root.runSubTaskOpen
                                EmptyHint { visible: subTaskModel.count === 0; text: "请选择运行记录，或当前任务暂无子任务。" }
                                Repeater {
                                    model: Math.min(subTaskModel.count, 8)
                                    delegate: RecordRow {
                                        title: subTaskModel.get(index).station + " · " + subTaskModel.get(index).system
                                        meta: subTaskModel.get(index).date + " · " + subTaskModel.get(index).step
                                        tag: subTaskModel.get(index).status
                                        subtag: subTaskModel.get(index).error || "正常"
                                    }
                                }
                            }

                            DisclosureHeader {
                                title: "技术详情"
                                expanded: root.runDetailOpen
                                onClicked: root.runDetailOpen = !root.runDetailOpen
                            }
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 7
                                visible: root.runDetailOpen
                                GridLayout {
                                    Layout.fillWidth: true
                                    columns: 2
                                    rowSpacing: 8
                                    columnSpacing: 8
                                    MiniBox { label: "指标"; value: root.taskDetailData.metrics || "-" }
                                    MiniBox { label: "系统"; value: root.taskDetailData.systems || "-" }
                                    MiniBox { label: "站点"; value: root.taskDetailData.stations || "0" }
                                    MiniBox { label: "时间"; value: root.taskDetailData.dateRange || "-" }
                                }
                                KeyValue { label: "创建时间"; value: root.taskDetailData.createdAt || "-" }
                                KeyValue { label: "开始时间"; value: root.taskDetailData.startedAt || "-" }
                                KeyValue { label: "结束时间"; value: root.taskDetailData.finishedAt || "-" }
                                KeyValue { label: "错误摘要"; value: root.taskDetailData.error || "-" }
                                Text {
                                    Layout.fillWidth: true
                                    text: root.taskDetailData.summary || "暂无摘要。"
                                    color: "#8EA7C4"
                                    font.pixelSize: 12
                                    wrapMode: Text.WordWrap
                                    lineHeight: 1.25
                                }
                            }

                            DisclosureHeader {
                                title: "运行日志 · " + (taskLogModel.count > 0 ? (taskLogModel.count + " 条") : "未展开")
                                expanded: root.runLogOpen
                                onClicked: root.runLogOpen = !root.runLogOpen
                            }
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 8
                                visible: root.runLogOpen
                                SectionHeader { title: root.taskLogStateData.title || "运行日志"; actionText: ""; onActionClicked: {} }
                                StepCard {
                                    indexText: "L"
                                    title: root.taskLogStateData.title || "运行日志"
                                    body: root.taskLogStateData.summary || "选择运行任务后可查看最近日志。"
                                }
                                EmptyHint { visible: taskLogModel.count === 0; text: "暂无运行日志。" }
                                Repeater {
                                    model: taskLogModel
                                    delegate: RecordRow {
                                        title: model.level + " · " + model.step
                                        meta: model.time
                                        tag: "LOG"
                                        subtag: model.message
                                    }
                                }
                            }
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 9
                            visible: root.opsMode === "analysis"
                            SectionHeader { title: "分析启动向导"; actionText: root.analysisBusy ? "处理中" : "刷新检查"; onActionClicked: workspace.refreshDataQuality() }
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 8
                                OpsTab { text: "1 数据"; active: root.analysisStep === 1; onClicked: root.analysisStep = 1 }
                                OpsTab { text: "2 指标"; active: root.analysisStep === 2; onClicked: root.analysisStep = 2 }
                                OpsTab { text: "3 预检"; active: root.analysisStep === 3; onClicked: root.analysisStep = 3 }
                            }

                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 9
                                visible: root.analysisStep === 1
                                StepCard {
                                    indexText: "1"
                                    title: root.conditionData.grade || "数据检查"
                                    body: (root.conditionData.canRun ? "当前数据满足标准分析入口。" : "当前数据暂不建议启动分析。") + " " + (root.conditionData.recommendations || "")
                                }
                                GridLayout {
                                    Layout.fillWidth: true
                                    columns: 2
                                    rowSpacing: 8
                                    columnSpacing: 8
                                    MiniBox { label: "站点"; value: (root.conditionData.stationCount || "0").toString() }
                                    MiniBox { label: "有效 OBS"; value: (root.conditionData.validObsFileCount || "0").toString() }
                                    MiniBox { label: "文件"; value: root.conditionData.validFiles || "0 / 0" }
                                    MiniBox { label: "采样"; value: root.conditionData.sampling || "-" }
                                }
                                KeyValue { label: "GNSS 系统"; value: root.conditionData.systems || "未识别" }
                                KeyValue { label: "文件类型"; value: root.conditionData.fileTypes || "暂无" }
                                Text {
                                    Layout.fillWidth: true
                                    text: "限制：" + (root.conditionData.limitations || "暂无明显阻断项")
                                    color: "#FFB454"
                                    font.pixelSize: 12
                                    wrapMode: Text.WordWrap
                                    lineHeight: 1.25
                                }
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 9
                                    OpsAction { text: "刷新数据检查"; enabled: !root.dataBusy; onClicked: workspace.refreshDataQuality() }
                                }
                            }

                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 9
                                visible: root.analysisStep === 2
                                StepCard {
                                    indexText: "2"
                                    title: "指标选择"
                                    body: "选择本次分析使用的确定性指标；S4C 为代理指标，DIXSG 需要多站支持。"
                                }
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 8
                                    OpsTab { text: "标准"; active: root.opsPlan === "standard"; onClicked: root.applyAnalysisPreset("standard") }
                                    OpsTab { text: "快速"; active: root.opsPlan === "quick"; onClicked: root.applyAnalysisPreset("quick") }
                                    OpsTab { text: "全部"; active: root.opsPlan === "all"; onClicked: root.applyAnalysisPreset("all") }
                                    OpsTab { text: "自定义"; active: root.opsPlan === "custom"; onClicked: root.opsPlan = "custom" }
                                }
                                Flow {
                                    Layout.fillWidth: true
                                    spacing: 8
                                    ProductPill { text: "ROTI"; checked: root.analysisUseRoti; onToggled: { root.opsPlan = "custom"; root.analysisUseRoti = checked } }
                                    ProductPill { text: "AATR"; checked: root.analysisUseAatr; onToggled: { root.opsPlan = "custom"; root.analysisUseAatr = checked } }
                                    ProductPill { text: "IAATR"; checked: root.analysisUseIaatr; onToggled: { root.opsPlan = "custom"; root.analysisUseIaatr = checked } }
                                    ProductPill { text: "S4C"; checked: root.analysisUseS4c; onToggled: { root.opsPlan = "custom"; root.analysisUseS4c = checked } }
                                    ProductPill { text: "DIXSG"; checked: root.analysisUseDixsg; onToggled: { root.opsPlan = "custom"; root.analysisUseDixsg = checked } }
                                    ProductPill { text: "SIGMA_PHI_F"; checked: root.analysisUseSigmaPhi; onToggled: { root.opsPlan = "custom"; root.analysisUseSigmaPhi = checked } }
                                }
                                KeyValue { label: "当前指标"; value: root.selectedAnalysisMetrics().join(" / ") || "未选择" }
                                KeyValue { label: "可用指标"; value: root.conditionData.availableMetrics || "暂无" }
                                KeyValue { label: "暂不可用"; value: root.conditionData.unavailableMetrics || "无明确阻断项" }
                                Text {
                                    Layout.fillWidth: true
                                    text: "科学边界：Copilot 不参与事件判定；风险等级由确定性规则产生；S4C 不等同于标准 S4。"
                                    color: "#8EA7C4"
                                    font.pixelSize: 12
                                    wrapMode: Text.WordWrap
                                    lineHeight: 1.25
                                }
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 9
                                    OpsAction {
                                        text: root.analysisBusy ? "预检中..." : "执行预检"
                                        enabled: !root.analysisBusy && root.selectedAnalysisMetrics().length > 0
                                        onClicked: {
                                            root.analysisStep = 3
                                            workspace.validateAnalysis(root.analysisPlanKey())
                                        }
                                    }
                                }
                            }

                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 9
                                visible: root.analysisStep === 3
                                StepCard { indexText: "3"; title: root.analysisData.title || "等待预检"; body: root.analysisData.summary || "执行预检后可启动分析。" }
                                KeyValue { label: "指标"; value: root.analysisData.metrics || root.selectedAnalysisMetrics().join(" / ") || "-" }
                                Text {
                                    Layout.fillWidth: true
                                    text: "预检提示：" + (root.analysisData.issues || "等待预检结果")
                                    color: root.analysisData.canStart ? "#8EA7C4" : "#FFB454"
                                    font.pixelSize: 12
                                    wrapMode: Text.WordWrap
                                    lineHeight: 1.25
                                }
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 9
                                    OpsAction { text: root.analysisBusy ? "预检中..." : "重新预检"; enabled: !root.analysisBusy; onClicked: workspace.validateAnalysis(root.analysisPlanKey()) }
                                    OpsAction {
                                        text: root.analysisBusy ? "启动中..." : "启动分析"
                                        enabled: !!root.analysisData.canStart && !root.analysisBusy
                                        onClicked: workspace.startAnalysis(root.analysisPlanKey())
                                    }
                                }
                            }

                            StepCard {
                                indexText: "B"
                                title: "分析边界"
                                body: "分析预检、指标选择和启动确认保持可追溯；任务创建、诊断和区域融合不改变既有规则。"
                            }
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 9
                            visible: root.opsMode === "event"
                            SectionHeader { title: "事件研判"; actionText: ""; onActionClicked: {} }
                            Rectangle {
                                Layout.fillWidth: true
                                Layout.preferredHeight: eventConclusionLayout.implicitHeight + 28
                                radius: 14
                                color: "#0B1829"
                                border.color: root.selectedEvent.riskColor || "#1B5282"
                                clip: true
                                ColumnLayout {
                                    id: eventConclusionLayout
                                    anchors.fill: parent
                                    anchors.margins: 14
                                    spacing: 10
                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: 10
                                        Rectangle {
                                            Layout.preferredWidth: 44
                                            Layout.preferredHeight: 44
                                            radius: 14
                                            color: "#0E2A46"
                                            border.color: root.selectedEvent.riskColor || "#1EA7FF"
                                            Text {
                                                anchors.centerIn: parent
                                                text: root.selectedEvent.eventType === "regional_event" ? "R" : "S"
                                                color: "#EAF4FF"
                                                font.pixelSize: 18
                                                font.bold: true
                                            }
                                        }
                                        ColumnLayout {
                                            Layout.fillWidth: true
                                            spacing: 4
                                            Text {
                                                Layout.fillWidth: true
                                                text: root.selectedEvent.title || "未选择事件"
                                                color: "#EAF4FF"
                                                font.pixelSize: 18
                                                font.bold: true
                                                wrapMode: Text.WordWrap
                                            }
                                            Text {
                                                Layout.fillWidth: true
                                                text: (root.selectedEvent.typeLabel || "事件") + " · " + (root.selectedEvent.time || "-")
                                                color: "#8EA7C4"
                                                font.pixelSize: 12
                                                wrapMode: Text.WordWrap
                                            }
                                        }
                                        Rectangle {
                                            Layout.preferredWidth: 94
                                            Layout.preferredHeight: 34
                                            radius: 17
                                            color: "#111827"
                                            border.color: root.selectedEvent.riskColor || "#1B4167"
                                            Text {
                                                anchors.centerIn: parent
                                                text: root.selectedEvent.riskLabel || "暂无"
                                                color: root.selectedEvent.riskColor || "#EAF4FF"
                                                font.pixelSize: 13
                                                font.bold: true
                                            }
                                        }
                                    }
                                    GridLayout {
                                        Layout.fillWidth: true
                                        columns: 2
                                        rowSpacing: 8
                                        columnSpacing: 8
                                        MiniBox { label: "可信度"; value: root.selectedEvent.confidencePercent || "0%"; accent: "#38BDF8" }
                                        MiniBox { label: "影响站点"; value: String(root.selectedEvent.stationCount || 0); accent: "#22D3EE" }
                                        MiniBox { label: "触发指标"; value: root.selectedEvent.metricText || "-"; accent: "#EAF4FF" }
                                        MiniBox { label: "证据/成员"; value: root.selectedEvent.evidenceText || "-"; accent: "#FBBF24" }
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        text: root.selectedEvent.summary || "请选择事件队列中的事件。"
                                        color: "#BFD2E6"
                                        font.pixelSize: 12
                                        wrapMode: Text.WordWrap
                                        lineHeight: 1.25
                                    }
                                }
                            }

                            SectionHeader { title: "证据链"; actionText: ""; onActionClicked: {} }
                            StepCard {
                                indexText: "1"
                                title: "指标异常"
                                body: "触发指标：" + (root.evidencePackageData.metrics || root.selectedEvent.metricText || "-") + "；证据项 " + (root.evidencePackageData.evidenceCount || "0") + " 条。"
                                good: evidenceRowModel.count > 0
                            }
                            StepCard {
                                indexText: "2"
                                title: "多站点支持"
                                body: "影响站点：" + (root.selectedEvent.stationText || (String(root.selectedEvent.stationCount || 0) + " 个站点")) + "。"
                                good: Number(root.selectedEvent.stationCount || 0) > 1
                            }
                            StepCard {
                                indexText: "3"
                                title: "区域一致性"
                                body: root.selectedEvent.eventType === "regional_event"
                                      ? "已形成区域事件，可结合成员站点复核。"
                                      : "当前为站点事件，暂未形成区域一致性结论。"
                                good: root.selectedEvent.eventType === "regional_event"
                            }
                            StepCard {
                                indexText: "4"
                                title: "风险结论"
                                body: "确定性规则给出：" + (root.selectedEvent.riskLabel || "-") + "；可信度 " + (root.selectedEvent.confidencePercent || "0%") + "。"
                                good: !!root.selectedEvent.eventId
                            }
                            StepCard {
                                indexText: "5"
                                title: "数据质量与限制"
                                body: root.evidencePackageData.limitations && root.evidencePackageData.limitations !== "-"
                                      ? root.evidencePackageData.limitations
                                      : "未发现单独列出的证据限制；区域边界不代表精确扰动边界。"
                            }

                            SectionHeader { title: "关键证据"; actionText: ""; onActionClicked: {} }
                            GridLayout {
                                Layout.fillWidth: true
                                columns: 2
                                rowSpacing: 8
                                columnSpacing: 8
                                KeyValue { label: "风险/可信度"; value: (root.evidencePackageData.risk || "-") + " · " + (root.evidencePackageData.confidence || "-") }
                                KeyValue { label: "触发指标"; value: root.evidencePackageData.metrics || "-" }
                                KeyValue { label: "证据项"; value: root.evidencePackageData.evidenceCount || "0" }
                                KeyValue { label: "时间窗"; value: root.evidencePackageData.time || "-" }
                            }
                            Text {
                                Layout.fillWidth: true
                                text: root.evidencePackageData.summary || "选择事件后将显示确定性证据包摘要。"
                                color: "#BFD2E6"
                                font.pixelSize: 12
                                wrapMode: Text.WordWrap
                                lineHeight: 1.25
                            }

                            DisclosureHeader {
                                title: "证据明细 · " + evidenceRowModel.count + " 条"
                                expanded: root.eventEvidenceDetailOpen
                                onClicked: root.eventEvidenceDetailOpen = !root.eventEvidenceDetailOpen
                            }
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 8
                                visible: root.eventEvidenceDetailOpen
                                EmptyHint { visible: evidenceRowModel.count === 0; text: "暂无证据项，请先选择事件。" }
                                Repeater {
                                    model: evidenceRowModel
                                    delegate: RecordRow {
                                        title: model.title
                                        meta: model.meta
                                        tag: model.tag
                                        subtag: model.id
                                    }
                                }
                                OpsAction {
                                    text: root.evidenceExportBusy ? "导出中..." : "导出证据 JSON"
                                    enabled: !root.evidenceExportBusy
                                    onClicked: workspace.exportEvidencePackage()
                                }
                            }

                            DisclosureHeader {
                                title: "事件列表 · " + eventModel.count + " 个"
                                expanded: root.eventListOpen
                                onClicked: root.eventListOpen = !root.eventListOpen
                            }
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 8
                                visible: root.eventListOpen
                                EmptyHint { visible: eventModel.count === 0; text: "当前任务暂无事件。完成分析或事件融合后会出现在这里。" }
                                Repeater {
                                    model: eventModel
                                    delegate: ClickableRecordRow {
                                        title: model.title
                                        meta: (model.typeLabel || "事件") + " · " + model.time + " · " + (model.stationText || "-")
                                        tag: model.riskLabel
                                        subtag: "可信度 " + model.confidencePercent
                                        selected: root.selectedEvent.eventId === model.eventId
                                        onClicked: workspace.selectEvent(model.eventId, model.eventType)
                                    }
                                }
                            }
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 9
                            visible: root.opsMode === "report"

                            SectionHeader { title: "报告中心"; actionText: ""; onActionClicked: {} }
                            Text {
                                Layout.fillWidth: true
                                text: "基于当前结果、事件和证据生成任务报告。预览展示报告内容摘要，导出时选择文件路径。"
                                color: "#8EA7C4"
                                font.pixelSize: 12
                                wrapMode: Text.WordWrap
                                lineHeight: 1.25
                            }
                            Rectangle {
                                Layout.fillWidth: true
                                Layout.preferredHeight: reportPreviewCardLayout.implicitHeight + 28
                                radius: 14
                                color: "#0B1829"
                                border.color: root.reportPreviewData.status === "blocked" ? "#F97316" : (root.reportPreviewData.status === "ready" ? "#22C55E" : "#1B5282")
                                clip: true
                                ColumnLayout {
                                    id: reportPreviewCardLayout
                                    anchors.fill: parent
                                    anchors.margins: 14
                                    spacing: 10
                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: 10
                                        Rectangle {
                                            Layout.preferredWidth: 44
                                            Layout.preferredHeight: 44
                                            radius: 14
                                            color: "#0E2A46"
                                            border.color: "#38BDF8"
                                            Text {
                                                anchors.centerIn: parent
                                                text: "R"
                                                color: "#EAF4FF"
                                                font.pixelSize: 18
                                                font.bold: true
                                            }
                                        }
                                        ColumnLayout {
                                            Layout.fillWidth: true
                                            spacing: 4
                                            Text {
                                                Layout.fillWidth: true
                                                text: root.reportPreviewData.title || "等待预览"
                                                color: "#EAF4FF"
                                                font.pixelSize: 18
                                                font.bold: true
                                                wrapMode: Text.WordWrap
                                            }
                                            Text {
                                                Layout.fillWidth: true
                                                text: root.reportPreviewData.source || "当前任务结果 / 风险事件 / 证据约束"
                                                color: "#8EA7C4"
                                                font.pixelSize: 12
                                                wrapMode: Text.WordWrap
                                            }
                                        }
                                        Badge {
                                            text: root.reportPreviewData.formats || "HTML / PDF / TXT"
                                            colorValue: "#8FD3FF"
                                            borderValue: "#1B5282"
                                        }
                                    }
                                    GridLayout {
                                        Layout.fillWidth: true
                                        columns: root.compactViewport ? 2 : 4
                                        rowSpacing: 8
                                        columnSpacing: 8
                                        MiniBox { label: "结果"; value: root.reportPreviewData.resultCount || "0"; accent: "#38BDF8" }
                                        MiniBox { label: "事件"; value: root.reportPreviewData.eventCount || "0"; accent: "#FBBF24" }
                                        MiniBox { label: "可信度"; value: root.reportPreviewData.confidence || "-"; accent: "#22D3EE" }
                                        MiniBox { label: "风险"; value: root.reportPreviewData.risk || "-"; accent: root.workspaceData.riskColor || "#EAF4FF" }
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        text: root.reportPreviewData.summary || "点击生成预览后显示报告摘要。"
                                        color: "#BFD2E6"
                                        font.pixelSize: 12
                                        wrapMode: Text.WordWrap
                                        lineHeight: 1.25
                                    }
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 9
                                OpsAction {
                                    text: root.reportBusy ? "生成中..." : "生成预览"
                                    primary: true
                                    enabled: !root.reportBusy
                                    onClicked: workspace.previewReport()
                                }
                                OpsAction {
                                    text: root.reportExportBusy ? "导出中..." : "导出报告"
                                    hintText: "选择路径"
                                    enabled: !root.reportExportBusy
                                    onClicked: workspace.exportReport()
                                }
                            }

                            SectionHeader { title: "报告内容"; actionText: ""; onActionClicked: {} }
                            KeyValue { label: "指标分布"; value: root.reportPreviewData.metrics || "-" }
                            KeyValue { label: "报告模板"; value: root.reportPreviewData.template || "Default Report Template" }
                            EmptyHint { visible: reportCardModel.count === 0; text: "预览生成后会展示报告结果卡片。" }
                            Repeater {
                                model: Math.min(reportCardModel.count, 4)
                                delegate: RecordRow {
                                    title: reportCardModel.get(index).title
                                    meta: reportCardModel.get(index).meta
                                    tag: reportCardModel.get(index).tag
                                    subtag: reportCardModel.get(index).subtag
                                }
                            }

                            SectionHeader { title: "导出状态"; actionText: ""; onActionClicked: {} }
                            Rectangle {
                                Layout.fillWidth: true
                                Layout.preferredHeight: exportStatusLayout.implicitHeight + 24
                                radius: 12
                                color: "#0E2136"
                                border.color: root.reportExportData.status === "done" ? "#22C55E" : "#1B4167"
                                RowLayout {
                                    id: exportStatusLayout
                                    anchors.fill: parent
                                    anchors.margins: 12
                                    spacing: 12
                                    Rectangle {
                                        Layout.preferredWidth: 38
                                        Layout.preferredHeight: 38
                                        radius: 12
                                        color: "#0A1727"
                                        border.color: root.reportExportData.status === "done" ? "#22C55E" : "#38BDF8"
                                        Text {
                                            anchors.centerIn: parent
                                            text: root.reportExportData.status === "done" ? "✓" : "↗"
                                            color: root.reportExportData.status === "done" ? "#86EFAC" : "#8FD3FF"
                                            font.pixelSize: 18
                                            font.bold: true
                                        }
                                    }
                                    ColumnLayout {
                                        Layout.fillWidth: true
                                        spacing: 5
                                        Text {
                                            Layout.fillWidth: true
                                            text: root.reportExportData.title || "等待导出"
                                            color: "#EAF4FF"
                                            font.pixelSize: 14
                                            font.bold: true
                                            wrapMode: Text.WordWrap
                                        }
                                        Text {
                                            Layout.fillWidth: true
                                            text: root.reportExportData.summary || "点击导出报告后选择保存路径。"
                                            color: "#8EA7C4"
                                            font.pixelSize: 11
                                            wrapMode: Text.WordWrap
                                            lineHeight: 1.2
                                        }
                                        Text {
                                            Layout.fillWidth: true
                                            visible: !!root.reportExportData.warning
                                            text: root.reportExportData.warning || ""
                                            color: "#FFB454"
                                            font.pixelSize: 11
                                            wrapMode: Text.WordWrap
                                        }
                                    }
                                    Badge {
                                        text: root.reportExportData.format || "-"
                                        colorValue: "#8FD3FF"
                                        borderValue: "#1B5282"
                                    }
                                }
                            }
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 9
                            visible: root.opsMode === "settings"
                            SectionHeader { title: "系统设置"; actionText: root.settingsBusy ? "保存中" : "保存全部"; onActionClicked: root.saveAllSettings() }
                            Rectangle {
                                Layout.fillWidth: true
                                Layout.preferredHeight: settingsStatusLayout.implicitHeight + 28
                                radius: 14
                                color: "#0B1829"
                                border.color: root.settingsActionData.status === "done" ? "#22C55E" : "#1B5282"
                                clip: true
                                ColumnLayout {
                                    id: settingsStatusLayout
                                    anchors.fill: parent
                                    anchors.margins: 14
                                    spacing: 12
                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: 10
                                        Rectangle {
                                            Layout.preferredWidth: 44
                                            Layout.preferredHeight: 44
                                            radius: 14
                                            color: "#0E2A46"
                                            border.color: "#38BDF8"
                                            Text {
                                                anchors.centerIn: parent
                                                text: "SYS"
                                                color: "#EAF4FF"
                                                font.pixelSize: 13
                                                font.bold: true
                                            }
                                        }
                                        ColumnLayout {
                                            Layout.fillWidth: true
                                            spacing: 4
                                            Text {
                                                Layout.fillWidth: true
                                                text: root.settingsActionData.title || "设置页已就绪"
                                                color: "#EAF4FF"
                                                font.pixelSize: 18
                                                font.bold: true
                                                wrapMode: Text.WordWrap
                                            }
                                            Text {
                                                Layout.fillWidth: true
                                                text: root.settingsActionData.summary || "可编辑常用设置；算法阈值、风险规则和数据库结构不由本页修改。"
                                                color: "#8EA7C4"
                                                font.pixelSize: 12
                                                wrapMode: Text.WordWrap
                                            }
                                        }
                                    }
                                    GridLayout {
                                        Layout.fillWidth: true
                                        columns: root.compactViewport ? 2 : 4
                                        rowSpacing: 8
                                        columnSpacing: 8
                                        MiniBox { label: "工作区"; value: root.settingsData.workspaceRoot || "workspace"; accent: "#38BDF8" }
                                        MiniBox { label: "Agent"; value: root.settingsData.agentMode || "关闭"; accent: root.settingsData.agentEnabled ? "#22C55E" : "#94A3B8" }
                                        MiniBox { label: "API Key"; value: root.settingsData.apiKeyStatus || "未设置"; accent: root.settingsData.apiKeyConfigured ? "#22C55E" : "#FBBF24" }
                                        MiniBox { label: "NAV 降级"; value: root.settingsData.navMode || "关闭"; accent: root.settingsData.navEnabled ? "#FBBF24" : "#94A3B8" }
                                    }
                                }
                            }

                            SectionHeader { title: "基础设置"; actionText: ""; onActionClicked: {} }
                            SettingInput { id: settingsOutputInput; label: "输出目录"; text: root.settingsData.outputPath || "workspace/outputs" }
                            SettingToggle {
                                label: "NAV 降级"
                                checked: root.settingsNavEnabled
                                onToggled: root.settingsNavEnabled = checked
                            }
                            SettingToggle {
                                label: "非 GPS SigmaPhiF"
                                checked: root.settingsNonGpsEnabled
                                onToggled: root.settingsNonGpsEnabled = checked
                            }
                            Text { Layout.fillWidth: true; text: "RINEX 近似 SigmaPhiF 策略"; color: "#8EA7C4"; font.pixelSize: 12; wrapMode: Text.WordWrap }
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 8
                                OpsTab { text: "WARNING"; active: root.settingsRinexPolicy === "WARNING"; onClicked: root.settingsRinexPolicy = "WARNING" }
                                OpsTab { text: "BLOCK"; active: root.settingsRinexPolicy === "BLOCK"; onClicked: root.settingsRinexPolicy = "BLOCK" }
                            }

                            SectionHeader { title: "数据下载"; actionText: ""; onActionClicked: {} }
                            Text { Layout.fillWidth: true; text: "下载模式"; color: "#8EA7C4"; font.pixelSize: 12; wrapMode: Text.WordWrap }
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 8
                                OpsTab { text: "快速公开源"; active: root.settingsDownloadMode === "PUBLIC_FAST"; onClicked: root.settingsDownloadMode = "PUBLIC_FAST" }
                                OpsTab { text: "CDDIS 完整"; active: root.settingsDownloadMode === "CDDIS_FULL"; onClicked: root.settingsDownloadMode = "CDDIS_FULL" }
                            }
                            SettingToggle {
                                label: "启用 Earthdata / CDDIS 账号"
                                checked: root.settingsEarthdataEnabled
                                onToggled: root.settingsEarthdataEnabled = checked
                            }
                            SettingInput { id: settingsEarthdataUsernameInput; label: "Earthdata 用户名"; text: root.settingsData.earthdataUsername || "" }
                            SettingInput {
                                id: settingsEarthdataPasswordInput
                                label: "Earthdata 密码"
                                text: ""
                                echoMode: TextInput.Password
                                placeholderText: root.settingsData.earthdataPasswordConfigured ? "············" : "未配置，输入后保存"
                            }
                            KeyValue { label: "账号状态"; value: root.settingsData.earthdataStatus || "未启用" }
                            Text {
                                Layout.fillWidth: true
                                text: root.settingsData.earthdataPasswordConfigured ? "Earthdata 密码已保存；为安全起见不在界面回显。" : "尚未保存 Earthdata 密码。"
                                color: root.settingsData.earthdataPasswordConfigured ? "#8FD3FF" : "#FFB454"
                                font.pixelSize: 12
                                wrapMode: Text.WordWrap
                            }

                            SectionHeader { title: "分析参数"; actionText: ""; onActionClicked: {} }
                            GridLayout {
                                Layout.fillWidth: true
                                columns: 2
                                rowSpacing: 8
                                columnSpacing: 8
                                SettingInput { id: settingsCutoffInput; label: "截止高度角"; text: root.settingsData.cutoff || "30" }
                                SettingInput { id: settingsRotiWindowInput; label: "ROTI 窗口(min)"; text: root.settingsData.rotiWindow || "5" }
                                SettingInput { id: settingsSigmaWindowInput; label: "SigmaPhiF 窗口(min)"; text: root.settingsData.sigmaWindow || "5" }
                                SettingInput { id: settingsMinArcInput; label: "最小弧段历元"; text: root.settingsData.minArcEpochs || "10" }
                                SettingInput { id: settingsBwOrderInput; label: "Butterworth 阶数"; text: root.settingsData.butterworthOrder || "6" }
                                SettingInput { id: settingsBwLowInput; label: "Butterworth 低频"; text: root.settingsData.butterworthLow || "0.001" }
                                SettingInput { id: settingsBwHighInput; label: "Butterworth 高频"; text: root.settingsData.butterworthHigh || "0.015" }
                            }

                            DisclosureHeader {
                                title: "DIXSG 参数"
                                expanded: root.settingsDixsgOpen
                                onClicked: root.settingsDixsgOpen = !root.settingsDixsgOpen
                            }
                            GridLayout {
                                Layout.fillWidth: true
                                visible: root.settingsDixsgOpen
                                columns: 2
                                rowSpacing: 8
                                columnSpacing: 8
                                SettingInput { id: settingsDixsgLevelsInput; label: "敏感度级数"; text: root.settingsData.dixsgLevels || "8" }
                                SettingInput { id: settingsDixsgFirstInput; label: "首级距离"; text: root.settingsData.dixsgFirst || "50" }
                                SettingInput { id: settingsDixsgStepInput; label: "距离步长"; text: root.settingsData.dixsgStep || "50" }
                                SettingInput { id: settingsDixsgMaxDistanceInput; label: "最大距离(km)"; text: root.settingsData.dixsgMaxDistance || "1000" }
                                SettingInput { id: settingsDixsgGridInput; label: "网格大小(deg)"; text: root.settingsData.dixsgGridSize || "1.0" }
                                SettingInput { id: settingsDixsgLatInput; label: "纬度范围"; text: root.settingsData.dixsgLatRange || "-90,90" }
                                SettingInput { id: settingsDixsgLonInput; label: "经度范围"; text: root.settingsData.dixsgLonRange || "-180,180" }
                            }

                            DisclosureHeader {
                                title: "周跳与阈值"
                                expanded: root.settingsThresholdOpen
                                onClicked: root.settingsThresholdOpen = !root.settingsThresholdOpen
                            }
                            ColumnLayout {
                                Layout.fillWidth: true
                                visible: root.settingsThresholdOpen
                                spacing: 8
                                GridLayout {
                                    Layout.fillWidth: true
                                    columns: 2
                                    rowSpacing: 8
                                    columnSpacing: 8
                                    SettingInput { id: settingsCsWindowInput; label: "周跳窗口"; text: root.settingsData.cycleSlipWindow || "30" }
                                    SettingInput { id: settingsCsGfInput; label: "GF 阈值因子"; text: root.settingsData.cycleSlipGf || "4.0" }
                                    SettingInput { id: settingsCsHmwInput; label: "HMW 阈值因子"; text: root.settingsData.cycleSlipHmw || "5.0" }
                                    SettingInput { id: settingsCsMinObsInput; label: "统计最小观测"; text: root.settingsData.cycleSlipMinObs || "5" }
                                }
                                SettingTextArea {
                                    id: settingsThresholdInput
                                    label: "阈值配置 JSON"
                                    text: root.settingsData.thresholdPresetsText || "{}"
                                }
                            }

                            SectionHeader { title: "Copilot / Agent"; actionText: ""; onActionClicked: {} }
                            SettingToggle {
                                label: "启用受控 Agent"
                                checked: root.settingsAgentEnabled
                                onToggled: root.settingsAgentEnabled = checked
                            }
                            SettingInput { id: settingsProviderInput; label: "服务商"; text: root.settingsData.provider || "DeepSeek" }
                            SettingInput { id: settingsBaseUrlInput; label: "Base URL"; text: root.settingsData.baseUrl || "https://api.deepseek.com" }
                            SettingInput { id: settingsModelInput; label: "模型"; text: root.settingsData.model || "deepseek-v4-flash" }
                            SettingInput {
                                id: settingsApiKeyInput
                                label: "API Key"
                                text: ""
                                echoMode: TextInput.Password
                                placeholderText: root.settingsData.apiKeyConfigured ? "············" : "未配置，输入后保存"
                            }
                            SettingInput { id: settingsTimeoutInput; label: "超时秒数"; text: root.settingsData.timeout || "10" }
                            Text {
                                Layout.fillWidth: true
                                text: root.settingsData.apiKeyConfigured ? "API Key 已保存；为安全起见不在界面回显。" : "尚未保存 API Key。"
                                color: root.settingsData.apiKeyConfigured ? "#8FD3FF" : "#FFB454"
                                font.pixelSize: 12
                                wrapMode: Text.WordWrap
                            }
                            Text {
                                Layout.fillWidth: true
                                text: root.settingsData.safetyBoundary || "Copilot 只读解释与导航，不参与事件判定。"
                                color: "#FFB454"
                                font.pixelSize: 12
                                wrapMode: Text.WordWrap
                                lineHeight: 1.25
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 9
                                OpsAction { text: root.settingsBusy ? "保存中..." : "保存全部设置"; primary: true; enabled: !root.settingsBusy; onClicked: root.saveAllSettings() }
                                OpsAction { text: "恢复默认"; enabled: !root.settingsBusy; onClicked: workspace.resetSettingsToDefaults() }
                            }

                            SectionHeader { title: "只读边界"; actionText: ""; onActionClicked: {} }
                            KeyValue { label: "主程序"; value: root.settingsData.runtimeMode || "桌面端" }
                            KeyValue { label: "功能调用"; value: root.settingsData.serviceBoundary || "通过当前任务服务完成" }
                            KeyValue { label: "界面模式"; value: "任务工作区" }
                            Text {
                                Layout.fillWidth: true
                                text: (root.settingsData.algorithmBoundary || "算法、阈值、风险规则、区域融合规则不由本页修改。") + "\n" + (root.settingsData.databaseBoundary || "不修改数据库结构，不新增迁移。")
                                color: "#FFB454"
                                font.pixelSize: 12
                                wrapMode: Text.WordWrap
                                lineHeight: 1.25
                            }
                        }

                        Item { Layout.fillHeight: true }

                        Text {
                            Layout.fillWidth: true
                            visible: !(root.opsMode === "data" && root.dataMode === "preprocess")
                            text: root.opsModeHint()
                            color: "#768EA9"
                            font.pixelSize: 12
                            lineHeight: 1.25
                            wrapMode: Text.WordWrap
                        }
                    }
                }
            }
        }
    }
    }

    Rectangle {
        visible: root.deleteTaskConfirmOpen
        anchors.fill: parent
        color: Qt.rgba(0, 0, 0, 0.46)
        z: 45
        MouseArea { anchors.fill: parent; onClicked: root.deleteTaskConfirmOpen = false }

        Rectangle {
            width: Math.min(460, parent.width - 48)
            implicitHeight: confirmLayout.implicitHeight + 36
            anchors.centerIn: parent
            radius: 14
            color: "#081321"
            border.color: "#F97316"
            MouseArea { anchors.fill: parent }

            ColumnLayout {
                id: confirmLayout
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.margins: 18
                spacing: 12

                Text {
                    Layout.fillWidth: true
                    text: "确认删除分析任务"
                    color: "#FFE7D1"
                    font.pixelSize: 18
                    font.bold: true
                }
                Text {
                    Layout.fillWidth: true
                    text: root.deleteTaskName || root.deleteTaskId
                    color: "#EAF4FF"
                    font.pixelSize: 13
                    font.bold: true
                    elide: Text.ElideRight
                }
                Text {
                    Layout.fillWidth: true
                    text: "此操作会删除该分析运行的结果目录、子任务、日志和关联记录；不会删除项目或原始下载数据。"
                    color: "#BFD2E6"
                    font.pixelSize: 12
                    lineHeight: 1.25
                    wrapMode: Text.WordWrap
                }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 10
                    Button {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 38
                        text: "取消"
                        onClicked: root.deleteTaskConfirmOpen = false
                        contentItem: Text {
                            text: parent.text
                            color: "#CFE1F4"
                            font.pixelSize: 13
                            font.bold: true
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                        }
                        background: Rectangle {
                            radius: 9
                            color: "#0E2136"
                            border.color: "#1B4167"
                        }
                    }
                    Button {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 38
                        text: "确认删除"
                        onClicked: {
                            var id = root.deleteTaskId
                            root.deleteTaskConfirmOpen = false
                            workspace.deleteTask(id)
                        }
                        contentItem: Text {
                            text: parent.text
                            color: "#FFFFFF"
                            font.pixelSize: 13
                            font.bold: true
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                        }
                        background: Rectangle {
                            radius: 9
                            color: parent.down ? "#9A3412" : "#EA580C"
                            border.color: "#FB923C"
                        }
                    }
                }
            }
        }
    }

    component SectionHeader: RowLayout {
        id: sectionHeader
        property string title
        property string actionText
        signal actionClicked()
        Layout.fillWidth: true
        Text {
            Layout.fillWidth: true
            text: parent.title
            color: "#EAF4FF"
            font.pixelSize: 14
            font.bold: true
            elide: Text.ElideRight
        }
        Button {
            visible: sectionHeader.actionText.length > 0
            Layout.preferredWidth: 108
            Layout.preferredHeight: 30
            contentItem: Text {
                text: sectionHeader.actionText
                color: "#8FD3FF"
                font.pixelSize: 12
                font.bold: true
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
                elide: Text.ElideRight
            }
            background: Rectangle {
                radius: 8
                color: "#0D1B2E"
                border.color: "#1B5282"
            }
            onClicked: sectionHeader.actionClicked()
        }
    }

    component DisclosureHeader: Button {
        id: disclosureHeader
        property string title
        property bool expanded: false
        Layout.fillWidth: true
        Layout.preferredHeight: 38
        clip: true
        contentItem: RowLayout {
            anchors.leftMargin: 2
            anchors.rightMargin: 2
            spacing: 8
            Text {
                Layout.fillWidth: true
                text: disclosureHeader.title
                color: "#BFD2E6"
                font.pixelSize: 13
                font.bold: true
                elide: Text.ElideRight
                verticalAlignment: Text.AlignVCenter
            }
            Text {
                text: disclosureHeader.expanded ? "收起" : "展开"
                color: "#38BDF8"
                font.pixelSize: 12
                font.bold: true
                verticalAlignment: Text.AlignVCenter
            }
            Text {
                text: disclosureHeader.expanded ? "^" : "v"
                color: "#38BDF8"
                font.pixelSize: 16
                font.bold: true
                verticalAlignment: Text.AlignVCenter
            }
        }
        background: Rectangle {
            radius: 10
            color: disclosureHeader.hovered ? "#10243A" : "#0A1727"
            border.color: disclosureHeader.hovered ? "#1EA7FF" : "#173759"
        }
    }

    component EmptyHint: Rectangle {
        id: emptyHint
        property string text
        Layout.fillWidth: true
        Layout.preferredHeight: 44
        radius: 10
        color: "#0B1829"
        border.color: "#173759"
        clip: true
        Text {
            anchors.centerIn: parent
            width: parent.width - 24
            text: emptyHint.text
            color: "#7F99B6"
            font.pixelSize: 12
            elide: Text.ElideRight
            horizontalAlignment: Text.AlignHCenter
            maximumLineCount: 1
        }
    }

    component ConclusionCard: Rectangle {
        id: conclusionCard
        property string title
        property string body
        property bool ok: false
        Layout.fillWidth: true
        Layout.preferredHeight: Math.max(92, conclusionCardLayout.implicitHeight + 28)
        radius: 14
        color: ok ? "#092432" : "#102033"
        border.color: ok ? "#0F766E" : "#243B55"
        clip: true
        RowLayout {
            id: conclusionCardLayout
            anchors.fill: parent
            anchors.margins: 14
            spacing: 12
            Rectangle {
                Layout.preferredWidth: 42
                Layout.preferredHeight: 42
                radius: 21
                color: ok ? "#103E3A" : "#132A44"
                border.color: ok ? "#2DD4BF" : "#38BDF8"
                Text {
                    anchors.centerIn: parent
                    text: ok ? "✓" : "i"
                    color: ok ? "#A7F3D0" : "#8FD3FF"
                    font.pixelSize: 20
                    font.bold: true
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 6
                Text {
                    Layout.fillWidth: true
                    text: conclusionCard.title
                    color: "#EAF4FF"
                    font.pixelSize: 16
                    font.bold: true
                    wrapMode: Text.WordWrap
                }
                Text {
                    Layout.fillWidth: true
                    text: conclusionCard.body
                    color: "#AFC5DE"
                    font.pixelSize: 12
                    lineHeight: 1.25
                    wrapMode: Text.WordWrap
                }
            }
        }
    }

    component RecordRow: Rectangle {
        id: recordRow
        property string title
        property string meta
        property string tag
        property string subtag
        Layout.fillWidth: true
        Layout.preferredHeight: Math.max(58, recordRowLayout.implicitHeight + 20)
        radius: 10
        color: "#0E2136"
        border.color: "#1B4167"
        clip: true
        RowLayout {
            id: recordRowLayout
            anchors.fill: parent
            anchors.leftMargin: 12
            anchors.rightMargin: 12
            spacing: 10
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 4
                Text {
                    Layout.fillWidth: true
                    text: recordRow.title
                    color: "#EAF4FF"
                    font.pixelSize: 13
                    font.bold: true
                    wrapMode: Text.WordWrap
                }
                Text {
                    Layout.fillWidth: true
                    text: recordRow.meta
                    color: "#8EA7C4"
                    font.pixelSize: 11
                    wrapMode: Text.WordWrap
                }
            }
            ColumnLayout {
                Layout.preferredWidth: root.compactViewport ? 68 : 82
                spacing: 4
                Text {
                    Layout.fillWidth: true
                    text: recordRow.tag
                    color: "#38BDF8"
                    font.pixelSize: 12
                    font.bold: true
                    horizontalAlignment: Text.AlignRight
                    wrapMode: Text.WordWrap
                }
                Text {
                    Layout.fillWidth: true
                    text: recordRow.subtag
                    color: "#7F99B6"
                    font.pixelSize: 10
                    horizontalAlignment: Text.AlignRight
                    wrapMode: Text.WordWrap
                }
            }
        }
    }

    component ClickableRecordRow: RecordRow {
        property bool selected: false
        signal clicked()
        signal doubleClicked()
        border.color: selected ? "#38BDF8" : (mouseArea.containsMouse ? "#38BDF8" : "#1B4167")
        MouseArea {
            id: mouseArea
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: parent.clicked()
            onDoubleClicked: parent.doubleClicked()
        }
    }

    component ResultRecordRow: Rectangle {
        id: resultRecordRow
        property string metric
        property string station
        property string system
        property string sampling
        property string chain
        property string statusText
        property string missing
        property string mean
        property string p95
        property string quality
        property bool selected: false
        signal clicked()
        signal doubleClicked()
        Layout.fillWidth: true
        Layout.preferredHeight: root.compactViewport ? 86 : 74
        radius: 10
        color: selected ? "#102A44" : "#0E2136"
        border.color: selected ? "#38BDF8" : (resultMouseArea.containsMouse ? "#38BDF8" : "#1B4167")
        clip: true
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 12
            anchors.rightMargin: 12
            spacing: 10
            ColumnLayout {
                Layout.preferredWidth: root.compactViewport ? 108 : 128
                spacing: 4
                Text {
                    Layout.fillWidth: true
                    text: resultRecordRow.metric + " · " + resultRecordRow.station
                    color: "#EAF4FF"
                    font.pixelSize: 13
                    font.bold: true
                    elide: Text.ElideRight
                }
                Text {
                    Layout.fillWidth: true
                    text: resultRecordRow.system
                    color: "#8EA7C4"
                    font.pixelSize: 11
                    elide: Text.ElideRight
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 5
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 6
                    Text { Layout.fillWidth: true; text: "采样 " + resultRecordRow.sampling; color: "#BFD2E6"; font.pixelSize: 11; elide: Text.ElideRight }
                    Text { Layout.preferredWidth: 86; text: "链 " + resultRecordRow.chain; color: "#BFD2E6"; font.pixelSize: 11; horizontalAlignment: Text.AlignRight; elide: Text.ElideRight }
                }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 6
                    Text { Layout.preferredWidth: 88; text: "均值 " + resultRecordRow.mean; color: "#8EA7C4"; font.pixelSize: 10; elide: Text.ElideRight }
                    Text { Layout.preferredWidth: 82; text: "P95 " + resultRecordRow.p95; color: "#8EA7C4"; font.pixelSize: 10; elide: Text.ElideRight }
                    Text { Layout.fillWidth: true; text: resultRecordRow.quality; color: "#7F99B6"; font.pixelSize: 10; elide: Text.ElideRight }
                }
            }
            ColumnLayout {
                Layout.preferredWidth: root.compactViewport ? 72 : 86
                spacing: 5
                Text {
                    Layout.fillWidth: true
                    text: resultRecordRow.statusText
                    color: "#38BDF8"
                    font.pixelSize: 12
                    font.bold: true
                    horizontalAlignment: Text.AlignRight
                    elide: Text.ElideRight
                }
                Text {
                    Layout.fillWidth: true
                    text: "缺失 " + resultRecordRow.missing
                    color: "#FBBF24"
                    font.pixelSize: 10
                    horizontalAlignment: Text.AlignRight
                    elide: Text.ElideRight
                }
            }
        }
        MouseArea {
            id: resultMouseArea
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: resultRecordRow.clicked()
            onDoubleClicked: resultRecordRow.doubleClicked()
        }
    }

    component IntermediateRecordRow: Rectangle {
        id: intermediateRecordRow
        property string title
        property string step
        property string path
        property string tag
        property string statusText
        property string readStatus
        Layout.fillWidth: true
        Layout.preferredHeight: 66
        radius: 10
        color: "#0E2136"
        border.color: intermediateRecordRow.readStatus === "可读取" ? "#1B4167" : "#704A1D"
        clip: true
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 12
            anchors.rightMargin: 12
            spacing: 10
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 4
                Text { Layout.fillWidth: true; text: intermediateRecordRow.title; color: "#EAF4FF"; font.pixelSize: 13; font.bold: true; elide: Text.ElideRight }
                Text { Layout.fillWidth: true; text: "步骤 " + intermediateRecordRow.step + " · " + intermediateRecordRow.path; color: "#8EA7C4"; font.pixelSize: 11; elide: Text.ElideMiddle }
            }
            ColumnLayout {
                Layout.preferredWidth: root.compactViewport ? 72 : 86
                spacing: 4
                Text { Layout.fillWidth: true; text: intermediateRecordRow.tag; color: "#38BDF8"; font.pixelSize: 12; font.bold: true; horizontalAlignment: Text.AlignRight; elide: Text.ElideRight }
                Text { Layout.fillWidth: true; text: intermediateRecordRow.readStatus || intermediateRecordRow.statusText; color: intermediateRecordRow.readStatus === "可读取" ? "#7F99B6" : "#FBBF24"; font.pixelSize: 10; horizontalAlignment: Text.AlignRight; elide: Text.ElideRight }
            }
        }
    }

    component ResultComboBox: ComboBox {
        id: resultComboBox
        property string currentTextValue
        property string placeholder
        property bool defaultToFirst: false
        signal picked(string value)
        textRole: "text"
        valueRole: "text"
        Layout.preferredHeight: 40
        clip: true
        Component.onCompleted: syncIndex()
        onCurrentTextValueChanged: syncIndex()
        onModelChanged: syncIndex()
        onCountChanged: syncIndex()
        onActivated: {
            if (currentIndex >= 0) {
                resultComboBox.picked(currentText)
            }
        }
        function syncIndex() {
            if (!model || count <= 0) {
                return
            }
            if (currentTextValue) {
                for (var i = 0; i < count; ++i) {
                    if (textAt(i) === currentTextValue) {
                        currentIndex = i
                        return
                    }
                }
            }
            if (defaultToFirst && currentIndex < 0) {
                currentIndex = 0
            }
        }
        contentItem: Text {
            leftPadding: 12
            rightPadding: 28
            text: resultComboBox.currentText || resultComboBox.placeholder
            color: resultComboBox.currentText ? "#EAF4FF" : "#7890AB"
            font.pixelSize: 12
            font.bold: true
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }
        indicator: Text {
            x: resultComboBox.width - width - 10
            y: (resultComboBox.height - height) / 2
            text: "▾"
            color: "#8FD3FF"
            font.pixelSize: 13
            font.bold: true
        }
        background: Rectangle {
            radius: 9
            color: resultComboBox.down ? "#123A63" : "#0E2136"
            border.color: resultComboBox.activeFocus ? "#38BDF8" : "#1B4167"
        }
        delegate: ItemDelegate {
            width: resultComboBox.width
            height: 34
            contentItem: Text {
                text: model.text
                color: "#EAF4FF"
                font.pixelSize: 12
                elide: Text.ElideRight
                verticalAlignment: Text.AlignVCenter
            }
            background: Rectangle {
                color: highlighted ? "#123A63" : "#0A1727"
            }
        }
        popup: Popup {
            y: resultComboBox.height + 4
            width: resultComboBox.width
            implicitHeight: Math.min(contentItem.implicitHeight, 220)
            padding: 2
            contentItem: ListView {
                clip: true
                implicitHeight: contentHeight
                model: resultComboBox.popup.visible ? resultComboBox.delegateModel : null
                currentIndex: resultComboBox.highlightedIndex
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
            }
            background: Rectangle {
                radius: 9
                color: "#081321"
                border.color: "#1B4167"
            }
        }
    }

    component ResultStatBox: Rectangle {
        id: resultStatBox
        property string label
        property string value
        property string accent: "#38BDF8"
        Layout.fillWidth: true
        Layout.preferredHeight: Math.max(52, resultStatLayout.implicitHeight + 12)
        radius: 10
        color: "#091828"
        border.color: "#153A5E"
        clip: true
        ColumnLayout {
            id: resultStatLayout
            anchors.fill: parent
            anchors.leftMargin: 12
            anchors.rightMargin: 12
            anchors.topMargin: 6
            anchors.bottomMargin: 5
            spacing: 1
            Text {
                Layout.fillWidth: true
                text: resultStatBox.value
                color: resultStatBox.accent
                font.pixelSize: 24
                font.bold: true
                wrapMode: Text.WordWrap
            }
            Text {
                Layout.fillWidth: true
                text: resultStatBox.label
                color: "#8EA7C4"
                font.pixelSize: 11
                wrapMode: Text.WordWrap
            }
        }
    }

    component CompactResultMeta: Rectangle {
        id: compactResultMeta
        property string label
        property string value
        property string accent: "#EAF4FF"
        Layout.fillWidth: true
        Layout.preferredHeight: Math.max(54, metaLayout.implicitHeight + 16)
        radius: 10
        color: "#0B1A2B"
        border.color: "#173759"
        clip: true
        RowLayout {
            id: metaLayout
            anchors.fill: parent
            anchors.leftMargin: 11
            anchors.rightMargin: 11
            spacing: 8
            Text {
                Layout.preferredWidth: 52
                text: compactResultMeta.label
                color: "#8EA7C4"
                font.pixelSize: 12
                verticalAlignment: Text.AlignVCenter
                wrapMode: Text.WordWrap
            }
            Text {
                Layout.fillWidth: true
                text: compactResultMeta.value
                color: compactResultMeta.accent
                font.pixelSize: String(compactResultMeta.value).length > 14 ? 11 : 13
                font.bold: true
                horizontalAlignment: Text.AlignRight
                verticalAlignment: Text.AlignVCenter
                wrapMode: Text.WordWrap
                lineHeight: 1.12
            }
        }
    }

    component MetricDistributionRow: Rectangle {
        id: metricDistributionRow
        property string metric
        property string countText
        property real ratio: 0
        Layout.fillWidth: true
        Layout.preferredHeight: 42
        radius: 10
        color: "#0A1727"
        border.color: "#173759"
        clip: true
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 12
            anchors.rightMargin: 12
            spacing: 10
            Text {
                Layout.preferredWidth: 86
                text: metricDistributionRow.metric
                color: "#EAF4FF"
                font.pixelSize: 13
                font.bold: true
                elide: Text.ElideRight
            }
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 8
                radius: 4
                color: "#10243A"
                Rectangle {
                    anchors.left: parent.left
                    anchors.top: parent.top
                    anchors.bottom: parent.bottom
                    width: Math.max(4, parent.width * Math.max(0, Math.min(1, metricDistributionRow.ratio)))
                    radius: 4
                    color: "#38BDF8"
                }
            }
            Text {
                Layout.preferredWidth: 48
                text: metricDistributionRow.countText
                color: "#8EA7C4"
                font.pixelSize: 12
                horizontalAlignment: Text.AlignRight
                elide: Text.ElideRight
            }
        }
    }

    component EvidenceMiniRow: Rectangle {
        id: evidenceMiniRow
        property string title
        property string meta
        property string tag
        Layout.fillWidth: true
        Layout.preferredHeight: 34
        radius: 8
        color: "#0E2136"
        border.color: "#1B4167"
        clip: true
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 9
            anchors.rightMargin: 9
            spacing: 8
            Text {
                Layout.fillWidth: true
                text: evidenceMiniRow.title
                color: "#EAF4FF"
                font.pixelSize: 11
                font.bold: true
                elide: Text.ElideRight
            }
            Text {
                Layout.preferredWidth: 58
                text: evidenceMiniRow.tag
                color: "#38BDF8"
                font.pixelSize: 10
                font.bold: true
                horizontalAlignment: Text.AlignRight
                elide: Text.ElideRight
            }
        }
        ToolTip.visible: hoverArea.containsMouse && evidenceMiniRow.meta.length > 0
        ToolTip.text: evidenceMiniRow.meta
        MouseArea {
            id: hoverArea
            anchors.fill: parent
            hoverEnabled: true
            acceptedButtons: Qt.NoButton
        }
    }

    component StepCard: Rectangle {
        id: stepCard
        property string indexText
        property string title
        property string body
        property bool good: false
        Layout.fillWidth: true
        Layout.preferredHeight: Math.max(66, stepCardLayout.implicitHeight + 24)
        radius: 12
        color: stepCard.good ? "#0B2430" : "#0E2136"
        border.color: stepCard.good ? "#146B68" : "#1B4167"
        clip: true
        RowLayout {
            id: stepCardLayout
            anchors.fill: parent
            anchors.margins: 12
            spacing: 12
            Rectangle {
                Layout.preferredWidth: 34
                Layout.preferredHeight: 34
                radius: 17
                color: stepCard.good ? "#0F3D3B" : "#123A63"
                border.color: stepCard.good ? "#2DD4BF" : "#1EA7FF"
                Text {
                    anchors.centerIn: parent
                    text: stepCard.indexText
                    color: stepCard.good ? "#A7F3D0" : "#EAF4FF"
                    font.pixelSize: 14
                    font.bold: true
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 4
                Text {
                    Layout.fillWidth: true
                    text: stepCard.title
                    color: "#EAF4FF"
                    font.pixelSize: 13
                    font.bold: true
                    wrapMode: Text.WordWrap
                }
                Text {
                    Layout.fillWidth: true
                    text: stepCard.body
                    color: "#8EA7C4"
                    font.pixelSize: 11
                    wrapMode: Text.WordWrap
                    lineHeight: 1.2
                }
            }
        }
    }

    component KeyValue: Rectangle {
        id: keyValue
        property string label
        property string value
        Layout.fillWidth: true
        Layout.preferredHeight: Math.max(36, keyValueRow.implicitHeight + 16)
        radius: 8
        color: "#091828"
        border.color: "#132B45"
        clip: true
        RowLayout {
            id: keyValueRow
            anchors.fill: parent
            anchors.leftMargin: 12
            anchors.rightMargin: 12
            spacing: 10
            Text {
                Layout.preferredWidth: root.compactViewport ? 78 : 92
                text: keyValue.label
                color: "#8EA7C4"
                font.pixelSize: 12
                wrapMode: Text.WordWrap
            }
            Text {
                Layout.fillWidth: true
                text: keyValue.value
                color: "#EAF4FF"
                font.pixelSize: 12
                font.bold: true
                horizontalAlignment: Text.AlignRight
                wrapMode: Text.WordWrap
                lineHeight: 1.2
            }
        }
    }

    component SettingInput: Rectangle {
        id: settingInput
        property string label
        property alias text: field.text
        property int echoMode: TextInput.Normal
        property string placeholderText: ""
        Layout.fillWidth: true
        Layout.preferredHeight: Math.max(58, settingInputLayout.implicitHeight + 14)
        radius: 10
        color: "#0E2136"
        border.color: field.activeFocus ? "#38BDF8" : "#1B4167"
        clip: true
        ColumnLayout {
            id: settingInputLayout
            anchors.fill: parent
            anchors.leftMargin: 12
            anchors.rightMargin: 12
            anchors.topMargin: 7
            anchors.bottomMargin: 7
            spacing: 4
            Text {
                Layout.fillWidth: true
                text: settingInput.label
                color: "#8EA7C4"
                font.pixelSize: 11
                wrapMode: Text.WordWrap
                maximumLineCount: 2
            }
            Item {
                Layout.fillWidth: true
                Layout.preferredHeight: 20
                Text {
                    anchors.fill: parent
                    text: settingInput.placeholderText
                    visible: field.text.length === 0 && !field.activeFocus && settingInput.placeholderText.length > 0
                    color: "#5F7895"
                    font.pixelSize: settingInput.placeholderText.indexOf("·") >= 0 ? 20 : 13
                    font.bold: settingInput.placeholderText.indexOf("·") >= 0
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                }
                TextInput {
                    id: field
                    anchors.fill: parent
                    color: "#EAF4FF"
                    selectionColor: "#1EA7FF"
                    selectedTextColor: "#FFFFFF"
                    font.pixelSize: 13
                    echoMode: settingInput.echoMode
                    clip: true
                }
            }
        }
    }

    component SettingTextArea: Rectangle {
        id: settingTextArea
        property string label
        property alias text: field.text
        Layout.fillWidth: true
        Layout.preferredHeight: 150
        radius: 10
        color: "#0E2136"
        border.color: field.activeFocus ? "#38BDF8" : "#1B4167"
        clip: true
        ColumnLayout {
            anchors.fill: parent
            anchors.leftMargin: 12
            anchors.rightMargin: 12
            anchors.topMargin: 8
            anchors.bottomMargin: 8
            spacing: 6
            Text {
                Layout.fillWidth: true
                text: settingTextArea.label
                color: "#8EA7C4"
                font.pixelSize: 11
                wrapMode: Text.WordWrap
            }
            TextArea {
                id: field
                Layout.fillWidth: true
                Layout.fillHeight: true
                color: "#EAF4FF"
                selectionColor: "#1EA7FF"
                selectedTextColor: "#FFFFFF"
                font.pixelSize: 12
                wrapMode: TextEdit.WrapAnywhere
                background: null
            }
        }
    }

    component SettingToggle: Rectangle {
        id: settingToggle
        property string label
        property bool checked: false
        signal toggled(bool checked)
        Layout.fillWidth: true
        Layout.preferredHeight: Math.max(42, settingToggleLayout.implicitHeight + 16)
        radius: 10
        color: "#0E2136"
        border.color: "#1B4167"
        clip: true
        RowLayout {
            id: settingToggleLayout
            anchors.fill: parent
            anchors.leftMargin: 12
            anchors.rightMargin: 12
            spacing: 10
            Text {
                Layout.fillWidth: true
                text: settingToggle.label
                color: "#EAF4FF"
                font.pixelSize: 13
                font.bold: true
                wrapMode: Text.WordWrap
                maximumLineCount: 2
            }
            Rectangle {
                Layout.preferredWidth: 44
                Layout.preferredHeight: 24
                radius: 12
                color: settingToggle.checked ? "#0F766E" : "#23354D"
                border.color: settingToggle.checked ? "#2DD4BF" : "#52657D"
                Rectangle {
                    width: 18
                    height: 18
                    radius: 9
                    y: 3
                    x: settingToggle.checked ? parent.width - width - 3 : 3
                    color: "#EAF4FF"
                    Behavior on x { NumberAnimation { duration: 120 } }
                }
            }
        }
        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.PointingHandCursor
            onClicked: {
                settingToggle.checked = !settingToggle.checked
                settingToggle.toggled(settingToggle.checked)
            }
        }
    }

    component PlannerInput: Rectangle {
        id: plannerInput
        property string label
        property alias text: input.text
        Layout.fillWidth: true
        Layout.preferredHeight: 54
        radius: 10
        color: "#0E2136"
        border.color: input.activeFocus ? "#38BDF8" : "#1B4167"
        clip: true
        ColumnLayout {
            anchors.fill: parent
            anchors.leftMargin: 12
            anchors.rightMargin: 12
            anchors.topMargin: 7
            anchors.bottomMargin: 7
            spacing: 3
            Text {
                Layout.fillWidth: true
                text: plannerInput.label
                color: "#8EA7C4"
                font.pixelSize: 11
                elide: Text.ElideRight
            }
            TextInput {
                id: input
                Layout.fillWidth: true
                color: "#EAF4FF"
                selectionColor: "#1EA7FF"
                selectedTextColor: "#FFFFFF"
                font.pixelSize: 13
                inputMask: "0000-00-00"
                clip: true
            }
        }
    }

    component ProductPill: Rectangle {
        id: productPill
        property string text
        property bool checked: false
        signal toggled(bool checked)
        width: Math.min(150, Math.max(62, label.implicitWidth + 28))
        height: 32
        radius: 9
        color: checked ? "#123A63" : "#0B1829"
        border.color: checked ? "#1EA7FF" : "#1B4167"
        clip: true
        Text {
            id: label
            anchors.centerIn: parent
            width: parent.width - 16
            text: productPill.text
            color: productPill.checked ? "#EAF4FF" : "#8EA7C4"
            font.pixelSize: 12
            font.bold: productPill.checked
            horizontalAlignment: Text.AlignHCenter
            elide: Text.ElideRight
        }
        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.PointingHandCursor
            onClicked: {
                productPill.checked = !productPill.checked
                productPill.toggled(productPill.checked)
            }
        }
    }

    component ChoicePill: Rectangle {
        id: choicePill
        property string text
        property bool active: false
        signal picked()
        width: Math.min(150, Math.max(62, label.implicitWidth + 28))
        height: 32
        radius: 9
        color: active ? "#123A63" : "#0B1829"
        border.color: active ? "#1EA7FF" : "#1B4167"
        clip: true
        Text {
            id: label
            anchors.centerIn: parent
            width: parent.width - 16
            text: choicePill.text
            color: choicePill.active ? "#EAF4FF" : "#8EA7C4"
            font.pixelSize: 12
            font.bold: choicePill.active
            horizontalAlignment: Text.AlignHCenter
            elide: Text.ElideRight
        }
        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.PointingHandCursor
            onClicked: choicePill.picked()
        }
    }

    component OpsTab: Button {
        property bool active: false
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        Layout.preferredWidth: 1
        Layout.preferredHeight: 36
        clip: true
        contentItem: Text {
            text: parent.text
            color: parent.active ? "#EAF4FF" : "#8EA7C4"
            font.pixelSize: 13
            font.bold: parent.active
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }
        background: Rectangle {
            radius: 9
            color: parent.active ? "#123A63" : "#0B1829"
            border.color: parent.active ? "#1EA7FF" : "#1B4167"
        }
    }

    component OpsAction: Button {
        property string hintText: ""
        property bool primary: false
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        Layout.preferredWidth: 1
        Layout.preferredHeight: root.compactViewport ? 42 : 46
        clip: true
        hoverEnabled: true
        contentItem: RowLayout {
            spacing: 10
            Rectangle {
                Layout.preferredWidth: 24
                Layout.preferredHeight: 24
                radius: 12
                color: parent.parent.primary ? "#1EA7FF" : "#102033"
                border.color: parent.parent.primary ? "#57C7FF" : "#2A4A68"
                Text {
                    anchors.centerIn: parent
                    text: ">"
                    color: parent.parent.parent.primary ? "#06111F" : "#8EA7C4"
                    font.pixelSize: 13
                    font.bold: true
                }
            }
            Text {
                Layout.fillWidth: true
                text: parent.parent.text
                color: parent.parent.primary ? "#EAF4FF" : "#BFD2E6"
                font.pixelSize: 14
                font.bold: parent.parent.primary
                elide: Text.ElideRight
                verticalAlignment: Text.AlignVCenter
            }
            Text {
                visible: parent.parent.hintText.length > 0
                text: parent.parent.hintText
                color: parent.parent.primary ? "#CFFAFE" : "#7EA1C3"
                font.pixelSize: 11
                font.bold: parent.parent.primary
                elide: Text.ElideRight
                Layout.maximumWidth: 72
            }
        }
        background: Rectangle {
            radius: 10
            color: parent.down ? "#123A63" : (parent.primary ? "#155AA0" : "#0B1A2B")
            border.color: parent.enabled ? (parent.hovered ? "#2B5E83" : (parent.primary ? "#1EA7FF" : "#1C3854")) : "#132B45"
            opacity: parent.enabled ? 1 : 0.55
        }
    }

    component HeaderButton: Button {
        property int widthValue: 120
        Layout.preferredWidth: widthValue
        Layout.preferredHeight: 38
        clip: true
        contentItem: Text {
            text: parent.text
            color: "#CFE1F4"
            font.pixelSize: 13
            font.bold: true
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }
        background: Rectangle {
            radius: 9
            color: "#0E1D31"
            border.color: "#254866"
        }
    }

    component PrimaryButton: Button {
        Layout.preferredWidth: 120
        Layout.preferredHeight: 38
        clip: true
        contentItem: Text {
            text: parent.text
            color: "#FFFFFF"
            font.pixelSize: 13
            font.bold: true
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
            maximumLineCount: 1
        }
        background: Rectangle {
            radius: 9
            color: "#168BFF"
            border.color: "#38BDF8"
        }
    }

    component InspectorModeButton: Button {
        property bool active: false
        Layout.preferredWidth: 98
        Layout.preferredHeight: 34
        leftPadding: 14
        rightPadding: 14
        hoverEnabled: true
        clip: true
        contentItem: Text {
            text: parent.text
            color: parent.active ? "#061524" : "#EAF4FF"
            font.pixelSize: 13
            font.bold: true
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
            maximumLineCount: 1
        }
        background: Rectangle {
            radius: 10
            color: parent.active
                   ? (parent.down ? "#1DB9D1" : "#2ED4EA")
                   : (parent.down ? "#123B5E" : (parent.hovered ? "#102F4D" : "#0D2238"))
            border.width: 1
            border.color: parent.active
                          ? "#7BE9F5"
                          : (parent.hovered ? "#35BDF8" : "#2B6B9A")
            Rectangle {
                anchors.fill: parent
                anchors.margins: 1
                radius: 9
                color: "transparent"
                border.width: parent.parent.active ? 0 : 1
                border.color: parent.parent.hovered ? "#1E7AAE" : "#163F63"
                opacity: parent.parent.active ? 0 : 0.7
            }
        }
    }

    component Badge: Rectangle {
        property string text
        property string colorValue: "#38BDF8"
        property string borderValue: "#38BDF8"
        Layout.preferredWidth: Math.max(72, label.implicitWidth + 22)
        Layout.preferredHeight: 28
        radius: 14
        color: Qt.rgba(0, 0, 0, 0.16)
        border.color: borderValue
        clip: true
        Text {
            id: label
            anchors.centerIn: parent
            width: parent.width - 14
            text: parent.text
            color: parent.colorValue
            font.pixelSize: 12
            font.bold: true
            horizontalAlignment: Text.AlignHCenter
            elide: Text.ElideRight
        }
    }

    component CopilotActionRow: Rectangle {
        id: copilotActionRow
        property string title
        property string summary
        property string level: "L1"
        property bool actionEnabled: true
        signal triggered()
        Layout.fillWidth: true
        Layout.preferredHeight: 48
        radius: 10
        opacity: actionEnabled ? 1 : 0.55
        color: mouseArea.containsMouse && actionEnabled ? "#123A63" : "#0E2136"
        border.color: mouseArea.containsMouse && actionEnabled ? "#38BDF8" : "#1B4167"
        clip: true
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 10
            anchors.rightMargin: 10
            spacing: 9
            Rectangle {
                Layout.preferredWidth: 28
                Layout.preferredHeight: 28
                radius: 10
                color: "#0A1727"
                border.color: "#1EA7FF"
                Text {
                    anchors.centerIn: parent
                    text: copilotActionRow.level
                    color: "#8FD3FF"
                    font.pixelSize: 10
                    font.bold: true
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2
                Text {
                    Layout.fillWidth: true
                    text: copilotActionRow.title
                    color: "#EAF4FF"
                    font.pixelSize: 12
                    font.bold: true
                    elide: Text.ElideRight
                }
                Text {
                    Layout.fillWidth: true
                    text: copilotActionRow.summary
                    color: "#8EA7C4"
                    font.pixelSize: 10
                    elide: Text.ElideRight
                }
            }
            Text {
                text: ">"
                color: "#57C7FF"
                font.pixelSize: 14
                font.bold: true
            }
        }
        MouseArea {
            id: mouseArea
            anchors.fill: parent
            hoverEnabled: true
            enabled: copilotActionRow.actionEnabled
            cursorShape: Qt.PointingHandCursor
            onClicked: copilotActionRow.triggered()
        }
    }

    component CopilotChip: Button {
        Layout.fillWidth: true
        Layout.preferredHeight: 30
        clip: true
        contentItem: Text {
            text: parent.text
            color: "#8FD3FF"
            font.pixelSize: 12
            font.bold: true
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }
        background: Rectangle {
            radius: 15
            color: "#0A1727"
            border.color: "#1B5282"
        }
    }

    component ModeButton: Button {
        property bool active: false
        Layout.fillWidth: true
        Layout.preferredHeight: 34
        hoverEnabled: true
        contentItem: Text {
            text: parent.text
            color: parent.active ? "#061524" : "#CFE1F4"
            font.pixelSize: 13
            font.bold: true
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }
        background: Rectangle {
            radius: 9
            color: parent.active ? "#2ED4EA" : (parent.hovered ? "#102F4D" : "#0D2238")
            border.color: parent.active ? "#7BE9F5" : "#2B6B9A"
        }
    }

    component LayerToggle: Item {
        id: layerToggle
        property string label
        property bool checked: true
        property bool enabled: true
        signal toggled(bool checked)
        Layout.fillWidth: true
        Layout.preferredHeight: 22
        opacity: enabled ? 1 : 0.45

        RowLayout {
            anchors.fill: parent
            spacing: 9
            Rectangle {
                Layout.preferredWidth: 15
                Layout.preferredHeight: 15
                radius: 4
                color: layerToggle.checked ? "#168BFF" : "transparent"
                border.color: layerToggle.checked ? "#57C7FF" : "#52657D"
                Text {
                    anchors.centerIn: parent
                    visible: layerToggle.checked
                    text: "✓"
                    color: "#FFFFFF"
                    font.pixelSize: 10
                    font.bold: true
                }
            }
            Text {
                Layout.fillWidth: true
                text: layerToggle.label
                color: "#D0E0F2"
                font.pixelSize: 13
                elide: Text.ElideRight
            }
        }

        MouseArea {
            anchors.fill: parent
            enabled: layerToggle.enabled
            cursorShape: Qt.PointingHandCursor
            onClicked: {
                layerToggle.checked = !layerToggle.checked
                layerToggle.toggled(layerToggle.checked)
            }
        }
    }

    component LegendDot: RowLayout {
        property string label
        property string colorValue
        spacing: 7
        Rectangle { Layout.preferredWidth: 8; Layout.preferredHeight: 8; radius: 4; color: colorValue }
        Text { Layout.maximumWidth: 120; text: label; color: "#9CB3CD"; font.pixelSize: 12; elide: Text.ElideRight }
    }

    component StatBox: Rectangle {
        id: statBox
        property string label
        property string value
        property string accent
        Layout.fillWidth: true
        Layout.preferredHeight: Math.max(78, statBoxLayout.implicitHeight + 16)
        radius: 10
        color: "#0E2136"
        border.color: "#1B4167"
        clip: true
        ColumnLayout {
            id: statBoxLayout
            anchors.fill: parent
            anchors.leftMargin: 8
            anchors.rightMargin: 8
            anchors.topMargin: 8
            anchors.bottomMargin: 8
            spacing: 3
            Text {
                Layout.fillWidth: true
                text: statBox.value
                color: statBox.accent
                font.pixelSize: String(statBox.value).length > 8 ? 17 : 24
                font.bold: true
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignBottom
                wrapMode: Text.WordWrap
            }
            Text {
                Layout.fillWidth: true
                text: statBox.label
                color: "#8EA7C4"
                font.pixelSize: 12
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignTop
                wrapMode: Text.WordWrap
            }
        }
    }

    component ProgressMeter: Rectangle {
        id: progressMeter
        property string title
        property string statusText
        property real ratio: 0
        property string accent: "#38BDF8"
        Layout.fillWidth: true
        Layout.preferredHeight: 78
        radius: 11
        color: "#0E2136"
        border.color: "#1B5282"
        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 12
            spacing: 8
            RowLayout {
                Layout.fillWidth: true
                spacing: 10
                Text {
                    Layout.fillWidth: true
                    text: progressMeter.title
                    color: "#EAF4FF"
                    font.pixelSize: 14
                    font.bold: true
                    elide: Text.ElideRight
                }
                Text {
                    text: progressMeter.statusText
                    color: progressMeter.accent
                    font.pixelSize: 12
                    font.bold: true
                    elide: Text.ElideRight
                    Layout.maximumWidth: 150
                }
            }
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 8
                radius: 4
                color: "#18324E"
                Rectangle {
                    width: parent.width * Math.max(0, Math.min(1, progressMeter.ratio))
                    height: parent.height
                    radius: 4
                    color: progressMeter.accent
                    Behavior on width { NumberAnimation { duration: 180 } }
                }
            }
        }
    }

    component PreprocessSkyPreview: Rectangle {
        id: skyPreview
        property string station: "-"
        property string systemName: "GPS"
        property real supportRatio: 0
        property string orbitLabel: "-"
        property bool realSkyAvailable: false
        property var skyPoints: []
        property var skyTracks: []
        Layout.preferredHeight: root.compactViewport ? 235 : 260
        radius: 12
        color: "#07111F"
        border.color: "#1B4167"
        clip: true
        onStationChanged: skyCanvas.requestPaint()
        onSystemNameChanged: skyCanvas.requestPaint()
        onSupportRatioChanged: skyCanvas.requestPaint()
        onRealSkyAvailableChanged: skyCanvas.requestPaint()
        onSkyPointsChanged: skyCanvas.requestPaint()
        onSkyTracksChanged: skyCanvas.requestPaint()

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 10
            spacing: 8
            RowLayout {
                Layout.fillWidth: true
                Text {
                    Layout.fillWidth: true
                    text: skyPreview.realSkyAvailable ? "天空图" : "天空图状态"
                    color: "#EAF4FF"
                    font.pixelSize: 13
                    font.bold: true
                    elide: Text.ElideRight
                }
                Text {
                    text: skyPreview.station + " · " + skyPreview.systemName
                    color: "#8FD3FF"
                    font.pixelSize: 11
                    elide: Text.ElideRight
                    Layout.maximumWidth: 120
                }
            }
            Canvas {
                id: skyCanvas
                Layout.fillWidth: true
                Layout.fillHeight: true
                onPaint: {
                    var ctx = getContext("2d")
                    ctx.clearRect(0, 0, width, height)
                    var cx = width * 0.5
                    var cy = height * 0.52
                    var radius = Math.min(width, height) * 0.47
                    ctx.strokeStyle = "rgba(56,189,248,0.28)"
                    ctx.lineWidth = 1
                    for (var r = 1; r <= 3; ++r) {
                        ctx.beginPath()
                        ctx.arc(cx, cy, radius * r / 3, 0, Math.PI * 2)
                        ctx.stroke()
                    }
                    for (var a = 0; a < 8; ++a) {
                        var angle = a * Math.PI / 4
                        ctx.beginPath()
                        ctx.moveTo(cx, cy)
                        ctx.lineTo(cx + Math.cos(angle) * radius, cy + Math.sin(angle) * radius)
                        ctx.stroke()
                    }
                    ctx.fillStyle = "#8EA7C4"
                    ctx.font = "10px sans-serif"
                    ctx.textAlign = "center"
                    ctx.fillText("N", cx, cy - radius - 6)
                    ctx.fillText("E", cx + radius + 8, cy + 3)
                    ctx.fillText("S", cx, cy + radius + 14)
                    ctx.fillText("W", cx - radius - 8, cy + 3)

                    if (!skyPreview.realSkyAvailable) {
                        ctx.fillStyle = "#FBBF24"
                        ctx.font = "12px sans-serif"
                        ctx.textAlign = "center"
                        ctx.fillText("接口未提供", cx, cy - 4)
                        ctx.fillStyle = "#8EA7C4"
                        ctx.font = "10px sans-serif"
                        ctx.fillText("真实方位角/高度角序列", cx, cy + 13)
                        return
                    }

                    function skyXY(point) {
                        var az = Number(point.az || 0) * Math.PI / 180
                        var el = Math.max(0, Math.min(90, Number(point.el || 0)))
                        var rr = radius * (1 - el / 90)
                        return { "x": cx + Math.sin(az) * rr, "y": cy - Math.cos(az) * rr }
                    }

                    var palette = ["#2DD4BF", "#38BDF8", "#60A5FA", "#A78BFA", "#FBBF24", "#FB7185"]
                    var tracks = skyPreview.skyTracks || []
                    if (tracks.length > 0) {
                        for (var t = 0; t < tracks.length; ++t) {
                            var track = tracks[t]
                            var trackPoints = track.points || []
                            if (trackPoints.length < 2) {
                                continue
                            }
                            ctx.strokeStyle = palette[t % palette.length]
                            ctx.lineWidth = 1.5
                            ctx.globalAlpha = 0.74
                            ctx.beginPath()
                            for (var p = 0; p < trackPoints.length; ++p) {
                                var pos = skyXY(trackPoints[p])
                                if (p === 0) {
                                    ctx.moveTo(pos.x, pos.y)
                                } else {
                                    ctx.lineTo(pos.x, pos.y)
                                }
                            }
                            ctx.stroke()
                            ctx.globalAlpha = 1
                            var lastPos = skyXY(trackPoints[trackPoints.length - 1])
                            ctx.fillStyle = palette[t % palette.length]
                            ctx.beginPath()
                            ctx.arc(lastPos.x, lastPos.y, 2.8, 0, Math.PI * 2)
                            ctx.fill()
                            if (t < 8) {
                                ctx.fillStyle = "#BFD2E6"
                                ctx.font = "9px sans-serif"
                                ctx.textAlign = "left"
                                ctx.fillText(track.sat || "", lastPos.x + 5, lastPos.y - 4)
                            }
                        }
                        return
                    }

                    var points = skyPreview.skyPoints || []
                    for (var i = 0; i < points.length; ++i) {
                        var point = points[i]
                        var xy = skyXY(point)
                        ctx.fillStyle = i % 3 === 0 ? "#2DD4BF" : "#38BDF8"
                        ctx.beginPath()
                        ctx.arc(xy.x, xy.y, 3.2, 0, Math.PI * 2)
                        ctx.fill()
                        if (i < 10) {
                            ctx.fillStyle = "#BFD2E6"
                            ctx.font = "9px sans-serif"
                            ctx.textAlign = "left"
                            ctx.fillText(point.sat || "", xy.x + 5, xy.y - 4)
                        }
                    }
                }
            }
            Text {
                Layout.fillWidth: true
                text: skyPreview.realSkyAvailable ? skyPreview.orbitLabel : "当前只展示文件覆盖状态，不伪造卫星位置。"
                color: "#8EA7C4"
                font.pixelSize: 11
                elide: Text.ElideRight
            }
        }
    }

    component PreprocessSupportChart: Rectangle {
        id: supportChart
        property real obsRatio: 0
        property real orbitRatio: 0
        property real clockRatio: 0
        property string supportPercent: "0%"
        Layout.preferredHeight: 180
        radius: 12
        color: "#07111F"
        border.color: "#1B4167"
        clip: true
        onObsRatioChanged: supportCanvas.requestPaint()
        onOrbitRatioChanged: supportCanvas.requestPaint()
        onClockRatioChanged: supportCanvas.requestPaint()
        onSupportPercentChanged: supportCanvas.requestPaint()

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 10
            spacing: 8
            RowLayout {
                Layout.fillWidth: true
                Text {
                    Layout.fillWidth: true
                    text: "观测支持度"
                    color: "#EAF4FF"
                    font.pixelSize: 13
                    font.bold: true
                    elide: Text.ElideRight
                }
                Text {
                    text: supportChart.supportPercent
                    color: "#22D3EE"
                    font.pixelSize: 16
                    font.bold: true
                }
            }
            Canvas {
                id: supportCanvas
                Layout.fillWidth: true
                Layout.fillHeight: true
                onPaint: {
                    var ctx = getContext("2d")
                    ctx.clearRect(0, 0, width, height)
                    var labels = ["OBS", "ORB", "CLK"]
                    var values = [
                        Math.max(0, Math.min(1, supportChart.obsRatio)),
                        Math.max(0, Math.min(1, supportChart.orbitRatio)),
                        Math.max(0, Math.min(1, supportChart.clockRatio))
                    ]
                    var colors = ["#22D3EE", "#38BDF8", "#14B8A6"]
                    var barH = Math.max(12, height / 7)
                    for (var i = 0; i < 3; ++i) {
                        var y = 18 + i * (barH + 18)
                        ctx.fillStyle = "#10243A"
                        ctx.fillRect(44, y, width - 58, barH)
                        ctx.fillStyle = colors[i]
                        ctx.fillRect(44, y, (width - 58) * values[i], barH)
                        ctx.fillStyle = "#9CB3CD"
                        ctx.font = "11px sans-serif"
                        ctx.textAlign = "left"
                        ctx.fillText(labels[i], 4, y + barH - 2)
                        ctx.textAlign = "right"
                        ctx.fillText(Math.round(values[i] * 100) + "%", width - 4, y + barH - 2)
                    }
                    ctx.strokeStyle = "rgba(56,189,248,0.18)"
                    ctx.lineWidth = 1
                    ctx.beginPath()
                    for (var p = 0; p < 18; ++p) {
                        var x = 44 + p * (width - 58) / 17
                        var wave = Math.sin(p * 0.75) * 10
                        var y2 = height - 18 - (values[p % 3] * 34) + wave
                        if (p === 0) ctx.moveTo(x, y2)
                        else ctx.lineTo(x, y2)
                    }
                    ctx.stroke()
                }
            }
        }
    }

    component PreprocessGeometryChart: Rectangle {
        id: geometryChart
        property var satCountSeries: []
        property var elevationSeries: []
        property var elevationTracks: []
        property bool realSkyAvailable: false
        Layout.preferredHeight: root.compactViewport ? 205 : 225
        radius: 12
        color: "#07111F"
        border.color: "#1B4167"
        clip: true
        onSatCountSeriesChanged: geometryCanvas.requestPaint()
        onElevationSeriesChanged: geometryCanvas.requestPaint()
        onElevationTracksChanged: geometryCanvas.requestPaint()
        onRealSkyAvailableChanged: geometryCanvas.requestPaint()

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 10
            spacing: 8
            RowLayout {
                Layout.fillWidth: true
                Text {
                    Layout.fillWidth: true
                    text: "卫星高度角 / 数量"
                    color: "#EAF4FF"
                    font.pixelSize: 13
                    font.bold: true
                    elide: Text.ElideRight
                }
                Flow {
                    spacing: 10
                    Text { text: "高度角"; color: "#38BDF8"; font.pixelSize: 11; font.bold: true }
                    Text { text: "卫星数"; color: "#2DD4BF"; font.pixelSize: 11; font.bold: true }
                }
            }
            Canvas {
                id: geometryCanvas
                Layout.fillWidth: true
                Layout.fillHeight: true
                onPaint: {
                    var ctx = getContext("2d")
                    ctx.clearRect(0, 0, width, height)
                    var left = 34
                    var right = width - 14
                    var top = 8
                    var split = Math.max(74, height * 0.66)
                    var elevBottom = split - 10
                    var countTop = split + 12
                    var bottom = height - 18
                    ctx.strokeStyle = "rgba(56,189,248,0.18)"
                    ctx.lineWidth = 1
                    for (var g = 0; g <= 3; ++g) {
                        var gy = top + (elevBottom - top) * g / 3
                        ctx.beginPath()
                        ctx.moveTo(left, gy)
                        ctx.lineTo(right, gy)
                        ctx.stroke()
                    }
                    ctx.strokeStyle = "rgba(45,212,191,0.16)"
                    ctx.beginPath()
                    ctx.moveTo(left, split)
                    ctx.lineTo(right, split)
                    ctx.stroke()
                    ctx.beginPath()
                    ctx.moveTo(left, bottom)
                    ctx.lineTo(right, bottom)
                    ctx.stroke()
                    ctx.fillStyle = "#7F99B6"
                    ctx.font = "10px sans-serif"
                    ctx.textAlign = "left"
                    ctx.fillText("90°", 4, top + 4)
                    ctx.fillText("0°", 4, elevBottom)
                    ctx.fillText("0", 4, bottom)
                    ctx.fillText("sat", 4, countTop + 8)

                    var counts = geometryChart.satCountSeries || []
                    var elevs = geometryChart.elevationSeries || []
                    var tracks = geometryChart.elevationTracks || []
                    if (!geometryChart.realSkyAvailable || (counts.length === 0 && elevs.length === 0 && tracks.length === 0)) {
                        ctx.fillStyle = "#FBBF24"
                        ctx.font = "12px sans-serif"
                        ctx.textAlign = "center"
                        ctx.fillText("暂无真实卫星几何曲线", width / 2, (top + bottom) / 2 - 4)
                        ctx.fillStyle = "#8EA7C4"
                        ctx.font = "10px sans-serif"
                        ctx.fillText("生成真实预处理预览后显示", width / 2, (top + bottom) / 2 + 13)
                        return
                    }

                    function maxValue(series, fallbackValue) {
                        var maxV = 0
                        for (var i = 0; i < series.length; ++i) {
                            maxV = Math.max(maxV, Number(series[i].value || 0))
                        }
                        return Math.max(maxV, fallbackValue)
                    }

                    function seriesX(series, i) {
                        var firstX = Number(series[0].x || 0)
                        var lastX = Number(series[series.length - 1].x || firstX)
                        var rawX = Number(series[i].x || i)
                        var denom = Math.max(1, lastX - firstX)
                        return left + (right - left) * Math.max(0, Math.min(1, (rawX - firstX) / denom))
                    }

                    function drawElevationSeries(series, color, widthValue, alphaValue) {
                        if (!series || series.length === 0) {
                            return
                        }
                        ctx.save()
                        ctx.strokeStyle = color
                        ctx.lineWidth = widthValue
                        ctx.globalAlpha = alphaValue
                        ctx.beginPath()
                        for (var i = 0; i < series.length; ++i) {
                            var x = seriesX(series, i)
                            var v = Math.max(0, Number(series[i].value || 0))
                            var y = elevBottom - (elevBottom - top) * Math.min(1, v / 90)
                            if (i === 0) {
                                ctx.moveTo(x, y)
                            } else {
                                ctx.lineTo(x, y)
                            }
                        }
                        ctx.stroke()
                        ctx.restore()
                    }

                    var palette = ["#38BDF8", "#2DD4BF", "#60A5FA", "#A78BFA", "#FBBF24", "#FB7185", "#34D399", "#93C5FD"]
                    if (tracks.length > 0) {
                        for (var t = 0; t < tracks.length; ++t) {
                            drawElevationSeries(tracks[t].values || [], palette[t % palette.length], 1.35, 0.72)
                        }
                    } else {
                        drawElevationSeries(elevs, "#38BDF8", 2, 0.95)
                    }

                    function drawCountSeries(series, maxV, color) {
                        if (!series || series.length === 0) {
                            return
                        }
                        ctx.strokeStyle = color
                        ctx.lineWidth = 2
                        ctx.beginPath()
                        for (var i = 0; i < series.length; ++i) {
                            var x = seriesX(series, i)
                            var v = Math.max(0, Number(series[i].value || 0))
                            var y = bottom - (bottom - countTop) * Math.min(1, v / Math.max(maxV, 0.001))
                            if (i === 0) {
                                ctx.moveTo(x, y)
                            } else {
                                ctx.lineTo(x, y)
                            }
                        }
                        ctx.stroke()
                    }

                    drawCountSeries(counts, maxValue(counts, 1), "#2DD4BF")
                }
            }
        }
    }

    component MiniBox: Rectangle {
        id: miniBox
        property string label
        property string value
        property string accent: "#EAF4FF"
        Layout.fillWidth: true
        Layout.preferredHeight: Math.max(58, miniBoxLayout.implicitHeight + 14)
        radius: 12
        color: "#0B1A2B"
        border.color: "#132A44"
        clip: true
        Rectangle {
            width: 3
            anchors.left: parent.left
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            radius: 2
            color: miniBox.accent
            opacity: 0.35
        }
        ColumnLayout {
            id: miniBoxLayout
            anchors.fill: parent
            anchors.leftMargin: 12
            anchors.rightMargin: 10
            anchors.topMargin: 7
            anchors.bottomMargin: 7
            spacing: 1
            Text {
                Layout.fillWidth: true
                Layout.fillHeight: true
                text: miniBox.value
                color: miniBox.accent
                font.pixelSize: String(miniBox.value).length > 14 ? 11 : (String(miniBox.value).length > 8 ? 14 : 21)
                font.bold: true
                horizontalAlignment: Text.AlignLeft
                verticalAlignment: Text.AlignBottom
                wrapMode: Text.WordWrap
            }
            Text {
                Layout.fillWidth: true
                text: miniBox.label
                color: "#8EA7C4"
                font.pixelSize: 11
                horizontalAlignment: Text.AlignLeft
                verticalAlignment: Text.AlignTop
                wrapMode: Text.WordWrap
            }
        }
    }
}

