# Timeouts and byte limits

Use `Timeouts(total=...)` to set the total time limit for a request. For shorter
limits on operations, use `pool`, `read` and `write`. Timeout values are in
seconds. Zero is a zero-duration timeout.

<a id="current-semantics"></a>

## Timeout types

| Setting | Default | Operation | Exception |
| --- | ---: | --- | --- |
| `connect` | 2 s | TCP connection attempt. For HTTPS through an HTTP proxy, this includes the CONNECT exchange. | Connector timeouts can cause `NetworkError`. If the total deadline expires first, FogHTTP raises `TimeoutError`. |
| `pool` | 1 s | A wait for a request slot or physical connection capacity | `PoolTimeout` |
| `total` | 30 s | Shared deadline for redirects, retries and the buffered response body. For streams, it stops when FogHTTP returns the headers. | `TimeoutError` |
| `read` | 10 s | A wait for the next frame of the response body | `ReadTimeout` |
| `write` | 10 s | Wait for progress on a non-empty upload or for the next chunk from the provider | `WriteTimeout` |

`PoolTimeout`, `ReadTimeout` and `WriteTimeout` inherit from
`foghttp.TimeoutError`. If the procedure is different for each cause, catch the
applicable timeout first. If available, `exc.diagnostic` contains the phase,
elapsed time and timeout in seconds, normalized origin and zero-based redirect
hop. It does not include paths, credentials, headers or body data.

## Client Defaults And Request Overrides

`Client(timeouts=...)` and `AsyncClient(timeouts=...)` set client defaults. If you
use `timeout=Timeouts(...)` on a request, you replace the pool, read, write and
total settings. For fields that you do not set, FogHTTP uses the `Timeouts`
defaults. To change one field, use `dataclasses.replace`.

```python
from dataclasses import replace

import foghttp

defaults = foghttp.Timeouts(pool=0.2, read=2.0, total=10.0)
with foghttp.Client(timeouts=defaults) as client:
    response = client.get("https://httpbin.org/get", timeout=replace(defaults, total=3.0))
    response.raise_for_status()
    print(response.status_code)  # 200
```

## Pool Timeout

`Limits.max_active_requests` and `max_active_requests_per_origin` set the maximum
number of active request slots. While a request waits for a slot, it uses one
position in the FIFO queue (`max_pending_requests`). If the first request in the
queue must wait for its origin, requests for other origins can also wait. If the
queue is full, FogHTTP immediately raises `PoolTimeout`.

