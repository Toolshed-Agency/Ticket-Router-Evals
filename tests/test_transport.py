"""The HTTP transport, against a local server on 127.0.0.1 (plan P4-D1, Task 5)."""

import socket
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from harness.transport import (
    HttpResponse,
    RequestsTransport,
    TransportError,
    TransportTimeout,
)


class Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        length = int(self.headers["Content-Length"])
        received = self.rfile.read(length)
        if self.path == "/slow":
            time.sleep(1.0)
        status = 503 if self.path == "/busy" else 200
        reply = b"echo:" + received + b":" + self.headers["x-test"].encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(reply)))
        self.end_headers()
        self.wfile.write(reply)

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture
def server() -> Iterator[str]:
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def test_post_returns_status_headers_and_body(server: str) -> None:
    response = RequestsTransport().post(f"{server}/ok", {"x-test": "h"}, b"hello", 5.0)
    assert response == HttpResponse(status=200, headers=response.headers, body=b"echo:hello:h")
    assert response.headers["content-type"] == "text/plain"  # any case


def test_an_error_status_is_a_response_not_an_exception(server: str) -> None:
    response = RequestsTransport().post(f"{server}/busy", {"x-test": "h"}, b"x", 5.0)
    assert response.status == 503


def test_a_slow_server_raises_a_timeout(server: str) -> None:
    with pytest.raises(TransportTimeout):
        RequestsTransport().post(f"{server}/slow", {"x-test": "h"}, b"x", 0.2)


def test_a_refused_connection_raises_a_transport_error() -> None:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    # Nothing listens on the port now.
    with pytest.raises(TransportError) as raised:
        RequestsTransport().post(f"http://127.0.0.1:{port}/", {}, b"x", 5.0)
    assert not isinstance(raised.value, TransportTimeout)


def test_a_timeout_is_a_transport_error() -> None:
    assert issubclass(TransportTimeout, TransportError)
