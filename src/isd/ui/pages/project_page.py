from __future__ import annotations

import os
import re
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
    QGroupBox,
    QGridLayout,
)


from isd.application import channels
from isd.application.command_bus import CommandBus
from isd.infrastructure.filesystem.file_scan import FileScanner
from isd.ui.i18n import LanguageManager, tr
from isd.ui.theme import C, page_title_style, section_label_style


class FileTypeDetector:
    """Auto-detect file type and GNSS system from file name.

    RINEX 2 naming: ssssDDD0.YYx  (x=o/n/g/l/h/q/p/c for OBS/NAV variants)
    RINEX 3 naming: ssss_R_YYYYDDDhhmm_Sampling_Duration_Types.rnx
      OBS types: MO, GO, EO, CO, RO, SO, JO, IO (mixed or per-system)
      NAV types: MN, GN, EN, CN, RN, SN, JN, IN (mixed or per-system)
    Also supports: .YYd (Hatanaka-compressed OBS), .YYp/.YYP (mixed NAV in RINEX2 style)
    """

    PATTERNS = {
        "OBS": [
            # RINEX 2 daily: ssssDDD0.YYo or ssssDDD0.YYd (Hatanaka)
            r"[A-Za-z0-9]{4}\d{3}[0-9]\.\d{2}[oOdD]$",
            # RINEX 2 hourly: ssssDDDa.YYo
            r"[A-Za-z0-9]{4}\d{3}[a-x]\.\d{2}[oOdD]$",
            # Non-standard RINEX2 with extra session chars: ssssDDDXxx.YYo (e.g. G142143E6.26O)
            r"[A-Za-z0-9]{4}\d{3}[A-Za-z0-9]+\.\d{2}[oOdD]$",
            # RINEX 3 OBS: *_MO.rnx, _GO.rnx, _EO.rnx, _CO.rnx, _RO.rnx, _SO.rnx, _JO.rnx
            r".*_[MGECRSI]O\.rnx$",
            # Generic .rnx / .obs (will be classified as OBS by default for RINEX3)
            r".*\.rnx$",
            r".*\.rnx\.gz$",
            r".*\.obs$",
            r".*\.crx$",
        ],
        "SP3": [r".*\.sp3$", r".*\.sp3\.gz$", r".*\.eph$", r".*\.eph\.gz$"],
        "CLK": [r".*\.clk$", r".*\.clk\.gz$"],
        "ATX": [r".*\.atx$", r".*\.atx\.gz$"],
        "NAV": [
            # .nav extension
            r".*\.nav$", r".*\.nav\.gz$",
            # RINEX 2 daily: ssssDDD0.YYn/g/l/h/q/p/c (GPS/GLONASS/Galileo/SBAS/QZSS/BDS)
            r"[A-Za-z0-9]{4}\d{3}[0-9]\.\d{2}[nNgGlLhHqQpPcC]$",
            # RINEX 2 hourly: ssssDDDa.YYn/g/l/h/q/p/c
            r"[A-Za-z0-9]{4}\d{3}[a-x]\.\d{2}[nNgGlLhHqQpPcC]$",
            # RINEX 2 mixed NAV: ssssDDD0.YYp or ssssDDD0.YYP
            r"[A-Za-z0-9]{4}\d{3}[0-9]\.\d{2}[pP]$",
            # Non-standard RINEX2 NAV with extra session chars: ssssDDDXxx.YYn/g/l/h/q/p/c (e.g. G142143E6.26N)
            r"[A-Za-z0-9]{4}\d{3}[A-Za-z0-9]+\.\d{2}[nNgGlLhHqQpPcC]$",
            # RINEX 3 NAV: _MN.rnx, _GN.rnx, _EN.rnx, _CN.rnx, _RN.rnx, _SN.rnx, _JN.rnx, _IN.rnx
            r".*_[MGECRSIJ]N\.rnx$",
        ],
    }

    # RINEX3 file type suffixes embedded in filename (e.g. _MO = Mixed OBS)
    _RINEX3_OBS_SUFFIXES = {'MO', 'GO', 'EO', 'CO', 'RO', 'SO', 'JO', 'IO'}
    _RINEX3_NAV_SUFFIXES = {'MN', 'GN', 'EN', 'CN', 'RN', 'SN', 'JN', 'IN'}

    SYSTEM_PATTERNS = {
        # RINEX 3 naming conventions
        "GPS": [r"COD0MGX", r"GA", r"GP", r"_GO\.", r"\.26G", r"G\d{2}"],
        "GLO": [r"GLONASS", r"GLU", r"GR", r"_RO\.", r"\.26R", r"R\d{2}"],
        "GAL": [r"GAL", r"E", r"GA", r"_EO\.", r"\.26E", r"E\d{2}", r"\.26C"],
        "BDS": [r"BDS", r"BDC", r"QZ", r"_CO\.", r"\.26L", r"C\d{2}"],
        "QZS": [r"QZSS", r"QZS", r"_JO\.", r"J\d{2}"],
        "SBAS": [r"SBAS", r"_SO\.", r"S\d{2}"],
        "IRNSS": [r"IRNSS", r"_IO\.", r"I\d{2}"],
    }

    @classmethod
    def detect_file_type(cls, filename: str) -> str | None:
        name = os.path.basename(filename).upper()
        # Check specific patterns first (NAV/OBS .rnx disambiguation)
        for ftype, patterns in cls.PATTERNS.items():
            for pat in patterns:
                if re.match(pat, name, re.IGNORECASE):
                    return ftype
        return None

    @classmethod
    def detect_file_type_smart(cls, filename: str) -> str | None:
        """Detect file type with RINEX3 .rnx disambiguation using embedded type codes."""
        name = os.path.basename(filename).upper()

        # Fast path: non-.rnx files use simple pattern matching
        if not name.endswith('.RNX') and not name.endswith('.RNX.GZ'):
            return cls.detect_file_type(filename)

        # For .rnx files, extract the RINEX3 type code before .rnx
        # e.g. G142143E6_R_20261430614_01D_15S_MO.rnx -> MO
        # e.g. G142143E6_R_20261430614_01D_MN.rnx -> MN
        m = re.search(r'_([MGECRSI][ON])\.RNX(?:\.GZ)?$', name)
        if m:
            code = m.group(1)
            if code in cls._RINEX3_OBS_SUFFIXES:
                return "OBS"
            if code in cls._RINEX3_NAV_SUFFIXES:
                return "NAV"

        # Fallback: generic .rnx treated as OBS
        return "OBS"

    @classmethod
    def detect_system(cls, filename: str) -> str | None:
        """Detect GNSS system from RINEX filename.

        RINEX 2 naming: ssssDDD0.YYx where x identifies the system
          - G = GPS
          - R = GLONASS
          - E = Galileo
          - C = BeiDou (also L suffix)
          - L = BeiDou (BDS B1/B2)
          - Q = QZSS
          - S = SBAS
          - I = IRNSS
        RINEX 3 naming: uses suffixes like _GO, _RO, _EO, _CO, _SO, etc.
        """
        name = os.path.basename(filename).upper()

        # Step 1: Check RINEX 3 type suffix first (most reliable for system detection)
        # RINEX 3: _GO, _RO, _EO, _CO, _SO, _JO, _IO = GPS/GLO/GAL/BDS/SBAS/QZSS/IRNSS OBS
        # RINEX 3: _GN, _RN, _EN, _CN, _SN, _JN, _IN = GPS/GLO/GAL/BDS/SBAS/QZSS/IRNSS NAV
        rinex3_obs_suffix = re.search(r'_([MGECRSIJ])O\.RNX', name)
        if rinex3_obs_suffix:
            system_map = {'G': 'GPS', 'R': 'GLO', 'E': 'GAL', 'C': 'BDS', 'S': 'SBAS', 'J': 'QZS', 'I': 'IRNSS', 'M': 'MIXED'}
            return system_map.get(rinex3_obs_suffix.group(1))

        rinex3_nav_suffix = re.search(r'_([MGECRSIJ])N\.RNX', name)
        if rinex3_nav_suffix:
            system_map = {'G': 'GPS', 'R': 'GLO', 'E': 'GAL', 'C': 'BDS', 'S': 'SBAS', 'J': 'QZS', 'I': 'IRNSS', 'M': 'MIXED'}
            return system_map.get(rinex3_nav_suffix.group(1))

        # Step 2: Check RINEX 2 file extension for system identification
        # Pattern: .YYX where X is the system letter (after version number like 26)
        # For OBS/NAV files: .26O, .26N (type), but for system-specific: .26G, .26R, .26E, .26L, .26C, etc.
        # System identifier appears in the suffix after version number
        rinex2_match = re.search(r'\.(\d{2})([A-Z])$', name)
        if rinex2_match:
            suffix_char = rinex2_match.group(2)
            # System letters in RINEX 2 (O/N are for OBS/NAV type, not system)
            rinex2_systems = {
                'G': 'GPS',   # GPS
                'R': 'GLO',   # GLONASS
                'E': 'GAL',   # Galileo
                'L': 'BDS',   # BeiDou (B1/B2)
                'C': 'BDS',   # BeiDou (B3)
                'Q': 'QZS',   # QZSS
                'S': 'SBAS',  # SBAS
                'I': 'IRNSS', # IRNSS
            }
            # Only return if it's a known system letter (not O, N which are OBS/NAV types)
            if suffix_char in rinex2_systems:
                return rinex2_systems[suffix_char]

        # Step 3: Check for explicit system name patterns (COD0MGX, GLONASS, GAL, BDS, etc.)
        for system, patterns in cls.SYSTEM_PATTERNS.items():
            for pat in patterns:
                try:
                    if re.search(pat, name):
                        return system
                except re.error:
                    continue

        return "UNKNOWN"

    @classmethod
    def detect_station(cls, filename: str) -> str | None:
        name = os.path.basename(filename).upper()
        match = re.match(r"([A-Z0-9]{4})", name)
        if match:
            return match.group(1)
        return None


