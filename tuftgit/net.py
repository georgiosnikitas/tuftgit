# Networking for Tuftgit: a non-fatal Wi-Fi state machine, one keep-alive
# AsyncFetch per host driven from generator tasks, and a UTC clock set from the
# HTTP Date header of GitHub's responses.
import time

import fetch
import tz

try:
    import network
except ImportError:  # the WASM harness has no radio and is always online
    network = None

BAD_SECRETS = 'Fix secrets.py: put each text value in straight double quotes, like GITHUB_TOKEN = "ghp_...".'


def _load_secrets():
    """secrets.py, or None, and the message to show when it fails to run."""
    try:
        import secrets
    except ImportError:
        return None, None
    except Exception:  # noqa: BLE001 - any mistake in the user's file
        # A value without quotes fails with NameError: name '<the value>' isn't defined,
        # so the error itself is never shown: it would put a token or password on screen.
        return None, BAD_SECRETS
    return secrets, None


secrets, secrets_error = _load_secrets()

# github.com pages send ~6 KB of headers, more than the firmware's default allows.
fetch.AsyncFetch.MAX_HEADER_BYTES = 16384

API = "api.github.com"
WEB = "github.com"
AVATARS = "avatars.githubusercontent.com"
_MAX_BYTES = {API: 2 * 1024 * 1024, WEB: 2 * 1024 * 1024, AVATARS: 256 * 1024}
_WIFI_TIMEOUT_MS = 30000
_WIFI_RETRIES = 1
_STATUS = {-3: "Incorrect password.", -2: "Access point {ssid} not found.", -1: "Connection failed."}
_BARS = (-80, -70, -60)  # RSSI in dBm that lights one, two and three arcs of the Wi-Fi icon


class NetError(Exception):
    pass


def setting(name):
    value = getattr(secrets, name, None)
    return None if value in (None, "") else value


class _Wifi:
    def __init__(self):
        self.wlan = None
        self.error = None
        self.deadline = 0
        self.retries = 0
        self.connecting = False

    def online(self):
        if network is None:
            return True
        return self.wlan is not None and self.wlan.isconnected()

    def bars(self):
        """Signal strength as 0-3 arcs, or None when offline or unknown."""
        if network is None or not self.online():
            return None
        try:
            rssi = self.wlan.status("rssi")
        except (OSError, ValueError):
            return None
        return sum(1 for level in _BARS if rssi >= level)

    def start(self):
        """Begin (or restart after a failure) connecting with secrets.py's details."""
        self.error = None
        if network is None:
            return
        ssid = setting("WIFI_SSID")
        if not ssid:
            self.error = "Set WIFI_SSID and WIFI_PASSWORD in secrets.py to go online."
            return
        if self.wlan is None:
            self.wlan = network.WLAN(network.STA_IF)
            self.wlan.active(True)
        if self.wlan.isconnected():
            return
        self.retries = _WIFI_RETRIES
        self._connect()

    def _connect(self):
        self.wlan.connect(setting("WIFI_SSID"), setting("WIFI_PASSWORD") or "")
        self.deadline = time.ticks_add(time.ticks_ms(), _WIFI_TIMEOUT_MS)
        self.connecting = True

    def poll(self):
        """True once online; raises NetError when the connection attempt fails."""
        if secrets_error:
            raise NetError(secrets_error)
        if self.online():
            self.connecting = False
            return True
        if self.error:
            raise NetError(self.error)
        if not self.connecting:
            self.start()
            if self.error:
                raise NetError(self.error)
            return self.online()
        status = self.wlan.status()
        timed_out = time.ticks_diff(time.ticks_ms(), self.deadline) > 0
        if status in _STATUS or timed_out:
            if self.retries:
                self.retries -= 1
                self._connect()
                return False
            self.connecting = False
            if timed_out and status not in _STATUS:
                self.error = "Wi-Fi connection to %s timed out." % setting("WIFI_SSID")
            else:
                self.error = "Wi-Fi connection failed: " + _STATUS[status].format(ssid=setting("WIFI_SSID"))
            raise NetError(self.error)
        return False

    def retry(self):
        """Clear a failure so the next request tries to connect again."""
        if self.error:
            self.error = None
            self.connecting = False


wifi = _Wifi()

# ---------------------------------------------------------------- clock

_clock = {"offset": None}
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _sync(headers):
    value = header(headers, "Date")
    if not value:
        return
    # IMF-fixdate: "Tue, 22 Dec 2026 16:21:00 GMT"
    try:
        parts = value.split()
        day = int(parts[1])
        month = _MONTHS.index(parts[2]) + 1
        year = int(parts[3])
        hour, minute, second = (int(v) for v in parts[4].split(":"))
    except (ValueError, IndexError):
        return
    _clock["offset"] = tz.epoch(year, month, day, hour, minute, second) - time.time()


def utc_now():
    """Seconds since the Unix epoch, or None until a GitHub response set the clock."""
    offset = _clock["offset"]
    return None if offset is None else time.time() + offset


def header(headers, name):
    name = name.lower()
    for key in headers:
        if key.lower() == name:
            return headers[key]
    return None


# ---------------------------------------------------------------- requests

_clients = {}
_busy = {}


def _header_line(line):
    """The firmware reads a header as `name, value = line.strip().split(": ", 1)`, which raises on an
    empty value such as the avatars host's "x-github-tenant: ". Without the trailing space it skips the line."""
    text = line.rstrip()
    return text + b"\r\n" if text.endswith(b":") else line


class _Fetch(fetch.AsyncFetch):
    def _read_line(self):
        line = yield from fetch.AsyncFetch._read_line(self)
        return _header_line(line)


def _client(host):
    client = _clients.get(host)
    if client is None:
        client = _clients[host] = _Fetch(host, max_bytes=_MAX_BYTES[host], timeout=20)
        client.on_error(lambda _fetch: True)
    return client


def _drop(host):
    client = _clients.pop(host, None)
    if client is not None:
        try:
            client.reset()
        except Exception:  # noqa: BLE001 - closing a broken socket must not mask the real error
            pass


def wait_online():
    while not wifi.poll():
        yield


def request(host, path, headers, data=None, method="GET"):
    """Generator: one HTTP exchange -> (status, headers, body bytes).
    Raises OSError/ValueError (network, timeout, size) and NetError (Wi-Fi)."""
    yield from wait_online()
    while _busy.get(host):
        yield
    _busy[host] = True
    try:
        client = _client(host)
        try:
            client.fetch(path, headers=headers, data=data, method=method)
            while True:
                status = client.update()
                if status == fetch.AsyncFetch.DONE or status == fetch.AsyncFetch.ERROR:
                    break
                yield
        except Exception:
            _drop(host)
            raise
        response_headers = client.http_response_headers
        body = bytes(client.body)
        code = client.http_status
        if host != AVATARS:
            _sync(response_headers)
        return code, response_headers, body
    finally:
        _busy[host] = False


def busy():
    for value in _busy.values():
        if value:
            return True
    return wifi.connecting
