# IANA time zones from assets/tz.txt (see tools/make_tz.mjs): validation, UTC
# offsets and en-US short zone names, as the simulator's Intl.DateTimeFormat.
import time

_zones = None
_rules = {}
_path = ["/system/apps/tuftgit/assets/tz.txt"]


def _load():
    global _zones
    if _zones is not None:
        return
    _zones = {}
    with open(_path[0]) as handle:
        for raw in handle:
            raw = raw.rstrip("\n")
            if not raw:
                continue
            if raw[0] == "@":
                space = raw.find(" ")
                _rules[raw[1:space]] = raw[space + 1:]
            else:
                space = raw.rfind(" ")
                _zones[raw[:space]] = raw[space + 1:]


def valid(name):
    """Intl accepts zone names case-insensitively but not with extra spaces."""
    if not isinstance(name, str):
        return False
    _load()
    return name.lower() in _zones


def _periods(name):
    _load()
    data = _rules[_zones[name.lower()]]
    if isinstance(data, str):
        periods = []
        for index, part in enumerate(data.split(";")):
            fields = part.split(",")
            if index == 0:
                periods.append((None, int(fields[0]), fields[1]))
            else:
                periods.append((int(fields[0]), int(fields[1]), fields[2]))
        _rules[_zones[name.lower()]] = data = periods
    return data


def zone(name, utc):
    """(offset minutes east of UTC, short name) at epoch seconds `utc`."""
    minute = utc // 60
    offset, short = 0, "UTC"
    for start, value, label in _periods(name):
        if start is not None and minute < start:
            break
        offset, short = value, label
    return offset, short


def fixed(hours):
    """Short name of a fixed whole/fractional hour offset, as `GMT+2`."""
    minutes = int(round(hours * 60))
    if not minutes:
        return "GMT"
    sign = "+" if minutes > 0 else "-"
    minutes = abs(minutes)
    label = "GMT" + sign + str(minutes // 60)
    if minutes % 60:
        label += ":" + "%02d" % (minutes % 60)
    return label


def clock(utc, offset_minutes):
    """24-hour HH:MM header clock."""
    parts = time.gmtime(int(utc) + offset_minutes * 60)
    return "%02d:%02d" % (parts[3], parts[4])


def local_time(name, utc):
    """en-US `h:mm AM Zone` for the profile card."""
    offset, short = zone(name, int(utc))
    parts = time.gmtime(int(utc) + offset * 60)
    hour = parts[3] % 12 or 12
    return "%d:%02d %s %s" % (hour, parts[4], "PM" if parts[3] >= 12 else "AM", short)


# The badge clock app's daylight saving rules for secrets.REGION:
# (hemisphere, week_in, month_in, weekday_in, hour_in,
#  week_out, month_out, weekday_out, hour_out, minutes clocks change by),
# week 0 = last week of the month, weekday 0 = Monday, transitions taken as UTC.
REGIONS = {
    "us": (0, 2, 3, 6, 2, 1, 11, 6, 2, 60),
    "cuba": (0, 2, 3, 6, 0, 1, 11, 6, 1, 60),
    "eu": (0, 0, 3, 6, 1, 0, 10, 6, 1, 60),
    "moldova": (0, 0, 3, 6, 2, 0, 10, 6, 3, 60),
    "lebanon": (0, 0, 3, 6, 0, 0, 10, 6, 0, 60),
    "egypt": (0, 0, 4, 4, 0, 0, 10, 3, 24, 60),
    "chile": (1, 1, 9, 5, 24, 1, 4, 5, 24, 60),
    "australia": (1, 1, 10, 6, 2, 1, 4, 6, 3, 60),
    "nz": (1, 0, 9, 6, 2, 1, 4, 6, 3, 60),
}
_MONTH_DAYS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def days_from_civil(year, month, day):
    """Days since 1970-01-01 in the proleptic Gregorian calendar."""
    if month <= 2:
        year -= 1
    era = (year if year >= 0 else year - 399) // 400
    yoe = year - era * 400
    doy = (153 * (month + (-3 if month > 2 else 9)) + 2) // 5 + day - 1
    doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
    return era * 146097 + doe - 719468


def epoch(year, month, day, hour=0, minute=0, second=0):
    return days_from_civil(year, month, day) * 86400 + hour * 3600 + minute * 60 + second


def _transition(week, month, weekday, hour, year):
    length = _MONTH_DAYS[month - 1]
    if month == 2 and year % 4 == 0 and (year % 100 != 0 or year % 400 == 0):
        length = 29
    day = 1 if week else length
    current = (days_from_civil(year, month, day) + 3) % 7
    while current != weekday:
        day += 1 if week else -1
        current = (current + (1 if week else -1)) % 7
    if week:
        day += (week - 1) * 7
    return epoch(year, month, day, hour)


def region_offset(region, hours, utc):
    """Minutes east of UTC for secrets.TIMEZONE hours plus REGION daylight saving."""
    minutes = int(round(hours * 60))
    rule = REGIONS.get(region.lower()) if isinstance(region, str) else None
    if rule is None:
        return minutes
    hemisphere, week_in, month_in, day_in, hour_in, week_out, month_out, day_out, hour_out, change = rule
    year = time.gmtime(int(utc))[0]
    dst = _transition(week_in, month_in, day_in, hour_in, year)
    std = _transition(week_out, month_out, day_out, hour_out, year)
    saving = (utc > dst or utc < std) if hemisphere else dst < utc < std
    return minutes + change if saving else minutes
