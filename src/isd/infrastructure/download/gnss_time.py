# -*- coding: utf-8 -*-
"""
GNSS Time conversion utilities.
Based on FAST project by Chang Chuntao, GNSS Research Center, Wuhan University.
"""
from __future__ import annotations

import datetime


def datetime2gnss(time: datetime.datetime) -> tuple[list[int], list[int], list[int], list[float]]:
    """
    Convert datetime to GNSS time components.

    Returns:
        YearMonthDay: [year, month, day]
        GPSWeekDay: [gps_week, day_of_week]
        YearDoy: [year, day_of_year]
        MjdSod: [modified_julian_date, seconds_of_day]
    """
    YearMonthDay = [time.year, time.month, time.day]
    gps_week_del_time = time - datetime.datetime(year=1980, month=1, day=6)
    gps_week = gps_week_del_time.days // 7
    gps_week_day = gps_week_del_time.days - gps_week * 7
    GPSWeekDay = [gps_week, gps_week_day]

    del_time = time - datetime.datetime(year=time.year, month=1, day=1)
    doy = del_time.days + 1
    YearDoy = [time.year, doy]

    mjd_t0 = datetime.datetime(1858, 11, 17, 0, 0, 0, 0)
    mjd = (time - mjd_t0).days
    sod = time.hour * 3600.0 + time.minute * 60.0 + time.second + time.microsecond / 1000000.0
    MjdSod = [mjd, sod]

    return YearMonthDay, GPSWeekDay, YearDoy, MjdSod


def gnss2datetime(gnss_time: str, time_type: str) -> datetime.datetime:
    """
    Convert GNSS time string to datetime.

    Args:
        gnss_time: Time string (e.g., "2024 001" for YearDoy)
        time_type: Format type - "YearDoy", "YearMonthDay", "GPSWeekDay", "MjdSod"
    """
    parts = gnss_time.split()
    if time_type == "YearMonthDay":
        return datetime.datetime(int(parts[0]), int(parts[1]), int(parts[2]), 0, 0, 0, 0)
    elif time_type == "YearDoy":
        day1 = datetime.datetime(int(parts[0]), 1, 1, 0, 0, 0, 0)
        return day1 + datetime.timedelta(days=int(parts[1]) - 1)
    elif time_type == "GPSWeekDay":
        wd1 = datetime.datetime(year=1980, month=1, day=6)
        return wd1 + datetime.timedelta(weeks=int(parts[0])) + datetime.timedelta(days=int(parts[1]))
    elif time_type == "MjdSod":
        mjd_t0 = datetime.datetime(1858, 11, 17, 0, 0, 0, 0)
        return mjd_t0 + datetime.timedelta(days=int(parts[0])) + datetime.timedelta(seconds=float(parts[1]))
    else:
        raise ValueError(f"Unsupported time type: {time_type}")


def doy2gpswd(year: int, doy: int) -> tuple[int, int]:
    """Convert year and day-of-year to GPS week and day-of-week."""
    time = gnss2datetime(f"{year} {doy}", "YearDoy")
    _, gps_week_day, _, _ = datetime2gnss(time)
    return gps_week_day[0], gps_week_day[1]


def replace_time_wildcard(template: str, time: datetime.datetime) -> str:
    """
    Replace time wildcards in FTP URL templates.

    Wildcards:
        <YYYY>: 4-digit year
        <YY>: 2-digit year
        <YEAR>: 4-digit year (same as YYYY)
        <DOY>: 3-digit day-of-year
        <GPSW>: GPS week number
        <GPSWD>: GPS week + day (e.g., 20895)
        <MM>: 2-digit month
        <MMM>: 3-letter month abbreviation
    """
    gps_week, gps_day = doy2gpswd(time.year, time.timetuple().tm_yday)

    replacements = {
        "<YYYY>": f"{time.year}",
        "<YEAR>": f"{time.year}",
        "<YY>": f"{time.year % 100:02d}",
        "<DOY>": f"{time.timetuple().tm_yday:03d}",
        "<GPSW>": str(gps_week),
        "<GPSWD>": f"{gps_week}{gps_day}",
        "<MM>": f"{time.month:02d}",
        "<MMM>": _month_abbr(time.month),
    }

    result = template
    for key, value in replacements.items():
        result = result.replace(key, value)
    return result


def _month_abbr(month: int) -> str:
    """Get 3-letter month abbreviation."""
    months = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
    return months[month - 1]