After admission, a request can wait for physical connection capacity
(`max_connections` or `max_connections_per_host`). Each acquisition has a
different `pool` timer. The two operations use the same `total` deadline.
`PoolTimeout.phase` identifies `pool_acquire` or `connection_acquire`.
`client.dump_pool_diagnostics()` gives the cause of the queue wait. Refer to
[Operational state](./lifecycle.md#operational-state).

## Total Timeout

A buffered request uses one deadline for admission, upload, response headers, body
reads and decompression. Redirects, intermediate body reads, retry backoff and
decoder waits use this time. If the total deadline expires first, FogHTTP raises
the base `foghttp.TimeoutError`.

The phase identifies the last operation (for example, `retry_backoff`). A timeout
during an upload can show `response_headers` because the transport waits for
headers. A write timeout has a `request_body` diagnostic.

Between steps, the decoder compares the time with the deadline. FogHTTP cannot
stop a codec call in progress. After HTTP EOF without a transport error, a
different request can use the connection again after a decoding error.

For streams, `total` stops when FogHTTP returns response headers. To set a
deadline for the full async download, include iteration in the application
timeout.

```python
import asyncio

import foghttp


async def main() -> None:
    async with foghttp.AsyncClient() as client:
        async with asyncio.timeout(5.0):
            async with client.stream("GET", "https://httpbin.org/stream-bytes/65536") as response:
                response.raise_for_status()
                size = 0
                async for chunk in response.aiter_bytes():
                    size += len(chunk)
            print(size)  # 65536


asyncio.run(main())
```

## Read Timeout

`read` starts again for each wait for a transport body frame. If the timer
expires, FogHTTP raises `ReadTimeout` with phase `response_body` and aborts an
open stream. A transfer can continue for more than `read` if FogHTTP gets each
frame before its timeout. This timer does not include decoder CPU time or
application processing between reads.

## Connect Timeout

Set `connect` in the client configuration before you use the client. A change to a
per-request `Timeouts` object does not change the connector configuration. For
different connection timeouts, use different clients.

FogHTTP exports `ConnectTimeout`, but the connector does not guarantee this
exception type for TCP connection timeouts. For an HTTPS target through an HTTP
proxy, one `connect` timer includes the proxy connection and CONNECT. If `total`
expires first, FogHTTP raises `foghttp.TimeoutError`.

## Write Timeout

FogHTTP uses `write` for socket writes and the wait for the next upload chunk. An
upload timeout causes `WriteTimeout` with phase `request_body`. If FogHTTP does
not send the full request body, it cannot use the connection again. Cancellation
and source failures also prevent reuse. When FogHTTP completes the upload, the
connection can go back to the keep-alive pool.

At timeout, FogHTTP stops the wait for a blocked Python provider. The provider can
run until it yields or returns.

## Upload Byte Limits

FogHTTP uses these limits for native buffers for streaming uploads. FogHTTP
buffers a multipart body if all file parts contain bytes. For a stream, FogHTTP
reserves bytes before it copies each native fragment.

The default for `Limits.max_upload_buffer_bytes` is 512 KiB for each logical
upload. This includes data from a previous attempt that stays in memory. The
default for `max_total_upload_buffer_bytes` is 16 MiB for each client. The two
limits must be positive integers. The maximum fragment size is 64 KiB. FogHTTP
uses smaller limits if you set them.

If no capacity is available, upload producers wait until capacity is available or
a deadline expires. The limit includes native data until the last owner releases
it. Cancellation, close and retry wake waiters and discard queued data. The limits
do not include caller objects, mutable chunk snapshots, buffered request bodies or
transport and TLS buffers. For source ownership, refer to
[Upload types](./upload-types.md).

## Buffered Body Limit

| Limit | Default | Exception |
| --- | ---: | --- |
| `Limits.max_response_body_size` | 10 MiB for each buffered response | `ResponseBodyTooLargeError` |
| `Limits.max_buffered_response_bytes` | 100 MiB for all active bodies of one client | `ResponseBodyBudgetExceededError` |

To disable a limit, set it to `None`. The aggregate budget includes encoded and
decoded bytes in memory at the same time. When the application gets the response,
it owns the Python bytes. Decoder workspaces have a different limit.

The maximum number of active buffered decoders on a runtime is equal to the worker
count. FogHTTP uses `total` for this wait and shows `response_body` at timeout.
FogHTTP does not reserve a decoder for identity or unknown encodings.

## Streaming Decoder Limits

If you set `decode_content=True` and the stream has a body, FogHTTP uses the two
limits. This includes identity encoding.

- The default for `max_stream_decoded_bytes` is `None`. FogHTTP counts the total
  output at each coding layer. If the total is more than the limit, FogHTTP raises
  `ResponseBodyTooLargeError`. The caller does not get the bytes that are more
  than the limit.
- The default for `max_stream_decoder_memory_bytes` is 128 MiB for each client. If
  capacity is not sufficient, FogHTTP immediately raises
  `ResponseBodyBudgetExceededError` before it makes the decoder. Raw streams and
  responses without a body do not reserve memory for a decoder.

Use integers from 0 thru `2**31 - 1`. FogHTTP rejects booleans. Only the output
limit accepts `None`. A zero output limit is sufficient for an empty body. A zero
memory limit prevents admission of a decoded stream with a body.

Each gzip or deflate layer reserves 1 MiB. Each Brotli layer reserves 32 MiB. The
buffers use `(layers + 2) * 64 KiB`. For four Brotli layers, 128 MiB plus 384 KiB
is necessary. This is more than the default limit. Identity reserves 128 KiB.

Reservations include pending output after HTTP EOF until the stream closes or you
complete the body. They measure decoder capacity. Process memory can be different.
Refer to [Content decoding](./streaming.md#content-decoding).

## Practical Defaults

Set `total` for the full operation with retries. For a short wait when all slots
are active, decrease `pool`. For a shorter maximum interval between reads or
writes, decrease `read` or `write`. Stream large downloads. Keep byte limits
finite for untrusted responses.