class MetricIndicator(QWidget):
    """Metric checkbox with green/red availability indicator."""

    def __init__(self, metric_name: str, description: str, parent=None):
        super().__init__(parent)
        self.metric_name = metric_name
        self._available = False

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self.checkbox = QCheckBox(metric_name)
        self.checkbox.setChecked(True)

        self.desc_label = QLabel(description)
        self.desc_label.setStyleSheet(f"color: {C.TEXT_SECONDARY}; font-size: 11px;")

        self.indicator = QLabel("●")
        self.indicator.setStyleSheet(f"color: {C.DANGER}; font-size: 16px; font-weight: bold;")

        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

        layout.addWidget(self.checkbox)
        layout.addWidget(self.desc_label)
        layout.addWidget(spacer)
        layout.addWidget(self.indicator)

    def set_available(self, available: bool, degraded: bool = False) -> None:
        self._available = available
        self.checkbox.setEnabled(available)
        if available and not degraded:
            self.indicator.setStyleSheet(f"color: {C.SUCCESS}; font-size: 16px; font-weight: bold;")
            self.checkbox.setStyleSheet("")
        elif available and degraded:
            self.indicator.setStyleSheet(f"color: {C.WARNING}; font-size: 16px; font-weight: bold;")
            self.checkbox.setStyleSheet("")
        else:
            self.indicator.setStyleSheet(f"color: {C.DANGER}; font-size: 16px; font-weight: bold;")
            self.checkbox.setStyleSheet(f"color: {C.TEXT_MUTED};")
            self.checkbox.setChecked(False)

    def isChecked(self) -> bool:
        return self.checkbox.isChecked()

    def setChecked(self, checked: bool) -> None:
        self.checkbox.setChecked(checked)


