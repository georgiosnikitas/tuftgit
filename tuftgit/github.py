# GitHub data for Tuftgit: a generator port of the simulator's github-data.js
# client and of the local server (server.js) behind it - gh's REST/GraphQL
# behaviour and messages, the request validation, and the public-page scrapers.
# Every public method is a generator: `result = yield from client.method(...)`.
import binascii
import json
import time

import net
import ojson
from queries import QUERIES

USER_AGENT = "Tuftgit-Tufty2350"
NETWORK_ERROR = "error connecting to api.github.com\ncheck your internet connection or https://githubstatus.com"
READ_PROJECT = "GitHub token needs read:project access. Add the read:project scope to GITHUB_TOKEN in secrets.py."
NO_TOKEN = "GitHub token needed: add GITHUB_TOKEN to secrets.py."
ANONYMOUS_LIMIT = "Rate limit reached: add GITHUB_TOKEN to secrets.py."
TOO_LARGE = "This GitHub response is too large for the badge to load."
_CACHE_BUDGET = 768 * 1024
_REDIRECTS = (301, 302, 303, 307, 308)


class GitHubError(Exception):
    pass


def _fail(message):
    raise GitHubError(message)


# ---------------------------------------------------------------- JavaScript helpers

class _Undefined:
    def __repr__(self):
        return "undefined"


U = _Undefined()


def js(value, *keys):
    """Optional chaining (value?.a?.[0]...): U for anything missing."""
    for key in keys:
        if isinstance(key, int):
            if not isinstance(value, list) or not -1 < key < len(value):
                return U
            value = value[key]
        else:
            if not isinstance(value, dict) or key not in value:
                return U
            value = value[key]
    return value


def nullish(value):
    return value is None or value is U


def coalesce(*values):
    """a ?? b ?? c"""
    for value in values[:-1]:
        if not nullish(value):
            return value
    return values[-1]


def truthy(value):
    """JavaScript truthiness for parsed JSON values (arrays/objects are truthy)."""
    if value is None or value is U or value is False:
        return False
    if isinstance(value, (list, dict)):
        return True
    return bool(value)


def first(*values):
    """a || b || c"""
    for value in values[:-1]:
        if truthy(value):
            return value
    return values[-1]


def js_str(value):
    """String(value) inside a template literal."""
    if value is U:
        return "undefined"
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, float) and value == int(value) and abs(value) < 1e21:
        return str(int(value))
    return str(value)


def en_us(value):
    """Number.prototype.toLocaleString("en-US")."""
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return js_str(value)
    negative = value < 0
    text = "%.3f" % abs(value) if isinstance(value, float) else str(abs(value))
    whole, _, fraction = text.partition(".")
    fraction = fraction.rstrip("0")
    groups = []
    while len(whole) > 3:
        groups.insert(0, whole[-3:])
        whole = whole[:-3]
    groups.insert(0, whole)
    text = ",".join(groups) + ("." + fraction if fraction else "")
    return "-" + text if negative and text != "0" else text


def _ascii_set(chars):
    return set(chars.encode())


_ALNUM = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
_URI_SAFE = _ascii_set(_ALNUM + "-_.!~*'()")
_FORM_SAFE = _ascii_set(_ALNUM + "*-._")
_WORD = _ascii_set(_ALNUM + "_")
_HEX = "0123456789abcdefABCDEF"


def encode_component(value):
    """encodeURIComponent"""
    out = []
    for byte in str(value).encode():
        out.append(chr(byte) if byte in _URI_SAFE else "%%%02X" % byte)
    return "".join(out)


def _form(value):
    out = []
    for byte in value.encode():
        if byte in _FORM_SAFE:
            out.append(chr(byte))
        elif byte == 32:
            out.append("+")
        else:
            out.append("%%%02X" % byte)
    return "".join(out)


def search_params(pairs):
    """new URLSearchParams(pairs).toString()"""
    return "&".join(_form(key) + "=" + _form(value) for key, value in pairs)


def _percent_bytes(value, plus):
    out = bytearray()
    raw = value.encode()
    index = 0
    n = len(raw)
    while index < n:
        byte = raw[index]
        if byte == 37 and index + 2 < n and chr(raw[index + 1]) in _HEX and chr(raw[index + 2]) in _HEX:
            out.append(int(raw[index + 1:index + 3], 16))
            index += 3
            continue
        if byte == 37 and not plus:
            return None
        out.append(32 if plus and byte == 43 else byte)
        index += 1
    return bytes(out)


def decode_component(value):
    """decodeURIComponent, raising its URIError message."""
    raw = _percent_bytes(value, False)
    try:
        if raw is None:
            raise ValueError
        return raw.decode()
    except (ValueError, UnicodeError):
        _fail("URI malformed")


def _parse_query(query):
    """URLSearchParams(query) entries."""
    pairs = []
    for part in query.split("&"):
        if not part:
            continue
        key, _, value = part.partition("=")
        key = _percent_bytes(key, True)
        value = _percent_bytes(value, True)
        pairs.append((key.decode() if key else "", value.decode() if value else ""))
    return pairs


def date(value):
    """new Date(value).toISOString().slice(0, 10) for GitHub timestamps."""
    if not truthy(value):
        return ""
    value = str(value)
    if len(value) > 19 and value[10] == "T":
        tail = value[19:]
        sign = tail.rfind("+")
        if sign < 0:
            sign = tail.rfind("-")
        if sign >= 0 and not tail.endswith("Z"):
            zone = tail[sign + 1:].replace(":", "")
            try:
                offset = int(zone[:2]) * 60 + int(zone[2:4] or "0")
                stamp = _epoch(value) - (offset if tail[sign] == "+" else -offset) * 60
                parts = time.gmtime(stamp)
                return "%04d-%02d-%02d" % (parts[0], parts[1], parts[2])
            except (ValueError, IndexError):
                pass
    return value[:10]


def _epoch(value):
    from tz import epoch
    return epoch(int(value[0:4]), int(value[5:7]), int(value[8:10]), int(value[11:13]), int(value[14:16]),
                 int(value[17:19]))


def valid_name(value):
    """/^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$/"""
    if not isinstance(value, str) or not 1 <= len(value) <= 39:
        return False
    for index, ch in enumerate(value):
        if ch in _ALNUM:
            continue
        if ch != "-" or index in (0, len(value) - 1):
            return False
    return True


def _chars(value, allowed):
    return bool(value) and all(ch in allowed for ch in value)


def valid_repo(value):
    return (isinstance(value, str) and 1 <= len(value) <= 100 and _chars(value, _ALNUM + "_.-") and
            value not in (".", ".."))


def _digits(value):
    return _chars(value, "0123456789")


def _issue_number(value):
    """/^[1-9]\\d{0,8}$/"""
    return _digits(value) and value[0] != "0" and len(value) <= 9


# ---------------------------------------------------------------- URLs

_SPECIAL = {"http": 80, "https": 443, "ws": 80, "wss": 443, "ftp": 21}
_PATH_ESCAPE = _ascii_set(' "<>^`{}')
_QUERY_ESCAPE = _ascii_set(" \"'<>")
_FRAGMENT_ESCAPE = _ascii_set(' "<>`')


def _escape(value, table):
    if all(32 < ord(ch) < 127 and ord(ch) not in table for ch in value):
        return value
    out = []
    for byte in value.encode():
        out.append("%%%02X" % byte if byte <= 32 or byte >= 127 or byte in table else chr(byte))
    return "".join(out)


def _dot(segment, dots):
    segment = segment.lower().replace("%2e", ".")
    return segment == dots


def _normalize(segments):
    out = []
    for index, segment in enumerate(segments):
        last = index == len(segments) - 1
        if _dot(segment, ".."):
            if out:
                out.pop()
            if last:
                out.append("")
        elif _dot(segment, "."):
            if last:
                out.append("")
        else:
            out.append(_escape(segment, _PATH_ESCAPE))
    return "/" + "/".join(out)


class URL:
    """The parts of a WHATWG URL Tuftgit reads, parsed against https://github.com<base>."""

    def __init__(self, scheme, userinfo, host, port, path, query, fragment):
        self.scheme = scheme
        self.userinfo = userinfo
        self.host = host
        self.port = port
        self.pathname = path
        self.search = "?" + query if query else ""
        self.hash = "#" + fragment if fragment else ""

    @property
    def origin(self):
        if self.scheme not in _SPECIAL:
            return "null"
        port = "" if self.port is None else ":" + str(self.port)
        return self.scheme + "://" + self.host + port


