from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)

from isd.application import channels
from isd.application.task_templates import build_quick_monitoring_config
from isd.ui.project_shell.style import (
    product_caption_style,
    product_dialog_stylesheet,
    product_section_label_style,
    product_title_style,
)
from isd.ui.theme import P


_ISSUE_TRANSLATIONS = {
    "PROJECT_ID_REQUIRED": "缺少当前任务信息，请先重新打开任务。",
    "STATION_IDS_REQUIRED": "没有可用测站，暂不能启动分析。",
    "SYSTEMS_REQUIRED": "没有可用 GNSS 系统，暂不能启动分析。",
    "METRICS_REQUIRED": "没有选择可计算指标，暂不能启动分析。",
    "STATION_NOT_FOUND": "部分测站缺少项目元数据，请重新扫描项目数据。",
    "PROVIDER_COORDINATE_NOT_FORMAL": "部分测站坐标来源为近似或非正式来源，空间定位结果仅用于辅助展示。",
    "PROVIDER_ANTENNA_NOT_FORMAL": "部分测站天线改正信息不完整，精密相位类指标解释需谨慎。",
    "DIXSG_MULTI_STATION_REQUIRED": "DIXSG 需要至少 2 个测站共同参与，当前测站数量不足。",
    "OBS_DATA_MISSING_FOR_DATE": "部分测站或日期缺少 OBS 观测文件，系统将仅使用可用数据；若全部缺失则不能启动分析。",
    "AATR_EVENT_DETECTION_DISABLED": "AATR 主要用于电离层活动强度参考，不单独作为标准事件触发依据。",
    "IAATR_WEAK_SUPPORT": "IAATR 作为瞬时扰动辅助证据使用，需结合 ROTI、S4C 等指标共同判断。",
    "NAV_FALLBACK_GLOBAL_DISABLED": "降级导航星历模式未启用，相关精密处理流程暂不能使用。",
    "SIGMAPHI_NON_GPS_GLOBAL_DISABLED": "非 GPS 的 σφ 增强指标未启用，暂不能计算该类指标。",
    "SIGMAPHI_NON_GPS_EXPERIMENTAL_ONLY": "非 GPS 的 σφ 指标需要实验模式支持，当前不建议作为标准结果使用。",
    "NAV_FALLBACK_DEGRADED_MODE": "轨道或钟差数据不完整，任务将使用降级导航星历模式，结果解释需谨慎。",
    "SIGMAPHI_SIMPLIFIED_MODE": "缺少 SP3 / CLK 精密产品，σφ 将使用简化模式，不能等同于标准闪烁监测结果。",
    "SIGMAPHI_NO_SP3_WARNING": "缺少 SP3 精密轨道文件，σφ 相关解释需谨慎。",
    "SIGMAPHI_NO_CLK_WARNING": "缺少 CLK 精密钟差文件，σφ 相关解释需谨慎。",
    "NAV_FALLBACK_NAV_MISSING": "已选择导航星历降级模式，但项目中缺少 NAV 文件。",
    "NAV_AVAILABLE_BUT_FALLBACK_DISABLED": "项目中存在 NAV 文件，但当前未启用降级导航星历模式。",
    "OUTPUT_DIR_NOT_WRITABLE": "输出目录不可写，请检查报告或成果输出路径权限。",
    "RINEX_APPROX_SIGMAPHI_BLOCKED": "RINEX 近似坐标策略阻断了 σφ 计算，请使用更可靠的坐标来源。",
    "RINEX_APPROX_SIGMAPHI_WARNING": "RINEX 近似坐标会降低 σφ 可靠性，相关结果仅建议辅助参考。",
    "PPP_NOT_READY_SIGMAPHI_BLOCKED": "PPP 精密定位尚未完成，当前策略阻断 σφ 计算。",
    "PPP_NOT_READY_SIGMAPHI_WARNING": "PPP 精密定位尚未完成，σφ 结果将作为提示级结果处理。",
    "CHAIN_LEVEL_FORCED_DEGRADED_BY_PROVIDER": "由于数据依赖不完整，本次分析将按降级处理链运行。",
    "CHAIN_LEVEL_FORCED_EXPERIMENTAL_BY_PROVIDER": "由于数据依赖不完整，本次分析将按实验处理链运行。",
    "CHAIN_LEVEL_FORCED_EXPERIMENTAL": "当前 σφ 设置需要实验处理链，结果不宜作为标准闪烁结论。",
}

