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