def parse_url(value, base="/"):
    """new URL(value, base ? "https://github.com" + base : undefined), or None when it throws."""
    if not isinstance(value, str):
        value = js_str(value)
    start, end = 0, len(value)
    while start < end and ord(value[start]) <= 32:
        start += 1
    while end > start and ord(value[end - 1]) <= 32:
        end -= 1
    value = value[start:end].replace("\t", "").replace("\n", "").replace("\r", "")
    fragment = None
    if "#" in value:
        value, fragment = value.split("#", 1)
        fragment = _escape(fragment, _FRAGMENT_ESCAPE)
    scheme = None
    colon = value.find(":")
    if colon > 0 and value[0].isalpha() and _chars(value[:colon], _ALNUM + "+-."):
        scheme = value[:colon].lower()
        rest = value[colon + 1:]
        if scheme not in _SPECIAL:
            path, _, query = rest.partition("?")
            return URL(scheme, "", "", None, path, query if "?" in rest else None, fragment)
        if scheme == "https" and base is not None and rest[:1] not in ("/", "\\"):
            scheme = None
            value = rest
        else:
            value = "//" + rest.lstrip("/\\")
    elif base is None:
        return None
    if scheme is None:
        scheme = "https"
    query = None
    if "?" in value:
        value, query = value.split("?", 1)
        query = _escape(query, _QUERY_ESCAPE)
    value = value.replace("\\", "/")
    userinfo, host, port = "", "github.com", None
    if value.startswith("//"):
        authority, slash, path = value[2:].partition("/")
        path = slash + path
        if "@" in authority:
            userinfo, authority = authority.rsplit("@", 1)
        host, _, port_text = authority.partition(":")
        host = host.lower()
        if not host:
            return None
        if port_text:
            if not _digits(port_text) or int(port_text) > 65535:
                return None
            port = int(port_text)
            if port == _SPECIAL[scheme]:
                port = None
        segments = path.split("/")[1:] if path else [""]
    elif value.startswith("/"):
        segments = value.split("/")[1:]
    elif value:
        directory = base.split("?")[0].split("/")[1:-1]
        segments = directory + value.split("/")
    else:
        segments = base.split("?")[0].split("/")[1:]
        if query is None:
            query = base.split("?", 1)[1] if "?" in base else None
    return URL(scheme, userinfo, host, port, _normalize(segments), query, fragment)


# ---------------------------------------------------------------- HTML (bytes)


def decode_html(value):
    """server.js decodeHtml"""
    if "&" not in value:
        return value
    parts = value.split("&")
    out = [parts[0]]
    named = {"amp": "&", "lt": "<", "gt": ">", "quot": '"', "apos": "'"}
    for part in parts[1:]:
        semi = part.find(";")
        decoded = None
        if semi > 0:
            entity = part[:semi].lower()
            if entity in named:
                decoded = named[entity]
            else:
                code = None
                if entity.startswith("#x") and _chars(entity[2:], _HEX):
                    code = int(entity[2:], 16)
                elif entity.startswith("#") and _digits(entity[1:]):
                    code = int(entity[1:])
                if code is not None and code <= 0x10FFFF:
                    decoded = "\ufffd" if 0xD800 <= code <= 0xDFFF else chr(code)
        if decoded is None:
            out.append("&" + part)
        else:
            out.append(decoded + part[semi + 1:])
    return "".join(out)


def _text(raw):
    try:
        return raw.decode()
    except UnicodeError:
        return "".join(chr(byte) if byte < 128 else "\ufffd" for byte in raw)


def _strip_tags(raw):
    """.replace(/<[^>]*>/g, " ") on bytes"""
    if b"<" not in raw:
        return raw
    out = []
    index = 0
    while True:
        lt = raw.find(b"<", index)
        gt = raw.find(b">", lt + 1) if lt >= 0 else -1
        if lt < 0 or gt < 0:
            out.append(raw[index:])
            return b"".join(out)
        out.append(raw[index:lt])
        out.append(b" ")
        index = gt + 1


def collapse(value):
    """.replace(/\\s+/g, " ")"""
    out = []
    space = False
    for ch in value:
        if ch in ojson._JS_SPACE:
            if not space:
                out.append(" ")
            space = True
        else:
            out.append(ch)
            space = False
    return "".join(out)


def _fragment_text(raw):
    """decodeHtml(fragment.replace(tags, " ").replace(/\\s+/g, " ")).trim()"""
    return ojson.js_trim(decode_html(collapse(_text(_strip_tags(raw)))))


def anchor_entries(html):
    """/<a\\b[^>]*href=(?:"([^"]+)"|'([^']+)')[^>]*>([\\s\\S]*?)<\\/a>/gi -> [(href, label)]"""
    low = html.lower()
    n = len(html)
    entries = []
    pos = 0
    while True:
        start = low.find(b"<a", pos)
        if start < 0:
            return entries
        pos = start + 1
        after = start + 2
        if after < n and html[after] in _WORD:
            continue
        close = low.find(b">", after)
        limit = n if close < 0 else close
        found = None
        candidate = low.rfind(b"href=", after, limit)
        while candidate >= 0 and found is None:
            found = _anchor(html, low, candidate + 5)
            if found is None:
                candidate = low.rfind(b"href=", after, candidate + 4)
        if found is not None:
            value, content, end = found
            entries.append((decode_html(_text(value)), _fragment_text(content)))
            pos = end


def _anchor(html, low, quote_at):
    if quote_at >= len(html):
        return None
    quote = html[quote_at]
    if quote not in (34, 39):
        return None
    close = html.find(b'"' if quote == 34 else b"'", quote_at + 1)
    if close <= quote_at + 1:
        return None
    gt = html.find(b">", close + 1)
    if gt < 0:
        return None
    end = low.find(b"</a>", gt + 1)
    if end < 0:
        return None
    return html[quote_at + 1:close], html[gt + 1:end], end + 4


def _space(html, index):
    n = len(html)
    while index < n and html[index] in (9, 10, 11, 12, 13, 32):
        index += 1
    return index


def _literal(low, index, text):
    return index + len(text) if low.startswith(text, index) else -1


def package_description(html):
    """The publicPackage description regex; None when it does not match."""
    low = html.lower()
    n = len(html)
    pos = 0
    while True:
        start = low.find(b"</h1>", pos)
        if start < 0:
            return None
        pos = start + 1
        i = _space(html, start + 5)
        for text in (b"</div>", b"</div>"):
            i = _literal(low, i, text)
            if i < 0:
                break
            i = _space(html, i)
        if i < 0:
            continue
        i = _literal(low, i, b"<div")
        if i < 0 or (i < n and html[i] in _WORD):
            continue
        i = low.find(b">", i)
        if i < 0:
            continue
        i = _space(html, i + 1)
        i = _literal(low, i, b"<div")
        if i < 0 or _space(html, i) == i:
            continue
        i = _literal(low, _space(html, i), b"class=")
        if i < 0 or i >= n or html[i] not in (34, 39):
            continue
        i = _literal(low, i + 1, b"col-12")
        if i < 0 or i >= n or html[i] not in (34, 39):
            continue
        i = _literal(low, _space(html, i + 1), b">")
        if i < 0:
            continue
        i = _literal(low, _space(html, i), b"<p")
        if i < 0 or i >= n:
            continue
        if html[i] != 62:
            if html[i] not in (9, 10, 11, 12, 13, 32):
                continue
            i = low.find(b">", i)
            if i < 0:
                continue
        content = i + 1
        end = low.find(b"</p>", content)
        while end >= 0:
            j = _space(html, end + 4)
            j = _literal(low, j, b"</div>")
            if j >= 0:
                j = _literal(low, _space(html, j), b"</div>")
            if j >= 0:
                return _fragment_text(html[content:end])
            end = low.find(b"</p>", end + 1)


def project_script(html, ident):
    """projectScript: the JSON inside <script ... id="ident" ...>...</script>."""
    low = html.lower()
    needle = ('id="' + ident + '"').lower().encode()
    n = len(html)
    pos = 0
    while True:
        start = low.find(b"<script", pos)
        if start < 0:
            _fail("GitHub did not include public project data (%s)." % ident)
        pos = start + 1
        after = start + 7
        if after < n and html[after] in _WORD:
            continue
        close = low.find(b">", after)
        limit = n if close < 0 else close
        if low.find(needle, after, limit) < 0 or close < 0:
            continue
        end = low.find(b"</script>", close + 1)
        if end < 0:
            continue
        try:
            return json.loads(html[close + 1:end])
        except (ValueError, UnicodeError):
            _fail("GitHub returned invalid public project data (%s)." % ident)


# ---------------------------------------------------------------- sorting


def _collation():
    order = "\t _-,;:!?.'\"()[]{}@*/\\&#%`^+<=>|~$0123456789aAbBcCdDeEfFgGhHiIjJkKlLmMnNoOpPqQrRsStTuUvVwWxXyYzZ"
    weights = {}
    rank = 0
    for index, ch in enumerate(order):
        if index and not (ch.isalpha() and ch.lower() == order[index - 1].lower()):
            rank += 1
        weights[ch] = rank
    return weights


_WEIGHTS = _collation()
_ACCENTS = {}
for _base, _chars_ in (("a", "\u00e0\u00e1\u00e2\u00e3\u00e4\u00e5"), ("c", "\u00e7"), ("e", "\u00e8\u00e9\u00ea\u00eb"),
                       ("i", "\u00ec\u00ed\u00ee\u00ef"), ("n", "\u00f1"), ("o", "\u00f2\u00f3\u00f4\u00f5\u00f6"),
                       ("u", "\u00f9\u00fa\u00fb\u00fc"), ("y", "\u00fd\u00ff")):
    for _index, _ch in enumerate(_chars_):
        _ACCENTS[_ch] = (_base, _index + 1)
        _ACCENTS[_ch.upper()] = (_base.upper(), _index + 1)


