# Redirects

The default for redirects is off. To follow redirects, set `follow_redirects=True`
in the `Client` or `AsyncClient` constructor. If the application must validate or
follow each `Location`, keep the default.

```python
import foghttp

with foghttp.Client(follow_redirects=True) as client:
    response = client.get("https://httpbin.org/redirect-to?url=/get")
    response.raise_for_status()
    print(response.url)  # https://httpbin.org/get
    for hop in response.history:
        print(hop.status_code, hop.request.method)  # 302 GET
```

<a id="supported-status-codes"></a>

## Redirect status codes

FogHTTP follows 301, 302, 303, 307 and 308 for GET, HEAD, POST and QUERY. GET and
HEAD keep their method. FogHTTP uses the last `Location` field. If the field is
missing or FogHTTP cannot resolve the URL, FogHTTP does not follow the redirect.
FogHTTP does not follow redirects for other methods. The retry policy can select
these responses.

<a id="final-url-and-history"></a>

## Last URL and history

`response.url` and `response.request` show the last hop. `response.history`
contains the other responses in sequence. For streaming requests, FogHTTP buffers
the redirect history and returns the last body as a stream.

## POST Method Rules

| Status | Next request |
| --- | --- |
| 301, 302, 303 | GET without the body or its content headers. |
| 307, 308 | POST. For the same origin, FogHTTP sends a replayable body again. For a permitted cross-origin redirect, FogHTTP sends POST without the body or its content headers. |

## QUERY Method Rules

| Status | Next request |
| --- | --- |
| 301, 302, 307, 308 | QUERY. The same origin receives the replayable body. A permitted cross-origin hop receives no body or content headers. |
| 303 | GET without the body or its content headers. |

A destination can reject a QUERY without a body. If FogHTTP must send a one-shot
file or stream again for a same-origin redirect, it raises `RequestError`. If you
can safely make the body again, use a factory that opens a new source.
[Upload replayability](./upload-types.md#replayability) ·
[RFC 10008](https://www.rfc-editor.org/rfc/rfc10008.html)

## Security Policy

For the same origin, the scheme, normalized host and effective port must match.
FogHTTP rejects HTTPS-to-HTTP downgrades. For a permitted cross-origin redirect,
FogHTTP removes the body. FogHTTP also removes the body from GET and HEAD
requests.

| Headers on the previous request | On the next hop |
| --- | --- |
| `Host`, framing, proxy and connection fields and names in `Connection` | FogHTTP discards these headers. The transport sets routing, framing and proxy authorization for the new request. |
| `If-Match`, `If-None-Match`, `If-Modified-Since`, `If-Unmodified-Since`, `If-Range` | FogHTTP removes these headers because the validator is for the previous resource. |
| `Authorization`, `Cookie`, `Origin`, `Referer` | FogHTTP keeps these headers only for the same origin. Refer to the cookie rules on this page. |
| Headers from callable authentication | For the same origin, FogHTTP calls the callback again if authentication is active. At the initial cross-origin hop, FogHTTP removes the authentication headers. Authentication stays off for all subsequent hops of this request. |
| `Content-*`, `Digest`, `Repr-Digest`, `Last-Modified` | If FogHTTP removes the body, it also removes these headers. |
| Other caller headers (for example, custom credentials in `X-API-Key`) | FogHTTP can send these headers to a different origin. To prevent this, keep `follow_redirects=False`. Validate each destination. |

If a caller header overrides an authentication header, FogHTTP uses the usual
rules for caller headers. [Authentication](./auth.md)

## Proxy Policy

If you set `proxy=`, FogHTTP uses the same proxy for each hop. It uses CONNECT for
HTTPS. If FogHTTP uses the
[environment proxy policy](./proxies.md#redirects-with-proxy-policy), FogHTTP
rejects cross-origin redirects. This includes redirects after a `NO_PROXY` match.
Without a proxy, `trust_env=True` does not activate this restriction.

## Redirect Limit

The default for `max_redirects` is 20. If the redirect count is more than this
limit, FogHTTP raises `RequestError` with the normalized origin. The error does
not include credentials, path, query or fragment.

## Cookie Scope

With `cookies=True`, FogHTTP selects cookies from the jar for each target URL
unless the request has a `Cookie` header. For the same origin, FogHTTP keeps the
header from the request or client defaults. If the authentication callback is
active, FogHTTP calls it again.

For a different origin, FogHTTP removes the header and disables authentication.
The jar can then select cookies for the target. This includes a different port on
the same host. Refer to [Cookies](./cookies.md).
