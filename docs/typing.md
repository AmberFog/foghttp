# Public Typing Contracts

Use a protocol from `foghttp.types` when a function accepts more than one type of
response. For request metadata and status, use `ResponseProtocol` with buffered
and streaming responses.

```python
import foghttp
from foghttp.types import ResponseProtocol


def response_summary(response: ResponseProtocol) -> str:
    return f"{response.request.method} {response.status_code}"


with foghttp.Client() as client:
    print(response_summary(client.get("https://httpbin.org/get")))  # GET 200
```

## Request And Response Protocols

| Protocol | Stable interface |
|---|---|
| `RequestProtocol` | Method, URL, headers and immutable request extensions for prepared requests and completed requests. |
| `ResponseProtocol` | Metadata, status flags, redirect history, retry trace, encoding and `raise_for_status()` for buffered and streaming responses. |
| `BufferedResponseProtocol` | `ResponseProtocol` plus buffered `content`, `text`, and `json()`. |
| `StreamResponseProtocol` | `ResponseProtocol` plus synchronous bytes, text, and line iterators and `close()`. |
| `AsyncStreamResponseProtocol` | `ResponseProtocol` plus asynchronous bytes, text, and line iterators, `close()`, and `aclose()`. |

`Request` and `RequestInfo` implement `RequestProtocol`. For body inputs, use the
[upload provider and factory types](./upload-types.md). For client wrappers,
`HttpVersion` and `HttpVersions` give the types for `http_versions=`. You can use
only `"HTTP/1.1"`.

The streaming protocols are for a response in an active context. The context
manager from `Client.stream()` or `AsyncClient.stream()` controls response body
cleanup. Refer to [Response streaming](./streaming.md).

## JSONCodec

`foghttp.JSONCodec` is a structural protocol. Each client accepts an instance or
module with synchronous `encode(value: object, /) -> bytes` and
`decode(data: bytes, /) -> Any` methods. Inheritance is optional. Before you make
an instance of a subclass, implement the two abstract methods.

```python
import json

import foghttp


class SortedJSON:
    def encode(self, value: object) -> bytes:
        return json.dumps(value, sort_keys=True, allow_nan=False).encode("utf-8")

    def decode(self, data: bytes) -> object:
        return json.loads(data.decode("utf-8"))


codec: foghttp.JSONCodec = SortedJSON()
with foghttp.Client(json_codec=codec) as client:
    request = client.build_request("POST", "https://api.example.com", json={"z": 1, "a": 2})
    assert request.content == b'{"a": 2, "z": 1}'
```

The codec controls validation and number conversion. `SortedJSON.encode()` rejects
`float("nan")`. The default encoder writes `null` for this value.
`SortedJSON.decode()` uses the default JSON rules in Python and accepts `b"NaN"`.
The default decoder rejects `b"NaN"`. Refer to
[JSON codecs](./request-builder.md#json-codecs) for migration notes.

For this example, install `msgspec` with `python -m pip install msgspec`. Use the
JSON module from `msgspec` directly with the client.

```python
import foghttp
import msgspec

with foghttp.Client(json_codec=msgspec.json) as client:
    response = client.post("https://httpbin.org/post", json={"id": 42})
    response.raise_for_status()

print(response.json()["json"])  # {'id': 42}
```

The two methods must be synchronous. FogHTTP validates them at client creation.
`encode()` must return `bytes`. If `decode()` returns an awaitable or an
asynchronous generator, `response.json()` raises `TypeError`.

Do not return a coroutine from `encode()` or `decode()`. FogHTTP raises
`TypeError` and does not call `coroutine.close()`. Your codec must do the
cleanup. Python can give a `RuntimeWarning` for an unawaited coroutine.

The two methods run in the calling thread. With `AsyncClient`, long conversions
can block the event loop. Select a codec that can use the same concurrency model
as the client.

## Hook And Policy Contracts

Import these callback types from `foghttp`.

| Contract | Meaning |
|---|---|
| `AuthHook` and `AuthRequest` | Synchronous request-aware authentication. |
| `TelemetryEventSink` and `TelemetryEvent` | Structural event-sink protocol and immutable telemetry event. |
| `TransportPolicyRequestHook` | Synchronous callback for the request policy. |
| `TransportPolicyResponseHook` | Synchronous callback for the response headers. |
| `TransportPolicyHooks` | Configuration that assigns the policy callbacks to lifecycle stages. |

Request, response, authentication and policy objects can contain full URLs or
headers. Give only trusted application code access to this data. Do not copy this
data directly into logs, metrics or traces. For telemetry, use `TelemetryEvent`.
Its URL can contain paths and query values that the redaction policy does not
remove.

## Stability Boundary

These protocols are for static type checks. Do not use these protocols with
`isinstance()` or `issubclass()`. If the code must use a specified FogHTTP class,
keep its concrete type annotation. Raw transports, sockets and cancellation
handles are private. To examine the package and its typing examples, use this
command.

```bash
uv run --locked --extra dev mypy --no-incremental
```