def collation_key(value):
    """Approximates String.prototype.localeCompare (ICU root order) as a sort key."""
    primary = []
    secondary = []
    tertiary = []
    for ch in value:
        accent = 0
        if ch in _ACCENTS:
            ch, accent = _ACCENTS[ch]
        weight = _WEIGHTS.get(ch)
        if weight is None:
            if ord(ch) < 32 or ord(ch) == 127:
                continue
            weight = 1000 + ord(ch.lower())
        primary.append(weight)
        secondary.append(accent)
        tertiary.append(1 if ch.isupper() else 0)
    return primary, secondary, tertiary


# ---------------------------------------------------------------- transport


def _json_message(body):
    text = _text(bytes(body[:64])).lstrip(" \t\n\r")
    if not text:
        return "Unexpected end of JSON input"
    if text[0] not in '{["-0123456789tfn':
        if len(body) <= 10:
            return "Unexpected token '%s', \"%s\" is not valid JSON" % (text[0], text)
        return "Unexpected token '%s', \"%s\"... is not valid JSON" % (text[0], text[:10])
    return "Unexpected end of JSON input"


def _parse(body):
    try:
        return json.loads(body)
    except (ValueError, UnicodeError):
        _fail(_json_message(body))


def _gh(message):
    """gh's stderr as the simulator server reports it."""
    message = ojson.js_trim(message)
    if "'read:project'" in message:
        return GitHubError(READ_PROJECT)
    return GitHubError(message)


def _gh_error(status, body):
    text = ""
    try:
        data = json.loads(body)
    except (ValueError, UnicodeError):
        data = None
    if isinstance(data, dict):
        message = data.get("message")
        if isinstance(message, str) and message:
            if status in (403, 429) and message.startswith("API rate limit exceeded for ") \
                    and not net.setting("GITHUB_TOKEN"):
                return GitHubError(ANONYMOUS_LIMIT)
            text = "%s (HTTP %d)" % (message, status)
        else:
            errors = data.get("errors")
            if isinstance(errors, list):
                parts = []
                for item in errors:
                    if isinstance(item, str):
                        parts.append(item)
                    elif isinstance(item, dict):
                        parts.append(item.get("message") if isinstance(item.get("message"), str) else "")
                text = "\n".join(parts)
    return _gh("gh: " + (text or "HTTP %d" % status))


def _transport_error(error, host):
    if isinstance(error, net.NetError):
        return GitHubError(str(error))
    if isinstance(error, ValueError) and "max_bytes" in str(error):
        return GitHubError(TOO_LARGE)
    if host == net.API:
        return GitHubError(NETWORK_ERROR)
    if isinstance(error, OSError) and error.args and error.args[0] == 110:
        return GitHubError("The operation was aborted due to timeout")
    return GitHubError("fetch failed")


def _exchange(host, path, headers, data=None, method="GET"):
    try:
        return (yield from net.request(host, path, headers, data, method))
    except MemoryError:
        raise
    except Exception as error:  # noqa: BLE001 - every transport failure maps to the simulator's message
        raise _transport_error(error, host)


