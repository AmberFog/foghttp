# Public Typing Contracts

Use a protocol from `foghttp.types` when a function accepts more than one
kind of response. For a function that reads only request metadata and status,
`ResponseProtocol` works with buffered and streaming responses alike.

```python
from foghttp.types import ResponseProtocol


def response_summary(response: ResponseProtocol) -> str:
    return f"{response.request.method} {response.status_code}"
```

## Request And Response Protocols

| Protocol | Stable surface |
|---|---|
| `RequestProtocol` | Method, URL, headers, and immutable request extensions shared by prepared requests and completed request metadata. |
| `ResponseProtocol` | Metadata, status flags, redirect history, retry trace, encoding, and `raise_for_status()` shared by buffered and streaming responses. |
| `BufferedResponseProtocol` | `ResponseProtocol` plus buffered `content`, `text`, and `json()`. |
| `StreamResponseProtocol` | `ResponseProtocol` plus synchronous bytes, text, and line iterators and `close()`. |
| `AsyncStreamResponseProtocol` | `ResponseProtocol` plus asynchronous bytes, text, and line iterators, `close()`, and `aclose()`. |

`Request` and `RequestInfo` both satisfy `RequestProtocol`. For body inputs,
use the [upload provider and factory types](./upload-types.md). For client
wrappers, `HttpVersion` and `HttpVersions` describe the `http_versions=`
option. The only supported version is `"HTTP/1.1"`.

The streaming protocols describe an already-entered response. The context
manager returned by `Client.stream()` or `AsyncClient.stream()` remains the
owner of response-body cleanup. See [Response streaming](./streaming.md).

## JSONCodec

`foghttp.JSONCodec` is a structural protocol. Both clients accept an instance
or module with synchronous `encode(value: object, /) -> bytes` and
`decode(data: bytes, /) -> Any` methods. Inheritance is optional. Explicit
subclasses must implement both abstract methods before instantiation.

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

The codec controls validation and number handling. `SortedJSON.encode()`
rejects `float("nan")`. The default encoder writes `null` for this value.
`SortedJSON.decode()` uses Python's default parsing rules and accepts `b"NaN"`.
The default decoder rejects `b"NaN"`.
Refer to [JSON codecs](./request-builder.md#json-codecs) for migration notes.

If your application installs `msgspec`, you can pass its JSON module directly.

```python
import foghttp
import msgspec

with foghttp.Client(json_codec=msgspec.json) as client:
    response = client.post("https://api.example.com/items", json={"id": 42})

item = response.json()
```

FogHTTP checks for both methods when constructing the client and rejects
non-byte encoded bodies before sending. If `decode()` returns an awaitable or
an asynchronous generator, `response.json()` raises `TypeError`.

Do not return a coroutine from `encode()` or `decode()`. FogHTTP raises
`TypeError` and does not call `coroutine.close()`. Your codec must do the
cleanup. Python can give a `RuntimeWarning` for an unawaited coroutine.

Both methods run in the calling thread. With `AsyncClient`, expensive
conversions can block the event loop.
Choose a codec that supports the client's concurrency model.

## Hook And Policy Contracts

FogHTTP's stable callback surfaces are available at the package root:

| Contract | Meaning |
|---|---|
| `AuthHook` and `AuthRequest` | Synchronous request-aware authentication. |
| `TelemetryEventSink` and `TelemetryEvent` | Structural event-sink protocol and immutable telemetry event. |
| `TransportPolicyRequestHook` | Synchronous request policy callback. |
| `TransportPolicyResponseHook` | Synchronous response-head policy callback. |
| `TransportPolicyHooks` | Configuration that assigns the policy callbacks to lifecycle stages. |

Request, response, auth, and policy contracts may expose full URLs or headers.
They are trusted application inputs, not telemetry-safe payloads. Do not copy
them directly into logs, metrics, or traces. Use `TelemetryEvent` when an
integration needs redacted observability data.

## Stability Boundary

These protocols are for static checking. They cannot be used with
`isinstance()` or `issubclass()`. Keep concrete annotations for code that
needs a specific FogHTTP class. Raw transports, sockets and cancellation
handles are private. To check the package and its typing examples, run:

```bash
uv run --locked --extra dev mypy --no-incremental
```
