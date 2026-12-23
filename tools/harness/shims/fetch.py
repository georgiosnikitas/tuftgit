# Harness-only stand-in for the firmware's frozen `fetch` module. The WASM
# runtime has no sockets, so each request is a synchronous XMLHttpRequest to the
# harness proxy (device.mjs), which performs the real HTTPS call without
# following redirects, exactly like the device. Only the AsyncFetch surface the
# app uses is implemented, with the same status values and error semantics.
import binascii
import json

import js


class HTTPException(Exception):
    def __init__(self, fetch):
        self.fetch = fetch
        super().__init__(f"HTTP error {fetch.http_status}")


class AsyncFetch:
    MAX_HEADER_BYTES = 4096
    BUFFER_MAX_SIZE = 256 * 1024
    IDLE = 0
    FETCHING = 1
    DONE = 2
    ERROR = 3
    STATUS_TEXT = ["Idle", "Fetching", "Done", "Error"]

    def __init__(self, host, port=None, use_tls=True, debug=False, buffer_size=None, max_bytes=None, timeout=None, step_bytes=None):
        self._host = host
        self._max_bytes = max_bytes or AsyncFetch.BUFFER_MAX_SIZE
        self._path = None
        self._pending = False
        self._headers = {}
        self._method = "GET"
        self._data = None
        self._status = AsyncFetch.IDLE
        self._status_code = None
        self._response_headers = {}
        self._body = b""
        self._on_error = None
        self._on_complete = None
        self._steps = 0

    def fetch(self, path, file=None, interval=None, headers=None, data=None, method=None, blocking=False):
        if self._pending:
            raise RuntimeError("Cannot interrupt a running fetch...")
        if path.startswith(("http://", "https://")):
            raise ValueError("fetch requires a relative path, not a full URL.")
        if headers is not None:
            self._headers = dict(headers)
        self._path = path[1:] if path.startswith("/") else path
        self._data = data
        if method is not None:
            self._method = method
        if self._data is not None and self._method == "GET":
            self._method = "POST"
        self._pending = True
        self._steps = 0
        self._body = b""

    def _perform(self):
        xhr = js.XMLHttpRequest.new()
        xhr.open(self._method, f"/proxy/{self._host}/{self._path}", False)
        for k in self._headers:
            xhr.setRequestHeader("x-fwd-" + k, str(self._headers[k]))
        body = self._data
        if isinstance(body, (bytes, bytearray, memoryview)):
            body = bytes(body).decode("utf-8")
        xhr.send(body if body is not None else None)
        if xhr.status != 200:
            raise OSError(f"Harness proxy failed with {xhr.status}")
        envelope = json.loads(xhr.responseText)
        if envelope.get("error"):
            raise OSError(envelope["error"])
        if envelope.get("headerBytes", 0) > AsyncFetch.MAX_HEADER_BYTES:
            raise ValueError(f"Response headers longer than {AsyncFetch.MAX_HEADER_BYTES} bytes")
        self._status_code = envelope["status"]
        self._response_headers = envelope["headers"]
        self._body = binascii.a2b_base64(envelope["body"].encode())
        if len(self._body) > self._max_bytes:
            raise ValueError(f"Response exceeds max_bytes of {self._max_bytes}")

    def update(self):
        self._status = AsyncFetch.IDLE
        if not self._pending:
            return self._status
        # One idle step first, so callers see FETCHING frames like on hardware.
        if self._steps == 0:
            self._steps = 1
            self._status = AsyncFetch.FETCHING
            return self._status
        try:
            self._perform()
        except Exception:
            self._pending = False
            self._status = AsyncFetch.ERROR
            raise
        self._pending = False
        if self._status_code == 200:
            self._status = AsyncFetch.DONE
            if callable(self._on_complete):
                self._on_complete(self)
        else:
            self._status = AsyncFetch.ERROR
            if not callable(self._on_error) or not self._on_error(self):
                raise HTTPException(self)
        return self._status

    @property
    def status(self):
        return self._status

    @property
    def done(self):
        return self._status == AsyncFetch.DONE

    @property
    def http_status(self):
        return self._status_code

    @property
    def http_response_headers(self):
        return self._response_headers

    @property
    def body(self):
        return memoryview(self._body)

    def to_json(self):
        return json.loads(self._body)

    def reset(self):
        self._pending = False
        self._path = None
        self._status = AsyncFetch.IDLE

    def on_complete(self, handler):
        self._on_complete = handler

    def on_error(self, handler):
        self._on_error = handler