_MESSAGE_TRANSLATIONS = {
    "Coordinate provider indicates non-formal source for some stations": _ISSUE_TRANSLATIONS[
        "PROVIDER_COORDINATE_NOT_FORMAL"
    ],
    "Antenna correction provider is non-formal for some stations": _ISSUE_TRANSLATIONS[
        "PROVIDER_ANTENNA_NOT_FORMAL"
    ],
    "AATR should not be used as standard event detection metric": _ISSUE_TRANSLATIONS[
        "AATR_EVENT_DETECTION_DISABLED"
    ],
    "IAATR is weak-support and for auxiliary analysis": _ISSUE_TRANSLATIONS["IAATR_WEAK_SUPPORT"],
}


class AnalysisStartDialog(QDialog):
    """Task-level wrapper for existing validate/create/start analysis flow."""

    add_data_requested = Signal()

    QUICK_METRICS = ["ROTI", "AATR", "IAATR"]
    STANDARD_METRICS = ["ROTI", "AATR", "IAATR", "S4C", "DIXSG"]

    def __init__(
        self,
        bus,
        project: dict,
        stations: list[dict],
        files: list[dict],
        condition: dict | None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.bus = bus
        self.project = project
        self.stations = stations
        self.files = files
        self.condition = condition or {}
        self.started_task_id = ""
        self._last_validation: dict | None = None

        self.setWindowTitle(f"分析启动 · {self._project_name()}")
        self.resize(780, 640)
        self.setMinimumSize(700, 560)
        self._build_ui()
        self._refresh_state()

    def _build_ui(self) -> None:
        self.setStyleSheet(product_dialog_stylesheet())
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        title = QLabel(f"分析启动 · {self._project_name()}")
        title.setStyleSheet(product_title_style(21))
        layout.addWidget(title)
        intro = QLabel("向导会先检查当前任务数据状态，再选择分析方案，最后复用现有预检与启动能力。")
        intro.setWordWrap(True)
        intro.setStyleSheet(product_caption_style())
        layout.addWidget(intro)

        self.data_card = self._card()
        data_layout = QVBoxLayout(self.data_card)
        data_layout.setContentsMargins(14, 12, 14, 12)
        data_layout.setSpacing(8)
        data_layout.addWidget(self._section_title("第一步：数据状态"))
        self.data_grid = QGridLayout()
        self.data_grid.setHorizontalSpacing(26)
        self.data_grid.setVerticalSpacing(8)
        data_layout.addLayout(self.data_grid)
        self.data_hint = QLabel()
        self.data_hint.setWordWrap(True)
        self.data_hint.setStyleSheet(f"color: {P.TEXT_SECONDARY}; background: transparent;")
        data_layout.addWidget(self.data_hint)
        layout.addWidget(self.data_card)

        self.plan_card = self._card()
        plan_layout = QVBoxLayout(self.plan_card)
        plan_layout.setContentsMargins(14, 12, 14, 12)
        plan_layout.setSpacing(8)
        plan_layout.addWidget(self._section_title("第二步：分析方案"))
        self.plan_combo = QComboBox()
        self.plan_combo.addItems(["标准扰动分析（推荐）", "快速监测", "自定义分析"])
        self.plan_combo.currentIndexChanged.connect(self._on_plan_changed)
        plan_layout.addWidget(self.plan_combo)
        self.plan_hint = QLabel()
        self.plan_hint.setWordWrap(True)
        self.plan_hint.setStyleSheet(f"color: {P.TEXT_SECONDARY}; background: transparent;")
        plan_layout.addWidget(self.plan_hint)
        layout.addWidget(self.plan_card)

        self.precheck_card = self._card()
        precheck_layout = QVBoxLayout(self.precheck_card)
        precheck_layout.setContentsMargins(14, 12, 14, 12)
        precheck_layout.setSpacing(8)
        precheck_layout.addWidget(self._section_title("第三步：预检与启动"))
        self.precheck_text = QTextEdit()
        self.precheck_text.setReadOnly(True)
        self.precheck_text.setMaximumHeight(180)
        precheck_layout.addWidget(self.precheck_text)
        layout.addWidget(self.precheck_card, 1)

        button_row = QHBoxLayout()
        button_row.addStretch()
        self.add_data_btn = QPushButton("添加数据")
        self.add_data_btn.setProperty("secondary", "true")
        self.add_data_btn.clicked.connect(self._request_add_data)
        self.validate_btn = QPushButton("预检")
        self.validate_btn.setProperty("secondary", "true")
        self.validate_btn.clicked.connect(self.validate_analysis)
        self.start_btn = QPushButton("开始分析")
        self.start_btn.clicked.connect(self.start_analysis)
        self.close_btn = QPushButton("关闭")
        self.close_btn.setProperty("secondary", "true")
        self.close_btn.clicked.connect(self.reject)
        button_row.addWidget(self.add_data_btn)
        button_row.addWidget(self.validate_btn)
        button_row.addWidget(self.start_btn)
        button_row.addWidget(self.close_btn)
        layout.addLayout(button_row)

    def _refresh_state(self) -> None:
        self._render_data_grid()
        can_run = self._can_run()
        obs_count = self._obs_count()
        if can_run:
            self.data_hint.setText("分析状态：可启动标准扰动分析。S4C 为 SNR 波动代理指标，不等同于标准 S4。")
            self.precheck_text.setPlainText("请先点击“预检”，确认数据条件、可计算指标和注意事项。")
        elif obs_count <= 0:
            self.data_hint.setText("当前任务暂无可分析数据。请先添加 RINEX 观测数据或在线下载数据。")
            self.precheck_text.setPlainText("阻断问题：缺少 OBS 观测文件，暂不能启动分析。")
        else:
            self.data_hint.setText(str(self.condition.get("summary") or "当前数据条件暂不可分析。"))
            self.precheck_text.setPlainText("请补齐数据条件后再启动分析。")
        self.plan_card.setVisible(can_run)
        self.precheck_card.setVisible(can_run)
        self.add_data_btn.setVisible(not can_run)
        self.validate_btn.setVisible(can_run)
        self.start_btn.setVisible(can_run)
        self.start_btn.setEnabled(False)
        self._on_plan_changed()

    def _render_data_grid(self) -> None:
        while self.data_grid.count():
            item = self.data_grid.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()
        rows = [
            ("当前任务", self._project_name()),
            ("站点", str(len(self.stations))),
            ("OBS 文件", str(self._obs_count())),
            ("数据时间范围", self._time_range_text()),
            ("可用 GNSS 系统", self._systems_text()),
            ("可用指标", self._metrics_text()),
            ("增强指标", self._enhanced_metrics_text()),
        ]
        for index, (label, value) in enumerate(rows):
            row = index // 2
            col = (index % 2) * 2
            self.data_grid.addWidget(self._muted_label(label), row, col)
            self.data_grid.addWidget(self._value_label(value), row, col + 1)

    def _on_plan_changed(self) -> None:
        plan = self._plan_key()
        if plan == "quick":
            metrics = " / ".join(self.QUICK_METRICS)
            text = f"{metrics}\n适合快速查看单站 TEC 扰动趋势。"
        elif plan == "custom":
            metrics = " / ".join(self._available_metrics() or self.STANDARD_METRICS)
            text = f"{metrics}\n用于高级用户调整指标组合和参数。高级参数将在后续版本开放，本轮使用当前可用指标组合。"
        else:
            metrics = " / ".join(self._standard_metrics())
            text = f"{metrics}\n适合生成站点事件、区域事件、证据链和报告摘要。"
        self.plan_hint.setText(text)
        self._last_validation = None
        if hasattr(self, "start_btn"):
            self.start_btn.setEnabled(False)

    def validate_analysis(self) -> bool:
        config = self._build_config()
        if not config:
            return False
        response = self.bus.dispatch(channels.TASK_VALIDATE, {"config": config})
        if not response.success or not isinstance(response.data, dict):
            QMessageBox.critical(self, "预检失败", response.error.message if response.error else "分析预检失败")
            return False
        self._last_validation = response.data
        issues = response.data.get("issues") or []
        blocking = [issue for issue in issues if issue.get("blocking")]
        can_run = bool(response.data.get("canRun")) and not blocking
        self.precheck_text.setPlainText(self._format_validation_result(config, issues, can_run))
        self.start_btn.setEnabled(can_run)
        return can_run

    def start_analysis(self) -> None:
        config = self._build_config()
        if not config:
            return
        validation = self._last_validation
        if not validation or not validation.get("canRun"):
            if not self.validate_analysis():
                return
            validation = self._last_validation or {}
        issues = validation.get("issues") or []
        blocking = [issue for issue in issues if issue.get("blocking")]
        if blocking:
            self.precheck_text.setPlainText(self._format_validation_result(config, issues, False))
            self.start_btn.setEnabled(False)
            return
        plan_name = self.plan_combo.currentText().split("（", 1)[0]
        created = self.bus.dispatch(
            channels.TASK_CREATE,
            {"name": f"{self._project_name()} · {plan_name}", "config": config},
        )
        if not created.success or not created.data:
            QMessageBox.critical(self, "启动失败", created.error.message if created.error else "创建分析运行记录失败")
            return
        self.started_task_id = str((created.data.get("task") or {}).get("id") or "")
        started = self.bus.dispatch(channels.TASK_START, {"taskId": self.started_task_id})
        if not started.success:
            QMessageBox.critical(self, "启动失败", started.error.message if started.error else "分析启动失败")
            return
        QMessageBox.information(self, "分析已启动", "分析已开始运行，工作区会自动刷新进度。")
        self.accept()

    def _format_validation_result(self, config: dict, issues: list[dict], can_run: bool) -> str:
        blocking = [issue for issue in issues if issue.get("blocking")]
        warnings = [issue for issue in issues if not issue.get("blocking")]
        lines: list[str] = []
        if can_run:
            lines.append("预检通过，可以启动标准扰动分析。")
        else:
            lines.append("预检未通过，请先处理阻断问题。")
        lines.extend(
            [
                "",
                "数据概况：",
                f"- 可计算指标：{' / '.join(config.get('metrics') or []) or '—'}",
                f"- 预计任务数量：{len(config.get('station_ids') or [])} 个站点 × {len(config.get('metrics') or [])} 个指标",
            ]
        )
        lines.extend(["", "阻断问题："])
        if blocking:
            lines.extend(f"- {self._issue_text(issue)}" for issue in blocking[:8])
        else:
            lines.append("- 无阻断问题。")
        lines.extend(["", "注意事项："])
        attention = [self._issue_text(issue) for issue in warnings[:8]]
        attention.extend(self._data_attention_notes(config))
        if attention:
            lines.extend(f"- {text}" for text in self._dedupe(attention))
        else:
            lines.append("- 暂无额外注意事项。")
        lines.extend(["", "指标说明："])
        lines.extend(f"- {text}" for text in self._metric_notes(config.get("metrics") or []))
        return "\n".join(lines)

    def _build_config(self) -> dict | None:
        if not self._can_run():
            QMessageBox.information(self, "暂不能启动分析", "当前任务暂无可分析数据，请先添加 OBS 观测文件。")
            return None
        config = build_quick_monitoring_config(self.project, self.stations)
        config["metrics"] = self._selected_metrics()
        return config

    def _selected_metrics(self) -> list[str]:
        available = set(self._available_metrics())
        if self._plan_key() == "quick":
            metrics = self.QUICK_METRICS
        elif self._plan_key() == "custom":
            metrics = self._available_metrics() or self.STANDARD_METRICS
        else:
            metrics = self._standard_metrics()
        if available:
            filtered = [metric for metric in metrics if metric in available]
            return filtered or metrics
        return metrics

    def _standard_metrics(self) -> list[str]:
        available = set(self._available_metrics())
        if not available:
            return self.STANDARD_METRICS
        return [metric for metric in self.STANDARD_METRICS if metric in available] or self.STANDARD_METRICS

    def _available_metrics(self) -> list[str]:
        return [str(item) for item in (self.condition.get("available_metrics") or []) if item]

    def _plan_key(self) -> str:
        text = self.plan_combo.currentText()
        if "快速" in text:
            return "quick"
        if "自定义" in text:
            return "custom"
        return "standard"

    def _can_run(self) -> bool:
        return bool(self.condition.get("can_run")) and bool(self.stations) and self._obs_count() > 0

    def _obs_count(self) -> int:
        return sum(1 for row in self.files if str(row.get("kind") or "").upper() == "OBS")

    def _systems_text(self) -> str:
        systems = sorted(
            {
                str(system)
                for station in self.stations
                for system in (station.get("systems") or [])
                if system
            }
        )
        return " / ".join(systems) or "—"

    def _metrics_text(self) -> str:
        ordered = ["ROTI", "AATR", "IAATR", "S4C", "DIXSG"]
        available = set(self._available_metrics())
        labels = []
        for metric in ordered:
            if metric in available:
                labels.append("S4C（代理）" if metric == "S4C" else metric)
        extra = [
            metric
            for metric in self._available_metrics()
            if metric not in {*ordered, "SIGMA_PHI", "SIGMA_PHI_F"}
        ]
        labels.extend(extra)
        return "、".join(labels) or "—"

    def _enhanced_metrics_text(self) -> str:
        available = set(self._available_metrics())
        if {"SIGMA_PHI", "SIGMA_PHI_F"} & available:
            return "σφ：增强指标，需高频相位数据和完整精密改正支持"
        return "σφ：需要高频相位数据或更完整精密改正支持"

    def _time_range_text(self) -> str:
        ranges = [
            station.get("time_coverage") or {}
            for station in self.stations
            if (station.get("time_coverage") or {}).get("start")
            and (station.get("time_coverage") or {}).get("end")
        ]
        starts = [str(item.get("start")) for item in ranges]
        ends = [str(item.get("end")) for item in ranges]
        if not starts or not ends:
            return "—"
        return f"{min(starts)} — {max(ends)}"

    def _issue_text(self, issue: dict) -> str:
        code = str(issue.get("code") or "")
        message = str(issue.get("message") or "")
        if code in _ISSUE_TRANSLATIONS:
            return _ISSUE_TRANSLATIONS[code]
        if message in _MESSAGE_TRANSLATIONS:
            return _MESSAGE_TRANSLATIONS[message]
        lower = message.lower()
        if "obs" in lower and "missing" in lower:
            return "缺少 OBS 观测文件，请补齐数据后再启动分析。"
        if "station" in lower and ("required" in lower or "missing" in lower):
            return "没有可用测站或部分测站缺少元数据。"
        if "output" in lower and "writable" in lower:
            return _ISSUE_TRANSLATIONS["OUTPUT_DIR_NOT_WRITABLE"]
        if any(token in lower for token in ["provider", "formal", "weak-support", "experimental", "fallback"]):
            return "存在数据依赖或处理链提示，建议在高级设置中确认数据来源后再解释结果。"
        return message or "存在数据提示，请检查数据条件。"

    def _data_attention_notes(self, config: dict) -> list[str]:
        notes: list[str] = []
        if not self._time_range_text() or self._time_range_text() == "—":
            notes.append("无法识别有效时间范围，请检查 OBS 文件日期信息。")
        metrics = set(config.get("metrics") or [])
        if {"SIGMA_PHI", "SIGMA_PHI_F"} & metrics:
            notes.append("缺少高频数据或精密改正时，无法形成可靠的标准 S4 / σφ 判断。")
        return notes

    def _metric_notes(self, metrics: list[str]) -> list[str]:
        selected = set(metrics)
        notes = []
        if "S4C" in selected:
            notes.append("S4C 为 SNR 波动代理指标，不等同于专业闪烁接收机输出的标准 S4。")
        if {"AATR", "IAATR"} & selected:
            notes.append("AATR / IAATR 为辅助扰动证据，需结合 ROTI、S4C 等指标共同判断。")
        if "DIXSG" in selected:
            notes.append("DIXSG 需要多站数据支持，更适合区域扰动一致性判断。")
        if not notes:
            notes.append("ROTI 可用于识别 TEC 变化率增强，是本向导的基础扰动指标。")
        return notes

    @staticmethod
    def _dedupe(items: list[str]) -> list[str]:
        seen = set()
        result = []
        for item in items:
            if not item or item in seen:
                continue
            seen.add(item)
            result.append(item)
        return result

    def _request_add_data(self) -> None:
        self.add_data_requested.emit()
        self.accept()

    def _card(self) -> QFrame:
        frame = QFrame()
        frame.setStyleSheet(
            f"QFrame {{ background: {P.PANEL}; border: 1px solid {P.PANEL_BORDER}; border-radius: {P.RADIUS_MD}px; }}"
        )
        return frame

    def _section_title(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setStyleSheet(product_section_label_style())
        return label

    def _muted_label(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setStyleSheet(product_caption_style())
        return label

    def _value_label(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setWordWrap(True)
        label.setStyleSheet(f"color: {P.TEXT}; font-size: 13px; font-weight: 800; background: transparent;")
        return label

    def _project_name(self) -> str:
        return str(self.project.get("name") or "未命名任务")
