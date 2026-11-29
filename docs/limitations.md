# Limitations

FogHTTP is an HTTP/1.1 client for Python services. Check the constraints below
when choosing a transport, accepting user-supplied URLs or migrating an
existing client.

## Compatibility Policy

Before 0.5.0, public interfaces can change between releases. The 0.4.2
wheel matrix covers GIL-enabled CPython 3.11 through 3.15. Linux aarch64
is cross-built and ABI-audited. The Linux binary dependency floor is glibc
2.17 on CPython 3.11–3.14 and 2.39 on 3.15. Free-threaded CPython needs a
different wheel. [Platforms and wheels](./packaging.md)

## Supported Today

`Client` and `AsyncClient` support buffered requests, multipart and streaming
uploads, and streamed responses. Reuse a client to share connections. An
async client belongs to one event loop. [Quickstart](./quickstart.md) ·
[HTTPX migration](./httpx-migration.md) · [Client lifecycle](./lifecycle.md)

<a id="practical-guidance"></a>

## Current Gaps And Constraints

| Area | What to plan for |
| --- | --- |
| HTTP version | HTTP/1.1 only. Omit `http_versions` or pass `["HTTP/1.1"]`. Connection caps include tracked idle keep-alive sockets. [Limits and timeouts](./timeouts.md) |
| TLS and proxies | Targets may use HTTP or HTTPS. A proxy endpoint must use `http://`; HTTPS targets use CONNECT. SOCKS, PAC, OS proxy discovery and TLS to the proxy are unsupported. Certificate verification is mandatory. Use bundled WebPKI roots or configure CA files. [Proxies](./proxies.md) · [TLS](./tls.md) |
| Untrusted URLs | Opt in to `SSRFPolicy` for direct requests, redirects and DNS checks. Proxy routes fail closed with this policy. [SSRF controls](./ssrf.md) |
| Redirects and retries | Both are opt-in. A direct upload stream cannot be replayed. Use a zero-argument factory that returns a fresh stream when replay is required. Cross-origin redirects have additional credential, body and proxy restrictions. [Redirects](./redirects.md) · [Retries](./retries.md) |
| Request bodies | Choose `json=`, `data=`, `content=` or `files=`. Multipart `files=` also accepts form fields in `data=`. Names, filenames and part content types must use printable ASCII. The transport owns framing headers such as `Host`, `Content-Length` and `Transfer-Encoding`. [Request builder](./request-builder.md) |
| Cookies and auth | The opt-in jar is in-memory and client-owned. It omits public-suffix and browser SameSite/third-party policy. Basic auth and synchronous credential callbacks are available. Applications own OAuth flows and asynchronous token acquisition. [Cookies](./cookies.md) · [Authentication](./auth.md) |
| Timeouts | Set `connect` on the client. Per-request settings can change `pool`, `read`, `write` and `total`. [Timeouts](./timeouts.md) |
| Streaming downloads | Bytes are raw by default. Opt in with `decode_content=True` for gzip, zlib-wrapped deflate or Brotli. Decoding supports up to four layers and rejects compressed 206 responses. Set `auto_accept_encoding` on the client or request to control negotiation separately. [Response streaming](./streaming.md#content-decoding) |
| Hooks and diagnostics | Policy callbacks run synchronously and may run on transport threads. The body hook observes internally consumed redirect bodies. Use `stats()` for monitoring and `dump_*` snapshots for diagnosis. [Policy hooks](./policy-hooks.md) · [Telemetry](./telemetry.md) |

## Streaming Upload Memory

By default, native upload buffers can hold 512 KiB per logical upload and
16 MiB per client. A retry shares the same per-upload budget while bytes from
an earlier attempt are still held. Caller-owned input, mutable Python
snapshots and transport buffers can use additional memory. [Upload byte limits](./timeouts.md#upload-byte-limits)

## Upload Cleanup Capacity

Across all clients in a process, cleanup defaults to 4,096 reservation units
and eight concurrently executing callbacks. A source and its distinct iterator
can require separate units. A request can raise `LifecycleError` before taking
ownership of a source or invoking its factory. A request's cleanup wait can
expire while the callback still holds its reservation. [Cleanup ownership and recovery](./upload-types.md#cleanup-admission-and-execution)

## Buffered Content Decoding

Buffered responses transparently decode gzip (including multiple members),
deflate and Brotli. Successful decoding removes the consumed `Content-Encoding`
and `Content-Length`. If a coding is unsupported, the buffered response keeps
its original bytes and headers. Buffered deflate accepts raw streams when
there is no valid zlib header. A valid header commits the decoder to zlib.
A truncated stream, bad checksum or unsupported dictionary raises
`RequestError` even if some bytes were decoded.

The original request deadline includes waiting for a decoder and processing
all coding layers. Live buffered decoders share a runtime-wide limit equal
to the worker count. Body limits apply to intermediate output. Codec workspace
uses additional memory. The transport can reuse a healthy connection after
receiving a complete HTTP body even if decoding later fails.
[Response limits and deadlines](./timeouts.md)

## Error Surface

| Failure | Exception or handling |
| --- | --- |
| Invalid Python options | Usually `TypeError` or `ValueError` at configuration time. A lazy transport setup failure, such as an unreadable CA file, raises `ConfigurationError` on first use. It also inherits from `ValueError`. |
| Transport failure before headers | `NetworkError` is a `RequestError`. A user upload factory can propagate its own exception. Only eligible transport failures enter the retry policy. |
| Pool saturation or timeout | `PoolTimeout` for a full pending queue or expired pool wait. Body progress timeouts raise `ReadTimeout` or `WriteTimeout`. A total deadline raises `foghttp.TimeoutError`; use its phase diagnostics. A separate `ConnectTimeout` mapping is reserved. |
| Rejected destination | `SSRFError` carries a typed `SSRFViolationReason`. |
| Invalid compressed data | Buffered decoding raises `RequestError`. Opt-in streaming decoding raises `ResponseDecodingError` and can fail after delivering earlier chunks. |
| Body or decoder budget exhausted | `ResponseBodyTooLargeError` identifies a per-response size limit. `ResponseBodyBudgetExceededError` identifies exhausted aggregate buffering or streaming decoder memory. |
