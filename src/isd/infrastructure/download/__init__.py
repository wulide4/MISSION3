# GNSS Data Download Module
# Based on FAST project by Chang Chuntao, GNSS Research Center, Wuhan University.
from isd.infrastructure.download.gnss_time import datetime2gnss, gnss2datetime, doy2gpswd, replace_time_wildcard
from isd.infrastructure.download.data_sources import FTP_SOURCES, FILE_KIND_SOURCES, DataSource, DownloadCandidate
from isd.infrastructure.download.downloader import GnssDownloader, DownloadTask, DownloadResult, download_sample_data
from isd.infrastructure.download.gnss_catalog import GnssCatalog, FileInfo, StationInfo
from isd.infrastructure.download.manager import (
    DownloadManager,
    DownloadProgress,
    ManagedDownloadResult,
    write_download_manifest,
)
from isd.infrastructure.download.auth import EarthdataAuth, earthdata_from_settings
