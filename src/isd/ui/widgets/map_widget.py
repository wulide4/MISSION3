"""Geographic map widget using Cartopy + Matplotlib rendered in a background thread.

Provides regional maps with coastlines, raster data overlay,
station markers, colorbar, and a time slider for 24-hour animation.
Heavy Cartopy rendering happens off the GUI thread to prevent freezes.
"""
from __future__ import annotations

import io
import math

import numpy as np
from matplotlib.figure import Figure
from matplotlib.colors import LinearSegmentedColormap
from PySide6.QtCore import Qt, QThread, QTimer, Signal, QObject

from isd.ui.theme import C
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

import cartopy.crs as ccrs
import cartopy.feature as cfeature

# ── High-contrast scintillation colormap ──
# Dark blue (quiet) → cyan → green → yellow → orange → red → white (extreme)
# Emphasizes contrast at low-mid range where most scintillation values lie.

_SCINT_DATA = [
    (0.05, 0.00, 0.20),   # deep blue-black (no scintillation)
    (0.05, 0.10, 0.45),   # dark blue
    (0.00, 0.30, 0.70),   # blue
    (0.00, 0.55, 0.85),   # light blue
    (0.00, 0.70, 0.60),   # teal
    (0.00, 0.80, 0.20),   # green
    (0.40, 0.90, 0.00),   # yellow-green
    (0.80, 0.90, 0.00),   # yellow
    (1.00, 0.70, 0.00),   # orange
    (1.00, 0.40, 0.00),   # dark orange
    (0.95, 0.10, 0.00),   # red
    (0.85, 0.00, 0.10),   # deep red
    (0.70, 0.00, 0.40),   # magenta (extreme)
]

_scint_cmap = LinearSegmentedColormap.from_list("scint", _SCINT_DATA, N=256)


def _render_to_bytes(
    frame_info: dict,
    grid_2d: np.ndarray,
    hour: int,
    station_bounds: tuple | None,
) -> bytes:
    """Render a map frame to PNG bytes (called from background thread)."""
    fig = Figure(figsize=(10, 5), dpi=100, facecolor="#121a2e")
    ax = fig.add_subplot(1, 1, 1, projection=ccrs.PlateCarree())
    ax.set_facecolor("#121a2e")

    lat_edges = frame_info["lat_edges"]
    lon_edges = frame_info["lon_edges"]
    lon_2d, lat_2d = np.meshgrid(lon_edges, lat_edges)

    if grid_2d is not None:
        data_2d = grid_2d
    else:
        data_2d = np.full((len(lat_edges) - 1, len(lon_edges) - 1), np.nan)

    # Features
    ax.add_feature(cfeature.LAND, facecolor="#5a8a5a", alpha=0.7)
    ax.add_feature(cfeature.OCEAN, facecolor="#080c14")
    ax.coastlines(resolution="110m", color="#8899bb", linewidth=0.8)

    lat_lo = frame_info["lat_lo"]
    lat_hi = frame_info["lat_hi"]
    lon_lo = frame_info["lon_lo"]
    lon_hi = frame_info["lon_hi"]

    # Gridlines
    gl = ax.gridlines(
        draw_labels=True, color="#8899bb", alpha=0.7,
        linestyle="--", linewidth=0.6,
    )
    gl.top_labels = False
    gl.right_labels = False
    gl.xlabel_style = {"color": "#aabbcc", "size": 8}
    gl.ylabel_style = {"color": "#aabbcc", "size": 8}

    # Auto-zoom to station region
    ax.set_extent([lon_lo, lon_hi, lat_lo, lat_hi], crs=ccrs.PlateCarree())

    # Raster overlay
    masked_data = np.ma.masked_where(np.isnan(data_2d), data_2d)
    mesh = ax.pcolormesh(
        lon_2d, lat_2d, masked_data,
        transform=ccrs.PlateCarree(),
        cmap=_scint_cmap,
        vmin=frame_info["vmin"],
        vmax=frame_info["vmax"],
        shading="flat",
    )

    # Station markers
    for sta in frame_info.get("stations", []):
        slat = sta.get("latitude")
        slon = sta.get("longitude")
        code = sta.get("station_code", "")
        if slat is None or slon is None:
            continue
        ax.plot(
            slon, slat, marker="o", color="#ffd700", markersize=7,
            markeredgecolor="white", markeredgewidth=0.8,
            transform=ccrs.PlateCarree(), zorder=5,
        )
        ax.text(
            slon + 0.5, slat + 0.5, code, color="#ffd700", fontsize=8,
            fontweight="bold", transform=ccrs.PlateCarree(), zorder=5,
        )

    # Title
    metric = frame_info.get("metric", "")
    ax.set_title(
        f"{metric} Hour - {hour}" if metric else f"Hour {hour}",
        color="#ffffff", fontsize=13, pad=10, fontweight="bold",
    )

    # Colorbar
    cbar = fig.colorbar(mesh, ax=ax, orientation="vertical", pad=0.05, shrink=0.8, aspect=30)
    dixsg_levels = frame_info.get("dixsg_levels")
    if dixsg_levels is not None and dixsg_levels > 0:
        n_levels = dixsg_levels + 1
        ticks = np.linspace(0.5, n_levels - 0.5, n_levels)
        labels = [str(i) for i in range(n_levels)]
        cbar.set_ticks(ticks)
        cbar.set_ticklabels(labels)
        mesh.set_clim(0, n_levels)
    cbar.set_label(frame_info.get("unit", ""), color="#cccccc", fontsize=10)
    cbar.ax.yaxis.set_tick_params(color="#cccccc", labelsize=8)
    for lbl in cbar.ax.yaxis.get_ticklabels():
        lbl.set_color("#cccccc")

    fig.tight_layout(pad=1.5)

    buf = io.BytesIO()
    fig.savefig(buf, format="png", facecolor=fig.get_facecolor())
    buf.seek(0)
    return buf.getvalue()


