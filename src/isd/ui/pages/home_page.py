from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from isd.application import channels
from isd.ui.i18n import LanguageManager
from isd.ui.theme import C
from isd.ui.widgets.globe_overview import GlobeOverview


class HomePage(QWidget):
    """Home dashboard with a globe overview and operational summaries."""

    def __init__(self, bus) -> None:
        super().__init__()
        self.bus = bus
        self._lm = LanguageManager.instance()
        self._refresh_timer: QTimer | None = None
        self._last_heatmap_path: Path | None = None
        self._build_ui()
        self._start_auto_refresh()
        self._lm.language_changed.connect(self._retranslate)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        QTimer.singleShot(250, self._refresh)

    def _txt(self, zh: str, en: str) -> str:
        return en if self._lm.lang == "en_US" else zh

    def _build_ui(self) -> None:
        main = QVBoxLayout(self)
        main.setContentsMargins(28, 24, 24, 20)
        main.setSpacing(16)

        header = QHBoxLayout()
        header.setSpacing(16)

        title_box = QWidget()
        title_box.setStyleSheet("background: transparent;")
        title_layout = QVBoxLayout(title_box)
        title_layout.setContentsMargins(0, 0, 0, 0)
        title_layout.setSpacing(4)
        self.title_label = QLabel()
        self.title_label.setStyleSheet(
            f"font-size: 28px; font-weight: 800; color: {C.TEXT_PRIMARY}; background: transparent;"
        )
        self.subtitle_label = QLabel()
        self.subtitle_label.setStyleSheet(
            f"font-size: 13px; color: {C.TEXT_SECONDARY}; background: transparent;"
        )
        title_layout.addWidget(self.title_label)
        title_layout.addWidget(self.subtitle_label)
        header.addWidget(title_box)
        header.addStretch()

        self.stats_summary = QLabel()
        self.stats_summary.setStyleSheet(
            f"color: {C.TEXT_SECONDARY}; font-size: 13px; background: {C.BG_SURFACE};"
            f"border: 1px solid {C.BORDER}; border-radius: 14px; padding: 7px 14px;"
        )
        header.addWidget(self.stats_summary)
        main.addLayout(header)

        body = QHBoxLayout()
        body.setSpacing(18)

        self.globe_panel = QFrame()
        self.globe_panel.setStyleSheet(
            f"QFrame {{ background-color: {C.BG_BASE}; border: 1px solid {C.BORDER};"
            "border-radius: 6px; }}"
        )
        globe_layout = QVBoxLayout(self.globe_panel)
        globe_layout.setContentsMargins(14, 14, 14, 12)
        globe_layout.setSpacing(8)
        self.globe = GlobeOverview()
        self.globe.setMinimumHeight(520)
        globe_layout.addWidget(self.globe)
        body.addWidget(self.globe_panel, 70)

        right = QWidget()
        right.setFixedWidth(352)
        right.setStyleSheet("background: transparent;")
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(12)

        self._stat_project = self._make_stat_card("0", "", C.ACCENT)
        self._stat_station = self._make_stat_card("0", "", C.ACCENT_CYAN)
        self._stat_running = self._make_stat_card("0", "", C.SUCCESS)
        self._stat_completed = self._make_stat_card("0", "", C.INFO)

        stats_grid = QGridLayout()
        stats_grid.setSpacing(10)
        stats_grid.addWidget(self._stat_project, 0, 0)
        stats_grid.addWidget(self._stat_station, 0, 1)
        stats_grid.addWidget(self._stat_running, 1, 0)
        stats_grid.addWidget(self._stat_completed, 1, 1)
        right_layout.addLayout(stats_grid)

        self._alert_box, self._alert_inner = self._make_panel()
        self._alert_title = self._make_panel_title()
        self._alert_title.setFixedHeight(28)
        self._alert_title.setStyleSheet("""
            color: #ffb45f;
            background-color: rgba(255, 180, 95, 0.075);
            border: 1px solid rgba(255, 180, 95, 0.22);
            border-left: 3px solid #ffb45f;
            border-radius: 6px;
            padding: 0 10px;
            font-size: 13px;
            font-weight: 900;
        """)
        self._alert_content = QLabel()
        self._alert_content.setWordWrap(True)
        self._alert_content.setTextFormat(Qt.TextFormat.RichText)
        self._alert_content.setStyleSheet(
            f"color: {C.TEXT_SECONDARY}; font-size: 12px; line-height: 145%; background: transparent;"
        )
        self._alert_inner.addWidget(self._alert_title)
        self._alert_inner.addWidget(self._alert_content)
        right_layout.addWidget(self._alert_box)

        self.info_box, self._info_layout = self._make_panel()
        self.info_box.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        right_layout.addWidget(self.info_box, 1)

        body.addWidget(right)
        main.addLayout(body, 1)
        self._retranslate()

    def _retranslate(self) -> None:
        self.title_label.setText(self._txt("电离层闪烁监测总览", "Ionospheric Scintillation Overview"))
        self.subtitle_label.setText(
            self._txt("多站 GNSS 数据处理、扰动热力图与运行状态汇总", "Multi-station GNSS processing, disturbance heatmap and operation summary")
        )
        self._set_stat_label(self._stat_project, self._txt("项目 / 任务", "Projects"))
        self._set_stat_label(self._stat_station, self._txt("观测站", "Stations"))
        self._set_stat_label(self._stat_running, self._txt("运行中", "Running"))
        self._set_stat_label(self._stat_completed, self._txt("已完成", "Completed"))
        self._alert_title.setText(self._txt("监测告警", "Monitoring Alerts"))
        self._refresh()

    def _start_auto_refresh(self) -> None:
        self._refresh_timer = QTimer(self)
        self._refresh_timer.timeout.connect(self._refresh)
        self._refresh_timer.start(15000)

    def _refresh(self) -> None:
        projects = self._rows(channels.PROJECT_LIST)
        tasks = self._rows(channels.TASK_LIST)

        running = sum(1 for task in tasks if self._status(task) == "RUNNING")
        completed = sum(1 for task in tasks if self._status(task) in {"COMPLETED", "PARTIAL_COMPLETED"})
        stations = self._collect_stations(projects)
        total_files = self._count_files(projects)

        self._set_stat_value(self._stat_project, str(len(projects)))
        self._set_stat_value(self._stat_station, str(len(stations)))
        self._set_stat_value(self._stat_running, str(running))
        self._set_stat_value(self._stat_completed, str(completed))
        self.stats_summary.setText(
            self._txt(
                f"任务 {len(projects)} | 站点 {len(stations)} | 文件 {total_files} | 运行 {running}",
                f"{len(projects)} projects | {len(stations)} stations | {total_files} files | {running} running",
            )
        )

        if stations:
            self.globe.set_stations(stations)

        heatmap_summary = self._load_latest_heatmap(tasks)
        if not heatmap_summary:
            if stations:
                self.globe.clear_heatmap(
                    self._txt("已加载站点分布，暂无 DIXSG 热力图结果", "Stations loaded. No DIXSG heatmap yet.")
                )
            else:
                self.globe.set_empty(
                    self._txt(
                        "暂无站点或结果数据\n完成一次任务后这里将显示全球监测态势",
                        "No stations or results yet.\nRun a task to populate this overview.",
                    )
                )

        self._load_alerts(tasks, heatmap_summary)
        self._update_recent_tasks(projects, tasks)

    def _rows(self, channel: str, payload: dict[str, Any] | None = None) -> list[dict]:
        rsp = self.bus.dispatch(channel, payload or {})
        if not rsp.success or not isinstance(rsp.data, list):
            return []
        return [row for row in rsp.data if isinstance(row, dict)]

    def _status(self, row: dict) -> str:
        return str(row.get("status") or "").upper()

    def _collect_stations(self, projects: list[dict]) -> list[dict]:
        unique: dict[tuple[str, float, float], dict] = {}
        for project in projects:
            pid = project.get("id")
            if not pid:
                continue
            rsp = self.bus.dispatch(channels.PROJECT_GET_STATIONS, {"projectId": pid})
            if not rsp.success:
                continue
            for station in rsp.data or []:
                try:
                    lat = float(station["latitude"])
                    lon = float(station["longitude"])
                except (KeyError, TypeError, ValueError):
                    continue
                code = str(station.get("station_code") or station.get("id") or "")
                unique[(code, round(lat, 5), round(lon, 5))] = {
                    "station_code": code,
                    "latitude": lat,
                    "longitude": lon,
                }
        return list(unique.values())

    def _count_files(self, projects: list[dict]) -> int:
        total = 0
        for project in projects:
            pid = project.get("id")
            if not pid:
                continue
            rsp = self.bus.dispatch(channels.PROJECT_GET_FILES, {"projectId": pid})
            if rsp.success and isinstance(rsp.data, list):
                total += len(rsp.data)
        return total

    def _load_latest_heatmap(self, tasks: list[dict]) -> dict[str, Any] | None:
        path = self._find_latest_dixsg_file(tasks)
        if path is None:
            self._last_heatmap_path = None
            return None
        try:
            with np.load(path, allow_pickle=True) as data:
                if "grid" not in data:
                    return None
                grid = np.asarray(data["grid"], dtype=float)
                if grid.ndim != 3:
                    return None
                lat_range = np.asarray(data.get("lat_range", [-90.0, 90.0]), dtype=float).reshape(-1)
                lon_range = np.asarray(data.get("lon_range", [-180.0, 180.0]), dtype=float).reshape(-1)
                if lat_range.size < 2 or lon_range.size < 2:
                    return None
                lat_edges = np.linspace(float(lat_range[0]), float(lat_range[1]), grid.shape[1] + 1)
                lon_edges = np.linspace(float(lon_range[0]), float(lon_range[1]), grid.shape[2] + 1)
                time_values = np.asarray(data.get("time", np.arange(grid.shape[0])), dtype=float)
        except Exception:
            return None

        self._last_heatmap_path = path
        self.globe.set_heatmap(
            grid,
            lat_edges,
            lon_edges,
            "DIXSG Disturbance Heatmap",
            time_values=time_values,
        )

        finite = grid[np.isfinite(grid)]
        active_cells = int(np.count_nonzero(np.isfinite(grid) & (grid > 0)))
        total_cells = int(grid.size)
        return {
            "path": path,
            "peak": float(np.nanmax(finite)) if finite.size else 0.0,
            "mean": float(np.nanmean(finite)) if finite.size else 0.0,
            "active_cells": active_cells,
            "coverage": active_cells / total_cells if total_cells else 0.0,
            "hours": int(grid.shape[0]),
        }

    def _find_latest_dixsg_file(self, tasks: list[dict]) -> Path | None:
        candidates: list[Path] = []
        for task in tasks:
            if self._status(task) not in {"COMPLETED", "PARTIAL_COMPLETED"}:
                continue
            project_id = task.get("project_id") or task.get("projectId")
            task_id = task.get("id")
            if not project_id or not task_id:
                continue
            results_dir = Path("workspace") / "projects" / str(project_id) / "tasks" / str(task_id) / "results"
            if results_dir.exists():
                candidates.extend(results_dir.glob("*DIXSG.npz"))

        if not candidates:
            projects_root = Path("workspace") / "projects"
            if projects_root.exists():
                candidates.extend(projects_root.rglob("*DIXSG.npz"))

        existing = [path for path in candidates if path.exists()]
        if not existing:
            return None
        return max(existing, key=lambda path: path.stat().st_mtime)

    def _load_alerts(self, tasks: list[dict], heatmap_summary: dict[str, Any] | None) -> None:
        lines: list[str] = []
        if heatmap_summary:
            lines.append(self._txt(
                f"峰值 DIXSG: {heatmap_summary['peak']:.3f}",
                f"Peak DIXSG: {heatmap_summary['peak']:.3f}",
            ))
            lines.append(self._txt(
                f"活跃栅格: {heatmap_summary['active_cells']} ({heatmap_summary['coverage']:.1%})",
                f"Active cells: {heatmap_summary['active_cells']} ({heatmap_summary['coverage']:.1%})",
            ))
            lines.append(self._txt(
                f"时间覆盖: {heatmap_summary['hours']} 小时",
                f"Time coverage: {heatmap_summary['hours']} hours",
            ))

        roti_summary = self._scan_roti_alerts(tasks)
        if roti_summary:
            lines.append(roti_summary)

        if not lines:
            lines.append(self._txt("暂无超限告警，等待最新计算结果。", "No active alerts. Waiting for computed results."))

        self._alert_content.setText("<br>".join(lines))

    def _scan_roti_alerts(self, tasks: list[dict]) -> str:
        roti_files: list[Path] = []
        for task in tasks:
            if self._status(task) not in {"COMPLETED", "PARTIAL_COMPLETED"}:
                continue
            project_id = task.get("project_id") or task.get("projectId")
            task_id = task.get("id")
            if not project_id or not task_id:
                continue
            results_dir = Path("workspace") / "projects" / str(project_id) / "tasks" / str(task_id) / "results"
            if results_dir.exists():
                roti_files.extend(results_dir.glob("*ROTI.npz"))
        roti_files = sorted(roti_files, key=lambda path: path.stat().st_mtime, reverse=True)[:20]
        if not roti_files:
            return ""

        checked = 0
        exceeded = 0
        max_roti = 0.0
        for path in roti_files:
            try:
                with np.load(path, allow_pickle=True) as data:
                    arr = np.asarray(data.get("values", data.get("roti")), dtype=float)
            except Exception:
                continue
            finite = arr[np.isfinite(arr)]
            if finite.size == 0:
                continue
            checked += 1
            peak = float(np.nanmax(finite))
            max_roti = max(max_roti, peak)
            if peak > 0.5:
                exceeded += 1
        if checked == 0:
            return ""
        return self._txt(
            f"ROTI 超阈值: {exceeded}/{checked}，最大 {max_roti:.3f}",
            f"ROTI over threshold: {exceeded}/{checked}, max {max_roti:.3f}",
        )

    def _update_recent_tasks(self, projects: list[dict], tasks: list[dict]) -> None:
        self._clear_info_layout()
        title = self._make_panel_title()
        title.setFixedHeight(28)
        title.setStyleSheet(f"""
            color: {C.SUCCESS};
            background-color: rgba(0, 230, 118, 0.065);
            border: 1px solid rgba(0, 230, 118, 0.20);
            border-left: 3px solid {C.SUCCESS};
            border-radius: 6px;
            padding: 0 10px;
            font-size: 13px;
            font-weight: 900;
        """)
        title.setText(self._txt("最近任务", "Recent Tasks"))
        self._info_layout.addWidget(title)

        project_names = {project.get("id"): project.get("name", "Unnamed") for project in projects}
        ordered = sorted(tasks, key=lambda row: row.get("finished_at") or row.get("created_at") or "", reverse=True)
        for task in ordered[:6]:
            status = self._status(task)
            color = {
                "RUNNING": C.SUCCESS,
                "COMPLETED": C.INFO,
                "PARTIAL_COMPLETED": C.WARNING,
                "FAILED": C.DANGER,
                "CANCELLED": C.WARNING,
            }.get(status, C.TEXT_SECONDARY)
            task_name = self._task_display_name(task, project_names)
            label = QLabel(f"{task_name}    {self._status_label(status)}")
            label.setStyleSheet(
                f"font-size: 12px; color: {color}; padding: 7px 9px;"
                f"background-color: rgba(255,255,255,0.025); border: 1px solid {C.BORDER};"
                "border-radius: 6px;"
            )
            self._info_layout.addWidget(label)

        if not ordered:
            for line in [
                self._txt("新建任务并下载 OBS/SP3/CLK/ATX 数据", "Create a task and download OBS/SP3/CLK/ATX data"),
                self._txt("选择 ROTI、AATR、DIXSG 等指标开始计算", "Select ROTI, AATR, DIXSG and start processing"),
                self._txt("首页将自动汇总站点、告警和热力图", "This dashboard will summarize stations, alerts and heatmaps"),
            ]:
                label = QLabel(line)
                label.setWordWrap(True)
                label.setStyleSheet(f"font-size: 12px; color: {C.TEXT_SECONDARY}; padding: 5px 0;")
                self._info_layout.addWidget(label)
        self._info_layout.addStretch()

    def _status_label(self, status: str) -> str:
        labels = {
            "DRAFT": self._txt("草稿", "Draft"),
            "READY": self._txt("就绪", "Ready"),
            "QUEUED": self._txt("排队中", "Queued"),
            "RUNNING": self._txt("运行中", "Running"),
            "PAUSED": self._txt("已暂停", "Paused"),
            "FAILED": self._txt("失败", "Failed"),
            "COMPLETED": self._txt("已完成", "Completed"),
            "PARTIAL_COMPLETED": self._txt("部分完成", "Partial"),
            "CANCELLED": self._txt("已取消", "Cancelled"),
        }
        return labels.get(status, status.title() if status else self._txt("未知", "Unknown"))

    def _task_display_name(self, task: dict, project_names: dict) -> str:
        raw_name = str(task.get("name") or "").strip()
        project_name = str(project_names.get(task.get("project_id"), "") or "").strip()
        is_auto_name = raw_name.startswith("task_") and raw_name[5:].isdigit()
        if project_name and (not raw_name or is_auto_name):
            return project_name
        return raw_name or project_name or "Task"

    def _make_panel(self) -> tuple[QFrame, QVBoxLayout]:
        panel = QFrame()
        panel.setStyleSheet(
            f"QFrame {{ background-color: {C.BG_SURFACE}; border: 1px solid {C.BORDER};"
            "border-radius: 6px; }}"
        )
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)
        return panel, layout

    def _make_panel_title(self) -> QLabel:
        label = QLabel()
        label.setStyleSheet(f"font-size: 14px; font-weight: 800; color: {C.TEXT_PRIMARY}; background: transparent;")
        return label

    def _make_stat_card(self, value: str, label: str, color: str) -> QFrame:
        card = QFrame()
        card.setStyleSheet(
            f"QFrame {{ background-color: {C.BG_SURFACE}; border: 1px solid {C.BORDER};"
            f"border-radius: 6px; }} QFrame:hover {{ border-color: {color}; }}"
        )
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        card.setMinimumHeight(92)
        layout = QVBoxLayout(card)
        layout.setSpacing(5)
        layout.setContentsMargins(10, 10, 10, 9)

        value_label = QLabel(value)
        value_label.setObjectName("stat_value")
        value_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        value_label.setStyleSheet(f"font-size: 28px; font-weight: 800; color: {color}; background: transparent;")

        desc_label = QLabel(label)
        desc_label.setObjectName("stat_label")
        desc_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        desc_label.setStyleSheet(f"font-size: 12px; color: {C.TEXT_SECONDARY}; background: transparent;")

        layout.addWidget(value_label)
        layout.addWidget(desc_label)
        return card

    def _set_stat_value(self, card: QFrame, value: str) -> None:
        label = card.findChild(QLabel, "stat_value")
        if label is not None:
            label.setText(value)

    def _set_stat_label(self, card: QFrame, value: str) -> None:
        label = card.findChild(QLabel, "stat_label")
        if label is not None:
            label.setText(value)

    def _clear_info_layout(self) -> None:
        while self._info_layout.count():
            item = self._info_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def update_projects(self, rows: list[dict]) -> None:
        self._refresh()

    def update_tasks(self, rows: list[dict]) -> None:
        self._refresh()
