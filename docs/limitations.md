<a id="limitations"></a>

# Limits

FogHTTP is an HTTP/1.1 client for Python services. Examine these limits
before you select a transport or accept URLs from users.

## Compatibility Policy

Before 0.5.0, public interfaces can change between releases. The 0.4.3 wheel
matrix includes CPython 3.11 thru 3.15 with the GIL. The Linux wheel target is
glibc 2.17. The release workflow builds and audits the Linux aarch64 wheel. It
does not install this wheel in the test matrix. Free-threaded CPython must use a
different wheel. [Platforms and wheels](./packaging.md)

<a id="supported-today"></a>

## Client functions

With `Client` and `AsyncClient`, you can use buffered requests, multipart and
streaming uploads and streaming responses. Use the same client to share
connections. Use an async client on one event loop only.
[Installation and examples](./quickstart.md) ·
[HTTPX migration](./httpx-migration.md) · [Client lifecycle](./lifecycle.md)

<a id="practical-guidance"></a>

<a id="current-gaps-and-constraints"></a>

## Configuration and limits

| Function | Conditions and limits |
| --- | --- |
| HTTP version | HTTP/1.1 only. Do not set `http_versions`, or use `["HTTP/1.1"]`. Connection limits include idle keep-alive sockets that the transport monitors. [Limits and timeouts](./timeouts.md) |
| TLS and proxies | Targets can use HTTP or HTTPS. Use `http://` for the proxy. HTTPS targets use CONNECT. FogHTTP has no SOCKS, PAC, OS proxy discovery or TLS to the proxy. FogHTTP always validates certificates. Use the WebPKI roots from FogHTTP or set CA files. [Proxies](./proxies.md) · [TLS](./tls.md) |
| Untrusted URLs | Enable `SSRFPolicy` for direct requests, redirects and DNS checks. This policy rejects proxy routes. [SSRF controls](./ssrf.md) |
| Redirects and retries | The default for redirects and retries is off. FogHTTP cannot send a direct upload stream again. For replay, use a zero-argument factory that returns a new stream. Cross-origin redirects have more restrictions on credentials, bodies and proxies. [Redirects](./redirects.md) · [Retries](./retries.md) |
| Request bodies | Select `json=`, `data=`, `content=` or `files=`. Multipart `files=` also accepts form fields in `data=`. Names, filenames and part content types must use printable ASCII. The transport sets headers that control the destination and framing (for example, `Host`, `Content-Length` and `Transfer-Encoding`). [Request builder](./request-builder.md) |
| Cookies and auth | Each client can keep a cookie jar in memory. The jar has no public-suffix list or browser rules for SameSite and third-party cookies. You can use Basic authentication and synchronous credential callbacks. Applications manage OAuth flows and asynchronous token acquisition. [Cookies](./cookies.md) · [Authentication](./auth.md) |
| Timeouts | Set `connect` on the client. Per-request settings can change `pool`, `read`, `write` and `total`. [Timeouts](./timeouts.md) |
| Streaming downloads | The default is raw bytes. For gzip, zlib-wrapped deflate or Brotli, set `decode_content=True`. For a response with a body, a decoded stream accepts a maximum of four layers and rejects compressed `206` responses. For HEAD, FogHTTP does not decode content. To control negotiation independently, set `auto_accept_encoding` on the client or request. [Response streaming](./streaming.md#content-decoding) |
| Hooks and diagnostics | Policy callbacks are synchronous and can run on transport threads. The body hook gets a snapshot without body bytes after FogHTTP reads an intermediate redirect body. Use `stats()` for monitoring and `dump_*` snapshots for diagnosis. [Policy hooks](./policy-hooks.md) · [Telemetry](./telemetry.md) |

## Streaming Upload Memory

Default limits for native upload buffers are 512 KiB for each logical upload and
16 MiB for each client. The upload limit for a retry includes bytes in memory from
a previous attempt. Caller input, mutable Python snapshots and transport buffers
can use more memory. [Upload byte limits](./timeouts.md#upload-byte-limits)

## Upload Cleanup Capacity

The default cleanup limits for all clients in a process are 4,096 reservation
units and eight callbacks at the same time. A source and a different iterator can
each use a unit. A request can cause `LifecycleError` before FogHTTP takes
ownership of a source or calls its factory. A cleanup timeout can occur while the
callback holds its reservation.
[Cleanup ownership and recovery](./upload-types.md#cleanup-admission-and-execution)

## Buffered Content Decoding

FogHTTP decodes gzip, deflate and Brotli for buffered responses. This includes
`x-gzip`, concatenated gzip members and compressed `206` responses. When FogHTTP
completes decoding, FogHTTP removes the applicable `Content-Encoding` and
`Content-Length`. If FogHTTP does not know a coding, the buffered response keeps
its initial bytes and headers.

Buffered deflate accepts raw streams without a correct zlib header. If the zlib
header is correct, the decoder uses only zlib. A truncated stream, incorrect
checksum or unsupported dictionary causes `RequestError`. This error can occur
after the decoder processes some bytes.

The initial request deadline includes decoder waits and processing for all coding
layers. Active buffered decoders share a runtime limit equal to the worker count.
FogHTTP uses the body limits for the output of each coding layer. Codec workspace
uses more memory. After the transport gets a full HTTP body, it can use a good
connection again. A subsequent decoding error does not prevent reuse.
[Response limits and deadlines](./timeouts.md)

<a id="error-surface"></a>

## Errors

| Failure | Exception or handling |
| --- | --- |
| Incorrect Python options | Usually `TypeError` or `ValueError` at configuration time. A transport setup error at initial use (for example, an unreadable CA file) causes `ConfigurationError`. It also inherits from `ValueError`. |
| Transport failure before headers | `NetworkError` is a `RequestError`. A user upload factory can propagate its own exception. FogHTTP retries only the transport failures in the retry policy. |
| Pool saturation or timeout | `PoolTimeout` for a full pending queue or expired pool wait. Body progress timeouts cause `ReadTimeout` or `WriteTimeout`. If the total deadline expires, FogHTTP raises `foghttp.TimeoutError`. Use the phase diagnostics. FogHTTP reserves `ConnectTimeout` for connection timeouts. |
| Rejected destination | `SSRFError` has a typed `SSRFViolationReason`. |
| Incorrect compressed data | Buffered decoding causes `RequestError`. With stream decoding on, FogHTTP raises `ResponseDecodingError`. This error can occur after you get some chunks. |
| Body or decoder budget exhausted | `ResponseBodyTooLargeError` identifies a per-response size limit. `ResponseBodyBudgetExceededError` identifies exhausted aggregate buffering or streaming decoder memory. |
