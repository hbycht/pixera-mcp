from __future__ import annotations

import json
import socket
import threading
import time
from collections.abc import Callable

import pytest

from pixera_mcp.client import DELIMITER, PixeraClient, PixeraError

Handler = Callable[[dict], list[dict]]


class FakePixera:
    """Speaks JSON/TCP (dl) like Pixera. ``handler`` maps a request to the messages sent back."""

    def __init__(self, handler: Handler, close_after_reply: bool = False) -> None:
        self.handler = handler
        self.close_after_reply = close_after_reply
        self.requests: list[dict] = []
        self.connections = 0
        self.closed = threading.Event()  # set when the server dropped a connection on purpose
        self._server = socket.create_server(("127.0.0.1", 0))
        self.port = self._server.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self) -> None:
        while True:
            try:
                conn, _ = self._server.accept()
            except OSError:
                return
            self.connections += 1
            threading.Thread(target=self._handle, args=(conn,), daemon=True).start()

    def _handle(self, conn: socket.socket) -> None:
        buf = b""
        with conn:
            while True:
                chunk = conn.recv(65536)
                if not chunk:
                    return
                buf += chunk
                while DELIMITER in buf:
                    raw, buf = buf.split(DELIMITER, 1)
                    request = json.loads(raw)
                    self.requests.append(request)
                    for message in self.handler(request):
                        conn.sendall(json.dumps(message).encode() + DELIMITER)
                    if self.close_after_reply:
                        conn.close()
                        self.closed.set()
                        return

    def close(self) -> None:
        self._server.close()


def reply(result):
    return lambda req: [{"jsonrpc": "2.0", "id": req["id"], "result": result}]


@pytest.fixture
def fake_factory():
    servers: list[FakePixera] = []

    def make(handler: Handler, **kwargs) -> tuple[FakePixera, PixeraClient]:
        server = FakePixera(handler, **kwargs)
        servers.append(server)
        return server, PixeraClient("127.0.0.1", server.port, timeout=2)

    yield make
    for server in servers:
        server.close()


def test_call_returns_result_and_sends_named_params(fake_factory):
    server, client = fake_factory(reply(513))
    assert client.call("Pixera.Utility.getApiRevision") == 513
    client.call("Pixera.Compound.setTransportModeOnTimeline", {"timelineName": "Ä", "mode": 1})
    assert server.requests[1]["params"] == {"timelineName": "Ä", "mode": 1}
    assert server.requests[1]["jsonrpc"] == "2.0"


def test_void_reply_returns_none(fake_factory):
    _, client = fake_factory(lambda req: [{"jsonrpc": "2.0", "id": req["id"]}])
    assert client.call("Pixera.Timelines.Timeline.play", {"handle": 1}) is None


def test_error_reply_raises_with_allowlist_hint(fake_factory):
    error = {"code": -32602, "message": "Access is not authorized."}
    _, client = fake_factory(lambda req: [{"jsonrpc": "2.0", "id": req["id"], "error": error, "result": None}])
    with pytest.raises(PixeraError, match="Allowlist"):
        client.call("Pixera.Utility.getApiRevision")


def test_events_before_reply_are_buffered(fake_factory):
    event = {"jsonrpc": "2.0", "type": "monEvent", "name": "cueApplied", "entries": []}
    _, client = fake_factory(lambda req: [event, {"jsonrpc": "2.0", "id": req["id"], "result": "ok"}])
    assert client.call("Pixera.Utility.noop") == "ok"
    assert list(client.events) == [event]


def test_reconnects_after_pixera_closed_the_connection(fake_factory):
    server, client = fake_factory(reply(1), close_after_reply=True)
    assert client.call("Pixera.Utility.noop") == 1
    assert server.closed.wait(2)
    time.sleep(0.05)  # let the FIN reach the client socket, as after a real Pixera restart
    assert client.call("Pixera.Utility.noop") == 1
    assert server.connections == 2


def test_unreachable_names_the_setting():
    probe = socket.create_server(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    client = PixeraClient("127.0.0.1", port, timeout=1)
    with pytest.raises(PixeraError, match=r"JSON/TCP \(dl\)"):
        client.call("Pixera.Utility.getApiRevision")


def test_silent_server_times_out(fake_factory):
    _, client = fake_factory(lambda req: [])
    client.timeout = 0.3
    with pytest.raises(PixeraError, match="No reply"):
        client.call("Pixera.Utility.getApiRevision")