def _api_headers():
    headers = {"Accept": "application/vnd.github+json", "User-Agent": USER_AGENT}
    token = net.setting("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = "Bearer " + token
    return headers


def _api(path, payload=None):
    """gh api: one REST GET (following redirects) or GraphQL POST -> (status, headers, body)."""
    headers = _api_headers()
    data = None
    method = "GET"
    if payload is not None:
        data = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json; charset=utf-8"
        method = "POST"
    for _ in range(11):
        status, response_headers, body = yield from _exchange(net.API, path, headers, data, method)
        location = net.header(response_headers, "Location") if status in _REDIRECTS and payload is None else None
        target = parse_url(location, path) if location else None
        if target is None or target.origin != "https://api.github.com":
            return status, response_headers, body
        path = target.pathname + target.search
    raise GitHubError(NETWORK_ERROR)


def _rest(path):
    status, headers, body = yield from _api(path)
    if not 200 <= status < 300:
        raise _gh_error(status, body)
    return headers, body


def _link_next(headers):
    """gh --paginate: the rel="next" target of the Link header."""
    value = net.header(headers, "Link") or ""
    for part in value.split(","):
        part = part.strip()
        if part.startswith("<") and ">" in part and 'rel="next"' in part:
            target = parse_url(part[1:part.index(">")], "/")
            if target is not None and target.origin == "https://api.github.com":
                return target.pathname + target.search
    return None


def public_page(path, accept="text/html"):
    """server.js publicGitHubPage: bytes (HTML) or parsed JSON."""
    target = parse_url(path, "/")
    if target is None or target.origin != "https://github.com":
        _fail("Unsupported GitHub public page.")
    path = target.pathname + target.search
    headers = {"Accept": accept, "User-Agent": "node", "Accept-Language": "*", "Sec-Fetch-Mode": "cors"}
    for _ in range(21):
        status, response_headers, body = yield from _exchange(net.WEB, path, headers)
        location = net.header(response_headers, "Location") if status in _REDIRECTS else None
        if location:
            target = parse_url(location, path)
            if target is None:
                _fail("fetch failed")
            if target.origin != "https://github.com":
                _fail("GitHub redirected outside its public site.")
            path = target.pathname + target.search
            continue
        if not 200 <= status < 300:
            _fail("GitHub public page returned HTTP %d." % status)
        return _parse(body) if accept == "application/json" else body
    _fail("fetch failed")


# ---------------------------------------------------------------- server.js validation

_USER_TAILS = ([], ["repos"], ["starred"], ["events", "public"])
_ALLOWED_QUERY = ("sort", "per_page", "page", "state", "affiliation", "visibility")


def _supported(path):
    if path in ("/user", "/user/repos"):
        return True
    parts = path.split("/")
    if len(parts) >= 3 and parts[1] == "users":
        return _chars(parts[2], _ALNUM + "-") and parts[3:] in _USER_TAILS
    if len(parts) < 4 or parts[1] != "repos" or not _chars(parts[2], _ALNUM + "-") or \
            not _chars(parts[3], _ALNUM + "_.-"):
        return False
    rest = parts[4:]
    if not rest or rest[0] == "contents":
        return True
    if len(rest) == 1:
        return rest[0] in ("branches", "tags", "issues", "pulls", "languages", "commits")
    if rest[0] == "issues":
        return _issue_number(rest[1]) and (len(rest) == 2 or (len(rest) == 3 and rest[2] in ("comments", "timeline")))
    if rest[0] == "actions":
        return rest[1] == "runs" and (len(rest) == 2 or (len(rest) == 4 and _digits(rest[2]) and rest[3] == "jobs"))
    return rest[0] == "commits" and len(rest) == 2 and len(rest[1]) == 40 and _chars(rest[1], _HEX)


def _check_get(path):
    """githubGet's path and query validation."""
    if not path.startswith("/") or path.startswith("//"):
        _fail("Invalid GitHub path.")
    target = parse_url(path, "/")
    if target is None or target.origin != "https://github.com" or not _supported(target.pathname):
        _fail("Unsupported GitHub path.")
    contents = "/contents/" in target.pathname + "/"
    for key, value in _parse_query(target.search[1:]):
        if key == "sha" and target.pathname.endswith("/commits") and value and len(value) <= 255 and \
                all(ord(ch) > 31 and ord(ch) != 127 for ch in value):
            continue
        if (key == "ref" and contents and (value.startswith("refs/heads/") or value.startswith("refs/tags/")) and
                len(value) > len("refs/tags/") + (value[5] == "h") and len(value) <= 1024 and
                all(ord(ch) > 31 and ord(ch) != 127 for ch in value)):
            continue
        if key not in _ALLOWED_QUERY or not _chars(value, _ALNUM + "_,.-"):
            _fail("Unsupported GitHub query.")
    return target.pathname + target.search


def _check_repo(repo):
    if not valid_repo(repo):
        _fail("Invalid repository name.")


def _graph_id(value, operation):
    if not isinstance(value, str) or not value or len(value) > 200 or not _chars(value, _ALNUM + "_+/=-"):
        _fail("Invalid discussion ID." if operation.startswith("discussion") else "Invalid project ID.")
    return value


def _variables(operation, params, utc_year):
    """server.js api(): the GraphQL variables gh sends for an operation."""
    variables = {}
    if operation in ("projectViews", "projectItems", "discussionComments", "discussionReplies"):
        variables["id"] = _graph_id(params.get("id"), operation)
    else:
        login = params.get("login")
        if not valid_name(login):
            _fail("Invalid GitHub username.")
        variables["login"] = login
    if operation == "projectItems" and "filter" in params:
        if len(params["filter"]) > 8192:
            _fail("Project view filter is too long.")
        variables["filter"] = params["filter"]
    if operation.startswith("repo"):
        _check_repo(params.get("repo"))
        variables["repo"] = params["repo"]
    if operation in ("repoTask", "repoIssueProjects"):
        number = js_str(params.get("number", U))
        if not _issue_number(number):
            _fail("Invalid issue or pull request number.")
        variables["number"] = int(number)
    if operation == "calendar":
        year = params.get("year")
        if not isinstance(year, int) or not 2008 <= year <= utc_year:
            _fail("Invalid contribution year.")
        variables["from"] = "%d-01-01T00:00:00Z" % year
        variables["to"] = "%d-12-31T23:59:59Z" % year
    else:
        cursor = params.get("cursor")
        if cursor:
            if len(cursor) > 500 or not _chars(cursor, _ALNUM + "_+/=-"):
                _fail("Invalid cursor.")
            variables["cursor"] = cursor
    return variables


# ---------------------------------------------------------------- record shapes


def repo_path(owner, name):
    return "/repos/%s/%s" % (encode_component(owner), encode_component(name))


def _repo(item):
    return {"name": item.get("name"), "owner": js(item, "owner", "login"), "language": item.get("language"),
            "stars": item.get("stargazers_count"), "description": item.get("description"),
            "url": item.get("html_url"), "defaultBranch": item.get("default_branch")}


def _contents_path(repository, path, ref):
    base = "%s/contents/%s" % (repo_path(repository["owner"], repository["name"]),
                               "/".join(encode_component(part) for part in path.split("/")))
    if not ref:
        return base
    qualified = "refs/%s/%s" % ("heads" if ref["kind"] == "branch" else "tags", ref["name"])
    return base + "?" + search_params((("ref", qualified),))


def _login(value):
    return js_str(coalesce(js(value, "login"), "ghost"))


def _discussion(item):
    return {"discussionId": item.get("id"), "title": item.get("title"),
            "meta": "%s \u00b7 #%s \u00b7 @%s \u00b7 %s" % (
                js_str(js(item, "repository", "nameWithOwner")), js_str(item.get("number", U)),
                _login(item.get("author")), date(item.get("createdAt"))),
            "body": item.get("bodyText"),
            "note": "%s \u00b7 %s comments" % (js_str(js(item, "category", "name")),
                                               js_str(js(item, "comments", "totalCount"))),
            "url": item.get("url")}


def _project(item):
    return {"id": item.get("id"), "title": item.get("title"), "meta": "Closed" if truthy(item.get("closed")) else "Open",
            "body": item.get("shortDescription"), "url": item.get("url")}


def _task_match(url):
    """/^https:\\/\\/github\\.com\\/([A-Za-z0-9-]+)\\/([A-Za-z0-9_.-]+)\\/(?:issues|pull)\\/([1-9]\\d{0,8})$/"""
    if not isinstance(url, str) or not url.startswith("https://github.com/"):
        return None
    parts = url[19:].split("/")
    if len(parts) != 4 or not _chars(parts[0], _ALNUM + "-") or not _chars(parts[1], _ALNUM + "_.-"):
        return None
    if parts[2] not in ("issues", "pull") or not _issue_number(parts[3]):
        return None
    return {"owner": parts[0], "name": parts[1], "number": int(parts[3])}


def with_task(card):
    task = _task_match(card.get("url"))
    if task is None:
        return card
    card = dict(card)
    card["task"] = task
    return card


def _hash(value):
    return isinstance(value, str) and len(value) == 40 and _chars(value, _HEX)


def _zeros(value):
    return _chars(value, "0")


_EVENT_TITLES = {
    "PushEvent": "Pushed commits", "CreateEvent": "Created a branch or tag", "DeleteEvent": "Deleted a branch or tag",
    "ReleaseEvent": "Published a release", "WatchEvent": "Starred a repository", "ForkEvent": "Forked a repository",
    "PublicEvent": "Made a repository public",
}


def _activity(event):
    payload = event.get("payload") or {}
    repo_name = js_str(js(event, "repo", "name"))
    names = repo_name.split("/")
    owner = names[0]
    name = names[1] if len(names) > 1 else U
    repo_url = "https://github.com/%s/%s" % (encode_component(owner), encode_component(js_str(name)))
    subject = first(payload.get("issue"), payload.get("pull_request"))
    kind = js_str(event.get("type", U))
    lines = []
    if truthy(payload.get("action")):
        lines.append("Action: " + js_str(payload["action"]))
    ref = payload.get("ref")
    if truthy(ref):
        ref = js_str(ref)
        if ref.startswith("refs/heads/"):
            ref = ref[11:]
        lines.append(("Tag" if payload.get("ref_type") == "tag" else "Branch") + ": " + ref)
    elif truthy(payload.get("ref_type")):
        lines.append("Reference type: " + js_str(payload["ref_type"]))
    actor = js(event, "actor", "login")
    if truthy(actor):
        lines.append("Actor: @" + js_str(actor))
    if truthy(event.get("created_at")):
        lines.append("When: " + js_str(event["created_at"]))
    head = payload.get("head")
    before = payload.get("before")
    if _hash(head):
        lines.append("Head commit: " + head[:12])
    previous = _hash(before) and not _zeros(before)
    if previous:
        lines.append("Previous commit: " + before[:12])
    description = first(js(payload, "comment", "body"), js(payload, "release", "body"), js(subject, "body"),
                        payload.get("description", U))
    if isinstance(description, str) and ojson.js_trim(description):
        lines.append(ojson.js_trim(description))
    commits = payload.get("commits")
    if isinstance(commits, list):
        messages = [ojson.js_trim(commit["message"]) for commit in commits
                    if isinstance(js(commit, "message"), str) and ojson.js_trim(commit["message"])]
        if messages:
            lines.append("Commits:\n" + "\n\n".join(messages))
    if not lines:
        lines.append("Event: " + kind)
    target = first(js(payload, "comment", "html_url"), js(payload, "release", "html_url"), js(subject, "html_url"))
    url = target if isinstance(target, str) and target.startswith("https://github.com/") else repo_url
    push = kind == "PushEvent" and _hash(head)
    if push:
        url = "%s/compare/%s...%s" % (repo_url, before, head) if previous else "%s/commit/%s" % (repo_url, head)
    fallback = kind[:-5] if kind.endswith("Event") else kind
    entry = {"title": coalesce(js(subject, "title"), js(payload, "release", "name"), _EVENT_TITLES.get(kind), fallback),
             "meta": "%s \u00b7 %s" % (repo_name, date(event.get("created_at"))),
             "body": "\n".join(lines), "url": url}
    if push:
        entry["activityCommit"] = {"owner": owner, "name": name, "sha": head}
    return entry


def _alert(kind, item):
    """server.js rest() mapping plus github-data.js security()."""
    if kind == "dependabot":
        title = js(item, "security_advisory", "summary")
        description = js(item, "security_advisory", "description")
        severity = js(item, "security_advisory", "severity")
    elif kind == "code":
        title = js(item, "rule", "description")
        description = js(item, "most_recent_instance", "message", "text")
        severity = js(item, "rule", "security_severity_level")
    else:
        title = item.get("secret_type_display_name", U)
        description = U
        severity = js(item, "rule", "security_severity_level")
    number = js_str(item.get("number", U))
    return {"title": title if truthy(title) else "%s alert #%s" % (kind, number),
            "meta": "#%s \u00b7 %s%s" % (number, date(item.get("created_at")),
                                         " \u00b7 " + js_str(severity) if truthy(severity) else ""),
            "badge": item.get("state"), "body": None if description is U else description,
            "url": item.get("html_url")}


# ---------------------------------------------------------------- public pages


def _project_location(path):
    """/^\\/users\\/([A-Za-z0-9-]+)\\/projects\\/(\\d+)(?:\\/views\\/\\d+)?\\/?$/ -> (login, number)"""
    if path.endswith("/"):
        path = path[:-1]
    parts = path.split("/")
    if len(parts) not in (5, 7) or parts[0] or parts[1] != "users" or not _chars(parts[2], _ALNUM + "-"):
        return None
    if parts[3] != "projects" or not _digits(parts[4]):
        return None
    if len(parts) == 7 and (parts[5] != "views" or not _digits(parts[6])):
        return None
    return parts[2], int(parts[4])


def _owner_project(path):
    """/^\\/((?:users|orgs)\\/[A-Za-z0-9-]+\\/projects\\/\\d+)\\/?$/ -> the captured path."""
    if not isinstance(path, str):
        return None
    if path.endswith("/"):
        path = path[:-1]
    parts = path.split("/")
    if len(parts) != 5 or parts[0] or parts[1] not in ("users", "orgs") or not _chars(parts[2], _ALNUM + "-"):
        return None
    if parts[3] != "projects" or not _digits(parts[4]):
        return None
    return path[1:]


_PACKAGE_TYPES = ("npm", "maven", "rubygems", "docker", "nuget", "container")


def _package_location(path, strict):
    """The packages regexes (case-insensitive) -> (login, type, rest)."""
    parts = path.split("/")
    if len(parts) < 7 or parts[0] or parts[1].lower() != "users" or not _chars(parts[2], _ALNUM + "-"):
        return None
    if parts[3].lower() != "packages" or parts[4].lower() not in _PACKAGE_TYPES or parts[5].lower() != "package":
        return None
    rest = parts[6:]
    if strict and not all(rest):
        return None
    rest = "/".join(rest)
    if not rest:
        return None
    return parts[2], parts[4], rest


def _cursor_text(value):
    if ojson.is_safe_integer(value) and value >= 0:
        return str(int(value))
    if isinstance(value, str) and 0 < len(value) <= 500:
        return value
    return U


def _append_unique(items, seen, additions):
    for item in additions:
        key = js(item, "id")
        if nullish(key):
            key = js(item, "contentId")
        if key is U or key in seen:
            continue
        seen.add(key)
        items.append(item)


def _complete_items(project_id, payload):
    grouped = isinstance(js(payload, "groupedItems"), list)
    groups = payload["groupedItems"] if grouped else [payload]
    for group in groups:
        if not isinstance(js(group, "nodes"), list) or not truthy(js(group, "pageInfo")):
            _fail("GitHub returned invalid project board data.")
    items = []
    seen = set()
    cursors = []
    for group in groups:
        _append_unique(items, seen, group["nodes"])
        if truthy(js(group, "pageInfo", "hasNextPage")):
            cursor = js(group, "pageInfo", "endCursor")
            if not truthy(cursor):
                _fail("GitHub returned an invalid project cursor.")
            if cursor not in cursors:
                cursors.append(cursor)
    for cursor in cursors:
        pages = 0
        while truthy(cursor):
            if pages >= 100:
                _fail("This public project view exceeds GitHub's 10,000-item limit.")
            if not isinstance(cursor, str) or len(cursor) > 500 or not _chars(cursor, _ALNUM + "_+/=-"):
                _fail("GitHub returned an invalid project cursor.")
            following = yield from public_page("/memexes/%s/paginated_items?after=%s" % (
                js_str(project_id), encode_component(cursor)), "application/json")
            if not isinstance(js(following, "nodes"), list) or not truthy(js(following, "pageInfo")):
                _fail("GitHub returned invalid paginated project data.")
            _append_unique(items, seen, following["nodes"])
            more = truthy(js(following, "pageInfo", "hasNextPage"))
            cursor = js(following, "pageInfo", "endCursor") if more else U
            if more and not truthy(cursor):
                _fail("GitHub returned an invalid project cursor.")
            pages += 1
    count = js(payload, "totalCount", "value")
    if not truthy(js(payload, "totalCount", "isApproximate")) and ojson.is_safe_integer(count) and count != len(items):
        _fail("GitHub returned an incomplete public project view.")
    return items


def _find(values, test):
    if isinstance(values, list):
        for value in values:
            if test(value):
                return value
    return U


def _project_view(view, columns, payload, items):
    grouped_data = []
    if isinstance(js(payload, "groupedItems"), list):
        grouped_data = coalesce(js(payload, "groups", "nodes"), [])
    grouping_id = js(view, "groupBy", 0)
    first_option = js(grouped_data, 0, "groupMetadata", "id")
    field = _find(columns, lambda column: js(column, "databaseId") == grouping_id)
    if field is U:
        field = _find(columns, lambda column: _find(js(column, "settings", "options"),
                                                    lambda option: js(option, "id") == first_option) is not U)
    options = coalesce(js(field, "settings", "options"), [])
    lanes = [{"title": js(option, "name"), "cards": []} for option in options]
    for group in grouped_data:
        value = js(group, "groupValue")
        if not any(lane["title"] == value for lane in lanes):
            lanes.append({"title": first(value, "No value"), "cards": []})
    ungrouped = {"title": "No value" if truthy(field) else "All items", "cards": []}
    for item in items:
        values = js(item, "memexProjectColumnValues")
        title_value = js(_find(values, lambda value: js(value, "memexProjectColumnId") == "Title"), "value")
        title = js(title_value, "title", "raw")
        if not isinstance(title, str) or not ojson.js_trim(title):
            continue
        group_value = U
        if truthy(field):
            group_value = js(_find(values, lambda value: js(value, "memexProjectColumnId") == js(field, "id")), "value")
        option_id = js(group_value, "id")
        group_name = js(_find(options, lambda option: js(option, "id") == option_id), "name")
        lane = _find(lanes, lambda candidate: candidate["title"] == group_name)
        if lane is U:
            lane = ungrouped
        card = {"title": title}
        if truthy(js(item, "state")):
            card["meta"] = item["state"]
        for value in (js(item, "content", "url"), js(title_value, "url")):
            if isinstance(value, str) and value.startswith("https://github.com/"):
                card["url"] = value
                break
        lane["cards"].append(card)
    if ungrouped["cards"] or not lanes:
        lanes.append(ungrouped)
    layout = js_str(coalesce(js(view, "layout"), "table")).replace("_layout", "", 1).lower()
    return {"title": js(view, "name"),
            "meta": "%s \u00b7 %s" % (layout, "View filter applied" if truthy(js(view, "filter")) else "Unfiltered"),
            "columns": lanes}


def public_projects(login):
    html = yield from public_page("/%s?tab=projects" % encode_component(login))
    projects = {}
    order = []
    for href, label in anchor_entries(html):
        target = parse_url(href, "/")
        match = _project_location(target.pathname) if target else None
        if match is None or match[0].lower() != login.lower() or not label:
            continue
        if match[1] not in projects:
            order.append(match[1])
            projects[match[1]] = {"title": label, "meta": "Public project",
                                  "url": "https://github.com/users/%s/projects/%d" % match}
    return [projects[number] for number in order]


def public_repo_projects(login, repo):
    projects = {}
    order = []
    for state in ("open", "closed"):
        positions = set()
        cursor = U
        sort_cursor = U
        pages = 0
        while True:
            if pages == 100:
                _fail("This repository lists more public projects than Tuftgit can load.")
            pairs = [("query", "is:" + state)]
            if cursor is not U:
                pairs.append(("cursor", cursor))
            if sort_cursor is not U:
                pairs.append(("sort_query_cursor", sort_cursor))
            page = yield from public_page("/%s/%s/projects?%s" % (
                encode_component(login), encode_component(repo), search_params(pairs)), "application/json")
            if not isinstance(js(page, "projects"), list):
                _fail("GitHub returned invalid repository project data.")
            for project in page["projects"]:
                match = _owner_project(js(project, "url"))
                title = js(project, "title")
                if match is None or js(project, "public") is not True or not isinstance(title, str) or \
                        not ojson.js_trim(title):
                    continue
                url = "https://github.com/" + match
                if url not in projects:
                    entry = {"title": ojson.js_trim(title),
                             "meta": "Public project \u00b7 " + ("Closed" if state == "closed" else "Open")}
                    description = js(project, "shortDescription")
                    if isinstance(description, str) and description:
                        entry["body"] = description
                    entry["url"] = url
                    order.append(url)
                    projects[url] = entry
            if not truthy(js(page, "hasNextPage")):
                break
            cursor = _cursor_text(js(page, "cursor"))
            raw_sort = js(page, "sortQueryCursor")
            sort_cursor = U if nullish(raw_sort) else _cursor_text(raw_sort)
            position = (cursor, sort_cursor)
            if cursor is U or (not nullish(raw_sort) and sort_cursor is U) or position in positions:
                _fail("GitHub returned an invalid repository project cursor.")
            positions.add(position)
            pages += 1
    return [projects[url] for url in order]


def public_packages(login):
    html = yield from public_page("/%s?tab=packages" % encode_component(login))
    packages = {}
    order = []
    for href, label in anchor_entries(html):
        target = parse_url(href, "/")
        match = _package_location(target.pathname, False) if target else None
        if match is None or match[0].lower() != login.lower():
            continue
        name = decode_component(match[2])
        key = match[1].lower() + "/" + name.lower()
        if key not in packages:
            order.append(key)
            packages[key] = {"title": label or name, "meta": match[1].lower() + " \u00b7 Public",
                             "note": "Public package", "url": "https://github.com" + target.pathname}
    return [packages[key] for key in order]


def public_package(login, value):
    target = parse_url(value, None) if isinstance(value, str) else None
    if target is None:
        _fail("Invalid GitHub package URL.")
    match = _package_location(target.pathname, True)
    if (target.origin != "https://github.com" or target.userinfo or target.search or target.hash or match is None or
            match[0].lower() != login.lower()):
        _fail("Invalid GitHub package URL.")
    html = yield from public_page(target.pathname)
    body = package_description(html)
    if body is None:
        _fail("GitHub returned an unrecognized package detail page.")
    return {"body": body}


def public_project(url):
    target = parse_url(url, None) if isinstance(url, str) else None
    if target is None:
        _fail("Invalid public project URL.")
    if target.origin != "https://github.com" or _owner_project(target.pathname) is None:
        _fail("Unsupported public project URL.")
    base = target.pathname[:-1] if target.pathname.endswith("/") else target.pathname
    first_page = yield from public_page(base + "/views/1")
    project = project_script(first_page, "memex-data")
    if js(project, "public") is not True:
        _fail("This project is not publicly available.")
    views = project_script(first_page, "memex-views")
    if not isinstance(views, list):
        _fail("GitHub returned invalid project views.")
    rendered = []
    for view in views:
        number = js(view, "number")
        if not ojson.is_safe_integer(number) or number < 1:
            _fail("GitHub returned an invalid project view.")
        html = first_page if number == 1 else (yield from public_page("%s/views/%d" % (base, number)))
        page_project = project_script(html, "memex-data")
        if js(page_project, "id") != project.get("id", U) or js(page_project, "public") is not True:
            _fail("GitHub returned a different or non-public project view.")
        columns = project_script(html, "memex-columns-data")
        payload = project_script(html, "memex-paginated-items-data")
        html = None
        if not isinstance(columns, list):
            _fail("GitHub returned invalid project board columns.")
        items = yield from _complete_items(project.get("id", U), payload)
        rendered.append(_project_view(view, columns, payload, items))
    return {"title": project.get("title"), "meta": "Public project",
            "body": first(project.get("shortDescription"), project.get("description"), ""),
            "url": "https://github.com" + base, "views": rendered}


# ---------------------------------------------------------------- client


class Client:
    """githubClient(username)"""

    def __init__(self, username):
        self.username = username
        self.account = "/users/" + encode_component(username)
        self._cache = {}
        self._order = []
        self._size = 0

    # -- transport -------------------------------------------------------

    def _utc_year(self):
        now = net.utc_now()
        return time.gmtime(int(now if now is not None else time.time()))[0]

    def graph(self, operation, params=None):
        if not net.setting("GITHUB_TOKEN"):
            # GitHub answers every anonymous GraphQL request with a misleading per-IP rate limit error.
            raise GitHubError(net.secrets_error or NO_TOKEN)
        variables = _variables(operation, dict({"login": self.username}, **(params or {})), self._utc_year())
        status, _, body = yield from _api("/graphql", {"query": QUERIES[operation], "variables": variables})
        if not 200 <= status < 300:
            raise _gh_error(status, body)
        result = _parse(body)
        errors = js(result, "errors")
        if isinstance(errors, list) and errors:
            raise _gh("gh: " + "\n".join(js_str(js(item, "message")) for item in errors))
        return js(result, "data")

    def graph_list(self, operation, params, connection_of):
        nodes = []
        cursor = None
        while True:
            call = dict(params)
            if cursor:
                call["cursor"] = cursor
            data = yield from self.graph(operation, call)
            connection = connection_of(data)
            if not truthy(connection):
                _fail("GitHub did not return this resource or access was denied.")
            nodes.extend(connection["nodes"])
            more = truthy(js(connection, "pageInfo", "hasNextPage"))
            cursor = js(connection, "pageInfo", "endCursor") if more else None
            if more and not truthy(cursor):
                _fail("GitHub returned an invalid pagination cursor.")
            if not truthy(cursor):
                return nodes

    def get(self, path):
        body = self._cache.get(path)
        if body is None:
            checked = _check_get(path)
            _, body = yield from _rest(checked)
            self._remember(path, body)
        return _parse(body)

    def _remember(self, path, body):
        # Commit responses include every file patch; do not retain them on the badge.
        if "/commits/" in path or len(body) > _CACHE_BUDGET // 2 or path in self._cache:
            return
        self._cache[path] = body
        self._order.append(path)
        self._size += len(body)
        while self._size > _CACHE_BUDGET and self._order:
            old = self._order.pop(0)
            self._size -= len(self._cache.pop(old))

    def get_pages(self, path, extract=None):
        entries = []
        page = 1
        joiner = "&" if "?" in path else "?"
        while True:
            batch = yield from self.get("%s%sper_page=100&page=%d" % (path, joiner, page))
            page += 1
            if extract is not None:
                batch = extract(batch)
            entries.extend(batch)
            if len(batch) != 100:
                return entries

    def rest_list(self, kind, owner, repo):
        """server.js rest() for the security alert lists."""
        routes = {"dependabot": "dependabot/alerts", "code": "code-scanning/alerts", "secrets": "secret-scanning/alerts"}
        if not valid_name(owner):
            _fail("Invalid request.")
        _check_repo(repo)
        if kind not in routes:
            _fail("Unknown security category.")
        endpoint = "/repos/%s/%s/%s?per_page=100" % (encode_component(owner), encode_component(repo), routes[kind])
        entries = []
        if kind == "dependabot":
            path = endpoint
            while path:
                headers, body = yield from _rest(path)
                batch = _parse(body)
                if not isinstance(batch, list):
                    _fail("Unexpected GitHub paginated response.")
                entries.extend(batch)
                batch = None
                path = _link_next(headers)
            if len(entries) > 10000:
                _fail("GitHub returned more than 10,000 entries.")
            return entries
        page = 1
        while True:
            _, body = yield from _rest("%s&page=%d" % (endpoint, page))
            page += 1
            batch = _parse(body)
            if not isinstance(batch, list):
                _fail("Unexpected GitHub response.")
            entries.extend(batch)
            if page > 100 and len(batch) == 100:
                _fail("GitHub returned more than 10,000 entries.")
            if len(batch) != 100:
                return entries

    # -- profile ---------------------------------------------------------

    def profile(self):
        return (yield from self.get(self.account))

    def calendar(self, year):
        data = yield from self.graph("calendar", {"year": year})
        user = js(data, "user")
        if not truthy(user):
            _fail("GitHub did not return this profile.")
        collection = user["contributionsCollection"]
        days = {}
        for week in collection["contributionCalendar"]["weeks"]:
            for day in week["contributionDays"]:
                days[day["date"]] = day["contributionCount"]
        return {"days": days, "status": user.get("status"),
                "summary": {"commits": collection.get("totalCommitContributions"),
                            "issues": collection.get("totalIssueContributions"),
                            "pullRequests": collection.get("totalPullRequestContributions"),
                            "reviews": collection.get("totalPullRequestReviewContributions")}}

    def activity(self, year):
        events = yield from self.get(self.account + "/events/public?per_page=100")
        prefix = "%s-" % year
        return [_activity(event) for event in events if date(event.get("created_at")).startswith(prefix)]

    def activity_commit(self, commit):
        result = yield from self.get("%s/commits/%s" % (repo_path(commit["owner"], commit["name"]), commit["sha"]))
        message = js(result, "commit", "message")
        if not isinstance(message, str) or not ojson.js_trim(message):
            _fail("GitHub did not return a commit message.")
        return message

    def commits(self, repository, ref, page=1):
        name = js(ref, "name")
        if not isinstance(name, str) or not name or len(name) > 255 or \
                any(ord(ch) <= 31 or ord(ch) == 127 for ch in name):
            _fail("Invalid branch name.")
        if not isinstance(page, int) or isinstance(page, bool) or page < 1:
            _fail("Invalid commit history page.")
        path = "%s/commits?sha=%s&per_page=100&page=%d" % (
            repo_path(repository["owner"], repository["name"]), encode_component(name), page)
        items = yield from self.get(path)
        if not isinstance(items, list):
            _fail("Unexpected GitHub commit history response.")
        entries = []
        for item in items:
            sha = js(item, "sha")
            message = js(item, "commit", "message")
            if not isinstance(sha, str) or len(sha) != 40 or not _chars(sha, _HEX):
                _fail("GitHub returned an invalid commit.")
            subject = message.split("\n", 1)[0].rstrip("\r") if isinstance(message, str) else ""
            author = first(js(item, "author", "login"), js(item, "commit", "author", "name"), "Unknown author")
            entries.append({
                "sha": sha,
                "title": subject or "Commit " + sha[:7],
                "meta": "@%s \u00b7 %s \u00b7 %s" %
                        (js_str(author), date(js(item, "commit", "author", "date")), sha[:7]),
            })
        return {"commits": entries, "hasMore": len(items) == 100}

    def commit(self, repository, sha):
        if not isinstance(sha, str) or len(sha) != 40 or not _chars(sha, _HEX):
            _fail("Invalid commit SHA.")
        result = yield from self.get("%s/commits/%s" % (
            repo_path(repository["owner"], repository["name"]), sha))
        message = js(result, "commit", "message")
        if not isinstance(message, str) or not ojson.js_trim(message):
            _fail("GitHub did not return this commit.")
        files = js(result, "files")
        if files is U:
            files = []
        if not isinstance(files, list):
            _fail("Unexpected GitHub commit files response.")
        author = first(js(result, "author", "login"), js(result, "commit", "author", "name"), "Unknown author")
        return {
            "sha": sha,
            "message": message,
            "author": js_str(author),
            "date": date(js(result, "commit", "author", "date")),
            "files": [{
                "filename": js(item, "filename"),
                "status": js(item, "status"),
                "additions": item.get("additions", 0),
                "deletions": item.get("deletions", 0),
            } for item in files],
        }

    def commit_diff(self, repository, sha, filename):
        if not isinstance(sha, str) or len(sha) != 40 or not _chars(sha, _HEX):
            _fail("Invalid commit SHA.")
        result = yield from self.get("%s/commits/%s" % (
            repo_path(repository["owner"], repository["name"]), sha))
        files = js(result, "files")
        if not isinstance(files, list):
            _fail("GitHub did not return this commit's changed files.")
        for item in files:
            if js(item, "filename") != filename:
                continue
            patch = js(item, "patch")
            if not isinstance(patch, str):
                return None
            lines = patch.split("\n")
            for index, value in enumerate(lines):
                if value.endswith("\r"):
                    lines[index] = value[:-1]
            return lines
        _fail("GitHub did not return this changed file.")

    # -- discussions -----------------------------------------------------

    def discussions(self, repository=None):
        if repository:
            nodes = yield from self.graph_list("repoDiscussions", {"login": repository["owner"], "repo": repository["name"]},
                                               lambda data: js(data, "repository", "discussions"))
        else:
            nodes = yield from self.graph_list("discussions", {}, lambda data: js(data, "user", "repositoryDiscussions"))
        return [_discussion(item) for item in nodes]

    def _replies(self, comment_id, cursor):
        params = {"id": comment_id}
        if cursor:
            params["cursor"] = cursor
        connection = js((yield from self.graph("discussionReplies", params)), "node", "replies")
        if not truthy(connection):
            _fail("GitHub did not return this discussion reply thread or access was denied.")
        return connection

    def _thread(self, comment):
        connection = js(comment, "replies")
        replies = []
        if truthy(js(connection, "pageInfo")):
            replies.extend(connection["nodes"])
        elif truthy(js(connection, "totalCount")):
            connection = yield from self._replies(comment.get("id"), None)
            replies.extend(connection["nodes"])
        more = truthy(js(connection, "pageInfo", "hasNextPage"))
        cursor = js(connection, "pageInfo", "endCursor") if more else U
        if more and not truthy(cursor):
            _fail("GitHub returned an invalid discussion reply cursor.")
        while truthy(cursor):
            connection = yield from self._replies(comment.get("id"), cursor)
            replies.extend(connection["nodes"])
            more = truthy(js(connection, "pageInfo", "hasNextPage"))
            cursor = js(connection, "pageInfo", "endCursor") if more else U
            if more and not truthy(cursor):
                _fail("GitHub returned an invalid discussion reply cursor.")
        completed = []
        for reply in replies:
            completed.append((yield from self._thread(reply)))
        return {"meta": "@%s \u00b7 %s" % (_login(comment.get("author")), date(comment.get("createdAt"))),
                "body": comment.get("body"), "replies": completed}

    def discussion_comments(self, discussion_id):
        comments = yield from self.graph_list("discussionComments", {"id": discussion_id},
                                              lambda data: js(data, "node", "comments"))
        completed = []
        for comment in comments:
            completed.append((yield from self._thread(comment)))
        return completed

    # -- projects --------------------------------------------------------

    def projects(self, repository=None):
        if not repository:
            return (yield from public_projects(self.username))
        try:
            nodes = yield from self.graph_list("repoProjects", {"login": repository["owner"], "repo": repository["name"]},
                                               lambda data: js(data, "repository", "projectsV2"))
            return [_project(item) for item in nodes]
        except GitHubError as error:
            if "read:project" not in str(error):
                raise
            try:
                return (yield from public_repo_projects(repository["owner"], repository["name"]))
            except Exception:  # noqa: BLE001 - the simulator rethrows the original error
                raise error

    def project(self, entry):
        if not truthy(entry.get("id")):
            result = yield from public_project(entry.get("url"))
            for view in result["views"]:
                for column in view["columns"]:
                    column["cards"] = [with_task(card) for card in column["cards"]]
            return result
        views = yield from self.graph_list("projectViews", {"id": entry["id"]}, lambda data: js(data, "node", "views"))
        rendered = []
        for view in views:
            params = {"id": entry["id"]}
            if truthy(view.get("filter")):
                params["filter"] = view["filter"]
            items = yield from self.graph_list("projectItems", params, _project_items)
            fields = js(view, "groupByFields", "nodes")
            field = js(fields, 0)
            field_name = js(field, "name")
            columns = [{"title": js(option, "name"), "cards": []} for option in first(js(field, "options"), [])]
            ungrouped = {"title": "No value" if truthy(field_name) else "All items", "cards": []}
            for item in items:
                content = item.get("content")
                if truthy(item.get("isArchived")) or not truthy(content):
                    continue
                value = js(_find(js(item, "fieldValues", "nodes"),
                                 lambda value: js(value, "field", "name") == field_name), "name")
                column = _find(columns, lambda candidate: candidate["title"] == value)
                if column is U:
                    column = ungrouped
                column["cards"].append(with_task({"title": content.get("title"),
                                                  "body": first(content.get("bodyText"), content.get("body", U)),
                                                  "url": content.get("url")}))
            if ungrouped["cards"] or not columns:
                columns.append(ungrouped)
            grouping = ""
            if truthy(field_name):
                grouping = " \u00b7 grouped by " + js_str(field_name)
            elif isinstance(fields, list) and fields:
                grouping = " \u00b7 grouping unavailable"
            rendered.append({
                "title": view.get("name"),
                "meta": "%s \u00b7 %s \u00b7 GitHub sorting not applied%s" % (
                    js_str(view.get("layout")).replace("_LAYOUT", "", 1).lower(),
                    "View filter applied" if truthy(view.get("filter")) else "Unfiltered", grouping),
                "columns": columns})
        result = dict(entry)
        result["views"] = rendered
        return result

    def task_details(self, task):
        state = {}

        def connection(data):
            found = js(data, "repository", "issueOrPullRequest")
            state["body"] = js(found, "bodyText")
            return js(found, "comments")

        comments = yield from self.graph_list("repoTask", {"login": task["owner"], "repo": task["name"],
                                                           "number": task["number"]}, connection)
        body = state.get("body", U)
        return {"body": None if body is U else body,
                "comments": [{"meta": "@%s \u00b7 %s" % (_login(comment.get("author")), date(comment.get("createdAt"))),
                              "body": comment.get("bodyText"), "replies": []} for comment in comments]}

    def _public_issue_projects(self, owner, name, number):
        projects = yield from public_repo_projects(owner, name)
        issue_url = ("https://github.com/%s/%s/issues/%s" % (owner, name, number)).lower()
        matches = []
        for entry in projects:
            project = yield from public_project(entry["url"])
            found = False
            for view in project["views"]:
                for column in view["columns"]:
                    for card in column["cards"]:
                        url = card.get("url")
                        if isinstance(url, str) and (url[:-1] if url.endswith("/") else url).lower() == issue_url:
                            found = True
            if found and entry["title"] not in matches:
                matches.append(entry["title"])
        return matches

    def issue_details(self, ref):
        owner, name, number = ref["owner"], ref["name"], ref["number"]
        path = "%s/issues/%d" % (repo_path(owner, name), number)
        issue = yield from self.get(path)
        comments = yield from self.get_pages(path + "/comments")
        timeline = yield from self.get_pages(path + "/timeline")
        if not isinstance(issue, dict) or issue.get("number") != number:
            _fail("GitHub did not return this issue.")
        projects = []
        project_error = None
        try:
            projects = yield from self.graph_list("repoIssueProjects", {"login": owner, "repo": name, "number": number},
                                                  lambda data: js(data, "repository", "issue", "projectItems"))
        except GitHubError as error:
            if "read:project" in str(error):
                try:
                    projects = yield from self._public_issue_projects(owner, name, number)
                except GitHubError as fallback:
                    project_error = str(fallback) or "Unable to load public issue projects."
            else:
                project_error = str(error) or "Unable to load issue projects."
        relationships = []
        development = []
        for event in timeline:
            linked = coalesce(js(event, "source", "issue"), js(event, "source", "pull_request"), js(event, "issue"),
                              js(event, "pull_request"))
            html_url = js(linked, "html_url")
            if truthy(html_url) and isinstance(js(linked, "title"), str):
                item = {"title": "#%s %s" % (js_str(js(linked, "number")), linked["title"]),
                        "meta": first(js(linked, "state"), "Linked"), "url": html_url}
                if truthy(js(linked, "pull_request")) or _pull_url(html_url):
                    development.append(item)
                elif event.get("event") in ("cross-referenced", "connected", "disconnected"):
                    relationships.append(item)
            elif truthy(event.get("commit_id")) and truthy(event.get("commit_url")) and event.get("event") == "referenced":
                actor = js(event, "actor", "login")
                development.append({"title": "Commit " + js_str(event["commit_id"])[:7],
                                    "meta": "@" + js_str(actor) if truthy(actor) else "Referenced commit",
                                    "url": event["commit_url"]})
        participants = []
        for login in [js(issue, "user", "login")] + [js(comment, "user", "login") for comment in comments]:
            if isinstance(login, str) and login and login not in participants:
                participants.append(login)
        labels = []
        for label in issue.get("labels") or []:
            value = label if isinstance(label, str) else js(label, "name")
            if truthy(value):
                labels.append(value)
        names = []
        for entry in projects:
            value = entry if isinstance(entry, str) else js(entry, "project", "title")
            if truthy(value):
                names.append(value)
        return {
            "issueDetails": True,
            "body": issue.get("body"),
            "badge": "Open" if issue.get("state") == "open" else "Closed",
            "assignees": [js(item, "login") for item in issue.get("assignees") or [] if truthy(js(item, "login"))],
            "labels": labels,
            "type": first(js(issue, "type", "name"), "Not specified"),
            "projects": names,
            "projectError": project_error,
            "milestone": first(js(issue, "milestone", "title"), "No milestone"),
            "relationships": relationships,
            "development": development,
            "participants": participants,
            "comments": [{"meta": "@%s \u00b7 %s" % (_login(comment.get("user")), date(comment.get("created_at"))),
                          "body": comment.get("body"), "replies": []} for comment in comments],
        }

    # -- packages --------------------------------------------------------

    def packages(self):
        return (yield from public_packages(self.username))

    def package(self, entry):
        if not valid_name(self.username):
            _fail("Invalid GitHub username.")
        extra = yield from public_package(self.username, entry.get("url"))
        result = dict(entry)
        result.update(extra)
        return result

    # -- repositories ----------------------------------------------------

    def security(self, repository, kind):
        items = yield from self.rest_list(kind, repository["owner"], repository["name"])
        return [_alert(kind, item) for item in items]

    def repositories(self):
        viewer = (yield from self.get("/user")) if net.setting("GITHUB_TOKEN") else None
        login = js(viewer, "login")
        if isinstance(login, str) and login.lower() == self.username.lower():
            path = "/user/repos?sort=updated&affiliation=owner&visibility=all"
        else:
            path = self.account + "/repos?sort=updated"
        return [_repo(item) for item in (yield from self.get_pages(path))]

    def stars(self):
        items = yield from self.get_pages(self.account + "/starred")
        return [{"title": item.get("full_name"),
                 "meta": "%s \u00b7 %s stars" % (js_str(coalesce(item.get("language"), "Unspecified language")),
                                                 js_str(item.get("stargazers_count", U))),
                 "body": item.get("description"), "url": item.get("html_url")} for item in items]

    def branches(self, repository):
        items = yield from self.get_pages(repo_path(repository["owner"], repository["name"]) + "/branches")
        return [{"kind": "branch", "name": item.get("name")} for item in items]

    def tags(self, repository):
        items = yield from self.get_pages(repo_path(repository["owner"], repository["name"]) + "/tags")
        return [{"kind": "tag", "name": item.get("name")} for item in items]

    def folder(self, repository, path="", ref=None):
        contents = yield from self.get(_contents_path(repository, path, ref))
        items = [item for item in contents if item.get("type") in ("dir", "file")]
        items.sort(key=lambda item: (0 if item["type"] == "dir" else 1, collation_key(js_str(item.get("name", U)))))
        return items

    def file(self, repository, item, ref=None):
        size = item.get("size")
        if isinstance(size, (int, float)) and size > 200000:
            _fail("This file is too large for the preview (200 KB limit).")
        result = yield from self.get(_contents_path(repository, item["path"], ref))
        if result.get("encoding") != "base64":
            _fail("GitHub did not return text content for this file.")
        html_url = result.get("html_url")
        content = result.get("content") or ""
        for ch in "\n\r\t\f ":
            content = content.replace(ch, "")
        try:
            raw = binascii.a2b_base64(content.encode())
        except ValueError:
            _fail("Failed to execute 'atob' on 'Window': The string to be decoded is not correctly encoded.")
        # Free each copy of the file as soon as the next one exists: the badge's heap is small.
        del content, result
        if b"\x00" in raw:
            _fail("Binary files cannot be displayed as source.")
        if raw.startswith(b"\xef\xbb\xbf"):
            raw = raw[3:]
        try:
            text = raw.decode()
        except UnicodeError:
            _fail("The encoded data was not valid for encoding utf-8")
        del raw
        extension = item["name"].split(".")[-1].lower()
        language = {"py": "Python", "js": "JavaScript", "md": "Markdown"}.get(extension, "Text")
        lines = text.split("\n")
        del text
        for index, value in enumerate(lines):
            if value.endswith("\r"):
                lines[index] = value[:-1]
        return {"name": item["name"], "path": "%s/%s" % (repository["name"], item["path"]), "language": language,
                "lines": lines, "url": html_url}

    def issues(self, repository):
        items = yield from self.get_pages(repo_path(repository["owner"], repository["name"]) + "/issues?state=all")
        return [{"title": item.get("title"),
                 "meta": "#%s \u00b7 @%s \u00b7 %s" % (js_str(item.get("number")), js_str(js(item, "user", "login")),
                                                       date(item.get("created_at"))),
                 "badge": "Open" if item.get("state") == "open" else "Closed", "body": item.get("body"),
                 "url": item.get("html_url"), "note": "%s comments" % js_str(item.get("comments", U)),
                 "issueRef": {"owner": repository["owner"], "name": repository["name"], "number": item.get("number")}}
                for item in items if not truthy(item.get("pull_request"))]

    def pull_requests(self, repository):
        nodes = yield from self.graph_list("repoPullRequests", {"login": repository["owner"], "repo": repository["name"]},
                                           lambda data: js(data, "repository", "pullRequests"))
        return [{"title": item.get("title"),
                 "meta": "#%s \u00b7 @%s \u00b7 %s" % (js_str(item.get("number")), _login(item.get("author")),
                                                       date(item.get("createdAt"))),
                 "badge": "Merged" if truthy(item.get("mergedAt")) else "Closed" if item.get("state") == "CLOSED" else
                 "Draft" if truthy(item.get("isDraft")) else "Open",
                 "body": item.get("body"), "url": item.get("url"),
                 "note": "%s \u2192 %s" % (js_str(item.get("headRefName", U)), js_str(item.get("baseRefName", U)))}
                for item in nodes]

    def actions(self, repository):
        runs = yield from self.get_pages(repo_path(repository["owner"], repository["name"]) + "/actions/runs",
                                         lambda result: result["workflow_runs"])
        entries = []
        for item in runs:
            conclusion = item.get("conclusion")
            if conclusion == "failure":
                badge = "Failed"
            elif conclusion == "success":
                badge = "Passed"
            else:
                badge = js_str(coalesce(conclusion, item.get("status", U))).replace("_", " ")
            entries.append({"title": item.get("display_title"),
                            "meta": "Run #%s \u00b7 %s \u00b7 %s" % (js_str(item.get("run_number", U)),
                                                                    js_str(coalesce(item.get("head_branch"), "")),
                                                                    date(item.get("created_at"))),
                            "badge": badge,
                            "body": "Workflow: %s \u00b7 Trigger: %s" % (js_str(item.get("name", U)),
                                                                        js_str(item.get("event", U))),
                            "url": item.get("html_url")})
        return entries

    def action_checks(self, repository, entry):
        target = parse_url(entry.get("url"), None)
        run_id = target.pathname.split("/")[-1] if target else ""
        jobs = yield from self.get_pages("%s/actions/runs/%s/jobs" % (repo_path(repository["owner"], repository["name"]),
                                                                      run_id), lambda result: result["jobs"])
        return ["%s \u00b7 %s" % (js_str(job.get("name", U)),
                                  js_str(coalesce(job.get("conclusion"), job.get("status", U))).replace("_", " "))
                for job in jobs]

    def insights(self, repository):
        path = repo_path(repository["owner"], repository["name"])
        body = self._cache.get(path + "/languages")
        if body is None:
            _, body = yield from _rest(_check_get(path + "/languages"))
            self._remember(path + "/languages", body)
        try:
            languages = ojson.loads(body)
        except (ValueError, IndexError, RuntimeError):
            _fail(_json_message(body))
        del body
        info = yield from self.get(path)
        metrics = [[info.get("stargazers_count"), "Stars"], [info.get("forks_count"), "Forks"],
                   [info.get("open_issues_count"), "Open issues & PRs"]]
        keys = ojson.js_keys(languages) if isinstance(languages, dict) else []
        entries = []
        if keys:
            entries.append({"title": "Languages", "meta": "Repository bytes",
                            "body": "\n".join("%s: %s bytes" % (key, en_us(languages[key])) for key in keys)})
        return {"metrics": metrics, "entries": entries}


def _project_items(data):
    node = js(data, "node")
    if not truthy(node):
        return None
    for item in node["items"]["nodes"]:
        if truthy(js(item, "fieldValues", "pageInfo", "hasNextPage")):
            _fail("A project item has more than 100 fields; Tuftgit cannot group it accurately.")
    return node["items"]


def _pull_url(url):
    """/\\/pull\\/\\d+$/"""
    if not isinstance(url, str):
        return False
    head, slash, number = url.rpartition("/")
    return bool(slash) and _digits(number) and head.endswith("/pull")
