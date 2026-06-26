"""Home page globe overview with station markers and hourly heatmap playback."""
from __future__ import annotations

import io

import numpy as np
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg  # noqa: F401
from PySide6.QtCore import QObject, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QSlider, QVBoxLayout, QWidget

import cartopy.crs as ccrs
import cartopy.feature as cfeature
from shiboken6 import isValid

from isd.ui.theme import C


DPI = 120
_LAND_COLOR = "#17283c"
_OCEAN_COLOR = "#08111d"
_COAST_COLOR = "#4774a0"
_BORDER_COLOR = "#2f405c"
_STATION_COLOR = "#ffd700"

_SCINT_CMAP = LinearSegmentedColormap.from_list(
    "isd_scintillation",
    ["#0b1730", "#1d4ed8", "#7c4dff", "#ffb020", "#ff4d6d"],
    N=256,
)


class _GlobeRenderWorker(QObject):
    """Render the globe to PNG bytes outside the GUI thread."""

    finished = Signal(bytes, int)

    def __init__(
        self,
        stations: list[dict],
        grid_2d: np.ndarray | None,
        lat_edges: np.ndarray | None,
        lon_edges: np.ndarray | None,
        heatmap_title: str,
        width: int,
        height: int,
        version: int,
    ) -> None:
        super().__init__()
        self._stations = [dict(sta) for sta in stations]
        self._grid_2d = grid_2d.copy() if grid_2d is not None else None
        self._lat_edges = lat_edges.copy() if lat_edges is not None else None
        self._lon_edges = lon_edges.copy() if lon_edges is not None else None
        self._heatmap_title = heatmap_title
        self._width = max(640, int(width))
        self._height = max(360, int(height))
        self._version = version

    def run(self) -> None:
        try:
            self.finished.emit(self._render(), self._version)
        except Exception:
            self.finished.emit(b"", self._version)

    def _render(self) -> bytes:
        fig = Figure(
            figsize=(self._width / DPI, self._height / DPI),
            dpi=DPI,
            facecolor=C.BG_DARK,
        )
        ax = fig.add_subplot(1, 1, 1, projection=ccrs.Robinson())
        ax.set_facecolor(C.BG_DARK)
        ax.set_global()

        try:
            ax.add_feature(cfeature.OCEAN, facecolor=_OCEAN_COLOR, zorder=0)
            ax.add_feature(cfeature.LAND, facecolor=_LAND_COLOR, edgecolor="none", zorder=1)
            ax.add_feature(cfeature.COASTLINE, linewidth=0.45, edgecolor=_COAST_COLOR, zorder=2)
            ax.add_feature(
                cfeature.BORDERS,
                linewidth=0.22,
                edgecolor=_BORDER_COLOR,
                linestyle="--",
                zorder=2,
            )
        except Exception:
            pass

        gl = ax.gridlines(color="#203554", linewidth=0.35, linestyle="--", alpha=0.65)
        gl.xlabels_top = False
        gl.ylabels_right = False

        mesh = self._draw_heatmap(ax)
        if mesh is not None:
            cbar = fig.colorbar(mesh, ax=ax, orientation="vertical", pad=0.018, shrink=0.62, aspect=22)
            cbar.set_label("DIXSG", color=C.TEXT_SECONDARY, fontsize=8)
            cbar.ax.yaxis.set_tick_params(color=C.TEXT_SECONDARY, labelsize=7)
            for lbl in cbar.ax.yaxis.get_ticklabels():
                lbl.set_color(C.TEXT_SECONDARY)

        station_count = len(self._stations)
        if station_count <= 8:
            marker_size = 3.8
            label_font_size = 5.6
            max_labels = 6
            min_label_lat_gap = 6.0
            min_label_lon_gap = 10.0
        elif station_count <= 20:
            marker_size = 3.0
            label_font_size = 4.8
            max_labels = 4
            min_label_lat_gap = 8.0
            min_label_lon_gap = 14.0
        else:
            marker_size = 2.4
            label_font_size = 4.2
            max_labels = 0
            min_label_lat_gap = 12.0
            min_label_lon_gap = 18.0

        label_positions: list[tuple[float, float]] = []
        for sta in self._stations:
            lat = sta.get("latitude")
            lon = sta.get("longitude")
            if lat is None or lon is None:
                continue
            code = str(sta.get("station_code") or "")[:8]
            lat_f = float(lat)
            lon_f = float(lon)
            ax.plot(
                lon_f,
                lat_f,
                marker="o",
                color=_STATION_COLOR,
                markersize=marker_size,
                markeredgecolor="white",
                markeredgewidth=0.35,
                transform=ccrs.PlateCarree(),
                zorder=5,
            )
            label_is_clear = all(
                abs(lat_f - old_lat) >= min_label_lat_gap
                or abs(lon_f - old_lon) >= min_label_lon_gap
                for old_lat, old_lon in label_positions
            )
            if code and label_is_clear and len(label_positions) < max_labels:
                label_positions.append((lat_f, lon_f))
                ax.text(
                    lon_f + 0.7,
                    lat_f + 0.7,
                    code,
                    color=_STATION_COLOR,
                    fontsize=label_font_size,
                    fontweight="bold",
                    transform=ccrs.PlateCarree(),
                    zorder=6,
                )

        if self._heatmap_title:
            ax.set_title(self._heatmap_title, color=C.TEXT_SECONDARY, fontsize=10, pad=8)

        try:
            ax.spines["geo"].set_edgecolor("#315173")
            ax.spines["geo"].set_linewidth(0.8)
        except Exception:
            pass

        fig.tight_layout(pad=0.8)
        buf = io.BytesIO()
        fig.savefig(buf, format="png", facecolor=fig.get_facecolor(), dpi=DPI)
        buf.seek(0)
        return buf.getvalue()

    def _draw_heatmap(self, ax):
        if self._grid_2d is None or self._lat_edges is None or self._lon_edges is None:
            return None
        grid = np.asarray(self._grid_2d, dtype=float)
        if grid.ndim != 2 or not np.isfinite(grid).any():
            return None

        lon_2d, lat_2d = np.meshgrid(self._lon_edges, self._lat_edges)
        masked = np.ma.masked_where(~np.isfinite(grid), grid)
        finite = grid[np.isfinite(grid)]
        vmax = float(np.nanpercentile(finite, 98)) if finite.size else 1.0
        vmax = max(vmax, float(np.nanmax(finite)) if finite.size else 1.0, 1.0)
        return ax.pcolormesh(
            lon_2d,
            lat_2d,
            masked,
            transform=ccrs.PlateCarree(),
            cmap=_SCINT_CMAP,
            vmin=0.0,
            vmax=vmax,
            alpha=0.78,
            shading="auto",
            zorder=3,
        )