class _RenderWorker(QObject):
    """Renders a map frame in a background thread."""
    finished = Signal(bytes, int, int)  # (png_bytes, hour, version)

    def __init__(self, frame_info: dict, grid_2d: np.ndarray | None,
                 hour: int, station_bounds: tuple | None,
                 version: int) -> None:
        super().__init__()
        self._frame_info = frame_info
        self._grid_2d = grid_2d
        self._hour = hour
        self._station_bounds = station_bounds
        self._version = version

    def run(self) -> None:
        try:
            png_data = _render_to_bytes(
                self._frame_info, self._grid_2d, self._hour, self._station_bounds,
            )
            self.finished.emit(png_data, self._hour, self._version)
        except Exception:
            self.finished.emit(b"", self._hour, self._version)


class MapWidget(QWidget):
    """Geographic map widget with time slider for animated regional maps.

    Heavy Cartopy rendering is done in a background QThread. The GUI thread
    only displays the resulting image, so it never freezes.
    """

    hour_changed = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)

        self._grid_3d: np.ndarray | None = None
        self._current_hour = 0
        self._n_hours = 0
        self._frame_info: dict = {}
        self._station_bounds: tuple | None = None
        self._rendered = False
        self._slider_timer: QTimer | None = None
        self._render_version = 0  # Monotonically increasing version counter

        # Image display
        self._image_label = QLabel()
        self._image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._image_label.setMinimumHeight(300)
        self._image_label.setStyleSheet("background-color: #121a2e;")

        # Background render thread
        self._render_thread: QThread | None = None
        self._render_worker: _RenderWorker | None = None
        # Park old threads here so they don't get GC'd while still running.
        # Cleaned up lazily in _invalidate_render().
        self._zombie_threads: list[QThread] = []

        # Time slider
        self._slider = QSlider(Qt.Orientation.Horizontal)
        self._slider.setRange(0, 23)
        self._slider.setValue(0)
        self._slider.setTickPosition(QSlider.TickPosition.TicksBelow)
        self._slider.setTickInterval(1)
        self._slider.valueChanged.connect(self._on_slider_changed)

        self._hour_label = QLabel("Hour: 0")
        self._hour_label.setStyleSheet("color: #8b9bb4; font-size: 12px; min-width: 60px;")

        self._play_btn = QPushButton("▶ 播放")
        self._play_btn.setFixedHeight(28)
        self._play_btn.setStyleSheet(self._play_style("play"))
        self._play_btn.clicked.connect(self._toggle_play)

        self._play_timer = QTimer(self)
        self._play_timer.timeout.connect(self._play_tick)

        slider_layout = QHBoxLayout()
        slider_layout.addWidget(self._hour_label)
        slider_layout.addWidget(self._slider, 1)
        slider_layout.addWidget(self._play_btn)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._image_label, 1)
        layout.addLayout(slider_layout)

    # ── Public API ──

    def set_station_bounds(self, stations: list[dict]) -> None:
        if not stations:
            return
        lats = [s["latitude"] for s in stations if s.get("latitude") is not None]
        lons = [s["longitude"] for s in stations if s.get("longitude") is not None]
        if not lats or not lons:
            return
        lat_lo = min(lats) - 5.0
        lat_hi = max(lats) + 5.0
        lon_lo = min(lons) - 8.0
        lon_hi = max(lons) + 8.0
        lat_lo, lat_hi = max(-90.0, lat_lo), min(90.0, lat_hi)
        lon_lo, lon_hi = max(-180.0, lon_lo), min(180.0, lon_hi)
        self._station_bounds = (lon_lo, lon_hi, lat_lo, lat_hi)
        self._rendered = False

    def ensure_rendered(self) -> None:
        if self._rendered:
            # Re-render to match current widget size
            if self._frame_info:
                self._start_render(self._current_hour)
            elif self._station_bounds:
                self._start_render_empty()
            return
        self._rendered = True
        if self._frame_info:
            self._start_render(self._current_hour)
        else:
            self._start_render_empty()

    def set_map_data(
        self,
        grid_3d: np.ndarray,
        lat_edges: np.ndarray,
        lon_edges: np.ndarray,
        stations: list[dict] | None = None,
        metric: str = "",
        unit: str = "",
        vmin: float = 0.0,
        vmax: float = 1.0,
        dixsg_levels: int | None = None,
    ) -> None:
        self._grid_3d = grid_3d
        n_hours = grid_3d.shape[0] if grid_3d.ndim == 3 else 1
        self._n_hours = n_hours
        self._slider.setRange(0, max(0, n_hours - 1))
        self._slider.setValue(0)
        self._current_hour = 0

        self._frame_info = {
            "lat_edges": lat_edges,
            "lon_edges": lon_edges,
            "lat_lo": float(lat_edges[0]),
            "lat_hi": float(lat_edges[-1]),
            "lon_lo": float(lon_edges[0]),
            "lon_hi": float(lon_edges[-1]),
            "stations": stations or [],
            "metric": metric,
            "unit": unit,
            "vmin": vmin,
            "vmax": vmax,
            "dixsg_levels": dixsg_levels,
        }

        self._start_render(0)
        self._rendered = True

    def update_data_only(self, grid_3d: np.ndarray) -> None:
        self._grid_3d = grid_3d
        self._start_render(self._current_hour)

    def clear(self) -> None:
        self._invalidate_render()
        self._frame_info = {}
        self._grid_3d = None
        self._n_hours = 0
        self._slider.setRange(0, 23)
        self._slider.setValue(0)
        self._current_hour = 0
        self._hour_label.setText("Hour: 0")
        self._rendered = False
        self._image_label.clear()
        self._image_label.setStyleSheet("background-color: #121a2e;")

    # ── Background rendering ──

    def _invalidate_render(self) -> None:
        """Bump version so any in-flight render result is discarded."""
        self._render_version += 1
        # Move current thread to zombie list so it won't be GC'd while running.
        # The version check in _on_render_done ensures its result is ignored.
        if self._render_thread is not None:
            self._zombie_threads.append(self._render_thread)
        self._render_thread = None
        self._render_worker = None
        # Reap finished zombies
        self._zombie_threads = [t for t in self._zombie_threads if t.isRunning()]

    def _start_render(self, hour: int) -> None:
        self._invalidate_render()

        info = self._frame_info
        if not info:
            return

        grid_2d = None
        if self._grid_3d is not None:
            grid_2d = self._grid_3d[hour] if self._grid_3d.ndim == 3 else self._grid_3d

        version = self._render_version
        self._render_thread = QThread()
        self._render_worker = _RenderWorker(info, grid_2d, hour, self._station_bounds, version)
        self._render_worker.moveToThread(self._render_thread)
        self._render_thread.started.connect(self._render_worker.run)
        self._render_worker.finished.connect(self._on_render_done)
        self._render_worker.finished.connect(self._render_thread.quit)
        self._render_thread.start()

    def _start_render_empty(self) -> None:
        """Render an empty map (coastlines only) in background."""
        self._invalidate_render()

        if not self._station_bounds:
            return

        lon_lo, lon_hi, lat_lo, lat_hi = self._station_bounds
        grid_res = 1.0
        lat_edges = np.arange(lat_lo, lat_hi + grid_res * 0.5, grid_res)
        lon_edges = np.arange(lon_lo, lon_hi + grid_res * 0.5, grid_res)
        empty_info = {
            "lat_edges": lat_edges,
            "lon_edges": lon_edges,
            "lat_lo": lat_lo,
            "lat_hi": lat_hi,
            "lon_lo": lon_lo,
            "lon_hi": lon_hi,
            "stations": [],
            "metric": "",
            "unit": "",
            "vmin": 0.0,
            "vmax": 1.0,
            "dixsg_levels": None,
        }

        version = self._render_version
        self._render_thread = QThread()
        self._render_worker = _RenderWorker(empty_info, None, 0, self._station_bounds, version)
        self._render_worker.moveToThread(self._render_thread)
        self._render_thread.started.connect(self._render_worker.run)
        self._render_worker.finished.connect(self._on_render_done)
        self._render_worker.finished.connect(self._render_thread.quit)
        self._render_thread.start()

    def _on_render_done(self, png_data: bytes, hour: int, version: int) -> None:
        # Discard stale results from superseded render requests
        if version != self._render_version:
            return
        if not png_data:
            return
        img = QImage()
        img.loadFromData(png_data)
        if img.isNull():
            return
        scaled = img.scaled(
            self._image_label.size(),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self._image_label.setPixmap(QPixmap.fromImage(scaled))

    # ── Slider ──

    def _on_slider_changed(self, value: int) -> None:
        self._current_hour = value
        self._hour_label.setText(f"Hour: {value}")
        self.hour_changed.emit(value)
        # Debounce: wait 200ms after last slider change before rendering
        if self._frame_info and self._rendered:
            if self._slider_timer is None:
                self._slider_timer = QTimer(self)
                self._slider_timer.setSingleShot(True)
                self._slider_timer.timeout.connect(self._do_slider_render)
            self._slider_timer.start(200)

    def _do_slider_render(self) -> None:
        self._start_render(self._current_hour)

    def _toggle_play(self) -> None:
        if self._play_timer.isActive():
            self._play_timer.stop()
            self._play_btn.setText("▶ 播放")
            self._play_btn.setStyleSheet(self._play_style("play"))
        else:
            self._play_timer.start(800)
            self._play_btn.setText("⏸ 暂停")
            self._play_btn.setStyleSheet(self._play_style("pause"))

    def _play_style(self, state: str) -> str:
        color = C.SUCCESS if state == "play" else C.DANGER
        return f"""
            QPushButton {{
                background: {C.BG_SURFACE}; color: {color};
                border: 1px solid {color}; border-radius: 14px;
                font-size: 11px; font-weight: bold; padding: 0 12px;
            }}
            QPushButton:hover {{
                background: rgba(0, 230, 118, 0.15); border-color: {color};
            }}
        """

    def _play_tick(self) -> None:
        nxt = (self._current_hour + 1) % 24
        self._slider.setValue(nxt)


def render_composite_24h(
    frame_info: dict,
    grid_3d: np.ndarray,
    output_path: str,
    fmt: str = "png",
    station_bounds: tuple | None = None,
) -> str:
    """Render 24 hourly maps into a single 6x4 grid image (academic paper style).

    Light background, white oceans, gray coastlines, serif fonts,
    shared colorbar with tick labels, and station markers in publication style.

    Args:
        frame_info: Dict with lat_edges, lon_edges, stations, metric, unit, vmin, vmax.
        grid_3d: (24, nlat, nlon) data array.
        output_path: File path to save the composite image.
        fmt: Output format — 'png', 'jpg', or 'pdf'.
        station_bounds: Optional (lon_lo, lon_hi, lat_lo, lat_hi) override.

    Returns:
        The output_path string.
    """
    n_hours = grid_3d.shape[0] if grid_3d.ndim == 3 else 1
    nrows, ncols = 6, 4

    fig = Figure(figsize=(16, 22), dpi=300, facecolor="white")

    lat_edges = frame_info["lat_edges"]
    lon_edges = frame_info["lon_edges"]
    lon_2d, lat_2d = np.meshgrid(lon_edges, lat_edges)
    vmin = frame_info.get("vmin", 0.0)
    vmax = frame_info.get("vmax", 1.0)
    metric = frame_info.get("metric", "")
    unit = frame_info.get("unit", "")
    stations = frame_info.get("stations", [])

    lat_lo = frame_info.get("lat_lo", float(lat_edges[0]))
    lat_hi = frame_info.get("lat_hi", float(lat_edges[-1]))
    lon_lo = frame_info.get("lon_lo", float(lon_edges[0]))
    lon_hi = frame_info.get("lon_hi", float(lon_edges[-1]))
    if station_bounds:
        lon_lo, lon_hi, lat_lo, lat_hi = station_bounds

    last_mesh = None
    for h in range(min(n_hours, nrows * ncols)):
        ax = fig.add_subplot(nrows, ncols, h + 1, projection=ccrs.PlateCarree())
        ax.set_facecolor("white")

        # Academic style: light gray land, white ocean
        ax.add_feature(cfeature.LAND, facecolor="#f0f0f0", edgecolor="none")
        ax.add_feature(cfeature.OCEAN, facecolor="white")
        ax.coastlines(resolution="110m", color="#333333", linewidth=0.4)
        # Country borders for additional geographic context
        ax.add_feature(cfeature.BORDERS, linestyle=":", linewidth=0.3, edgecolor="#999999")

        ax.set_extent([lon_lo, lon_hi, lat_lo, lat_hi], crs=ccrs.PlateCarree())

        # Lat/lon grid lines with labels on left/bottom edges only
        gl = ax.gridlines(
            draw_labels=True, color="#cccccc", alpha=0.8,
            linestyle="--", linewidth=0.3,
        )
        gl.top_labels = False
        gl.right_labels = False
        gl.xlabel_style = {"size": 6, "color": "#333333"}
        gl.ylabel_style = {"size": 6, "color": "#333333"}

        if grid_3d.ndim == 3 and h < grid_3d.shape[0]:
            data_2d = grid_3d[h]
        else:
            data_2d = np.full((len(lat_edges) - 1, len(lon_edges) - 1), np.nan)

        masked = np.ma.masked_where(np.isnan(data_2d), data_2d)
        last_mesh = ax.pcolormesh(
            lon_2d, lat_2d, masked,
            transform=ccrs.PlateCarree(),
            cmap=_scint_cmap, vmin=vmin, vmax=vmax, shading="flat",
        )

        # Station markers: black triangle with label
        for sta in stations:
            slat = sta.get("latitude")
            slon = sta.get("longitude")
            code = sta.get("station_code", "")
            if slat is None or slon is None:
                continue
            ax.plot(
                slon, slat, marker="^", color="black", markersize=5,
                markeredgecolor="black", markeredgewidth=0.5,
                transform=ccrs.PlateCarree(), zorder=5,
            )
            if code:
                ax.text(
                    slon + 0.3, slat + 0.3, code, color="black", fontsize=5,
                    fontweight="bold", transform=ccrs.PlateCarree(), zorder=5,
                )

        # Subplot title: "(a) 00:00 UT" style
        letter = chr(ord("a") + h)
        ax.set_title(
            f"({letter}) {h:02d}:00 UT",
            fontsize=8, color="black", pad=4, fontfamily="serif",
        )
        ax.tick_params(labelsize=5, colors="#333333")

    # Suptitle — academic style
    fig.suptitle(
        f"{metric} — 24-Hour Spatial Distribution" if metric else "24-Hour Spatial Distribution",
        fontsize=14, fontweight="bold", color="black", y=0.99, fontfamily="serif",
    )

    # Shared colorbar on the right
    if last_mesh is not None:
        cbar_ax = fig.add_axes([0.94, 0.10, 0.015, 0.80])
        cbar = fig.colorbar(last_mesh, cax=cbar_ax, orientation="vertical")
        cbar.set_label(unit, fontsize=9, color="black", fontfamily="serif")
        cbar.ax.tick_params(labelsize=7, colors="black")

    fig.subplots_adjust(
        left=0.06, right=0.92, top=0.95, bottom=0.03,
        wspace=0.20, hspace=0.28,
    )
    fig.savefig(output_path, format=fmt, facecolor="white")
    return output_path
