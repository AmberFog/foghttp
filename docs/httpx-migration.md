# Migrating from HTTPX

Most buffered calls use familiar names. Check URL construction, defaults,
response handling and body ownership before switching a service. The HTTPX
examples and wire-format differences below refer to [HTTPX 0.28.1](https://github.com/encode/httpx/tree/0.28.1/httpx).
Check FogHTTP's [Python and platform support](./packaging.md) first.

## Start With An Explicit Client

Replace module-level calls such as `httpx.get(url)` with an explicitly owned
client. Create one per application or worker, reuse it across requests, and
close it at shutdown. An `AsyncClient` belongs to one event loop.
[Client lifecycle](./lifecycle.md#explicit-client-ownership)

```python
import foghttp

with foghttp.Client(base_url="https://api.example.com/v1/") as client:
    response = client.post("users", json={"name": "Ada"})
    response.raise_for_status()
    user = response.json()
```

For async calls, use `async with foghttp.AsyncClient(...)` and
`await client.post(...)`. Buffered `response.json()` stays synchronous.
Set client defaults in the constructor. Pass changing headers or parameters
per request.

## Common Request And Response Replacements

**URLs and parameters.** Given a base URL ending in `/v1/`, HTTPX puts both
`"users"` and `"/users"` below `/v1/`. In FogHTTP, a leading slash starts at
the origin root. Inspect a built request to see where each path goes.

```python
import foghttp

with foghttp.Client(base_url="https://api.example.com/v1/") as client:
    assert client.build_request("GET", "users").url == "https://api.example.com/v1/users"
    assert client.build_request("GET", "/users").url == "https://api.example.com/users"
```

HTTPX request parameters replace matching client defaults. Supplying request
`params=` (even `{}`) or nonempty client params can replace the URL's query.
FogHTTP appends URL query, client defaults and request parameters in that
order, preserving duplicates. For signed URLs or cache keys, supply the final
wire query in one place. Pass HTTPX headers or parameters with repeated names
as `old_headers.multi_items()` or `old_params.multi_items()`.

Use explicit strings when scalar spelling matters. HTTPX
encodes `True` and `None` as `true` and an empty value, while FogHTTP uses
`True` and `None`. FogHTTP accepts string request headers and a string raw
query. Decode byte input deliberately and use percent-encoded ASCII for an
exact raw query. Leave transport-managed headers, including `Host`,
`Content-Length`, `Connection` and `Proxy-Authorization`, to FogHTTP.
[Request building and header rules](./request-builder.md)

| If your HTTPX code uses | Change in FogHTTP |
| --- | --- |
| `response.raise_for_status().json()` | Call the methods separately. `raise_for_status()` returns `None` and raises only for 4xx/5xx. |
| `response.headers[name]` | Ordinary lookup returns the last value. Use `get_list(name)` for all values. Recover original response header octets with Latin-1 encoding if needed. |
| `response.url`, `response.elapsed` | URL is a string and elapsed time is a float in seconds. |
| `default_encoding=` or `response.encoding = ...` | Decode `response.content` with the required codec or pass `encoding=` to the text/line stream iterator. |
| Custom JSON decoding or serialization | Pass a [JSONCodec](./typing.md#jsoncodec) to `Client(json_codec=...)` or `AsyncClient(json_codec=...)`. For a single request, use pre-encoded `content=` with an explicit JSON content type or parse `response.content` directly. |
| Non-finite JSON floats | HTTPX rejects them in request JSON and accepts them when parsing a response. The [FogHTTP default codec](./request-builder.md#json-codecs) sends them as `null` and rejects them in incoming JSON with `json.JSONDecodeError`. |

Catch `foghttp.FogHTTPError` for library failures, `RequestError` for transport
failures, and `HTTPStatusError` for HTTP status errors. The latter carries
`.response`. Request and timeout exceptions do not promise HTTPX's
`.request` attribute. Buffered body size and budget failures derive from
`ResponseError`, outside `RequestError`.

## Client Defaults That Differ

| Setting | HTTPX | FogHTTP |
| --- | --- | --- |
| Environment | `trust_env=True` | `False`. Opt in for environment proxy and CA settings. |
| Redirects | Off by default, per-request override available | Off by default, client-level policy. Automatic redirects support GET, HEAD, POST and QUERY. |
| Timeouts | Five-second inactivity default | Separate connect, pool, read, write and total budgets. |
| Cookies | Client jar enabled | Enable a server-populated jar with `cookies=True`. |
| Default headers | Adds `Accept`, `User-Agent` and negotiates compression | Set required `Accept` and `User-Agent` explicitly. `auto_accept_encoding=True` negotiates compression for buffered or content-decoded responses. |
| Capacity | Connection pool limits | Separate request, connection and buffered-body limits. The default buffered limit is 10 MiB per response and 100 MiB per client. |

## Authentication

Move Basic auth to the client constructor, e.g.
`Client(auth=("service-user", password))`. Both credentials must be strings.
FogHTTP uses UTF-8 and rejects colons in the username. For one request, a
bearer token can be supplied as an explicit `Authorization` header. For
credential refresh, use a synchronous, thread-safe callback. Keep Digest,
OAuth/provider flows, async auth and `.netrc` discovery in the application or
the existing HTTPX client. [Authentication](./auth.md)

## Forms And Files

Use `data={"tag": ["a", "b"]}` for repeated form fields. Omit `files` when
there are no files. In HTTPX an empty file mapping leaves nonempty form data
URL-encoded, while FogHTTP selects multipart. FogHTTP also encodes `data={}`
as an empty form where HTTPX sends no form body.

For a multipart upload, pass `files={"file": (filename, binary_file, mime)}`.
FogHTTP uses `application/octet-stream` when the type is omitted. Seek to
offset zero if you intend to send the whole file: FogHTTP reads from the
current position. Use bytes for buffered file content and printable ASCII for
field names, filenames and part types. Put ordinary fields in `data=` and let
FogHTTP generate the boundary. Per-part headers, omitted filenames in tuples,
and a `None` part type have no equivalent.

Direct multipart files stay caller-owned. A direct stream used as the whole
`content=` becomes client-owned at transport handoff. An unsent prepared
request or a stream context that was never entered leaves ownership with the
caller. For redirects or retries, provide a zero-argument source factory that
opens a fresh stream per attempt. In multipart requests, combine factory
parts with buffered parts or other factories. [Upload ownership and replay](./upload-types.md)

## Cookies

Use `Client(cookies=True)` to retain server-issued cookies across calls on
that client, or pass a `Cookie` header for one request. Applications requiring
a preloaded, mutable, shared or persistent jar need a different session
strategy. [Cookie limits and policy](./cookies.md)

## Proxies

Use `Client(proxy="http://proxy.internal:8080")` for one proxy. HTTPS targets
use CONNECT. For environment routing, opt in with `trust_env=True` and check
the `NO_PROXY` rules: CIDR is rejected and environment-derived routing
blocks cross-origin redirects. [Proxy routing](./proxies.md)

HTTPX can use `SSL_CERT_FILE` or `SSL_CERT_DIR` as replacement trust. In
FogHTTP the file adds to bundled roots and the directory is ignored. For
replacement trust, configure `TLSConfig(ca_certificates=ca_file,
trust_webpki_roots=False)`. [TLS trust](./tls.md)

## Streaming

| In HTTPX | In a FogHTTP `client.stream(...)` context |
| --- | --- |
| `iter_raw()` | Default `iter_bytes()` yields content-encoded bytes after transfer framing. |
| `iter_bytes()`, `iter_text()`, `iter_lines()` with decompression | Set `decode_content=True`. To request compression, also set `auto_accept_encoding=True` on the client or supply your own header. |
| `chunk_size=`, `read()`, `aread()`, download progress | Rechunk or count bytes in your consumer, or make a buffered request. |
| `response.elapsed` after consuming the stream | FogHTTP measures time through response acquisition. Time the entire context for end-to-end download latency. |

The async equivalent uses `async with` and `aiter_*`. The default line limit
is 1,048,576 decoded characters. Set `max_line_chars` for longer trusted
lines. With `decode_content=True`, an unsupported content coding or a
compressed partial (206) response raises `ResponseDecodingError` on context
entry. A malformed or truncated body can raise it later, after successful reads.
[Streaming and decoder limits](./streaming.md)

## Timeout Semantics

Replace `httpx.Timeout(...)` with `foghttp.Timeouts(connect=2.0, pool=10.0,
read=10.0, write=10.0, total=60.0)`. Pass it as `Client(timeouts=...)` for
client defaults or `client.get(url, timeout=...)` for one request. Choose
the total deadline to suit your workload. It covers acquire, send, retries,
redirects and buffered body collection. For a streaming response it ends at
headers. Use an application deadline to bound later consumption.

`None` selects defaults. A per-request `Timeouts` replaces the whole object
with its own field defaults. The connector still uses the **client's**
`connect` timeout. Catch `PoolTimeout`, `ReadTimeout` and `WriteTimeout`
before `foghttp.TimeoutError`. Connector timeouts may surface as
`NetworkError`. An outer `asyncio.timeout()` raises Python's built-in
`TimeoutError` and cannot interrupt a running sync callback. [Timeouts](./timeouts.md)

## Unsupported Or Non-Equivalent HTTPX Features

Keep HTTPX for HTTP/2, SOCKS or transport mounts, arbitrary SSL contexts or
mTLS, and WSGI/ASGI in-process transports. FogHTTP uses local HTTP servers
for integration tests. For `OPTIONS`, call `client.request("OPTIONS", url)`.
For observation use [telemetry](./telemetry.md), and for trusted admission
checks use [policy hooks](./policy-hooks.md). [Supported scope](./limitations.md)

## Migration Checklist

1. Compare the built URL, query order, repeated headers and serialized body.
2. Exercise the client with the service's real proxy, trust, redirect and timeout settings.
3. Test HTTP errors, body limits, stream interruption and upload replay alongside successful requests.
