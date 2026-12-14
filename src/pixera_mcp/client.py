"""Client for the PIXERA Native API over JSON/TCP (dl).

Each message is a JSON-RPC 2.0 object followed by the ASCII delimiter ``0xPX``.
Pixera sends replies the same way. Replies are matched by id; anything else that
arrives in between (monitoring events) is kept in ``events``.
"""

from __future__ import annotations

import itertools
import json
import select
import socket
import threading
from collections import deque
from typing import Any

DELIMITER = b"0xPX"


class PixeraError(Exception):
    """Pixera answered with an error, or could not be reached."""


class PixeraClient:
    def __init__(self, host: str = "127.0.0.1", port: int = 1400, timeout: float = 10.0) -> None:
        self.host = host
        self.port = port
        self.timeout = timeout
        self.events: deque[dict[str, Any]] = deque(maxlen=1000)
        self._sock: socket.socket | None = None
        self._buf = b""
        self._ids = itertools.count(1)
        self._lock = threading.Lock()

    @property
    def address(self) -> str:
        return f"{self.host}:{self.port}"

    def close(self) -> None:
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
        self._sock = None
        self._buf = b""

    def call(self, method: str, params: dict[str, Any] | None = None) -> Any:
        """Send one request and return its ``result`` (None for void methods)."""
        with self._lock:
            request_id = next(self._ids)
            payload = json.dumps(
                {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params or {}},
                ensure_ascii=False,
            ).encode("utf-8") + DELIMITER
            self._send(payload)
            try:
                reply = self._await_reply(request_id)
            except (OSError, ValueError) as exc:
                # Drop the connection so a late reply cannot be read as the answer to the next call.
                self.close()
                raise PixeraError(f"No reply from Pixera at {self.address} for {method}: {exc}") from exc

        error = reply.get("error")
        if error:
            code = error.get("code") if isinstance(error, dict) else None
            message = error.get("message") if isinstance(error, dict) else str(error)
            hint = ""
            if message == "Access is not authorized.":
                hint = " (Pixera Settings > API: the Control Action Allowlist blocks this method)"
            raise PixeraError(f"Pixera error {code}: {message}{hint}")
        return reply.get("result")

    def _send(self, payload: bytes) -> None:
        self._drop_if_closed()
        reused = self._sock is not None
        try:
            if self._sock is None:
                self._connect()
            assert self._sock is not None
            self._sock.sendall(payload)
        except OSError as exc:
            self.close()
            if not reused:
                raise PixeraError(self._unreachable(exc)) from exc
            # Sending on the kept-alive connection failed, so Pixera got nothing: reconnect once.
            try:
                self._connect()
                assert self._sock is not None
                self._sock.sendall(payload)
            except OSError as exc2:
                self.close()
                raise PixeraError(self._unreachable(exc2)) from exc2

    def _drop_if_closed(self) -> None:
        """Notice a connection Pixera closed (e.g. after a restart) before sending on it."""
        if self._sock is None:
            return
        try:
            readable, _, _ = select.select([self._sock], [], [], 0)
            if not readable:
                return
            chunk = self._sock.recv(65536)
        except OSError:
            chunk = b""
        if chunk:
            self._buf += chunk  # unsolicited data such as monitoring events
        else:
            self.close()

    def _connect(self) -> None:
        self._sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        self._sock.settimeout(self.timeout)
        self._buf = b""

    def _unreachable(self, exc: Exception) -> str:
        return (
            f"Cannot reach Pixera at {self.address} ({exc}). Check Pixera Settings > API: "
            "an API Access entry with protocol JSON/TCP (dl) on this port and adapter, "
            "then restart Pixera."
        )

    def _await_reply(self, request_id: int) -> dict[str, Any]:
        while True:
            message = self._read_message()
            if message.get("id") == request_id:
                return message
            if "id" not in message or message.get("type") == "monEvent":
                self.events.append(message)
            # A reply with another id is stale (its call timed out earlier): ignore it.

    def _read_message(self) -> dict[str, Any]:
        assert self._sock is not None
        while DELIMITER not in self._buf:
            chunk = self._sock.recv(65536)
            if not chunk:
                raise ConnectionError("connection closed by Pixera")
            self._buf += chunk
        raw, self._buf = self._buf.split(DELIMITER, 1)
        message = json.loads(raw.decode("utf-8"))
        if not isinstance(message, dict):
            raise ValueError(f"unexpected message: {raw[:200]!r}")
        return message
