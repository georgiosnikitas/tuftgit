"""Run Tuftgit's modules under CPython: path and asset setup, stand-ins for the
firmware's fetch module and secrets.py, and a fake transport for net.request."""
import json
import os
import sys
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "tuftgit")
ASSETS = os.path.join(APP, "assets")
sys.path.insert(0, APP)


class _AsyncFetch:
    DONE = 1
    ERROR = 2
    MAX_HEADER_BYTES = 4096

    def __init__(self, host, **options):
        pass

    def on_error(self, handler):
        pass

    def _read_line(self):
        yield from ()
        return b""


fetch = types.ModuleType("fetch")
fetch.AsyncFetch = _AsyncFetch
sys.modules["fetch"] = fetch
secrets = types.ModuleType("secrets")
secrets.GITHUB_TOKEN = "test-token"
sys.modules["secrets"] = secrets

import emoji  # noqa: E402
import linebreak  # noqa: E402
import tz  # noqa: E402

emoji.PATH = os.path.join(ASSETS, "emoji.bin")
linebreak.PATH = os.path.join(ASSETS, "linebreak.bin")
tz._path[0] = os.path.join(ASSETS, "tz.txt")

import github  # noqa: E402
import net  # noqa: E402
from queries import QUERIES  # noqa: E402

_OPERATIONS = {query: name for name, query in QUERIES.items()}


def run(task):
    """Drive a generator task to completion and return its value."""
    try:
        while True:
            next(task)
    except StopIteration as stop:
        return stop.value


class Request:
    def __init__(self, host, path, headers, data, method):
        self.host = host
        self.path = path
        self.headers = headers
        self.method = method
        self.body = json.loads(data) if data else None
        self.operation = _OPERATIONS.get(self.body["query"]) if self.body else None
        self.variables = self.body["variables"] if self.body else None
        self.pathname, _, self.query = path.partition("?")
        self.params = dict(github._parse_query(self.query))


def reply(value, status=200, headers=None):
    """A response for value: bytes and str as they are, anything else as JSON."""
    if isinstance(value, str):
        value = value.encode()
    elif not isinstance(value, bytes):
        value = json.dumps(value).encode()
    return status, headers or {}, value


def graph(data):
    return reply({"data": data})


class Server:
    """Replaces net.request; handler(request) returns a reply() tuple or raises."""

    def __init__(self, handler):
        self.handler = handler
        self.requests = []
        self._saved = net.request

    def __enter__(self):
        net.request = self
        return self

    def __exit__(self, *exc):
        net.request = self._saved

    def __call__(self, host, path, headers, data=None, method="GET"):
        request = Request(host, path, headers, data, method)
        self.requests.append(request)
        yield from ()
        return self.handler(request)

    @property
    def paths(self):
        return [request.path for request in self.requests]


def import_ui():
    """Import ui.py, whose fonts are opened from the device's app folder."""
    if "ui" in sys.modules:
        return sys.modules["ui"]
    import text

    # Patch the constructor rather than rebinding text.Face, so every importer sees one class.
    device_init = text.Face.__init__

    def init(self, path, mono):
        device_init(self, path.replace("/system/apps/tuftgit", APP), mono)

    text.Face.__init__ = init
    try:
        import ui
    finally:
        text.Face.__init__ = device_init
    return ui
