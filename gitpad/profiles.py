# profiles.json: the simulator's readProfiles/validateProfile/validateExport,
# with the same messages and the same (JavaScript) key iteration order.
import ojson
import tz

_DAYS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


class ProfileError(ValueError):
    pass


def _fail(message):
    raise ProfileError(message)


def _username(value):
    """/^[a-z0-9](?:[a-z0-9-]{0,37}[a-z0-9])?$/i"""
    if not 1 <= len(value) <= 39:
        return False
    for index, ch in enumerate(value):
        alnum = "a" <= ch <= "z" or "A" <= ch <= "Z" or "0" <= ch <= "9"
        if not alnum and not (ch == "-" and 0 < index < len(value) - 1):
            return False
    return True


def _iso_day(day, year):
    """Date.parse(day) round-trips through toISOString().slice(0, 10)."""
    if len(day) != 10 or not day.startswith(year + "-") or day[7] != "-":
        return False
    for index in (5, 6, 8, 9):
        if day[index] not in "0123456789":
            return False
    y = int(year)
    month = int(day[5:7])
    date = int(day[8:10])
    if not 1 <= month <= 12 or date < 1:
        return False
    limit = _DAYS[month - 1]
    if month == 2 and y % 4 == 0 and (y % 100 != 0 or y % 400 == 0):
        limit = 29
    return date <= limit


def _string_or_missing(item, key):
    return key not in item or isinstance(item[key], str)


def entry(item):
    return (ojson.is_object(item) and isinstance(item.get("title"), str) and ojson.js_trim(item["title"]) != "" and
            all(_string_or_missing(item, key) for key in ("meta", "body", "badge", "note")) and
            ("url" not in item or (isinstance(item["url"], str) and item["url"].startswith("https://github.com/"))))


def project(item):
    if not entry(item) or not isinstance(item.get("views"), list):
        return False
    for view in item["views"]:
        if not entry(view) or not isinstance(view.get("columns"), list):
            return False
        for column in view["columns"]:
            if not entry(column) or not isinstance(column.get("cards"), list):
                return False
            for card in column["cards"]:
                if not entry(card):
                    return False
    return True


def _list(value, key, validate, label):
    if key not in value:
        return
    items = value[key]
    if not isinstance(items, list) or not all(validate(item) for item in items):
        _fail("Invalid " + label + " export.")


def validate_export(value):
    if "contributions" in value:
        contributions = value["contributions"]
        if not ojson.is_object(contributions):
            _fail("contributions must map years to daily counts.")
        for year in ojson.js_keys(contributions):
            days = contributions[year]
            if (len(year) != 4 or any(ch not in "0123456789" for ch in year) or not ojson.is_object(days) or
                    not len(days)):
                _fail("Invalid contribution year.")
            for day in ojson.js_keys(days):
                hits = days[day]
                if not _iso_day(day, year) or not ojson.is_safe_integer(hits) or hits < 0:
                    _fail("Invalid contribution date or count.")
    _list(value, "projects", project, "projects")
    _list(value, "discussions", entry, "discussions")
    _list(value, "packages", entry, "packages")
    if "repositories" in value:
        repositories = value["repositories"]
        if not ojson.is_object(repositories):
            _fail("repositories must map owner/name to repository exports.")
        for key in ojson.js_keys(repositories):
            data = repositories[key]
            if not ojson.is_object(data):
                _fail("Invalid repository export.")
            _list(data, "projects", project, "repository projects")
            _list(data, "discussions", entry, "repository discussions")
            _list(data, "security", entry, "repository security")


def validate_profile(value):
    if not ojson.is_object(value):
        _fail("Use a JSON object.")
    username = value.get("username")
    if not isinstance(username, str) or not _username(ojson.js_trim(username)):
        _fail("Enter a GitHub username without @.")
    value["username"] = ojson.js_trim(username)
    if "timeZone" in value:
        zone = value["timeZone"]
        if not isinstance(zone, str) or not ojson.js_trim(zone):
            _fail("timeZone must be a valid time zone.")
        if not tz.valid(zone):
            _fail("Use a valid time zone, such as Europe/Athens.")
    if "status" in value and (not isinstance(value["status"], str) or ojson.utf16_length(value["status"]) > 240):
        _fail("status must be text of at most 240 characters.")
    validate_export(value)
    return value


def read_profiles(config):
    """(profiles, default profile) from a parsed profiles.json document."""
    profiles = config.get("profiles") if ojson.is_object(config) else None
    if not isinstance(profiles, list) or not profiles:
        _fail("profiles.json must contain a non-empty profiles list.")
    profiles = [validate_profile(item) for item in profiles]
    by_username = {}
    for item in profiles:
        by_username[item["username"].lower()] = item
    if len(by_username) != len(profiles):
        _fail("Each GitHub username must appear only once.")
    default = config.get("defaultProfile")
    default = by_username.get(ojson.js_trim(default).lower()) if isinstance(default, str) else None
    if default is None:
        _fail("defaultProfile must match a username in the profiles list.")
    return profiles, default


def load(text):
    """Parse and validate profiles.json text, raising ProfileError with the simulator's message."""
    try:
        config = ojson.loads(text)
    except (ValueError, IndexError, RuntimeError):
        _fail("profiles.json is not valid JSON.")
    return read_profiles(config)
