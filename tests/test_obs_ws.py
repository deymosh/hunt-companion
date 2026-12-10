"""Tests for obs_ws.ReqClient against a fake obs-websocket v5 server (no real OBS)."""
from __future__ import annotations

import base64
import hashlib
import json
import socket
import struct
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hunt_companion.capture import obs_ws

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
SALT = "test-salt"
CHALLENGE = "test-challenge"
PASSWORD = "test-password"


def expected_auth(password: str) -> str:
    """Authentication string per the obs-websocket v5 spec."""
    secret = base64.b64encode(hashlib.sha256((password + SALT).encode("utf-8")).digest()).decode("ascii")
    return base64.b64encode(hashlib.sha256((secret + CHALLENGE).encode("utf-8")).digest()).decode("ascii")


def encode_frame(opcode: int, payload: bytes, fin: bool = True) -> bytes:
    """One unmasked server frame."""
    first = (0x80 if fin else 0) | opcode
    n = len(payload)
    if n < 126:
        return struct.pack("!BB", first, n) + payload
    if n < 1 << 16:
        return struct.pack("!BBH", first, 126, n) + payload
    return struct.pack("!BBQ", first, 127, n) + payload


class FakeServer:
    """Accepts one client, performs the upgrade + auth, then answers scripted requests."""

    def __init__(self, password: str):
        self.password = password
        self.identify: dict | None = None
        self.error: BaseException | None = None
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(1)
        self.listener.settimeout(10)
        self.port = self.listener.getsockname()[1]
        self._buf = b""
        self._conn: socket.socket | None = None
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    # -- frames ----------------------------------------------------------------------------------
    def _exact(self, n: int) -> bytes:
        out = bytearray()
        if self._buf:
            take = min(n, len(self._buf))
            out += self._buf[:take]
            self._buf = self._buf[take:]
        while len(out) < n:
            chunk = self._conn.recv(n - len(out))
            if not chunk:
                raise ConnectionError("client closed")
            out += chunk
        return bytes(out)

    def _read_frame(self):
        first, second = self._exact(2)
        fin = bool(first & 0x80)
        opcode = first & 0x0F
        n = second & 0x7F
        if n == 126:
            n = struct.unpack("!H", self._exact(2))[0]
        elif n == 127:
            n = struct.unpack("!Q", self._exact(8))[0]
        mask = self._exact(4) if second & 0x80 else None
        payload = self._exact(n) if n else b""
        if mask:
            payload = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
        return fin, opcode, payload

    def _send(self, opcode: int, payload: bytes, fin: bool = True):
        self._conn.sendall(encode_frame(opcode, payload, fin))

    def _send_json(self, obj: dict):
        self._send(0x1, json.dumps(obj).encode("utf-8"))

    def _recv_json(self):
        parts = []
        while True:
            fin, opcode, payload = self._read_frame()
            if opcode == 0x8:
                return None
            if opcode == 0x9:  # ping
                self._send(0xA, payload)
                continue
            if opcode == 0xA:
                continue
            parts.append(payload)
            if fin:
                return json.loads(b"".join(parts).decode("utf-8"))

    # -- protocol --------------------------------------------------------------------------------
    def _run(self):
        try:
            self._conn, _ = self.listener.accept()
            self._conn.settimeout(10)
            self._upgrade()
            if self._identify():
                self._serve()
        except BaseException as e:  # reported by the test
            self.error = e
        finally:
            if self._conn is not None:
                try:
                    self._conn.close()
                except OSError:
                    pass
            self.listener.close()

    def _upgrade(self):
        data = b""
        while b"\r\n\r\n" not in data:
            chunk = self._conn.recv(4096)
            if not chunk:
                raise ConnectionError("client closed during upgrade")
            data += chunk
        head, _, self._buf = data.partition(b"\r\n\r\n")
        lines = head.decode("iso-8859-1").split("\r\n")
        assert lines[0] == "GET / HTTP/1.1", lines[0]
        headers = {}
        for line in lines[1:]:
            name, sep, value = line.partition(":")
            if sep:
                headers[name.strip().lower()] = value.strip()
        assert headers["sec-websocket-protocol"] == "obswebsocket.json"
        assert headers["sec-websocket-version"] == "13"
        accept = base64.b64encode(
            hashlib.sha1((headers["sec-websocket-key"] + GUID).encode("ascii")).digest()).decode("ascii")
        response = (
            "HTTP/1.1 101 Switching Protocols\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Accept: {accept}\r\n"
            "Sec-WebSocket-Protocol: obswebsocket.json\r\n"
            "\r\n"
        )
        self._conn.sendall(response.encode("ascii"))
        self._send_json({"op": 0, "d": {"obsWebSocketVersion": "5.5.4", "rpcVersion": 1,
                                        "authentication": {"challenge": CHALLENGE, "salt": SALT}}})

    def _identify(self) -> bool:
        msg = self._recv_json()
        if msg is None:
            raise ConnectionError("client closed before Identify")
        assert msg["op"] == 1, msg
        self.identify = msg["d"]
        if self.identify.get("authentication") != expected_auth(self.password):
            self._send(0x8, struct.pack("!H", obs_ws.CLOSE_AUTH_FAILED))
            return False
        self._send_json({"op": 2, "d": {"negotiatedRpcVersion": 1}})
        return True

    def _response(self, request_id: str, request_type: str, data: dict | None,
                  result: bool = True, code: int = 100, comment: str = "") -> dict:
        msg = {"op": 7, "d": {"requestType": request_type, "requestId": request_id,
                              "requestStatus": {"result": result, "code": code, "comment": comment}}}
        if data is not None:
            msg["d"]["responseData"] = data
        return msg

    def _serve(self):
        while True:
            msg = self._recv_json()
            if msg is None:
                return
            if msg["op"] != 6:
                continue
            rid = msg["d"]["requestId"]
            req = msg["d"]["requestType"]
            if req == "GetVersion":
                self._send_json(self._response(rid, req, {"obsVersion": "32.0.4"}))
            elif req == "Fail":
                self._send_json(self._response(rid, req, None, result=False, code=600,
                                               comment="No source was found"))
            elif req == "Big":
                self._send_json(self._response(rid, req, {"blob": "x" * 70000}))
            elif req == "Fragmented":
                payload = json.dumps(self._response(rid, req, {"parts": ["a", "b"]})).encode("utf-8")
                cut = len(payload) // 2
                self._send(0x1, payload[:cut], fin=False)
                self._send(0x0, payload[cut:], fin=True)
            elif req == "EventFirst":
                self._send_json({"op": 5, "d": {"eventType": "TestEvent", "eventIntent": 0,
                                                "eventData": {"note": "skip me"}}})
                self._send_json(self._response(rid, req, {"ok": True}))
            else:
                self._send_json(self._response(rid, req, None, result=False, code=204,
                                               comment=f"unknown request {req}"))

    def join(self):
        self.thread.join(timeout=10)
        assert not self.thread.is_alive(), "fake server did not finish"


