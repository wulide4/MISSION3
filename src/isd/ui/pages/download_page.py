# -*- coding: utf-8 -*-
"""Data download page for OBS, SP3, CLK, ATX and NAV products."""
from __future__ import annotations

import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSpacerItem,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from isd.application import channels
from isd.application.command_bus import CommandBus
from isd.infrastructure.download.auth import EarthdataAuth, earthdata_from_settings
from isd.infrastructure.download.gnss_catalog import FileInfo, StationInfo
from isd.infrastructure.download.manager import (
    DownloadProgress,
    ManagedDownloadResult,
    write_download_manifest,
)
from isd.infrastructure.download.station_registry import REGION_STATIONS, get_stations_by_region
from isd.ui.i18n import LanguageManager, tr
from isd.ui.project_shell.style import apply_product_table_style, product_title_style
from isd.ui.theme import P
from isd.workers.download_worker import CatalogThread, DownloadThread


class _StepBar(QWidget):
    """A simple 3-step indicator bar."""

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        steps = [
            tr("dl.step_select"), tr("dl.step_query"), tr("dl.step_download"),
        ]
        self._labels: list[QLabel] = []
        self._sep1 = QFrame()
        self._sep2 = QFrame()

        for i, text in enumerate(steps):
            lbl = QLabel(f"  {i + 1}. {text}  ")
            lbl.setStyleSheet(self._style(i == 0, True))
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._labels.append(lbl)
            layout.addWidget(lbl)
            if i < 2:
                sep = QFrame()
                sep.setFixedHeight(2)
                sep.setStyleSheet(f"background: {P.PANEL_BORDER_STRONG}; border-radius: 1px;")
                sep.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
                layout.addWidget(sep)

        layout.addStretch()
        self._active_idx = 0

    def _style(self, active: bool, enabled: bool = True) -> str:
        bg = "rgba(47, 128, 237, 0.12)" if active else "transparent"
        fg = P.BLUE if active else (P.TEXT_MUTED if enabled else P.PANEL_BORDER_STRONG)
        return f"""
            background: {bg}; color: {fg}; font-size: 13px; font-weight: bold;
            border-radius: 6px; padding: 4px 10px;
        """

    def set_active(self, index: int) -> None:
        self._active_idx = index
        for i, lbl in enumerate(self._labels):
            lbl.setStyleSheet(self._style(i == index))


