# Response Streaming

Use `Client.stream()` or `AsyncClient.stream()` to read a response in parts.
Enter the context to send the request. Read the body in the context.

**Async**

```python
import asyncio

import foghttp


async def main() -> None:
    async with foghttp.AsyncClient() as client:
        async with client.stream("GET", "https://httpbin.org/stream-bytes/65536") as response:
            response.raise_for_status()
            size = 0
            async for chunk in response.aiter_bytes():
                size += len(chunk)
        print(size)  # 65536


asyncio.run(main())
```

**Sync**

```python
import foghttp

with foghttp.Client() as client:
    with client.stream("GET", "https://httpbin.org/stream-bytes/65536") as response:
        response.raise_for_status()
        size = sum(len(chunk) for chunk in response.iter_bytes())
    print(size)  # 65536
```

## Contract

When the context opens, you can get the status, headers, URL, request, HTTP
version, elapsed time and redirect history. Select one body iterator. If you try
to read the stream again, FogHTTP raises `LifecycleError`.

| To read | Sync | Async |
| --- | --- | --- |
| Bytes | `iter_bytes()` | `aiter_bytes()` |
| Text chunks | `iter_text()` | `aiter_text()` |
| Lines without line endings | `iter_lines()` | `aiter_lines()` |

FogHTTP uses the response charset for incremental text decoding. A character can
have bytes in different chunks. If the charset is missing, incorrect, unknown or
not for text, FogHTTP uses UTF-8. The stream decoder does not examine a BOM.

To select an encoding, use `iter_text(encoding="utf-8")`. The default error mode
is `errors="replace"`. If you give an incorrect encoding, FogHTTP raises
`LookupError` at the initial iteration and closes the response.

The line reader uses LF, CR and CRLF as line endings. It keeps empty lines and a
last line without a terminator. The default for `max_line_chars` is 1,048,576. A
longer line causes `ResponseError`. A limit of zero or less causes `ValueError`
before iteration. Use `None` only for a trusted stream without a line limit.

At byte EOF, FogHTTP completes the body. An exit, cancellation or body
error before EOF aborts the body and releases the slot.
`response.close()` and `await response.aclose()` are idempotent.

A text or line error closes the response. A subsequent telemetry error cannot
replace the initial error. After byte EOF, a text decoding error does not change
the `success` result. Refer to
[Stream events](./telemetry.md#streaming-duration-semantics).

## Redirects

FogHTTP buffers redirect responses in `response.history`. Before a retry for an
HTTP status, FogHTTP reads and discards the response body. If a read error occurs,
FogHTTP does not retry. Only the last response uses the stream decoder. Refer to
[Redirects](./redirects.md) and [Retries](./retries.md).

## Content Decoding

With the default configuration, streams return content-encoded bytes. To
decompress data before byte, text or line iteration, use
`client.stream("GET", url, decode_content=True)`.

To tell the server which codings the client can decode, set
`auto_accept_encoding=True` in the constructor or the `stream()` call. You can
also supply the header directly. FogHTTP automatically decodes a buffered response
only if it can decode all the content codings.
[Negotiation precedence](./request-builder.md#accept-encoding-negotiation)

- For `gzip` and `x-gzip`, FogHTTP validates each concatenated member, its
  checksum and its length. FogHTTP rejects trailing data and padding.
- For `deflate`, a zlib wrapper is necessary. FogHTTP rejects raw DEFLATE, preset
  dictionaries, concatenated streams and trailing bytes.
- For `br`, FogHTTP accepts only standard Brotli windows. It rejects concatenated
  streams, trailing bytes and external dictionaries. Brotli has no general
  integrity checksum. Thus, the decoder can accept a bitstream after a change to
  the data.
- FogHTTP accepts a maximum of four layers of non-identity coding. It decodes the
  last coding in the header first and continues to the initial coding. FogHTTP
  ignores letter case in coding tokens. Empty list elements and `identity` do not
  add a layer.

For HEAD and statuses 1xx, 204, 205 and 304, FogHTTP does not decode the body and
keeps the headers. For other responses, these errors occur only if you set
`decode_content=True`. Incorrect or unknown codings, too many layers or a
compressed `206` response cause `ResponseDecodingError`. The error occurs at
context entry, before you get the response.

FogHTTP keeps the headers for identity-only bodies and uses the limits for decoded
streams. When FogHTTP decompresses the body, it removes `Content-Encoding` and
`Content-Length`. The decoded response contains only the remaining headers.

Corrupt or truncated content causes `ResponseDecodingError` during iteration. If a
compressed response must have a body, zero encoded bytes show truncation. Read to
the end of the stream to find errors in the last part. This API does not
authenticate the content.

[Decoder memory limits](./timeouts.md#streaming-decoder-limits) are different from
output limits. FogHTTP uses backpressure. At HTTP EOF, the transport can release
the connection for reuse. The stream can hold a request slot and decoder memory
until the stream closes or you complete the body. A subsequent decoder error does
not close a connection that a different request can use.

## Timeouts

FogHTTP uses `pool`, `write` and `total` for the upload, redirects and response
headers. During iteration, `read` sets the maximum time to wait for each transport
frame. A read timeout aborts the body and causes `ReadTimeout` with phase
`response_body`. The timer does not include decoder CPU time or the time the
caller uses to process a chunk.

For one async deadline for the full download, put context entry and iteration in
`asyncio.timeout()`. The decoder yields between bounded codec calls. Refer to
[Total timeout](./timeouts.md#total-timeout) for an example.

<a id="current-boundaries"></a>

## Stream ownership

Before you enter the stream, select the raw or decoded representation. The stream
has one owner. You cannot read the stream again to get the other representation.
For streaming request bodies, refer to [Upload types](./upload-types.md).
