"""Minimal obs-websocket v5 request client over a raw RFC 6455 WebSocket (stdlib only).

Speaks the OBS JSON sub-protocol (obswebsocket.json), authenticates with the SHA-256
challenge/response scheme and exposes synchronous send() calls. One lock serialises
send() and disconnect(), so several threads can share one client.
"""
from __future__ import annotations

import base64
import hashlib
import itertools
import json
import os
import socket
import struct
import threading

_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
_OP_CONTINUATION = 0x0
_OP_TEXT = 0x1
_OP_CLOSE = 0x8
_OP_PING = 0x9
_OP_PONG = 0xA
_OP_HELLO = 0
_OP_IDENTIFY = 1
_OP_IDENTIFIED = 2
_OP_REQUEST = 6
_OP_REQUEST_RESPONSE = 7
CLOSE_AUTH_FAILED = 4009


class OBSError(Exception):
    """An obs-websocket request failed (requestStatus.result was false)."""

    def __init__(self, code, comment=""):
        self.code = code
        self.comment = comment or ""
        super().__init__(f"OBS error {code}: {self.comment}" if self.comment else f"OBS error {code}")


class ReqClient:
    """Synchronous request-only obs-websocket v5 client."""

    def __init__(self, host="localhost", port=4455, password="", timeout=5):
        self.host = host
        self.port = port
        self.timeout = timeout
        self._password = password or ""
        self._sock = None
        self._buf = b""
        self._lock = threading.Lock()
        self._ids = itertools.count(1)
        try:
            self._connect()
        except BaseException:
            self._close_socket()
            raise

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.disconnect()
        return False

    # -- connection ------------------------------------------------------------------------------
    def _connect(self):
        self._sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        request = (
            f"GET / HTTP/1.1\r\n"
            f"Host: {self.host}:{self.port}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n"
            f"Sec-WebSocket-Protocol: obswebsocket.json\r\n"
            f"\r\n"
        )
        self._sock.sendall(request.encode("ascii"))
        status, headers = self._read_http_head()
        expected = base64.b64encode(hashlib.sha1((key + _WS_GUID).encode("ascii")).digest()).decode("ascii")
        if status != 101:
            raise ConnectionError(f"WebSocket upgrade refused (HTTP {status})")
        if headers.get("sec-websocket-accept") != expected:
            raise ConnectionError("WebSocket handshake failed: bad Sec-WebSocket-Accept")
        self._handshake()

    def _read_http_head(self):
        data = b""
        while b"\r\n\r\n" not in data:
            chunk = self._sock.recv(4096)
            if not chunk:
                raise ConnectionError("OBS closed the connection during the handshake")
            data += chunk
        head, _, self._buf = data.partition(b"\r\n\r\n")
        lines = head.decode("iso-8859-1").split("\r\n")
        try:
            status = int(lines[0].split()[1])
        except (IndexError, ValueError):
            raise ConnectionError(f"Malformed HTTP response: {lines[0]!r}") from None
        headers = {}
        for line in lines[1:]:
            name, sep, value = line.partition(":")
            if sep:
                headers[name.strip().lower()] = value.strip()
        return status, headers

    def _handshake(self):
        hello = self._recv_json()
        if hello.get("op") != _OP_HELLO:
            raise OBSError(-1, f"expected Hello, got op {hello.get('op')}")
        data = hello.get("d") or {}
        identify = {"rpcVersion": 1, "eventSubscriptions": 0}
        auth = data.get("authentication")
        if auth:
            secret = base64.b64encode(
                hashlib.sha256((self._password + auth["salt"]).encode("utf-8")).digest()).decode("ascii")
            identify["authentication"] = base64.b64encode(
                hashlib.sha256((secret + auth["challenge"]).encode("utf-8")).digest()).decode("ascii")
        self._send_json({"op": _OP_IDENTIFY, "d": identify})
        try:
            msg = self._recv_json()
        except ConnectionError as e:
            if getattr(e, "code", None) == CLOSE_AUTH_FAILED:
                raise OBSError(CLOSE_AUTH_FAILED, "authentication failed") from None
            raise
        if msg.get("op") != _OP_IDENTIFIED:
            raise OBSError(-1, f"expected Identified, got op {msg.get('op')}")

    def _close_socket(self):
        sock, self._sock = self._sock, None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass

    def disconnect(self):
        """Send a close frame and close the socket; safe to call more than once."""
        with self._lock:
            sock = self._sock
            if sock is None:
                return
            try:
                self._send_frame(_OP_CLOSE, struct.pack("!H", 1000))
            except OSError:
                pass
            self._sock = None
            try:
                sock.close()
            except OSError:
                pass

    # -- requests --------------------------------------------------------------------------------
    def send(self, request_type, data=None, raw=True):
        """Send a request and return its responseData dict.

        `raw` exists for call-site compatibility and is ignored.
        """
        with self._lock:
            request_id = str(next(self._ids))
            body = {"requestType": request_type, "requestId": request_id}
            if data is not None:
                body["requestData"] = data
            self._send_json({"op": _OP_REQUEST, "d": body})
            while True:
                msg = self._recv_json()
                if msg.get("op") != _OP_REQUEST_RESPONSE:
                    continue
                response = msg.get("d") or {}
                if response.get("requestId") != request_id:
                    continue
                status = response.get("requestStatus") or {}
                if not status.get("result"):
                    raise OBSError(status.get("code", 0), status.get("comment", ""))
                return response.get("responseData") or {}

    # -- frame layer -----------------------------------------------------------------------------
    def _send_json(self, obj):
        self._send_frame(_OP_TEXT, json.dumps(obj).encode("utf-8"))

    def _send_frame(self, opcode, payload):
        """Send one masked, final client frame."""
        if self._sock is None:
            raise ConnectionError("WebSocket is closed")
        mask = os.urandom(4)
        n = len(payload)
        if n < 126:
            head = struct.pack("!BB", 0x80 | opcode, 0x80 | n)
        elif n < 1 << 16:
            head = struct.pack("!BBH", 0x80 | opcode, 0x80 | 126, n)
        else:
            head = struct.pack("!BBQ", 0x80 | opcode, 0x80 | 127, n)
        masked = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
        self._sock.sendall(head + mask + masked)

    def _recv_exact(self, n):
        out = bytearray()
        if self._buf:
            take = min(n, len(self._buf))
            out += self._buf[:take]
            self._buf = self._buf[take:]
        while len(out) < n:
            chunk = self._sock.recv(n - len(out))
            if not chunk:
                raise ConnectionError("OBS closed the connection")
            out += chunk
        return bytes(out)

    def _read_frame(self):
        first, second = self._recv_exact(2)
        fin = bool(first & 0x80)
        opcode = first & 0x0F
        masked = bool(second & 0x80)
        n = second & 0x7F
        if n == 126:
            n = struct.unpack("!H", self._recv_exact(2))[0]
        elif n == 127:
            n = struct.unpack("!Q", self._recv_exact(8))[0]
        mask = self._recv_exact(4) if masked else None
        payload = self._recv_exact(n) if n else b""
        if mask:
            payload = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
        return fin, opcode, payload

    def _recv_message(self):
        """Return the payload of the next complete data message, handling control frames."""
        parts = []
        while True:
            fin, opcode, payload = self._read_frame()
            if opcode == _OP_PING:
                self._send_frame(_OP_PONG, payload)
                continue
            if opcode == _OP_PONG:
                continue
            if opcode == _OP_CLOSE:
                code = struct.unpack("!H", payload[:2])[0] if len(payload) >= 2 else 1005
                try:
                    self._send_frame(_OP_CLOSE, struct.pack("!H", code))
                except OSError:
                    pass
                err = ConnectionError(f"OBS closed the WebSocket (code {code})")
                err.code = code
                raise err
            if opcode == _OP_CONTINUATION:
                parts.append(payload)
            else:
                parts = [payload]
            if fin:
                return b"".join(parts)

    def _recv_json(self):
        return json.loads(self._recv_message().decode("utf-8"))
