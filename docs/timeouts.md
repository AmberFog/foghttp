# Timeouts and byte limits

Use `Timeouts(total=...)` to set an overall request budget. Use `pool`,
`read` and `write` to detect a specific stall sooner. Timeout values are in
seconds. Zero is a zero-duration timeout.

## Current Semantics

| Setting | Default | What expires | Exception |
| --- | ---: | --- | --- |
| `connect` | 2 s | A TCP connection attempt by the client's connector | Connector timeouts can surface as `NetworkError`. If the total deadline expires first, it raises `TimeoutError`. |
| `pool` | 1 s | A wait for a request slot or physical connection capacity | `PoolTimeout` |
| `total` | 30 s | The shared deadline across redirects and retries, including the buffered response body. For streams it ends when headers are returned | `TimeoutError` |
| `read` | 10 s | A wait for the next response body frame | `ReadTimeout` |
| `write` | 10 s | A stall sending a non-empty request body or waiting for its next provider chunk | `WriteTimeout` |

`PoolTimeout`, `ReadTimeout` and `WriteTimeout` inherit from
`foghttp.TimeoutError`. Catch a specific timeout first if handling
depends on the cause. When available, `exc.diagnostic` contains the phase,
elapsed time and timeout in seconds, normalized origin and zero-based redirect
hop. It excludes paths, credentials, headers and body data.

## Client Defaults And Request Overrides

`Client(timeouts=...)` and `AsyncClient(timeouts=...)` set client defaults.
Passing `timeout=Timeouts(...)` to a request replaces its pool, read, write and
total settings. Unspecified fields in that object use the `Timeouts` defaults.
Use `dataclasses.replace` when a single field should differ.

```python
from dataclasses import replace
import foghttp

defaults = foghttp.Timeouts(pool=0.2, read=2.0, total=10.0)
with foghttp.Client(timeouts=defaults) as client:
    response = client.get("https://api.example.com/users", timeout=replace(defaults, total=3.0))
    response.raise_for_status()
```

## Pool Timeout

`Limits.max_active_requests` and `max_active_requests_per_origin` cap active
request slots. A request waiting for a slot occupies one place in the bounded
FIFO queue (`max_pending_requests`). A saturated origin at the head can delay
other origins. A full queue fails immediately.

Once admitted, a request may still wait for `max_connections` or
`max_connections_per_host`, which cap physical connections. Each acquisition
has a separate `pool` budget, both within the same `total` deadline.
`PoolTimeout.phase` distinguishes `pool_acquire` from `connection_acquire`.
`client.dump_pool_diagnostics()` reports what is blocking queued requests.
See [Operational state](./lifecycle.md#operational-state).

## Total Timeout

A buffered request uses one deadline for admission, upload, response headers,
body reads and decompression. Redirects, draining intermediate responses,
retry backoff and waiting for a decoder all consume that budget. If the total
deadline expires first, FogHTTP raises the base `foghttp.TimeoutError`. Its
phase reports where execution stopped, including `retry_backoff`. An expiry
during an upload can report `response_headers` because the transport is still
waiting for headers. A stalled write has its own `request_body` diagnostic.

Buffered decoders check the deadline between bounded steps. A running codec
call cannot be interrupted mid-call. A decoding error after clean HTTP EOF
does not undo reuse of the connection by another request.

For streams, `total` ends when FogHTTP returns response headers. To bound
the entire async download, include iteration inside the application's timeout.

```python
import asyncio
import foghttp

async with foghttp.AsyncClient() as client:
    async with asyncio.timeout(5.0):
        async with client.stream("GET", "https://api.example.com/export") as response:
            response.raise_for_status()
            size = 0
            async for chunk in response.aiter_bytes():
                size += len(chunk)
```

## Read Timeout

`read` restarts for each wait for a transport body frame. Expiry raises
`ReadTimeout` with phase `response_body` and aborts an open stream. A transfer
can last longer than `read` as long as it makes progress. This timer excludes
decoder CPU time and application processing between reads.

## Connect Timeout

Set `connect` on the client before first use. Changing it on a per-request
`Timeouts` object leaves the existing connector configuration in effect. Use
separate clients if upstreams need different connect timeouts. FogHTTP exports
`ConnectTimeout`, but the current connector does not guarantee that exception
type for TCP connect timeouts.

## Write Timeout

`write` covers socket write progress and availability of the next streaming
upload chunk. A stalled upload raises `WriteTimeout` with phase
`request_body`. An incomplete request body, cancellation or source failure
makes the assigned connection unsafe for reuse. A successful upload can return
its connection to the keep-alive pool. A timeout stops waiting for a blocked
Python provider. The provider itself can run until it yields or returns.

## Upload Byte Limits

Streaming and multipart uploads reserve bytes before copying each native
fragment. `Limits.max_upload_buffer_bytes` defaults to 512 KiB per logical
upload, including retained data from a previous attempt. The client-wide
`max_total_upload_buffer_bytes` defaults to 16 MiB. Both require positive
integers. Fragments are at most 64 KiB and respect smaller limits.

When capacity runs out, upload producers wait under the existing deadlines.
Native data stays charged until its last owner releases it. Cancellation, close
and retry wake waiters and discard queued data. These caps exclude caller
objects, mutable-chunk snapshots, buffered request bodies and transport/TLS
buffers. For source ownership see [Upload types](./upload-types.md).

## Buffered Body Limit

| Limit | Default | Result if exceeded |
| --- | ---: | --- |
| `Limits.max_response_body_size` | 10 MiB per buffered response | `ResponseBodyTooLargeError` |
| `Limits.max_buffered_response_bytes` | 100 MiB across one client's in-flight bodies | `ResponseBodyBudgetExceededError` |

Both accept `None` to disable that cap. The aggregate budget includes encoded
and decoded bytes retained together. After a response is returned, its Python
bytes belong to the application. Decoder workspaces have a separate limit.
Each runtime admits at most one active buffered decoder per worker. Waiting
for one uses `total` and reports `response_body` on expiry. Identity and
unsupported encodings bypass decoder admission.

## Streaming Decoder Limits

A body-bearing stream opened with `decode_content=True` uses both limits,
including when the server returns identity encoding.

- `max_stream_decoded_bytes` defaults to `None`. A configured limit caps
  cumulative output at each coding layer. Exceeding it raises
  `ResponseBodyTooLargeError` before delivering the excess bytes.
- `max_stream_decoder_memory_bytes` defaults to 128 MiB per client. Admission
  is immediate: insufficient capacity raises `ResponseBodyBudgetExceededError`
  before decoder creation. Raw streams and responses without a body reserve
  nothing.

The integer range is 0 through `2**31 - 1`, excluding booleans. Only the
output cap accepts `None`. Zero output allows an empty body. Zero memory
prevents admission of a body-bearing decoded stream.

Each gzip/deflate layer reserves 1 MiB, each Brotli layer 32 MiB, plus
`(layers + 2) * 64 KiB` for buffers. Identity reserves 128 KiB. Reservations
cover pending output after HTTP EOF until completion or close. They measure
decoder capacity rather than process memory. See
[Content decoding](./streaming.md#content-decoding).

## Practical Defaults

Size `total` for the complete operation, including retries. Lower `pool` for
work that should fail fast on saturation. Lower `read` or `write` when a gap
in progress matters more than overall transfer time. Stream large downloads
and keep byte limits finite for untrusted responses.
