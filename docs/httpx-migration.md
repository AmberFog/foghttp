<a id="migrating-from-httpx"></a>

# HTTPX migration

Before you change clients, compare the URL, headers and body of each request.
These examples refer to [HTTPX 0.28.1](https://github.com/encode/httpx/tree/0.28.1/httpx).
Refer to [Python and platform support](./packaging.md) for FogHTTP requirements.

## Start With An Explicit Client

Replace module-level calls (for example, `httpx.get(url)`) with calls on a client.
Make one client for each application or worker. Use it for related requests. Close
it at shutdown. Use an `AsyncClient` on one event loop only.
[Client lifecycle](./lifecycle.md#explicit-client-ownership)

```python
import foghttp

with foghttp.Client(base_url="https://httpbin.org") as client:
    response = client.post("post", json={"name": "Ada"})
    response.raise_for_status()
    print(response.json()["json"])  # {'name': 'Ada'}
```

For async calls, use `async with foghttp.AsyncClient(...)` and
`await client.post(...)`. Buffered `response.json()` stays synchronous. Set client
defaults in the constructor. Set different headers or parameters for each request
as necessary.

<a id="common-request-and-response-replacements"></a>

## Requests and responses

**URLs and parameters.** If the base URL ends in `/v1/`, HTTPX puts `"users"` and
`"/users"` in `/v1/`. In FogHTTP, a leading slash starts at the origin root.
Examine the URL in the prepared request.

```python
import foghttp

with foghttp.Client(base_url="https://api.example.com/v1/") as client:
    assert client.build_request("GET", "users").url == "https://api.example.com/v1/users"
    assert client.build_request("GET", "/users").url == "https://api.example.com/users"
```

HTTPX request parameters replace matching client defaults. Request `params=` (also
`{}`) or nonempty client parameters can replace the query in the URL. FogHTTP
keeps duplicate keys. The sequence is URL query, client defaults and request
parameters.

For signed URLs or cache keys, supply the full query in one parameter. For HTTPX
headers or parameters with the same name, use `old_headers.multi_items()` or
`old_params.multi_items()`.

If the scalar representation is important, use strings. HTTPX encodes `True` and
`None` as `true` and an empty value. FogHTTP uses `True` and `None`. FogHTTP
accepts string request headers and a raw query string.

Decode byte input. To keep the raw query bytes, use percent-encoded ASCII. Let
FogHTTP set the transport headers (for example, `Host`, `Content-Length`,
`Connection` and `Proxy-Authorization`).
[Request building and header rules](./request-builder.md)

| If your HTTPX code uses | Change in FogHTTP |
| --- | --- |
| `response.raise_for_status().json()` | Call `response.raise_for_status()` before `response.json()`. `raise_for_status()` raises `HTTPStatusError` for 400 thru 599. For other status codes, it returns `None`. |
| `response.headers[name]` | A lookup returns the last value. For all values, use `get_list(name)`. If necessary, use Latin-1 encoding to get the initial response header octets. |
| `response.url`, `response.elapsed` | URL is a string and elapsed time is a float in seconds. |
| `default_encoding=` or `response.encoding = ...` | Decode `response.content` with the applicable codec or use `encoding=` with the text or line iterator. |
| Custom JSON decoding or serialization | Use a [JSONCodec](./typing.md#jsoncodec) with `Client(json_codec=...)` or `AsyncClient(json_codec=...)`. For one request, use pre-encoded `content=` with a JSON content type or parse `response.content` directly. |
| Non-finite JSON floats | HTTPX rejects these values in request JSON and accepts them when it parses a response. The [FogHTTP default codec](./request-builder.md#json-codecs) sends them as `null` and rejects them in response JSON with `json.JSONDecodeError`. |

Catch `foghttp.FogHTTPError` for library failures, `RequestError` for transport
failures and `HTTPStatusError` for HTTP status errors. `HTTPStatusError` has
`.response`. `RequestError` and `TimeoutError` do not define the HTTPX `.request`
attribute. Buffered body size and budget errors derive from `ResponseError`. They
do not derive from `RequestError`.

<a id="client-defaults-that-differ"></a>

## Client defaults

| Setting | HTTPX | FogHTTP |
| --- | --- | --- |
| Environment | `trust_env=True` | `False`. Set `trust_env=True` for environment proxy and CA settings. |
| Redirects | Default off. You can change this for each request. | Default off. Set the policy on the client. FogHTTP follows redirects for GET, HEAD, POST and QUERY. |
| Timeouts | Five-second inactivity default | Different connect, pool, read, write and total budgets. |
| Cookies | Client jar enabled | Enable a server-populated jar with `cookies=True`. |
| Default headers | HTTPX adds `Accept` and `User-Agent` and negotiates compression. | If necessary, set `Accept` and `User-Agent`. Use `auto_accept_encoding=True` for compression negotiation on buffered or content-decoded responses. |
| Capacity | Connection pool limits | Different request, connection and buffered body limits. The default limits for buffered data are 10 MiB for each response and 100 MiB for each client. |

## Authentication

Set Basic authentication in the client constructor (for example,
`Client(auth=("service-user", password))`). The two credentials must be strings.
FogHTTP uses UTF-8 and rejects colons in the username. For one request, you can
set a bearer token in the `Authorization` header.

For credential refresh, use a synchronous, thread-safe callback. Keep Digest,
OAuth provider flows, async authentication and `.netrc` discovery in the
application or the HTTPX client. [Authentication](./auth.md)

## Forms And Files

For form fields with the same name, use `data={"tag": ["a", "b"]}`. If there are
no files, do not set `files`. With an empty file mapping, HTTPX keeps nonempty
form data URL-encoded. FogHTTP selects multipart. For `data={}`, FogHTTP encodes
an empty form and HTTPX sends no form body.

For a multipart upload, use `files={"file": (filename, binary_file, mime)}`. If
you do not set the type, FogHTTP uses `application/octet-stream`. FogHTTP reads
from the current file position. To send the full file, set the position to zero.

Use bytes for buffered file content and printable ASCII for field names, filenames
and part types. Put form fields in `data=`. Let FogHTTP set the boundary. You
cannot use per-part headers, tuples without filenames or a `None` part type.

The caller keeps ownership of direct multipart files. At transport handoff, the
client gets ownership of a direct stream that supplies all of `content=`. If you
do not send a prepared request, you keep ownership. If you do not enter a stream
context, you also keep ownership.

For redirects or retries, use a zero-argument source factory that opens a new
stream for each attempt. In multipart requests, use factory parts with buffered
parts or other factories. [Upload ownership and replay](./upload-types.md)

## Cookies

To keep cookies from the server between calls on one client, use
`Client(cookies=True)`. For one request, set a `Cookie` header. For a preloaded,
mutable, shared or persistent jar, use a different session strategy.
[Cookie limits and policy](./cookies.md)

## Proxies

If you set `proxy=`, it overrides environment routing and `NO_PROXY`. For HTTPS,
FogHTTP uses CONNECT. For environment routing, set `trust_env=True`. FogHTTP
rejects CIDR entries. The environment proxy policy blocks cross-origin redirects,
also after a `NO_PROXY` match. Refer to
[Proxy routing](./proxies.md#redirects-with-proxy-policy).

HTTPX can use `SSL_CERT_FILE` or `SSL_CERT_DIR` as replacement trust.
With `trust_env=True` and no explicit `tls=`, FogHTTP adds the file to the
WebPKI roots. It ignores the directory. For replacement trust, use
`TLSConfig(ca_certificates=ca_file, trust_webpki_roots=False)`.
Refer to [TLS trust](./tls.md).

## Streaming

| In HTTPX | In a FogHTTP `client.stream(...)` context |
| --- | --- |
| `iter_raw()` | Default `iter_bytes()` yields content-encoded bytes after transfer framing. |
| `iter_bytes()`, `iter_text()`, `iter_lines()` with decompression | Set `decode_content=True`. To request compression, also set `auto_accept_encoding=True` on the client or supply your own header. |
| `chunk_size=`, `read()`, `aread()`, download progress | Rechunk or count bytes in your consumer, or make a buffered request. |
| `response.elapsed` after you read the stream | FogHTTP measures time until you get the response headers. Measure the time for the full context to get the end-to-end download latency. |

The async equivalent uses `async with` and `aiter_*`. The default line limit is
1,048,576 decoded characters. Set `max_line_chars` for longer trusted lines.

If you set `decode_content=True`, FogHTTP validates the content coding at context
entry for responses with a body. An unknown coding or compressed partial (206)
response causes `ResponseDecodingError`. An incorrect or truncated body can cause
this error after FogHTTP reads some data without errors.
[Streaming and decoder limits](./streaming.md)

## Timeout Semantics

Replace `httpx.Timeout(...)` with
`foghttp.Timeouts(connect=2.0, pool=10.0, read=10.0, write=10.0, total=60.0)`. Use
`Client(timeouts=...)` for client defaults or `client.get(url, timeout=...)` for
one request. Select the total deadline for your workload. It includes acquisition,
send, retries, redirects and buffered body collection. For streams, the deadline
stops at the headers. Use an application deadline for the body.

For one request, `timeout=None` uses the client settings. A new `Timeouts` object
uses its defaults for fields that you do not set. The connector uses the `connect`
timeout of the **client**.

Catch `PoolTimeout`, `ReadTimeout` and `WriteTimeout` before
`foghttp.TimeoutError`. Connector timeouts can cause `NetworkError`. An outer
`asyncio.timeout()` raises the Python built-in `TimeoutError` and cannot stop a
synchronous callback in progress. [Timeouts](./timeouts.md)

## Unsupported Or Non-Equivalent HTTPX Features

Keep HTTPX for HTTP/2, SOCKS, transport mounts, custom SSL contexts, mTLS and WSGI
or ASGI in-process transports. For `OPTIONS`, call
`client.request("OPTIONS", url)`. For event data, use [telemetry](./telemetry.md).
For trusted admission checks, use [policy hooks](./policy-hooks.md).
[Supported scope](./limitations.md)

## Migration Checklist

1. Compare the prepared URL, query sequence, headers with the same name and
   serialized body.
2. Do a test with the proxy, trust, redirect and timeout settings of the service.
3. Do tests for requests with and without HTTP errors, body limits, stream
   interruption and upload replay.