class GlobeOverview(QWidget):
    """Dashboard globe with optional 24-hour DIXSG playback."""

    rendered = Signal()
    hour_changed = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._stations: list[dict] = []
        self._grid: np.ndarray | None = None
        self._lat_edges: np.ndarray | None = None
        self._lon_edges: np.ndarray | None = None
        self._title = ""
        self._current_hour = 0
        self._hint_text = ""
        self._pixmap: QPixmap | None = None

        self._render_version = 0
        self._render_thread: QThread | None = None
        self._render_worker: _GlobeRenderWorker | None = None
        self._zombie_threads: list[QThread] = []
        self._render_timer: QTimer | None = None

        self.setMinimumSize(520, 360)
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        self._image_label = QLabel()
        self._image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._image_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._image_label.setStyleSheet(
            f"background-color: {C.BG_BASE}; border: none; border-radius: 6px;"
        )

        self._hint_label = QLabel(self._image_label)
        self._hint_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._hint_label.setWordWrap(True)
        self._hint_label.setStyleSheet(
            f"color: {C.TEXT_SECONDARY}; font-size: 14px; background: rgba(8,13,22,170);"
            "padding: 10px; border-radius: 6px;"
        )
        self._hint_label.hide()

        self._meta_label = QLabel("DIXSG 00:00")
        self._meta_label.setStyleSheet(f"color: {C.TEXT_SECONDARY}; font-size: 13px;")

        self._hour_label = QLabel("00:00")
        self._hour_label.setFixedWidth(46)
        self._hour_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._hour_label.setStyleSheet(f"color: {C.ACCENT_CYAN}; font-size: 13px; font-weight: 700;")

        self._slider = QSlider(Qt.Orientation.Horizontal)
        self._slider.setRange(0, 23)
        self._slider.setValue(0)
        self._slider.setTickInterval(1)
        self._slider.setTickPosition(QSlider.TickPosition.TicksBelow)
        self._slider.valueChanged.connect(self._on_hour_changed)
        self._slider.setStyleSheet(
            f"""
            QSlider::groove:horizontal {{
                height: 5px;
                background: {C.BG_BASE};
                border: 1px solid {C.BORDER};
                border-radius: 3px;
            }}
            QSlider::handle:horizontal {{
                width: 14px;
                margin: -5px 0;
                border-radius: 7px;
                background: {C.ACCENT_CYAN};
            }}
            QSlider::sub-page:horizontal {{
                background: {C.ACCENT};
                border-radius: 3px;
            }}
            """
        )

        control = QHBoxLayout()
        control.setContentsMargins(4, 0, 4, 0)
        control.setSpacing(10)
        control.addWidget(self._meta_label)
        control.addWidget(self._slider, 1)
        control.addWidget(self._hour_label)

        root.addWidget(self._image_label, 1)
        root.addLayout(control)

    def set_stations(self, stations: list[dict]) -> None:
        unique: dict[tuple[str, float, float], dict] = {}
        for sta in stations:
            try:
                lat = float(sta["latitude"])
                lon = float(sta["longitude"])
            except (KeyError, TypeError, ValueError):
                continue
            code = str(sta.get("station_code") or "")
            unique[(code, round(lat, 5), round(lon, 5))] = {
                "station_code": code,
                "latitude": lat,
                "longitude": lon,
            }
        self._stations = list(unique.values())
        if self._stations:
            self._hint_label.hide()
            self._hint_text = ""
        self._schedule_render()

    def set_heatmap(
        self,
        grid: np.ndarray,
        lat_edges: np.ndarray,
        lon_edges: np.ndarray,
        title: str = "",
        time_values: np.ndarray | None = None,
    ) -> None:
        arr = np.asarray(grid, dtype=float)
        if arr.ndim == 2:
            arr = arr[np.newaxis, :, :]
        self._grid = arr
        self._lat_edges = np.asarray(lat_edges, dtype=float)
        self._lon_edges = np.asarray(lon_edges, dtype=float)
        self._title = title
        n_hours = max(1, arr.shape[0])
        self._slider.setEnabled(n_hours > 1)
        self._slider.setRange(0, n_hours - 1)
        if self._current_hour >= n_hours:
            self._current_hour = 0
            self._slider.setValue(0)
        self._hint_text = ""
        self._hint_label.hide()
        self._update_labels(time_values)
        self._schedule_render()

    def clear_heatmap(self, label: str = "") -> None:
        self._grid = None
        self._lat_edges = None
        self._lon_edges = None
        self._title = ""
        self._slider.setEnabled(False)
        self._slider.setRange(0, 23)
        self._current_hour = 0
        self._slider.setValue(0)
        self._meta_label.setText("Stations")
        self._hour_label.setText("--")
        if label:
            self._hint_text = label
            self._hint_label.setText(label)
            self._hint_label.show()
        self._schedule_render()

    def set_empty(self, label: str) -> None:
        self._stations = []
        self.clear_heatmap(label)

    def render(self) -> None:
        self._start_render()

    def _current_grid(self) -> np.ndarray | None:
        if self._grid is None:
            return None
        idx = min(max(self._current_hour, 0), self._grid.shape[0] - 1)
        return self._grid[idx]

    def _update_labels(self, time_values: np.ndarray | None = None) -> None:
        label_hour = self._current_hour
        if time_values is not None and len(time_values) > self._current_hour:
            try:
                label_hour = int(time_values[self._current_hour])
            except (TypeError, ValueError):
                label_hour = self._current_hour
        self._hour_label.setText(f"{label_hour:02d}:00")
        self._meta_label.setText(f"DIXSG heatmap / {self._grid.shape[0] if self._grid is not None else 0}h")

    def _on_hour_changed(self, value: int) -> None:
        self._current_hour = int(value)
        self._update_labels()
        self.hour_changed.emit(self._current_hour)
        if self._grid is not None:
            self._schedule_render()

    def _schedule_render(self) -> None:
        if self._render_timer is not None:
            self._render_timer.stop()
        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.timeout.connect(self._start_render)
        self._render_timer.start(140)

    def _invalidate_render(self) -> None:
        self._render_version += 1
        if self._render_thread is not None and isValid(self._render_thread):
            self._zombie_threads.append(self._render_thread)
        self._render_thread = None
        self._render_worker = None
        alive_threads: list[QThread] = []
        for thread in self._zombie_threads:
            try:
                if isValid(thread) and thread.isRunning():
                    alive_threads.append(thread)
            except RuntimeError:
                pass
        self._zombie_threads = alive_threads

    def _start_render(self) -> None:
        self._invalidate_render()
        width = self._image_label.width()
        height = self._image_label.height()
        if width < 50 or height < 50:
            width, height = 900, 520

        self._render_worker = _GlobeRenderWorker(
            stations=self._stations,
            grid_2d=self._current_grid(),
            lat_edges=self._lat_edges,
            lon_edges=self._lon_edges,
            heatmap_title=self._title,
            width=width,
            height=height,
            version=self._render_version,
        )
        self._render_thread = QThread()
        self._render_worker.moveToThread(self._render_thread)
        self._render_thread.started.connect(self._render_worker.run)
        self._render_worker.finished.connect(self._on_render_done)
        self._render_worker.finished.connect(self._render_thread.quit)
        self._render_worker.finished.connect(self._render_worker.deleteLater)
        self._render_thread.finished.connect(self._render_thread.deleteLater)
        self._render_thread.start()

    def _on_render_done(self, png_data: bytes, version: int) -> None:
        if version != self._render_version or not png_data:
            return
        pixmap = QPixmap()
        pixmap.loadFromData(png_data)
        if pixmap.isNull():
            return
        self._pixmap = pixmap
        self._image_label.setPixmap(
            pixmap.scaled(
                self._image_label.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )
        if self._hint_text:
            self._hint_label.setText(self._hint_text)
            self._hint_label.show()
        else:
            self._hint_label.hide()
        self.rendered.emit()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._hint_label.setGeometry(self._image_label.rect().adjusted(24, 24, -24, -24))
        if self._pixmap:
            self._image_label.setPixmap(
                self._pixmap.scaled(
                    self._image_label.size(),
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
