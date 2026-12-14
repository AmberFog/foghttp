__all__ = ("RetryTestServer", "start_retry_test_server")

from contextlib import suppress
from dataclasses import dataclass
from socket import SHUT_WR, socket
from socketserver import BaseRequestHandler, ThreadingTCPServer
import threading
import time
from typing import Self, cast
from urllib.parse import urlsplit

from foghttp.status_codes.server_error import INTERNAL_SERVER_ERROR, SERVICE_UNAVAILABLE
from foghttp.status_codes.success import OK

from .constants import (
    ALWAYS_CLOSE_PATH,
    ALWAYS_STATUS_PATH,
    CLOSE_THEN_OK_PATH,
    EARLY_CLOSE_THEN_OK_PATH,
    EARLY_STATUS_THEN_OK_PATH,
    INCOMPLETE_RETRYABLE_RESPONSE_PATH,
    STATUS_THEN_OK_PATH,
)
from .models import RetryRequest, RetryServerSnapshot


HTTP_HEAD_END = b"\r\n\r\n"
HTTP_LINE_END = b"\r\n"
EARLY_UPLOAD_GATE_TIMEOUT = "first upload did not reach blocked state"
MAX_REQUEST_BODY_SIZE = 1024 * 1024
MAX_REQUEST_HEAD_SIZE = 64 * 1024
INVALID_CHUNK_DELIMITER = "invalid chunk delimiter"
INVALID_CHUNK_SIZE = "invalid chunk size"
INVALID_CONTENT_LENGTH = "invalid content-length"
INVALID_REQUEST_LINE = "invalid request line"
INCOMPLETE_RESPONSE_BODY = b"incomplete"
INCOMPLETE_RESPONSE_CONTENT_LENGTH = len(INCOMPLETE_RESPONSE_BODY) + 1
REQUEST_BODY_LIMIT_EXCEEDED = "request body exceeds test server limit"
REQUEST_HEAD_LIMIT_EXCEEDED = "request head exceeds test server limit"
SERVER_HOST = "127.0.0.1"
SERVER_JOIN_TIMEOUT = 1.0
SERVER_POLL_INTERVAL = 0.01
SOCKET_READ_SIZE = 4096
SOCKET_TIMEOUT = 2.0
UNEXPECTED_END_OF_REQUEST = "unexpected end of request"


@dataclass(slots=True)
class RetryTestServer:
    server: "RetryTCPServer"
    thread: threading.Thread

    @property
    def url(self) -> str:
        host, port = self.server.server_address
        return f"http://{host}:{port}"

    def snapshot(self) -> RetryServerSnapshot:
        return self.server.state.snapshot()

    @property
    def first_upload_gate_waiting(self) -> threading.Event:
        return self.server.state.first_upload_gate_waiting

    def coordinate_upload(
        self,
        first_waiting: threading.Event,
        *,
        path: str = EARLY_STATUS_THEN_OK_PATH,
    ) -> None:
        self.server.state.coordinate_upload(path, first_waiting)

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=SERVER_JOIN_TIMEOUT)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, _exc_type: object, _exc: object, _traceback: object) -> None:
        self.close()


def start_retry_test_server() -> RetryTestServer:
    server = RetryTCPServer((SERVER_HOST, 0), RetryHTTPHandler)
    thread = threading.Thread(
        target=server.serve_forever,
        kwargs={"poll_interval": SERVER_POLL_INTERVAL},
        daemon=True,
    )
    thread.start()
    return RetryTestServer(server=server, thread=thread)


class RetryTCPServer(ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        server_address: tuple[str, int],
        handler_type: type[BaseRequestHandler],
    ) -> None:
        self.state = RetryServerState()
        super().__init__(server_address, handler_type)

    def handle_error(self, _request: object, _client_address: object) -> None:
        return


class RetryHTTPHandler(BaseRequestHandler):
    def handle(self) -> None:
        connection = cast("socket", self.request)
        connection.settimeout(SOCKET_TIMEOUT)
        server = cast("RetryTCPServer", self.server)
        connection_id = server.state.register_connection()
        pending = b""

        while True:
            try:
                request_head, pending = _read_parsed_request_head(connection, pending)
            except (OSError, ValueError):
                break
            if request_head is None:
                break

            path = urlsplit(request_head.target).path
            if _handle_early_request(connection, server.state, request_head, connection_id, path):
                return

            try:
                body, pending = _read_request_body(connection, pending, request_head.headers)
            except (OSError, ValueError):
                return
            parsed = ParsedRequest(
                method=request_head.method,
                target=request_head.target,
                headers=request_head.headers,
                body=body,
            )
            attempt = server.state.record_request(
                RetryRequest(
                    path=path,
                    method=parsed.method,
                    body=parsed.body,
                    connection_id=connection_id,
                    authorization=parsed.headers.get("authorization"),
                    accept_encoding=parsed.headers.get("accept-encoding"),
                ),
            )
            if path == INCOMPLETE_RETRYABLE_RESPONSE_PATH:
                response = _raw_response(
                    SERVICE_UNAVAILABLE,
                    "Service Unavailable",
                    INCOMPLETE_RESPONSE_BODY,
                    close=True,
                    content_length=INCOMPLETE_RESPONSE_CONTENT_LENGTH,
                )
                connection.sendall(response)
                return
            if path == ALWAYS_CLOSE_PATH or (path == CLOSE_THEN_OK_PATH and attempt == 1):
                return

            if path == ALWAYS_STATUS_PATH or (path == STATUS_THEN_OK_PATH and attempt == 1):
                response = _raw_response(SERVICE_UNAVAILABLE, "Service Unavailable", b"retryable")
            else:
                response = _raw_response(OK, "OK", parsed.body or b"ok")
            connection.sendall(response)

            if _request_closes_connection(parsed.headers):
                return


