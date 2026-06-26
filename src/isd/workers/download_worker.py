from __future__ import annotations

from PySide6.QtCore import QThread, Signal

from isd.infrastructure.download.auth import EarthdataAuth
from isd.infrastructure.download.gnss_catalog import GnssCatalog
from isd.infrastructure.download.manager import DownloadManager, DownloadProgress


class CatalogThread(QThread):
    progress = Signal(str)
    finished = Signal(object)
    error = Signal(str)

    def __init__(self, sites, start_date, end_date, data_types, earthdata_auth):
        super().__init__()
        self.sites = sites
        self.start_date = start_date
        self.end_date = end_date
        self.data_types = data_types
        self.earthdata_auth = earthdata_auth

    def run(self) -> None:
        try:
            catalog = GnssCatalog(
                progress_callback=self.progress.emit,
                earthdata_auth=self.earthdata_auth,
            )
            result = catalog.list_stations(self.sites, self.start_date, self.end_date, self.data_types)
            self.finished.emit(result)
        except Exception as exc:  # noqa: BLE001
            self.error.emit(str(exc))


class DownloadThread(QThread):
    progress = Signal(object)
    finished = Signal(list)
    error = Signal(str)

    def __init__(self, output_dir, files_to_download, earthdata_auth):
        super().__init__()
        self.output_dir = output_dir
        self.files_to_download = files_to_download
        self.earthdata_auth = earthdata_auth

    def run(self) -> None:
        try:
            manager = DownloadManager(
                self.output_dir,
                parallel=4,
                per_host=2,
                progress_callback=self._on_progress,
                earthdata_auth=self.earthdata_auth,
            )
            self.finished.emit(manager.download(self.files_to_download))
        except Exception as exc:  # noqa: BLE001
            self.error.emit(str(exc))

    def _on_progress(self, progress: DownloadProgress) -> None:
        self.progress.emit(progress)