def start(password: str = PASSWORD) -> FakeServer:
    return FakeServer(password)


def test_auth_and_requests():
    server = start()
    client = obs_ws.ReqClient("127.0.0.1", server.port, PASSWORD, timeout=5)
    try:
        assert client.send("GetVersion") == {"obsVersion": "32.0.4"}

        with pytest.raises(obs_ws.OBSError) as err:
            client.send("Fail")
        assert err.value.code == 600
        assert err.value.comment == "No source was found"
        assert "600" in str(err.value)

        big = client.send("Big")
        assert len(big["blob"]) == 70000

        fragmented = client.send("Fragmented")
        assert fragmented == {"parts": ["a", "b"]}

        event_first = client.send("EventFirst")
        assert event_first == {"ok": True}
    finally:
        client.disconnect()
        client.disconnect()  # idempotent

    server.join()
    assert server.error is None, server.error
    assert server.identify["rpcVersion"] == 1
    assert server.identify["eventSubscriptions"] == 0
    assert server.identify["authentication"] == expected_auth(PASSWORD)


def test_wrong_password_raises_obserror():
    server = start(PASSWORD)
    with pytest.raises(obs_ws.OBSError) as err:
        obs_ws.ReqClient("127.0.0.1", server.port, "wrong-password", timeout=5)
    assert err.value.code == obs_ws.CLOSE_AUTH_FAILED
    server.join()
    assert server.error is None, server.error