class RetryServerState:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._next_connection_id = 0
        self._requests: list[RetryRequest] = []
        self._upload_gates: dict[str, threading.Event] = {}
        self._early_upload_gate_passed: bool | None = None
        self._early_upload_gate_error: str | None = None
        self._early_upload_events: list[tuple[str, int]] = []
        self.first_upload_gate_waiting = threading.Event()

    def coordinate_upload(self, path: str, first_waiting: threading.Event) -> None:
        with self._lock:
            self._upload_gates[path] = first_waiting

    def wait_for_upload(self, path: str) -> bool:
        self.record_upload_event("headers_received")
        with self._lock:
            first_waiting = self._upload_gates.get(path)
        if first_waiting is None:
            return True
        self.record_upload_event("gate_wait_entered")
        self.first_upload_gate_waiting.set()
        passed = first_waiting.wait(SOCKET_TIMEOUT)
        with self._lock:
            self._early_upload_gate_passed = passed
            if not passed:
                self._early_upload_gate_error = EARLY_UPLOAD_GATE_TIMEOUT
        return passed

    def record_upload_event(self, name: str) -> None:
        with self._lock:
            self._early_upload_events.append((name, time.monotonic_ns()))

    def register_connection(self) -> int:
        with self._lock:
            self._next_connection_id += 1
            return self._next_connection_id

    def record_request(self, request: RetryRequest) -> int:
        with self._lock:
            self._requests.append(request)
            return sum(item.path == request.path for item in self._requests)

    def record_first_request(self, request: RetryRequest) -> bool:
        with self._lock:
            if any(item.path == request.path for item in self._requests):
                return False
            self._requests.append(request)
            return True

    def snapshot(self) -> RetryServerSnapshot:
        with self._lock:
            return RetryServerSnapshot(
                requests=tuple(self._requests),
                early_upload_gate_passed=self._early_upload_gate_passed,
                early_upload_gate_error=self._early_upload_gate_error,
                early_upload_events=tuple(self._early_upload_events),
            )


@dataclass(frozen=True, slots=True)
class ParsedRequest:
    method: str
    target: str
    headers: dict[str, str]
    body: bytes


@dataclass(frozen=True, slots=True)
class ParsedRequestHead:
    method: str
    target: str
    headers: dict[str, str]


def _handle_early_request(
    connection: socket,
    state: RetryServerState,
    request_head: ParsedRequestHead,
    connection_id: int,
    path: str,
) -> bool:
    if path not in {EARLY_STATUS_THEN_OK_PATH, EARLY_CLOSE_THEN_OK_PATH}:
        return False
    if not state.record_first_request(
        RetryRequest(
            path=path,
            method=request_head.method,
            body=b"",
            connection_id=connection_id,
            authorization=request_head.headers.get("authorization"),
            accept_encoding=request_head.headers.get("accept-encoding"),
        ),
    ):
        return False
    if not state.wait_for_upload(path):
        connection.sendall(
            _raw_response(
                INTERNAL_SERVER_ERROR,
                "Internal Server Error",
                EARLY_UPLOAD_GATE_TIMEOUT.encode(),
                close=True,
            ),
        )
    elif path == EARLY_CLOSE_THEN_OK_PATH:
        state.record_upload_event("early_close")
    else:
        response = _raw_response(
            SERVICE_UNAVAILABLE,
            "Service Unavailable",
            b"retryable",
            close=True,
        )
        state.record_upload_event("early_status")
        connection.sendall(response)
        _drain_early_upload(connection)
    return True


def _drain_early_upload(connection: socket) -> None:
    # Closing with upload bytes in flight can reset the connection before the client reads the 503.
    with suppress(OSError):
        connection.shutdown(SHUT_WR)
        deadline = time.monotonic() + SOCKET_TIMEOUT
        remaining = MAX_REQUEST_BODY_SIZE
        while remaining:
            timeout = deadline - time.monotonic()
            if timeout <= 0:
                return
            connection.settimeout(timeout)
            chunk = connection.recv(min(SOCKET_READ_SIZE, remaining))
            if not chunk:
                return
            remaining -= len(chunk)