class DataUploadPage(QWidget):
    def __init__(self, bus: CommandBus) -> None:
        super().__init__()
        self.bus = bus
        self._lm = LanguageManager.instance()
        self.current_project_id: str | None = None
        self.current_task_id: str | None = None
        self.current_project_name: str | None = None
        self.uploaded_files: list[dict] = []
        self._progress_timer: QTimer | None = None
        self._scan_data: dict | None = None
        self._validated_config: dict | None = None

        self._build_ui()
        self._load_tasks()
        self._lm.language_changed.connect(self._retranslate)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._load_tasks()

    def _build_ui(self) -> None:
        self._title_label = QLabel(tr("upload.title"))
        self._title_label.setStyleSheet(page_title_style())

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setSpacing(12)
        content_layout.addWidget(self._title_label)
        content_layout.addWidget(self._build_file_section())
        content_layout.addWidget(self._build_metric_section())
        content_layout.addWidget(self._build_system_section())
        content_layout.addWidget(self._build_status_section())
        content_layout.addStretch()

        scroll.setWidget(content)

        # Root layout: scroll area + fixed action bar at bottom
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(scroll, 1)
        layout.addLayout(self._build_action_bar())

    def _retranslate(self) -> None:
        self._title_label.setText(tr("upload.title"))
        self._file_box.setTitle(tr("upload.file_section"))
        self._metric_box.setTitle(tr("upload.metric_section"))
        self._metric_hint.setText(tr("upload.metric_hint"))
        self._status_box.setTitle(tr("upload.status_section"))
        self.status_label.setText(tr("upload.status.waiting"))
        self.process_btn.setText(tr("upload.process_btn"))
        self.stop_btn.setText(tr("upload.stop_btn"))
        self.clear_all_btn.setText(tr("upload.clear_btn"))
        self._system_box.setTitle(tr("upload.system_section"))

        # Update file labels
        self._obs_label.setText(tr("upload.obs_label"))
        self._sp3_label.setText(tr("upload.sp3_label"))
        self._atx_label.setText(tr("upload.atx_label"))
        self._clk_label.setText(tr("upload.clk_label"))
        self._nav_label.setText(tr("upload.nav_label"))

        # Update upload "Add" buttons
        for btn in self._upload_add_btns:
            btn.setText(tr("upload.add_btn"))

        # Update metric descriptions
        self.metric_roti.desc_label.setText(tr("upload.metric.roti.desc"))
        self.metric_aatr.desc_label.setText(tr("upload.metric.aatr.desc"))
        self.metric_iaatr.desc_label.setText(tr("upload.metric.iaatr.desc"))
        self.metric_dixsg.desc_label.setText(tr("upload.metric.dixsg.desc"))
        self.metric_sigma.desc_label.setText(tr("upload.metric.sigma.desc"))
        self.metric_s4c.desc_label.setText(tr("upload.metric.s4c.desc"))

        self.exp_sigma.setText(tr("upload.exp_sigma"))
        self.exp_sigma.setToolTip(tr("upload.exp_sigma_tooltip"))
        self._add_all_btn.setText(tr("upload.add_all_btn"))
        self._add_all_btn.setToolTip(tr("upload.add_all_tooltip"))

    def _build_file_section(self) -> QGroupBox:
        box = QGroupBox(tr("upload.file_section"))
        self._file_box = box

        # Task selector section
        task_layout = QHBoxLayout()
        task_layout.addWidget(QLabel(tr("upload.task_label")))

        self._task_combo = QComboBox()
        self._task_combo.currentIndexChanged.connect(self._on_task_changed)
        task_layout.addWidget(self._task_combo)

        self._load_existing_btn = QPushButton(tr("upload.load_existing"))
        self._load_existing_btn.clicked.connect(self._on_load_existing_clicked)
        task_layout.addWidget(self._load_existing_btn)
        task_layout.addStretch()

        self.obs_files = self._make_file_list()
        self.sp3_files = self._make_file_list()
        self.atx_files = self._make_file_list()
        self.clk_files = self._make_file_list()
        self.nav_files = self._make_file_list()

        self._upload_add_btns: list[QPushButton] = []

        self.exp_sigma = QCheckBox(tr("upload.exp_sigma"))
        self.exp_sigma.setToolTip(tr("upload.exp_sigma_tooltip"))

        self.sys_gps = QCheckBox("GPS")
        self.sys_glo = QCheckBox("GLO")
        self.sys_gal = QCheckBox("GAL")
        self.sys_bds = QCheckBox("BDS")
        self.sys_gps.setChecked(True)

        grid = QGridLayout()
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(1, 1)

        self._obs_label = QLabel(tr("upload.obs_label"))
        grid.addWidget(self._obs_label, 0, 0)
        btn = self._make_upload_btn(tr("upload.add_btn"), self.obs_files, ["OBS"])
        self._upload_add_btns.append(btn)
        grid.addWidget(btn, 0, 1)
        grid.addWidget(self.obs_files, 1, 0, 1, 2)

        self._sp3_label = QLabel(tr("upload.sp3_label"))
        grid.addWidget(self._sp3_label, 2, 0)
        btn = self._make_upload_btn(tr("upload.add_btn"), self.sp3_files, ["SP3"])
        self._upload_add_btns.append(btn)
        grid.addWidget(btn, 2, 1)
        grid.addWidget(self.sp3_files, 3, 0, 1, 2)

        self._atx_label = QLabel(tr("upload.atx_label"))
        grid.addWidget(self._atx_label, 4, 0)
        btn = self._make_upload_btn(tr("upload.add_btn"), self.atx_files, ["ATX"])
        self._upload_add_btns.append(btn)
        grid.addWidget(btn, 4, 1)
        grid.addWidget(self.atx_files, 5, 0, 1, 2)

        self._clk_label = QLabel(tr("upload.clk_label"))
        grid.addWidget(self._clk_label, 6, 0)
        btn = self._make_upload_btn(tr("upload.add_btn"), self.clk_files, ["CLK"])
        self._upload_add_btns.append(btn)
        grid.addWidget(btn, 6, 1)
        grid.addWidget(self.clk_files, 7, 0, 1, 2)

        self._nav_label = QLabel(tr("upload.nav_label"))
        grid.addWidget(self._nav_label, 8, 0)
        btn = self._make_upload_btn(tr("upload.add_btn"), self.nav_files, ["NAV"])
        self._upload_add_btns.append(btn)
        grid.addWidget(btn, 8, 1)
        grid.addWidget(self.nav_files, 9, 0, 1, 2)

        v_layout = QVBoxLayout(box)
        v_layout.addLayout(task_layout)
        v_layout.addLayout(grid)

        # Unified "Add all files" button for batch upload (auto-detects type)
        self._add_all_btn = QPushButton(tr("upload.add_all_btn"))
        self._add_all_btn.setProperty("secondary", "true")
        self._add_all_btn.setToolTip(tr("upload.add_all_tooltip"))
        self._add_all_btn.clicked.connect(self._upload_all_files)
        v_layout.addWidget(self._add_all_btn)

        for ftype in ["obs", "sp3", "atx", "clk", "nav"]:
            file_list = getattr(self, f"{ftype}_files")
            file_list.itemChanged.connect(self._on_file_list_changed)

        return box

    def _build_metric_section(self) -> QGroupBox:
        box = QGroupBox(tr("upload.metric_section"))
        self._metric_box = box

        self._metric_hint = QLabel(tr("upload.metric_hint"))
        self._metric_hint.setStyleSheet(f"color: {C.TEXT_SECONDARY}; font-size: 12px; margin-bottom: 8px;")

        self.metric_roti = MetricIndicator("ROTI", tr("upload.metric.roti.desc"))
        self.metric_aatr = MetricIndicator("AATR", tr("upload.metric.aatr.desc"))
        self.metric_iaatr = MetricIndicator("IAATR", tr("upload.metric.iaatr.desc"))
        self.metric_dixsg = MetricIndicator("DIXSG", tr("upload.metric.dixsg.desc"))
        self.metric_sigma = MetricIndicator("σφf", tr("upload.metric.sigma.desc"))
        self.metric_s4c = MetricIndicator("S4C", tr("upload.metric.s4c.desc"))

        v_layout = QVBoxLayout(box)
        v_layout.addWidget(self._metric_hint)
        v_layout.addWidget(self.metric_roti)
        v_layout.addWidget(self.metric_aatr)
        v_layout.addWidget(self.metric_iaatr)
        v_layout.addWidget(self.metric_dixsg)
        v_layout.addWidget(self.metric_sigma)

        sigma_exp_row = QHBoxLayout()
        sigma_exp_row.setContentsMargins(20, 0, 0, 0)
        sigma_exp_row.addWidget(self.exp_sigma)
        sigma_exp_row.addStretch(1)
        v_layout.addLayout(sigma_exp_row)

        v_layout.addWidget(self.metric_s4c)

        return box

    def _build_system_section(self) -> QGroupBox:
        box = QGroupBox(tr("upload.system_section"))
        self._system_box = box

        layout = QHBoxLayout(box)
        for w in [self.sys_gps, self.sys_glo, self.sys_gal, self.sys_bds]:
            layout.addWidget(w)
        layout.addStretch(1)
        return box

    def _build_status_section(self) -> QGroupBox:
        box = QGroupBox(tr("upload.status_section"))
        self._status_box = box

        self.status_label = QLabel(tr("upload.status.waiting"))
        self.status_label.setStyleSheet(section_label_style())

        self.info_label = QLabel("")
        self.info_label.setStyleSheet(f"color: {C.SUCCESS}; font-size: 13px;")

        v_layout = QVBoxLayout(box)
        v_layout.addWidget(self.status_label)
        v_layout.addWidget(self.info_label)

        return box

    def _build_action_bar(self):
        """Build the fixed bottom action bar (progress + buttons)."""
        vbox = QVBoxLayout()
        vbox.setContentsMargins(12, 8, 12, 12)
        vbox.setSpacing(6)

        self.progress_label = QLabel("")
        self.progress_label.setStyleSheet(f"color: {C.SUCCESS}; font-size: 12px;")

        self.progress = QProgressBar()
        self.progress.setMaximumHeight(8)
        self.progress.setTextVisible(True)
        self.progress.hide()

        btn_layout = QHBoxLayout()

        self.process_btn = QPushButton(tr("upload.process_btn"))
        self.process_btn.clicked.connect(self._process)
        self.process_btn.setStyleSheet(f"""
            QPushButton {{
                background: {C.GRAD_CTA};
                color: {C.BG_DARK};
                font-weight: bold;
                min-height: 40px;
                font-size: 14px;
            }}
        """)
        self.process_btn.setEnabled(False)

        self.stop_btn = QPushButton(tr("upload.stop_btn"))
        self.stop_btn.setProperty("secondary", "true")
        self.stop_btn.clicked.connect(self._stop_current_task)
        self.stop_btn.setEnabled(False)

        self.clear_all_btn = QPushButton(tr("upload.clear_btn"))
        self.clear_all_btn.setProperty("secondary", "true")
        self.clear_all_btn.clicked.connect(self._clear_all)

        btn_layout.addWidget(self.process_btn)
        btn_layout.addWidget(self.stop_btn)
        btn_layout.addWidget(self.clear_all_btn)

        vbox.addWidget(self.progress_label)
        vbox.addWidget(self.progress)
        vbox.addLayout(btn_layout)

        return vbox

    def _make_file_list(self) -> QListWidget:
        lst = QListWidget()
        lst.setMaximumHeight(60)
        lst.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        return lst

    def _make_upload_btn(self, text: str, target_list: QListWidget, file_types: list) -> QPushButton:
        btn = QPushButton(text)
        btn.setProperty("secondary", "true")
        btn.setMaximumWidth(80)
        btn.clicked.connect(lambda: self._upload_files(target_list, file_types))
        return btn

    def _upload_files(self, target_list: QListWidget, file_types: list) -> None:
        filters = {
            "OBS": "RINEX OBS Files (*.??o *.??d *.rnx *.obs *.??o.gz *.??d.gz *.??o.Z *.??d.Z *_MO.rnx *_GO.rnx *_EO.rnx *_CO.rnx *_RO.rnx *_SO.rnx *_JO.rnx);;All Files (*)",
            "SP3": "SP3 Files (*.sp3 *.eph *.sp3.gz *.eph.gz);;All Files (*)",
            "CLK": "CLK Files (*.clk *.clk.gz);;All Files (*)",
            "ATX": "ATX Files (*.atx *.atx.gz);;All Files (*)",
            "NAV": "NAV Files (*.nav *.nav.gz *.??n *.??g *.??l *.??h *.??q *.??p *.??c *.??N *.??G *.??L *.??H *.??Q *.??P *.??C *_MN.rnx *_GN.rnx *_EN.rnx *_CN.rnx *_RN.rnx *_SN.rnx *_JN.rnx);;All Files (*)",
        }

        files, _ = QFileDialog.getOpenFileNames(
            self,
            tr("upload.dlg.select_file").format(file_types[0]),
            "",
            ";".join(filters.get(ft, "All Files (*)") for ft in file_types)
        )

        if not files:
            return

        target_list.clear()

        for path in files:
            filename = os.path.basename(path)
            ftype = FileTypeDetector.detect_file_type_smart(filename)
            system = FileTypeDetector.detect_system(filename)
            station = FileTypeDetector.detect_station(filename)
            # Extract file_date from filename for dateProviders
            file_date = self._extract_date_from_filename(filename)

            item = QListWidgetItem(filename)
            item.setData(Qt.ItemDataRole.UserRole, {
                "path": path,
                "type": ftype,
                "system": system,
                "station": station,
                "file_date": file_date,
            })

            if ftype in file_types:
                target_list.addItem(item)
            elif ftype is not None:
                # File recognized but type doesn't match slot — auto-route
                target_list.addItem(item)

        self._on_file_list_changed()

    def _upload_all_files(self) -> None:
        """Batch upload: open files or directory and auto-distribute by type."""
        # Ask user to choose between files or directory
        choice = QMessageBox.question(
            self,
            tr("upload.dlg.select_type"),
            tr("upload.dlg.select_type_msg"),
            QMessageBox.StandardButton.Open | QMessageBox.StandardButton.Yes,
            QMessageBox.StandardButton.Open,
        )

        files: list[str] = []

        if choice == QMessageBox.StandardButton.Yes or choice == QMessageBox.StandardButton.Open:
            # User chose to select files
            files, _ = QFileDialog.getOpenFileNames(
                self,
                tr("upload.dlg.select_all_files"),
                "",
                "RINEX & GNSS Files (*.rnx *.rnx.gz *.obs *.??o *.??d *.??n *.??g *.??l *.??h *.??q *.??p *.??c "
                "*.??O *.??D *.??N *.??G *.??L *.??H *.??Q *.??P *.??C "
                "*.sp3 *.sp3.gz *.eph *.clk *.clk.gz *.atx *.atx.gz);;All Files (*)",
            )
        else:
            # User cancelled - return
            return

        if not files:
            # If no files selected, check if they want to select a directory instead
            dir_path = QFileDialog.getExistingDirectory(
                self,
                tr("upload.dlg.select_directory"),
                "",
                QFileDialog.Option.ShowDirsOnly,
            )
            if dir_path:
                files = self._get_files_from_directory(dir_path)

        if not files:
            return

        self._add_files_to_lists(files)

    def _get_files_from_directory(self, directory: str) -> list[str]:
        """Recursively get all RINEX files from a directory and its subdirectories."""
        from pathlib import Path

        supported_extensions = {
            '.rnx', '.rnx.gz', '.obs',
            '.sp3', '.sp3.gz', '.eph',
            '.clk', '.clk.gz',
            '.atx', '.atx.gz',
            '.nav', '.nav.gz',
        }

        skip_dirs = {'.git', '__pycache__', 'node_modules', '.pytest_cache', '.venv', 'venv'}

        files = []
        dir_path = Path(directory)

        for item in dir_path.rglob('*'):
            # Skip directories that should be ignored
            if item.is_dir():
                if any(skip in item.parts for skip in skip_dirs):
                    continue
                continue

            # Check if it's a supported file type by extension
            if not item.is_file():
                continue

            suffix = item.suffix.lower()

            # Check direct extension match
            if suffix in supported_extensions:
                files.append(str(item.resolve()))
                continue

            # Check for 2-character RINEX extensions like .26o, .26n
            # RINEX 2 format: ssssDDD0.YYx where x is the file type letter
            if len(suffix) >= 3 and suffix.startswith('.'):
                # Get the last character(s) to check for RINEX 2 suffix
                stem = item.stem
                if len(stem) >= 2:
                    # Check for patterns like .26o, .26n, .26g, etc.
                    rinex2_suffixes = 'oOdDnNgGlLhHqQpPcC'
                    # Check the character after version number (e.g., .26O -> O)
                    if stem[-2:].isalpha():
                        last_chars = stem[-2:].lower()
                        for i, c in enumerate(last_chars):
                            if c in rinex2_suffixes:
                                files.append(str(item.resolve()))
                                break

        return files

    def _add_files_to_lists(self, files: list[str]) -> None:
        """Add a list of file paths to appropriate file lists based on type detection."""
        if not files:
            return

        # Map file type to the correct list widget
        type_to_list = {
            "OBS": self.obs_files,
            "SP3": self.sp3_files,
            "CLK": self.clk_files,
            "ATX": self.atx_files,
            "NAV": self.nav_files,
        }

        # Accumulate items per list so we don't clear existing entries
        new_items: dict[str, list[QListWidgetItem]] = {
            "OBS": [], "SP3": [], "CLK": [], "ATX": [], "NAV": [],
        }

        for path in files:
            filename = os.path.basename(path)
            ftype = FileTypeDetector.detect_file_type_smart(filename)
            system = FileTypeDetector.detect_system(filename)
            station = FileTypeDetector.detect_station(filename)
            # Extract file_date from filename for dateProviders
            file_date = self._extract_date_from_filename(filename)

            item = QListWidgetItem(filename)
            item.setData(Qt.ItemDataRole.UserRole, {
                "path": path,
                "type": ftype,
                "system": system,
                "station": station,
                "file_date": file_date,
            })

            if ftype in new_items:
                new_items[ftype].append(item)

        for ftype, items in new_items.items():
            target = type_to_list[ftype]
            for item in items:
                target.addItem(item)

        self._on_file_list_changed()

    def _on_file_list_changed(self) -> None:
        self._scan_data = None
        self._validated_config = None
        all_files = []
        for ftype in ["obs", "sp3", "atx", "clk", "nav"]:
            file_list = getattr(self, f"{ftype}_files")
            for i in range(file_list.count()):
                item = file_list.item(i)
                data = item.data(Qt.ItemDataRole.UserRole)
                if data:
                    all_files.append(data)

        self.uploaded_files = all_files

        stations = set()
        systems = set()
        for f in all_files:
            if f.get("station"):
                stations.add(f["station"])
            if f.get("system") and f.get("system") != "UNKNOWN":
                systems.add(f["system"])

        obs_count = self.obs_files.count()
        sp3_count = self.sp3_files.count()
        atx_count = self.atx_files.count()
        clk_count = self.clk_files.count()
        nav_count = self.nav_files.count()

        self._update_metric_indicators(stations, obs_count, sp3_count, atx_count, clk_count, nav_count)

        if obs_count == 0:
            self.status_label.setText(tr("upload.status.no_obs"))
            self.status_label.setStyleSheet(f"color: {C.DANGER}; font-size: 13px;")
            self.info_label.setText("")
            self.process_btn.setEnabled(False)
        else:
            info_parts = []
            if stations:
                info_parts.append(f"{tr('upload.info.station')}: {', '.join(sorted(stations))}")
            if systems:
                info_parts.append(f"{tr('upload.info.system')}: {', '.join(sorted(systems))}")
            files_info = f"{obs_count} OBS"
            if sp3_count > 0:
                files_info += f", {sp3_count} SP3"
            if atx_count > 0:
                files_info += f", {atx_count} ATX"
            if clk_count > 0:
                files_info += f", {clk_count} CLK"
            if nav_count > 0:
                files_info += f", {nav_count} NAV"
            self.info_label.setText(" | ".join(info_parts))
            self.status_label.setText(tr("upload.status.files_ready").format(files_info))
            self.status_label.setStyleSheet(f"color: {C.SUCCESS}; font-size: 13px;")
            self.process_btn.setEnabled(True)

    def _update_metric_indicators(self, stations: set, obs_count: int, sp3_count: int,
                                    atx_count: int, clk_count: int, nav_count: int) -> None:
        has_obs = obs_count > 0
        has_sp3 = sp3_count > 0
        has_atx = atx_count > 0
        has_clk = clk_count > 0
        has_nav = nav_count > 0
        has_multiple_stations = len(stations) >= 2

        # Check if OBS files have actual dual-frequency GPS data
        has_dual_freq = False
        if has_obs:
            has_dual_freq = self._check_dual_frequency_support()

        # ROTI: needs OBS with dual-frequency GPS data
        self.metric_roti.set_available(has_obs and has_dual_freq)
        # AATR: needs OBS with dual-frequency GPS data
        self.metric_aatr.set_available(has_obs and has_dual_freq)
        # IAATR: needs OBS with dual-frequency GPS data
        self.metric_iaatr.set_available(has_obs and has_dual_freq)
        # DIXSG: needs OBS + at least 2 stations with dual-frequency data
        self.metric_dixsg.set_available(has_obs and has_multiple_stations and has_dual_freq)
        if len(stations) > 20:
            self.metric_dixsg.setChecked(False)

        # SIGMA_PHI_F per M_ISSION paper:
        # Full mode: OBS (dual-freq) + SP3 + CLK + ATX (geodetic detrending with precise products)
        # Simplified mode: OBS (dual-freq) only (skip geodetic detrending, use GF phase directly)
        sigma_full = has_obs and has_dual_freq and has_atx and has_sp3 and (has_clk or has_nav)
        sigma_simplified = has_obs and has_dual_freq and not sigma_full
        if sigma_full:
            self.metric_sigma.set_available(True, degraded=False)
        elif sigma_simplified:
            self.metric_sigma.set_available(True, degraded=True)
        else:
            self.metric_sigma.set_available(False)
        if len(stations) > 10:
            self.metric_sigma.setChecked(False)

        # S4C: needs OBS with SNR data (same dual-frequency check as ROTI)
        self.metric_s4c.set_available(has_obs and has_dual_freq)

        any_metric_available = any(
            indicator._available
            for indicator in [
                self.metric_roti,
                self.metric_aatr,
                self.metric_iaatr,
                self.metric_dixsg,
                self.metric_sigma,
                self.metric_s4c,
            ]
        )

        if obs_count > 0:
            self.process_btn.setEnabled(any_metric_available)
        else:
            self.process_btn.setEnabled(False)

    def _check_dual_frequency_support(self) -> bool:
        """Check if uploaded OBS files contain dual-frequency GPS phase data (L1+L2)."""
        from isd.infrastructure.filesystem.rinex_parser import RinexParser

        for i in range(self.obs_files.count()):
            item = self.obs_files.item(i)
            data = item.data(Qt.ItemDataRole.UserRole) if item else None
            if not data:
                continue
            path = data.get("path", "")
            try:
                parser = RinexParser()
                header = parser.parse_header(Path(path))
                if header.obs_types and "GPS" in header.obs_types:
                    gps_obs = header.obs_types["GPS"]
                    # Check for L1 and L2 phase observations (L1C, L1W, L2C, L2L, L2W, etc.)
                    has_l1 = any(obs.startswith("L1") for obs in gps_obs)
                    has_l2 = any(obs.startswith("L2") for obs in gps_obs)
                    if has_l1 and has_l2:
                        return True
            except Exception:
                continue
        return False

    def _clear_files(self) -> None:
        self._scan_data = None
        self._validated_config = None
        for ftype in ["obs", "sp3", "atx", "clk", "nav"]:
            getattr(self, f"{ftype}_files").clear()
        self.uploaded_files = []

        self.metric_roti.set_available(False)
        self.metric_aatr.set_available(False)
        self.metric_iaatr.set_available(False)
        self.metric_dixsg.set_available(False)
        self.metric_sigma.set_available(False)
        self.metric_s4c.set_available(False)

        self.metric_roti.setChecked(True)
        self.metric_aatr.setChecked(True)
        self.metric_iaatr.setChecked(True)
        self.metric_dixsg.setChecked(False)
        self.metric_sigma.setChecked(False)
        self.metric_s4c.setChecked(True)

        self.status_label.setText(tr("upload.status.please_upload_required"))
        self.status_label.setStyleSheet(section_label_style())
        self.info_label.setText("")
        self.process_btn.setEnabled(False)

    def _load_tasks(self) -> None:
        """Load task/project list into combo box.

        Shows Projects in the dropdown (since "New Task" in task page creates a Project).
        This makes the workflow simpler: create project -> select in dropdown -> process data.
        """
        self._task_combo.clear()
        self._task_combo.addItem("-- 选择任务 --", None)

        # Load Projects (since "New Task" in task page creates a Project)
        rsp = self.bus.dispatch(channels.PROJECT_LIST, {})

        if rsp.success and rsp.data:
            for proj in rsp.data:
                proj_id = proj.get("id", "")
                proj_name = proj.get("name", "Unnamed")
                status = proj.get("status", "ACTIVE")
                # Display: project_name [STATUS]
                display_text = f"{proj_name} [{status}]"
                self._task_combo.addItem(display_text, proj)
        else:
            # Fallback: try tasks
            rsp2 = self.bus.dispatch(channels.TASK_LIST, {})
            if rsp2.success and rsp2.data:
                for task in rsp2.data:
                    task_id = task.get("id", "")
                    task_name = task.get("name", "") or f"Task {task_id[:8]}"
                    status = task.get("status", "UNKNOWN")
                    display_text = f"{task_name} [{status}]"
                    self._task_combo.addItem(display_text, task)

    def _on_task_changed(self, index: int) -> None:
        """Handle task/project selection change - auto-load files."""
        if index < 0:
            return
        data = self._task_combo.currentData()
        if data is None:
            self.current_task_id = None
            self.current_project_id = None
            self.current_project_name = None
        else:
            # Check if it's a project (has "status" but no "task_type") or task
            if data.get("status") and not data.get("task_type"):
                # It's a Project
                self.current_project_id = data.get("id")
                self.current_task_id = None
                self.current_project_name = data.get("name")
            else:
                # It's a Task
                self.current_task_id = data.get("id")
                self.current_project_id = data.get("project_id") or data.get("projectId") or self.current_task_id
                self.current_project_name = data.get("name")
            self._on_load_existing_clicked()

    def _on_load_existing_clicked(self) -> None:
        """Load existing files from the selected project/task directory."""
        selected_id = self.current_project_id or self.current_task_id
        if not selected_id:
            QMessageBox.warning(self, tr("dlg.info"), tr("upload.warn.select_task"))
            return

        project_dir = Path("workspace") / "projects" / selected_id
        raw_dir = project_dir / "raw"

        if not raw_dir.exists():
            # Try alternative path structure
            output_dir = Path("workspace") / "outputs" / selected_id
            raw_dir = output_dir / "raw"

        if not raw_dir.exists():
            QMessageBox.information(self, tr("dlg.info"), tr("upload.warn.no_files"))
            return

        self._clear_files()
        self._load_files_from_directory(raw_dir)

        # Also check shared ATX directory
        shared_atx = Path("workspace/shared/atx")
        if shared_atx.exists():
            self._add_shared_atx_files(shared_atx)

        self._on_file_list_changed()
        self._update_metrics_from_loaded_files()

        obs_count = self.obs_files.count()
        self.status_label.setText(tr("upload.status.loaded").format(obs_count))
        self.status_label.setStyleSheet(f"color: {C.SUCCESS}; font-size: 13px;")

    def _update_metrics_from_loaded_files(self) -> None:
        """Update metric indicators and process button based on loaded files."""
        obs_count = self.obs_files.count()
        sp3_count = self.sp3_files.count()
        atx_count = self.atx_files.count()
        clk_count = self.clk_files.count()
        nav_count = self.nav_files.count()

        stations = set()
        for i in range(self.obs_files.count()):
            item = self.obs_files.item(i)
            data = item.data(Qt.ItemDataRole.UserRole) if item else None
            if data:
                stations.add(data.get("station", ""))

        self._update_metric_indicators(stations, obs_count, sp3_count, atx_count, clk_count, nav_count)

    def _load_files_from_directory(self, directory: Path) -> None:
        """Recursively load files from directory into appropriate file lists."""
        file_mappings = {
            "OBS": self.obs_files,
            "SP3": self.sp3_files,
            "ATX": self.atx_files,
            "CLK": self.clk_files,
            "NAV": self.nav_files,
        }

        for file_path in directory.rglob("*"):
            if not file_path.is_file():
                continue
            # Skip compressed/temp files
            suffix = file_path.suffix.lower()
            if suffix in {".gz", ".zip", ".Z", ".part", ".tmp"}:
                continue
            filename = file_path.name
            ftype = FileTypeDetector.detect_file_type(filename)
            if ftype and ftype in file_mappings:
                target_list = file_mappings[ftype]
                item = QListWidgetItem(filename)
                item.setData(Qt.ItemDataRole.UserRole, {
                    "path": str(file_path.resolve()),
                    "type": ftype,
                    "system": FileTypeDetector.detect_system(filename),
                    "station": FileTypeDetector.detect_station(filename),
                })
                target_list.addItem(item)

    def _add_shared_atx_files(self, atx_dir: Path) -> None:
        """Add ATX files from shared directory if no ATX already loaded."""
        if self.atx_files.count() > 0:
            return
        for file_path in atx_dir.glob("*"):
            if not file_path.is_file():
                continue
            suffix = file_path.suffix.lower()
            if suffix in {".gz", ".zip", ".Z", ".part", ".tmp"}:
                continue
            ftype = FileTypeDetector.detect_file_type(file_path.name)
            if ftype == "ATX":
                item = QListWidgetItem(file_path.name)
                item.setData(Qt.ItemDataRole.UserRole, {
                    "path": str(file_path.resolve()),
                    "type": "ATX",
                    "system": "UNKNOWN",
                    "station": "GLOBAL",
                })
                self.atx_files.addItem(item)

    def _clear_all(self) -> None:
        self._stop_all_running_tasks()
        self._stop_progress_timer()
        self._reset_progress()
        self._clear_files()

    def _stop_all_running_tasks(self) -> None:
        rsp = self.bus.dispatch(channels.TASK_LIST, {})
        if not rsp.success:
            return
        stopped = []
        for task in rsp.data or []:
            if task.get("status") == "RUNNING":
                task_id = task.get("id")
                if task_id:
                    self.bus.dispatch(channels.TASK_STOP, {"taskId": task_id})
                    stopped.append(task_id)
        if stopped:
            self.status_label.setText(tr("upload.status.stopped_tasks").format(len(stopped)))
            self.status_label.setStyleSheet(f"color: {C.WARNING}; font-size: 13px;")

    def _stop_current_task(self) -> None:
        if not self.current_task_id:
            return
        rsp = self.bus.dispatch(channels.TASK_STOP, {"taskId": self.current_task_id})
        if rsp.success:
            self.status_label.setText(tr("upload.status.stop_requested"))
            self.status_label.setStyleSheet(f"color: {C.WARNING}; font-size: 13px;")
            self.progress_label.setText(tr("upload.progress.stop_requested"))
            self.stop_btn.setEnabled(False)
        else:
            QMessageBox.warning(self, tr("dlg.warning"), tr("upload.warn.stop_failed"))

    def _reset_progress(self) -> None:
        self.current_task_id = None
        self.progress.hide()
        self.progress.setValue(0)
        self.progress_label.setText("")
        self.stop_btn.setEnabled(False)

    def _process(self) -> None:
        self._stop_all_running_tasks()

        obs_count = self.obs_files.count()
        sp3_count = self.sp3_files.count()
        atx_count = self.atx_files.count()

        if obs_count == 0:
            QMessageBox.warning(self, tr("dlg.warning"), tr("upload.warn.no_obs"))
            return

        selected_metrics = []
        if self.metric_roti.isChecked() and self.metric_roti._available:
            selected_metrics.append("ROTI")
        if self.metric_aatr.isChecked() and self.metric_aatr._available:
            selected_metrics.append("AATR")
        if self.metric_iaatr.isChecked() and self.metric_iaatr._available:
            selected_metrics.append("IAATR")
        if self.metric_dixsg.isChecked() and self.metric_dixsg._available:
            selected_metrics.append("DIXSG")
        if self.metric_sigma.isChecked() and self.metric_sigma._available:
            selected_metrics.append("SIGMA_PHI_F")
        if self.metric_s4c.isChecked() and self.metric_s4c._available:
            selected_metrics.append("S4C")

        if not selected_metrics:
            QMessageBox.warning(self, tr("dlg.warning"), tr("upload.warn.no_metric"))
            return

        if not self.uploaded_files:
            QMessageBox.warning(self, tr("dlg.warning"), tr("upload.warn.no_file"))
            return

        # If no project is selected, auto-detect from existing projects
        if not self.current_project_id:
            proj_rsp = self.bus.dispatch(channels.PROJECT_LIST, {})
            if proj_rsp.success and proj_rsp.data:
                self.current_project_id = proj_rsp.data[0].get("id")

        if not self.current_project_id:
            QMessageBox.warning(self, tr("dlg.warning"), tr("upload.warn.select_task"))
            return

        self.progress.show()
        self.progress.setValue(0)
        self.progress_label.setText(tr("upload.progress.scanning_files"))

        scan_rsp = self.bus.dispatch(
            channels.PROJECT_SCAN_FILES,
            {
                "projectId": self.current_project_id,
                "paths": [str(f.get("path", "")) for f in self.uploaded_files if f.get("path")],
                "metrics": selected_metrics,
            },
        )
        if not scan_rsp.success:
            self.progress.hide()
            self.progress_label.setText("")
            QMessageBox.critical(self, tr("dlg.error"), scan_rsp.error.message if scan_rsp.error else tr("upload.error.scan_files"))
            return

        self._scan_data = scan_rsp.data or {}
        files = self._scan_data.get("files") or []
        stations = self._scan_data.get("stations") or []
        dependency_summary = self._scan_data.get("dependencySummary") or {}

        station_ids = sorted({str(row.get("station_code") or "").upper() for row in stations if row.get("station_code")})
        if not station_ids:
            station_ids = sorted({str(row.get("station_id") or "").upper() for row in files if row.get("station_id")})
        if not station_ids:
            self.progress.hide()
            self.progress_label.setText("")
            QMessageBox.critical(self, tr("dlg.error"), tr("upload.error.no_station"))
            return

        system_list = sorted({sys for row in files for sys in (row.get("systems") or []) if sys})
        if not system_list:
            system_list = ["GPS"]

        # Filter by user-selected systems
        selected_systems = []
        if self.sys_gps.isChecked():
            selected_systems.append("GPS")
        if self.sys_glo.isChecked():
            selected_systems.append("GLO")
        if self.sys_gal.isChecked():
            selected_systems.append("GAL")
        if self.sys_bds.isChecked():
            selected_systems.append("BDS")
        if selected_systems:
            system_list = [s for s in system_list if s in selected_systems]
            if not system_list:
                system_list = selected_systems

        # Date range should be based on OBS files only (not SP3/CLK which may span more days)
        obs_dates = sorted({
            str(row.get("file_date") or "")
            for row in files
            if row.get("kind") == "OBS" and row.get("file_date")
        })
        if obs_dates:
            date_range = {"start": obs_dates[0], "end": obs_dates[-1]}
        else:
            # Fallback: use all file dates if no OBS dates found
            file_dates = sorted({str(row.get("file_date") or "") for row in files if row.get("file_date")})
            if file_dates:
                date_range = {"start": file_dates[0], "end": file_dates[-1]}
            else:
                date_range = self._detect_date_range()

        chain_level = "FORMAL"
        if selected_metrics and dependency_summary:
            levels = {str(row.get("chainLevel") or "FORMAL") for row in dependency_summary.values()}
            if "DEGRADED" in levels:
                chain_level = "DEGRADED"
            elif "EXPERIMENTAL" in levels:
                chain_level = "EXPERIMENTAL"

        # Build station-to-OBS-file mapping for RINEX data access
        station_obs_map = {}
        for row in files:
            if row.get("kind") == "OBS" and row.get("station_id"):
                station_obs_map[row["station_id"].upper()] = row.get("file_path", "")

        # Build date-based product paths for SP3/CLK/ATX/NAV so task_worker can find them
        date_providers: dict[str, dict] = {}
        for row in files:
            fd = row.get("file_date")
            if not fd:
                continue
            if fd not in date_providers:
                date_providers[fd] = {"sp3Paths": [], "clkPaths": [], "navPaths": []}
            dp = date_providers[fd]
            kind = row.get("kind", "")
            fpath = row.get("file_path", "")
            if kind == "SP3":
                dp["sp3Paths"].append(fpath)
            elif kind == "CLK":
                dp["clkPaths"].append(fpath)
            elif kind == "NAV":
                dp["navPaths"].append(fpath)

        # Collect global ATX path (not date-specific)
        atx_path_global = None
        for row in files:
            if row.get("kind") == "ATX":
                atx_path_global = row.get("file_path", "")
                break

        config = {
            "project_id": self.current_project_id,
            "station_ids": station_ids,
            "date_range": date_range,
            "systems": system_list,
            "metrics": selected_metrics,
            "chain_level": chain_level,
            "sampling_mode": "STANDARD_30S",
            "output_path": f"workspace/outputs/{self.current_project_id}",
            "parallelism": 2,
            "enable_intermediate_save": True,
            "enable_intermediate_preview": True,
            "enable_nav_fallback": any((row.get("kind") == "NAV") for row in files),
            "enable_experimental_sigma_phi_f": self.exp_sigma.isChecked(),
            "parameter_source": "auto",
            "threshold_source": "auto",
            "receiver_threshold_preset": None,
            "threshold_config": [],
            "algorithm_config": {},
            "provider_metadata": {
                "filePaths": [f.get("path", "") for f in self.uploaded_files if f.get("path")],
                "stationProviders": {
                    sid: {"obsPath": path, "coordinateSource": "RINEX_APPROX"}
                    for sid, path in station_obs_map.items()
                },
                "dateProviders": date_providers,
                "atxPath": atx_path_global,
            },
        }

        validate_rsp = self.bus.dispatch(channels.TASK_VALIDATE, {"config": config})
        if not validate_rsp.success:
            self.progress.hide()
            self.progress_label.setText("")
            QMessageBox.critical(self, tr("dlg.error"), validate_rsp.error.message if validate_rsp.error else tr("upload.error.validate_failed"))
            return

        validation = validate_rsp.data or {}
        issues = validation.get("issues") or []
        blocking_issues = [issue for issue in issues if issue.get("blocking")]
        warning_issues = [issue for issue in issues if not issue.get("blocking")]
        if blocking_issues:
            self.progress.hide()
            self.progress_label.setText("")
            message = "\n".join(f"- {issue.get('message', tr('upload.info.unknown_blocking'))}" for issue in blocking_issues[:8])
            self.status_label.setText(tr("upload.error.validate_blocked"))
            self.status_label.setStyleSheet(f"color: {C.DANGER}; font-size: 13px;")
            self.info_label.setText(message)
            QMessageBox.critical(self, tr("dlg.error"), tr("upload.error.validate_blocked_detail").format(message))
            return

        if validation.get("derivedChainLevel"):
            config["chain_level"] = validation.get("derivedChainLevel")
        if validation.get("derivedSamplingMode"):
            config["sampling_mode"] = validation.get("derivedSamplingMode")
        self._validated_config = config

        self.progress.setValue(35)
        self.progress_label.setText(tr("upload.progress.creating_task"))
        display_task_name = self._make_processing_task_name()

        create_rsp = self.bus.dispatch(
            channels.TASK_CREATE,
            {
                "name": display_task_name,
                "taskType": "SINGLE",
                "config": config,
            },
        )

        if not create_rsp.success:
            self.progress.hide()
            self.progress_label.setText("")
            QMessageBox.critical(self, tr("dlg.error"), create_rsp.error.message if create_rsp.error else tr("upload.error.create_task"))
            return

        task_id = create_rsp.data.get("task", {}).get("id")
        start_rsp = self.bus.dispatch(channels.TASK_START, {"taskId": task_id})

        if start_rsp.success:
            self.current_task_id = task_id
            self.stop_btn.setEnabled(True)
            warning_text = ""
            if warning_issues:
                warning_text = " | " + tr("upload.info.warning_prefix") + ": " + "; ".join(str(issue.get("message")) for issue in warning_issues[:3])
            self.progress_label.setText(tr("upload.progress.task_started").format(display_task_name))
            self.status_label.setText(tr("upload.progress.processing").format(display_task_name))
            self.status_label.setStyleSheet(f"color: {C.ACCENT_CYAN}; font-size: 13px;")
            self.info_label.setText(
                f"{tr('upload.info.station')}: {', '.join(station_ids)} | {tr('upload.info.system')}: {', '.join(system_list)} | {date_range['start']} {tr('upload.info.date_to')} {date_range['end']}{warning_text}"
            )
            self.progress.setValue(40)
            self._start_progress_timer()
        else:
            self.progress.hide()
            self.progress_label.setText("")
            QMessageBox.warning(self, tr("dlg.warning"), tr("upload.warn.start_failed"))

    def _make_processing_task_name(self) -> str:
        base = (self.current_project_name or "").strip()
        if not base and self.current_project_id:
            rsp = self.bus.dispatch(channels.PROJECT_LIST, {})
            if rsp.success:
                for project in rsp.data or []:
                    if project.get("id") == self.current_project_id:
                        base = str(project.get("name") or "").strip()
                        break
        if base:
            return f"{base} 计算任务"
        return f"数据处理任务（{len(self.uploaded_files)} 个文件）"

    def _start_progress_timer(self) -> None:
        if self._progress_timer is not None:
            self._progress_timer.stop()
        self._progress_timer = QTimer(self)
        self._progress_timer.timeout.connect(self._update_task_progress)
        self._progress_timer.start(2000)

    def _stop_progress_timer(self) -> None:
        if self._progress_timer is not None:
            self._progress_timer.stop()
            self._progress_timer = None

    def _update_task_progress(self) -> None:
        if not self.current_task_id:
            self._stop_progress_timer()
            return

        rsp = self.bus.dispatch(channels.TASK_GET, {"taskId": self.current_task_id})
        if not rsp.success:
            return

        data = rsp.data or {}
        task_inner = data.get("task", {})
        subtasks = data.get("subTasks", [])
        runtime = data.get("runtime") or {}
        status = task_inner.get("status", "")

        if status == "COMPLETED":
            self.progress.setValue(100)
            self.progress_label.setText(tr("upload.progress.task_completed"))
            self.status_label.setText(tr("upload.status.task_completed"))
            self.status_label.setStyleSheet(f"color: {C.SUCCESS}; font-size: 13px;")
            self.stop_btn.setEnabled(False)
            self._stop_progress_timer()
            return
        elif status == "FAILED":
            self.progress_label.setText(tr("upload.progress.task_failed"))
            self.status_label.setText(tr("upload.status.task_failed").format(task_inner.get('latest_error', tr('upload.info.unknown_error'))))
            self.status_label.setStyleSheet(f"color: {C.DANGER}; font-size: 13px;")
            self.stop_btn.setEnabled(False)
            self._stop_progress_timer()
            return
        elif status in ("STOPPING", "CANCELLED"):
            self.progress_label.setText(tr("upload.progress.status").format(status))
            self.status_label.setText(tr("upload.status.stop_requested") if status == "STOPPING" else tr("task.status.cancelled"))
            self.status_label.setStyleSheet(f"color: {C.WARNING}; font-size: 13px;")
            self.stop_btn.setEnabled(False)
            if status == "CANCELLED":
                self._stop_progress_timer()
            return
        elif status == "RUNNING":
            total = int(runtime.get("total") or 0)
            done = int(runtime.get("done") or 0)
            if total <= 0:
                total = len(subtasks)
                done = sum(1 for s in subtasks if s.get("status") in ("COMPLETED", "FAILED"))
            if total == 0:
                self.progress_label.setText(tr("upload.progress.initializing"))
                return
            pct = int(done / total * 100) if total > 0 else 0
            self.progress.setValue(pct)
            self.progress_label.setText(tr("upload.progress.running").format(done, total, pct))
            self.stop_btn.setEnabled(True)
        else:
            self.progress_label.setText(tr("upload.progress.status").format(status))

    def _detect_date_range(self) -> dict:
        dates = set()
        for f in self.uploaded_files:
            fname = os.path.basename(f.get("path", ""))
            match = re.search(r"\.(\d{2})[\d.]*\.", fname)
            if match:
                year_2digit = int(match.group(1))
                year = 2000 + year_2digit if year_2digit < 90 else 1900 + year_2digit
                dates.add(year)

        if dates:
            return {
                "start": f"{min(dates)}-01-01",
                "end": f"{max(dates)}-12-31",
            }
        return {"start": "2024-01-01", "end": "2024-12-31"}

    def _extract_date_from_filename(self, filename: str) -> str | None:
        """Extract date from RINEX filename (RINEX 2 DOY or RINEX 3 timestamp).

        RINEX 2: ssssDDD0.YYx -> DOY format (e.g., G142143E6.26O -> year=2026, DOY=143)
        RINEX 3: ssss_R_YYYYDOYHHMM_... -> timestamp format (e.g., G142143E6_R_20261430614_...)

        Returns: ISO date string (YYYY-MM-DD) or None if cannot extract.
        """
        import re
        from datetime import datetime, timedelta

        # Try RINEX 3 format first: _YYYYDOY_ (e.g., _20261430614_ = year 2026, DOY 143)
        # Example: G142143E6_R_20261430614_01D_15S_MO.rnx
        match_rnx3 = re.search(r'_(\d{4})(\d{3})(\d{4})_', filename)
        if match_rnx3:
            year = int(match_rnx3.group(1))
            doy = int(match_rnx3.group(2))
            if 2000 <= year <= 2100 and 1 <= doy <= 366:
                try:
                    date = datetime(year, 1, 1) + timedelta(days=doy - 1)
                    return f"{year:04d}-{date.month:02d}-{date.day:02d}"
                except ValueError:
                    pass

        # Try RINEX 2 format: find all 3-digit numbers and use the one that's a valid DOY
        # Example: G142143E6.26O -> 143 is DOY (the one that's NOT the station code)
        # We find year from .XX pattern, then find valid DOY (001-366) closest to the end
        year_match = re.search(r'\.(\d{2})([A-Za-z])', filename)
        if year_match:
            year_2digit = int(year_match.group(1))
            year = 2000 + year_2digit if year_2digit < 90 else 1900 + year_2digit

            # Find all 3-digit numbers and pick the valid DOY that's closest to the extension
            doy_matches = re.findall(r'(\d{3})', filename)
            for m in reversed(doy_matches):  # Try from end to front
                doy = int(m)
                if 1 <= doy <= 366:
                    try:
                        date = datetime(year, 1, 1) + timedelta(days=doy - 1)
                        return f"{year:04d}-{date.month:02d}-{date.day:02d}"
                    except ValueError:
                        pass

        return None
