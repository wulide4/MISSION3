import gzip
from pathlib import Path

from isd.domain.enums import FileKind, ValidationStatus
from isd.infrastructure.filesystem.file_scan import FileScanner
from isd.infrastructure.filesystem.rinex_io import read_rinex_text


def _rinex3_header() -> str:
    def line(value: str, label: str) -> str:
        return f"{value:<60}{label}\n"

    return "".join(
        [
            line("     3.04           OBSERVATION DATA    M", "RINEX VERSION / TYPE"),
            line("TEST", "MARKER NAME"),
            line("     30.000", "INTERVAL"),
            line("G    2 L1C L2W", "SYS / # / OBS TYPES"),
            line("", "END OF HEADER"),
        ]
    )


def test_scanner_reads_gzip_rinex3_observation_header(tmp_path: Path) -> None:
    source = tmp_path / "ABCD00CHN_R_20240010000_01D_30S_MO.rnx.gz"
    with gzip.open(source, "wt", encoding="utf-8") as stream:
        stream.write(_rinex3_header())

    assert "RINEX VERSION / TYPE" in read_rinex_text(source)

    files, stations, issues = FileScanner().scan_project("project-1", [str(tmp_path)])

    assert not issues
    assert len(files) == 1
    assert files[0].kind is FileKind.OBS
    assert files[0].station_id == "TEST"
    assert files[0].file_date == "2024-01-01"
    assert files[0].validation_status is ValidationStatus.VALID
    assert [station.station_code for station in stations] == ["TEST"]


def test_scanner_marks_unreadable_compressed_observation_invalid(tmp_path: Path) -> None:
    source = tmp_path / "ABCD00CHN_R_20240010000_01D_30S_MO.rnx.gz"
    source.write_bytes(b"not a compressed RINEX file")

    files, _, issues = FileScanner().scan_project("project-1", [str(tmp_path)])

    assert not issues
    assert len(files) == 1
    assert files[0].kind is FileKind.OBS
    assert files[0].validation_status is ValidationStatus.INVALID
    assert files[0].issues == ["OBS_HEADER_READ_FAILED"]