class DataDownloadPage(QWidget):
    def __init__(self, bus: CommandBus, workspace_root: str | Path = "workspace") -> None:
        super().__init__()
        self.bus = bus
        self._lm = LanguageManager.instance()
        self.workspace_root = Path(workspace_root)
        self.current_task_id: str | None = None
        self._catalog_thread: CatalogThread | None = None
        self._download_thread: DownloadThread | None = None
        self._all_files: list[FileInfo] = []
        self._last_output_dir: Path | None = None
        self._last_query_sites: list[str] = []
        self._last_query_start: datetime.date | None = None
        self._last_query_end: datetime.date | None = None
        self._last_query_types: list[str] = []
        self._earthdata_auth = EarthdataAuth()

        self._build_ui()
        self._load_tasks()
        self._lm.language_changed.connect(self._retranslate)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._load_tasks()

    def set_project(self, project_id: str | None) -> None:
        if not project_id:
            return
        self.current_task_id = project_id
        for i in range(self._task_combo.count()):
            data = self._task_combo.itemData(i)
            if data and data.get("id") == project_id:
                self._task_combo.setCurrentIndex(i)
                break

    def apply_download_plan(self, plan: dict | None) -> None:
        """Apply a UI-level download plan without querying or downloading."""
        plan = dict(plan or {})
        region_key = str(plan.get("regionKey") or "")
        if region_key:
            for i in range(self._region_combo.count()):
                if self._region_combo.itemData(i) == region_key:
                    self._region_combo.setCurrentIndex(i)
                    break
        stations = plan.get("stations") or []
        if stations:
            self.station_edit.setText(", ".join(str(item).upper() for item in stations if item))
        for attr, key in ((self.start_date_edit, "startDate"), (self.end_date_edit, "endDate")):
            try:
                value = datetime.date.fromisoformat(str(plan.get(key) or ""))
            except ValueError:
                continue
            attr.setDate(value)
        product_list = {str(item).upper() for item in (plan.get("productList") or [])}
        if product_list:
            for dtype, checkbox in self.data_type_checks.items():
                checkbox.setChecked(dtype.upper() in product_list)
        self.file_table.setRowCount(0)
        self._all_files = []
        self._download_btn.setEnabled(False)
        summary = str(plan.get("summary") or "QML 下载计划已套用")
        self._status_label.setText(f"{summary}。请确认后查询候选数据。")

    # ── UI Construction ──────────────────────────────────────────────────

    def _build_ui(self) -> None:
        self.setStyleSheet(f"QWidget {{ background: {P.APP_BG}; color: {P.TEXT}; }}")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 12)
        layout.setSpacing(12)

        # Title + step bar
        title_row = QHBoxLayout()
        self.title_label = QLabel(tr("dl.title"))
        self.title_label.setStyleSheet(product_title_style())
        title_row.addWidget(self.title_label)
        title_row.addStretch()
        layout.addLayout(title_row)

        self._step_bar = _StepBar()
        layout.addWidget(self._step_bar)

        # Two-column layout
        columns = QHBoxLayout()
        columns.setSpacing(16)

        # Left panel — compact
        left = QWidget()
        left.setFixedWidth(380)
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(6)

        left_layout.addWidget(self._build_task_selector())
        left_layout.addWidget(self._build_region_section())
        left_layout.addWidget(self._build_station_section())
        left_layout.addWidget(self._build_options_section())

        self._query_btn = QPushButton(tr("dl.btn_query"))
        self._query_btn.setStyleSheet(f"""
            QPushButton {{
                background: {P.BLUE}; color: white;
                border: none; border-radius: {P.RADIUS_SM}px;
                font-weight: bold; min-height: 36px; font-size: 13px;
            }}
            QPushButton:hover {{ background: {P.BLUE_HOVER}; }}
        """)
        self._query_btn.clicked.connect(self._on_query_clicked)
        left_layout.addWidget(self._query_btn)
        left_layout.addStretch()

        # Right panel — results
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(8)

        self._status_label = QLabel(tr("dl.status_ready"))
        self._status_label.setStyleSheet(f"color: {P.TEXT_MUTED}; font-size: 12px; background: transparent;")
        right_layout.addWidget(self._status_label)

        right_layout.addWidget(self._build_table_section(), 1)

        columns.addWidget(left)
        columns.addWidget(right, 1)
        layout.addLayout(columns, 1)

        # Bottom bar
        bottom = QVBoxLayout()
        bottom.setSpacing(6)

        self._progress_bar = QProgressBar()
        self._progress_bar.setRange(0, 100)
        self._progress_bar.setValue(0)
        self._progress_bar.setMaximumHeight(8)
        self._progress_bar.setTextVisible(True)
        bottom.addWidget(self._progress_bar)

        self._download_btn = QPushButton(tr("dl.btn_download"))
        self._download_btn.setEnabled(False)
        self._download_btn.setStyleSheet(f"""
            QPushButton {{
                background: {P.GREEN}; color: white;
                border: none; border-radius: {P.RADIUS_SM}px;
                font-weight: bold; min-height: 38px; font-size: 14px;
            }}
        """)
        self._download_btn.clicked.connect(self._on_download_clicked)
        bottom.addWidget(self._download_btn)

        layout.addLayout(bottom)

    def _build_task_selector(self) -> QGroupBox:
        self._task_box = QGroupBox(tr("dl.task_section"))
        layout = QHBoxLayout(self._task_box)
        self._task_combo = QComboBox()
        self._task_combo.currentIndexChanged.connect(self._on_task_combo_changed)
        layout.addWidget(self._task_combo)
        return self._task_box

    def _build_region_section(self) -> QGroupBox:
        self._region_box = QGroupBox(tr("dl.region_section"))
        layout = QHBoxLayout(self._region_box)
        self._region_combo = QComboBox()
        for region in REGION_STATIONS.keys():
            count = len(REGION_STATIONS[region])
            self._region_combo.addItem(f"{region} ({count} 站)", region)
        self._region_combo.currentIndexChanged.connect(
            lambda idx: self._on_region_selected(idx) if idx >= 0 else None
        )
        layout.addWidget(self._region_combo)
        return self._region_box

    def _build_station_section(self) -> QGroupBox:
        self._station_box = QGroupBox(tr("dl.station_section"))
        layout = QVBoxLayout(self._station_box)
        self.station_edit = QLineEdit()
        self.station_edit.setPlaceholderText(tr("dl.station_placeholder"))
        layout.addWidget(self.station_edit)
        return self._station_box

    def _build_options_section(self) -> QGroupBox:
        self._options_box = QGroupBox(tr("dl.options"))
        layout = QVBoxLayout(self._options_box)
        layout.setSpacing(8)

        date_row = QHBoxLayout()
        date_row.setSpacing(8)
        self.start_date_edit = QDateEdit()
        self.start_date_edit.setCalendarPopup(True)
        self.start_date_edit.setDate(datetime.date(2024, 1, 1))
        self.start_date_edit.setDisplayFormat("yyyy-MM-dd")
        date_row.addWidget(QLabel(tr("dl.start_date")))
        date_row.addWidget(self.start_date_edit)

        self.end_date_edit = QDateEdit()
        self.end_date_edit.setCalendarPopup(True)
        self.end_date_edit.setDate(datetime.date(2024, 1, 1))
        self.end_date_edit.setDisplayFormat("yyyy-MM-dd")
        date_row.addWidget(QLabel(tr("dl.end_date")))
        date_row.addWidget(self.end_date_edit)
        layout.addLayout(date_row)

        self.data_type_checks: dict[str, QCheckBox] = {}
        type_panel = QVBoxLayout()
        type_panel.setSpacing(4)

        row1 = QHBoxLayout()
        row1.setSpacing(4)
        row2 = QHBoxLayout()
        row2.setSpacing(4)

        type_items = [
            ("OBS", "dl.dtype_obs", True),
            ("SP3", "dl.dtype_sp3", True),
            ("CLK", "dl.dtype_clk", True),
            ("ATX", "dl.dtype_atx", False),
            ("NAV", "dl.dtype_nav", False),
        ]
        for i, (dtype, key, checked) in enumerate(type_items):
            cb = QCheckBox(tr(key))
            cb.setChecked(checked)
            self.data_type_checks[dtype] = cb
            (row1 if i < 3 else row2).addWidget(cb)

        row1.addStretch()
        row2.addStretch()
        type_panel.addLayout(row1)
        type_panel.addLayout(row2)

        layout.addWidget(QLabel(tr("dl.data_types")))
        layout.addLayout(type_panel)

        return self._options_box

    def _build_table_section(self) -> QGroupBox:
        self._results_box = QGroupBox(tr("dl.results_section"))
        layout = QVBoxLayout(self._results_box)

        self.info_label = QLabel(tr("dl.results_hint"))
        self.info_label.setStyleSheet(f"color: {P.TEXT_MUTED}; font-size: 12px; background: transparent;")
        layout.addWidget(self.info_label)

        self.file_table = QTableWidget()
        self.file_table.setColumnCount(6)
        self.file_table.setHorizontalHeaderLabels([
            tr("dl.col_select"), tr("dl.col_type"), tr("dl.col_date_station"),
            tr("dl.col_filename"), tr("dl.col_size"), tr("dl.col_source"),
        ])
        self.file_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.file_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.file_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.file_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.file_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self.file_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.file_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self.file_table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)
        self.file_table.setColumnWidth(0, 36)
        self.file_table.setColumnWidth(1, 44)
        self.file_table.setColumnWidth(2, 130)
        self.file_table.setColumnWidth(4, 62)
        self.file_table.setColumnWidth(5, 72)
        apply_product_table_style(self.file_table)
        layout.addWidget(self.file_table, 1)
        return self._results_box

    # ── Retranslation ────────────────────────────────────────────────────

    def _retranslate(self) -> None:
        self.title_label.setText(tr("dl.title"))
        self._task_box.setTitle(tr("dl.task_section"))
        self._region_box.setTitle(tr("dl.region_section"))
        self._station_box.setTitle(tr("dl.station_section"))
        self.station_edit.setPlaceholderText(tr("dl.station_placeholder"))
        self._options_box.setTitle(tr("dl.options"))
        target = self.current_task_id or ""
        if target:
            self._task_box.setTitle(tr("dl.task_section") + f" — {target[:16]}")
        self._query_btn.setText(tr("dl.btn_query"))
        self._download_btn.setText(tr("dl.btn_download"))
        self._results_box.setTitle(tr("dl.results_section"))
        self.info_label.setText(tr("dl.results_hint"))
        self.file_table.setHorizontalHeaderLabels([
            tr("dl.col_select"), tr("dl.col_type"), tr("dl.col_date_station"),
            tr("dl.col_filename"), tr("dl.col_size"), tr("dl.col_source"),
        ])
        for dtype, key, _ in [
            ("OBS", "dl.dtype_obs", True),
            ("SP3", "dl.dtype_sp3", True),
            ("CLK", "dl.dtype_clk", True),
            ("ATX", "dl.dtype_atx", False),
            ("NAV", "dl.dtype_nav", False),
        ]:
            if dtype in self.data_type_checks:
                self.data_type_checks[dtype].setText(tr(key))

    # ── Region / Query / Download Logic ──────────────────────────────────

    def _on_region_selected(self, idx: int) -> None:
        region = self._region_combo.itemData(idx)
        if not region:
            return
        self._on_region_clicked(region)

    def _on_region_clicked(self, region: str) -> None:
        stations = get_stations_by_region(region)
        self.station_edit.setText(", ".join(stations))
        self._status_label.setText(tr("dl.region_selected").format(region, len(stations)))

    def _on_query_clicked(self) -> None:
        stations = self._get_stations_from_input()
        if not stations:
            QMessageBox.warning(self, tr("dlg.warning"), tr("dl.warn_no_station"))
            return
        start_date = self.start_date_edit.date().toPython()
        end_date = self.end_date_edit.date().toPython()
        if start_date > end_date:
            QMessageBox.warning(self, tr("dlg.warning"), tr("dl.warn_bad_date"))
            return
        data_types = [key for key, cb in self.data_type_checks.items() if cb.isChecked()]
        if not data_types:
            QMessageBox.warning(self, tr("dlg.warning"), tr("dl.warn_no_type"))
            return
        self._start_query(stations, start_date, end_date, data_types)

    def _start_query(self, sites, start_date, end_date, data_types) -> None:
        self._step_bar.set_active(1)
        self._status_label.setText(tr("dl.status_querying"))
        self._query_btn.setEnabled(False)
        self._download_btn.setEnabled(False)
        self._progress_bar.setValue(0)
        self.file_table.setRowCount(0)
        self._last_query_sites = sites
        self._last_query_start = start_date
        self._last_query_end = end_date
        self._last_query_types = data_types

        self._earthdata_auth = self._load_earthdata_auth()
        self._catalog_thread = CatalogThread(sites, start_date, end_date, data_types, self._earthdata_auth)
        self._catalog_thread.progress.connect(self._on_catalog_progress)
        self._catalog_thread.finished.connect(self._on_catalog_finished)
        self._catalog_thread.error.connect(self._on_catalog_error)
        self._catalog_thread.start()

    def _on_catalog_progress(self, msg: str) -> None:
        self._status_label.setText(msg)
        # Parse "查询候选源: 42/200" style progress strings
        if ":" in msg and "/" in msg:
            try:
                parts = msg.rsplit(":", 1)[-1].strip()
                done, total = parts.split("/")
                pct = int(done) * 100 // max(1, int(total))
                self._progress_bar.setValue(pct)
                self._set_progress_style("query")
            except (ValueError, IndexError):
                pass

    def _on_catalog_finished(self, results: dict[str, StationInfo]) -> None:
        self._query_btn.setEnabled(True)
        all_files: list[FileInfo] = []
        for station_info in results.values():
            all_files.extend(station_info.files)
        self._all_files = sorted(all_files, key=lambda f: (f.kind, f.station or "", f.date or datetime.date.min))
        self._populate_table(self._all_files)
        total_size = sum(file_info.size for file_info in self._all_files)
        info = tr("dl.found_items").format(len(self._all_files), self._format_size(total_size))
        missing_obs = self._missing_obs_keys(self._all_files)
        if missing_obs:
            preview = ", ".join(missing_obs[:8])
            if len(missing_obs) > 8:
                preview += tr("dl.obs_missing_more").format(len(missing_obs))
            info += tr("dl.obs_missing").format(preview)
        self.info_label.setText(info)
        self._status_label.setText(tr("dl.status_done"))
        self._progress_bar.setValue(100 if self._all_files else 0)
        self._download_btn.setEnabled(bool(self._all_files))

    def _populate_table(self, files: list[FileInfo]) -> None:
        self.file_table.setRowCount(0)
        for file_info in files:
            row = self.file_table.rowCount()
            self.file_table.insertRow(row)
            cb_item = QTableWidgetItem()
            cb_item.setCheckState(Qt.CheckState.Checked)
            cb_item.setData(Qt.ItemDataRole.UserRole, file_info)
            self.file_table.setItem(row, 0, cb_item)
            self.file_table.setItem(row, 1, QTableWidgetItem(file_info.kind))
            self.file_table.setItem(row, 2, QTableWidgetItem(self._date_station_text(file_info)))
            self.file_table.setItem(row, 3, QTableWidgetItem(file_info.filename))
            self.file_table.setItem(row, 4, QTableWidgetItem(self._format_size(file_info.size)))
            self.file_table.setItem(row, 5, QTableWidgetItem(file_info.source))

    def _on_catalog_error(self, error: str) -> None:
        self._status_label.setText(tr("dl.status_error").format(error))
        self._query_btn.setEnabled(True)
        self._step_bar.set_active(0)
        QMessageBox.critical(self, tr("dlg.error"), tr("dl.status_error").format(error))

    def _on_download_clicked(self) -> None:
        selected_files = self._get_selected_files()
        if not selected_files:
            QMessageBox.warning(self, tr("dlg.warning"), tr("dl.warn_no_selection"))
            return
        self._start_download(selected_files)

    def _start_download(self, files_to_download: list[FileInfo]) -> None:
        self._step_bar.set_active(2)
        output_dir = self._output_dir()
        self._last_output_dir = output_dir
        output_dir.mkdir(parents=True, exist_ok=True)
        self._status_label.setText(tr("dl.status_downloading").format(len(files_to_download)))
        self._query_btn.setEnabled(False)
        self._download_btn.setEnabled(False)
        self._progress_bar.setValue(0)
        self._earthdata_auth = self._load_earthdata_auth()
        self._download_thread = DownloadThread(output_dir, files_to_download, self._earthdata_auth)
        self._download_thread.progress.connect(self._on_download_progress)
        self._download_thread.finished.connect(self._on_download_finished)
        self._download_thread.error.connect(self._on_download_error)
        self._download_thread.start()

    def _set_progress_style(self, phase: str) -> None:
        """Change progress bar color: cyan for query, green for download."""
        color = P.BLUE if phase == "query" else P.GREEN
        self._progress_bar.setStyleSheet(f"""
            QProgressBar {{
                background-color: {P.PANEL_ALT}; border: 1px solid {P.PANEL_BORDER};
                border-radius: 4px; text-align: center; color: {P.TEXT_SECONDARY};
                min-height: 10px;
            }}
            QProgressBar::chunk {{
                background: {color}; border-radius: 3px;
            }}
        """)

    def _on_download_progress(self, progress: DownloadProgress) -> None:
        self._set_progress_style("download")
        phase_map = {
            "DOWNLOAD": tr("dl.phase_download"),
            "PROCESSING": tr("dl.phase_processing"),
            "DONE": tr("dl.phase_done"),
        }
        phase_label = phase_map.get(progress.phase, progress.phase)
        source_info = f" [{progress.source}]" if progress.source else ""
        msg = progress.message or f"{phase_label} {progress.source or ''}"
        if progress.current == 0 and progress.total == 1:
            self._status_label.setText(f"[{phase_label}]{source_info} {msg}")
            return
        percent = int(progress.current * 100 / max(1, progress.total)) if progress.total else 0
        suffix = f" | {self._format_size(int(progress.speed_bps))}/s" if progress.speed_bps else ""
        if progress.eta_sec and progress.eta_sec > 0:
            suffix += f" | ETA {int(progress.eta_sec)}s"
        self._progress_bar.setValue(percent)
        self._status_label.setText(f"[{phase_label}]{source_info} {msg}{suffix}")

    def _on_download_finished(self, results: list[ManagedDownloadResult]) -> None:
        self._step_bar.set_active(0)
        success = sum(1 for result in results if result.success)
        fail = len(results) - success
        if self.current_task_id and self._last_output_dir:
            self._status_label.setText(tr("dl.status_scanning"))
            QApplication.processEvents()
            project_id = self.current_task_id
            output_dir = self._last_output_dir

            def do_scan():
                scan_rsp = self.bus.dispatch(
                    channels.PROJECT_SCAN_FILES,
                    {"projectId": project_id, "paths": [str((output_dir / "raw").resolve())]},
                )
                imp_count = 0
                imp_error = ""
                if scan_rsp.success:
                    summary = (scan_rsp.data or {}).get("summary") or {}
                    imp_count = int(summary.get("fileCount") or 0)
                    for result in results:
                        result.imported = result.success
                    write_download_manifest(output_dir, results)
                    self._status_label.setText(tr("dl.status_scan_done"))
                else:
                    imp_error = scan_rsp.error.message if scan_rsp.error else "unknown"
                    self._status_label.setText(tr("dl.status_scan_fail").format(imp_error))
                QTimer.singleShot(100, lambda: self._finish_download_complete(
                    success, fail, imp_count, imp_error, results))

            QTimer.singleShot(100, do_scan)
        else:
            self._finish_download_complete(success, fail, 0, "", results)

    def _finish_download_complete(self, success, fail, imported_count, import_error, results) -> None:
        self._enable_buttons()
        self._progress_bar.setValue(100)
        self._progress_bar.setStyleSheet("")  # Reset to theme default
        if imported_count:
            status = tr("dl.status_download_done_import").format(success, fail, imported_count)
        else:
            status = tr("dl.status_download_done").format(success, fail)
        if import_error:
            status += f", {import_error}"
        self._status_label.setText(status)
        failures = [r for r in results if not r.success]
        detail = status
        if failures:
            detail += "\n\n" + tr("dl.fail_items") + "\n" + "\n".join(
                f"- {r.canonical_key}: {r.error}" for r in failures[:8])
        QMessageBox.information(self, tr("dl.complete"), detail)

    def _on_download_error(self, error: str) -> None:
        self._step_bar.set_active(0)
        self._status_label.setText(tr("dl.status_download_error").format(error))
        self._enable_buttons()
        QMessageBox.critical(self, tr("dlg.error"), tr("dl.status_download_error").format(error))

    # ── Helpers ──────────────────────────────────────────────────────────

    def _output_dir(self) -> Path:
        return (self.workspace_root / "projects" / self.current_task_id) if self.current_task_id \
            else (self.workspace_root / "downloads")

    def _load_earthdata_auth(self) -> EarthdataAuth:
        rsp = self.bus.dispatch(channels.SETTINGS_GET, {})
        return earthdata_from_settings(rsp.data or {}) if rsp.success else EarthdataAuth()

    def _get_stations_from_input(self) -> list[str]:
        text = self.station_edit.text().strip()
        return [part.strip().upper() for part in text.split(",") if part.strip()] if text else []

    def _get_selected_files(self) -> list[FileInfo]:
        selected: list[FileInfo] = []
        for row in range(self.file_table.rowCount()):
            item = self.file_table.item(row, 0)
            if item and item.checkState() == Qt.CheckState.Checked:
                file_info = item.data(Qt.ItemDataRole.UserRole)
                if file_info:
                    selected.append(file_info)
        return selected

    def _enable_buttons(self) -> None:
        self._query_btn.setEnabled(True)
        self._download_btn.setEnabled(bool(self._all_files))

    def _date_station_text(self, file_info: FileInfo) -> str:
        date_text = file_info.date.isoformat() if file_info.date else "GLOBAL"
        return f"{date_text} / {file_info.station}" if file_info.station else date_text

    def _format_size(self, size: int) -> str:
        if size < 1024:
            return f"{size} B"
        if size < 1024 * 1024:
            return f"{size / 1024:.1f} KB"
        if size < 1024 * 1024 * 1024:
            return f"{size / (1024 * 1024):.1f} MB"
        return f"{size / (1024 * 1024 * 1024):.1f} GB"

    def _missing_obs_keys(self, files: list[FileInfo]) -> list[str]:
        if "OBS" not in self._last_query_types or not self._last_query_start or not self._last_query_end:
            return []
        found = {
            ((file_info.station or "").upper(), file_info.date)
            for file_info in files
            if file_info.kind == "OBS" and file_info.station and file_info.date
        }
        missing: list[str] = []
        current = self._last_query_start
        while current <= self._last_query_end:
            for site in self._last_query_sites:
                if (site.upper(), current) not in found:
                    missing.append(f"{site.upper()}@{current.isoformat()}")
            current += datetime.timedelta(days=1)
        return missing

    def _on_task_combo_changed(self, index: int) -> None:
        if index < 0:
            return
        data = self._task_combo.currentData()
        self.current_task_id = data.get("id") if data else None

    def _load_tasks(self) -> None:
        self._task_combo.clear()
        rsp = self.bus.dispatch(channels.PROJECT_LIST, {})
        if rsp.success and rsp.data:
            for proj in rsp.data:
                self._task_combo.addItem(proj.get("name", "Unnamed"), proj)