def _read_parsed_request_head(
    connection: socket,
    pending: bytes,
) -> tuple[ParsedRequestHead | None, bytes]:
    request_head, pending = _read_request_head(connection, pending)
    if request_head is None:
        return None, pending

    lines = request_head.decode("iso-8859-1").split("\r\n")
    try:
        method, target, _version = lines[0].split(maxsplit=2)
    except ValueError as error:
        raise ValueError(INVALID_REQUEST_LINE) from error
    headers = _parse_headers(lines[1:])
    return ParsedRequestHead(method=method, target=target, headers=headers), pending


def _read_request_head(connection: socket, pending: bytes) -> tuple[bytes | None, bytes]:
    while HTTP_HEAD_END not in pending:
        chunk = connection.recv(SOCKET_READ_SIZE)
        if not chunk:
            return None, pending
        pending += chunk
        if len(pending) > MAX_REQUEST_HEAD_SIZE:
            raise ValueError(REQUEST_HEAD_LIMIT_EXCEEDED)
    head, _separator, pending = pending.partition(HTTP_HEAD_END)
    return head, pending


def _parse_headers(lines: list[str]) -> dict[str, str]:
    headers: dict[str, str] = {}
    for line in lines:
        name, separator, value = line.partition(":")
        if separator:
            headers[name.strip().casefold()] = value.strip()
    return headers


def _read_request_body(
    connection: socket,
    pending: bytes,
    headers: dict[str, str],
) -> tuple[bytes, bytes]:
    transfer_encodings = {
        token.strip().casefold() for token in headers.get("transfer-encoding", "").split(",") if token.strip()
    }
    if "chunked" in transfer_encodings:
        return _read_chunked_body(connection, pending)

    raw_content_length = headers.get("content-length", "0")
    try:
        content_length = int(raw_content_length)
    except ValueError as error:
        raise ValueError(INVALID_CONTENT_LENGTH) from error
    if not 0 <= content_length <= MAX_REQUEST_BODY_SIZE:
        raise ValueError(REQUEST_BODY_LIMIT_EXCEEDED)
    return _read_exact(connection, pending, content_length)


def _read_chunked_body(connection: socket, pending: bytes) -> tuple[bytes, bytes]:
    body = bytearray()
    while True:
        size_line, pending = _read_line(connection, pending)
        try:
            size = int(size_line.split(b";", maxsplit=1)[0], 16)
        except ValueError as error:
            raise ValueError(INVALID_CHUNK_SIZE) from error
        if size == 0:
            return bytes(body), _consume_trailers(connection, pending)
        if len(body) + size > MAX_REQUEST_BODY_SIZE:
            raise ValueError(REQUEST_BODY_LIMIT_EXCEEDED)
        chunk, pending = _read_exact(connection, pending, size)
        line_end, pending = _read_exact(connection, pending, len(HTTP_LINE_END))
        if line_end != HTTP_LINE_END:
            raise ValueError(INVALID_CHUNK_DELIMITER)
        body.extend(chunk)


def _consume_trailers(connection: socket, pending: bytes) -> bytes:
    while True:
        line, pending = _read_line(connection, pending)
        if not line:
            return pending


def _read_line(connection: socket, pending: bytes) -> tuple[bytes, bytes]:
    while HTTP_LINE_END not in pending:
        chunk = connection.recv(SOCKET_READ_SIZE)
        if not chunk:
            raise ValueError(UNEXPECTED_END_OF_REQUEST)
        pending += chunk
    line, _separator, pending = pending.partition(HTTP_LINE_END)
    return line, pending


def _read_exact(connection: socket, pending: bytes, size: int) -> tuple[bytes, bytes]:
    while len(pending) < size:
        chunk = connection.recv(min(SOCKET_READ_SIZE, size - len(pending)))
        if not chunk:
            raise ValueError(UNEXPECTED_END_OF_REQUEST)
        pending += chunk
    return pending[:size], pending[size:]


def _request_closes_connection(headers: dict[str, str]) -> bool:
    tokens = {token.strip().casefold() for token in headers.get("connection", "").split(",")}
    return "close" in tokens


def _raw_response(
    status_code: int,
    reason: str,
    content: bytes,
    *,
    close: bool = False,
    content_length: int | None = None,
) -> bytes:
    connection = "close" if close else "keep-alive"
    declared_content_length = len(content) if content_length is None else content_length
    return (
        f"HTTP/1.1 {status_code} {reason}\r\n"
        f"content-length: {declared_content_length}\r\n"
        "content-type: application/octet-stream\r\n"
        f"connection: {connection}\r\n"
        "\r\n"
    ).encode() + content
