# Response Streaming

Use `Client.stream()` or `AsyncClient.stream()` to consume a response without
holding the whole body in memory. Enter the context to send the request and
read the body inside it.

**Async**

```python
import foghttp

async with foghttp.AsyncClient() as client:
    async with client.stream("GET", "https://api.example.com/export") as response:
        response.raise_for_status()
        size = 0
        async for chunk in response.aiter_bytes():
            size += len(chunk)
```

**Sync**

```python
import foghttp

with foghttp.Client() as client:
    with client.stream("GET", "https://api.example.com/export") as response:
        response.raise_for_status()
        size = sum(len(chunk) for chunk in response.iter_bytes())
```

## Contract

Status, headers, URL, request, HTTP version, elapsed time and redirect history
are available when the context opens. Choose one body iterator. Attempting to
consume a stream again raises `LifecycleError`.

| To read | Sync | Async |
| --- | --- | --- |
| Bytes | `iter_bytes()` | `aiter_bytes()` |
| Text chunks | `iter_text()` | `aiter_text()` |
| Lines without line endings | `iter_lines()` | `aiter_lines()` |

Text decoding is incremental across chunk boundaries. The default encoding
comes from the response charset, falling back to UTF-8 for missing, malformed,
unknown or non-text encodings. Streaming does not inspect a BOM. Use
`iter_text(encoding="utf-8", errors="replace")` to override it. Explicit
invalid encodings raise `LookupError` on first iteration and close the response.

Line readers handle LF, CRLF, empty lines and an unterminated final line.
`max_line_chars` defaults to 1,048,576 characters. Override it for a known
format or pass `None` to allow unbounded lines from a trusted stream.

Reaching EOF completes the body. Leaving the context early, cancelling a read
or encountering a body error aborts it and releases the slot. Explicit
`response.close()` and asynchronous `await response.aclose()` are idempotent.
A text/line failure closes the underlying response. A secondary telemetry
cleanup error cannot mask it. At byte EOF, completion telemetry runs before
the text decoder finalizes an incomplete final character.

## Redirects

The final response body is streamed. Intermediate redirect responses in
`response.history` and retry responses are buffered. Stream decoding applies
only to the final response. See [Redirects](./redirects.md).

## Content Decoding

Streams return content-encoded bytes by default. Use
`client.stream("GET", url, decode_content=True)` to decompress before byte,
text or line iteration. To also advertise supported codings, set
`auto_accept_encoding=True` on the client constructor or the individual
`stream()` call, or supply the header explicitly. Buffered responses
decode supported content automatically. [Negotiation precedence](./request-builder.md#accept-encoding-negotiation)

- `gzip` (including `x-gzip`) validates every concatenated member and its
  checksum/length. Trailing junk or padding is rejected.
- `deflate` requires a zlib wrapper. Raw DEFLATE, preset dictionaries,
  concatenated streams, and trailing bytes are rejected.
- `br` accepts standard Brotli windows only, with no concatenated streams,
  trailing bytes, or external dictionaries. Brotli has no general integrity
  checksum, so a modification can still produce a valid bitstream.
- At most four non-identity coding layers are accepted, in reverse header
  order. Coding tokens are case-insensitive. Empty list elements and `identity`
  do not add a layer.

Malformed/unknown coding, too many layers, or a compressed `206` response raises
`ResponseDecodingError` on context entry, before exposing a response. HEAD and
no-body statuses bypass decoding and keep their headers. Identity-only bodies
also retain headers but still use decoded-mode limits. Actual decompression
removes `Content-Encoding` and `Content-Length`. The decoded response exposes
only the resulting headers.

Corrupt or truncated content raises `ResponseDecodingError` during iteration.
Zero encoded bytes with a body-bearing compressed response are truncation, not
an empty decoded body. Earlier delivered bytes cannot be revoked: exhaust the
iterator to establish success. This API does not provide authenticated delivery.

Decoder memory is bounded independently of total output. See
[streaming limits](./timeouts.md#streaming-decoder-limits). Output is delivered
with backpressure, without buffering the whole response. Connection reuse follows
clean HTTP EOF, while the request slot, decoder reservation and client ownership
remain live until decoded content finishes or is closed. A late decoding failure
can therefore coexist with a reuse-eligible transport, without closing a socket
that another request has already borrowed.

## Timeouts

`pool`, `write` and `total` apply while obtaining the response, including
the upload, redirects and response headers. During iteration, `read` bounds
the wait for each transport frame. A stalled read aborts the body and raises
`ReadTimeout` with phase `response_body`. The timer excludes decoder CPU
work and time the caller spends processing a chunk.

For an async deadline covering the entire download, wrap both context entry
and iteration in `asyncio.timeout()`. Decoding yields between bounded codec
calls. See [Total timeout](./timeouts.md#total-timeout) for an example.

## Current Boundaries

Select the raw or decoded representation before entering the stream. It has
one owner and cannot be replayed to recover the other representation. For
streaming request bodies, see [Upload types](./upload-types.md).
