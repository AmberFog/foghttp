# Redirects

Redirects are off by default. Set `follow_redirects=True` when creating a
`Client` or `AsyncClient`. Use the default when the application needs to
validate or follow each `Location` itself.

```python
import foghttp

with foghttp.Client(follow_redirects=True) as client:
    response = client.get("https://example.com/old")
    print(response.url)
    for hop in response.history:
        print(hop.status_code, hop.request.method, hop.url)
```

## Supported Status Codes

FogHTTP follows 301, 302, 303, 307 and 308 for GET, HEAD, POST and QUERY.
GET and HEAD keep their method. Other methods return the redirect response
without automatically following it.

## Final URL and History

`response.url` and `response.request` describe the final hop. Earlier
responses appear in `response.history` in the order received. Streamed
requests buffer redirect history and expose the final body as a stream.

## POST Method Rules

| Status | Next request |
| --- | --- |
| 301, 302, 303 | GET with the body and its content headers removed. |
| 307, 308 | POST. A same-origin hop resends a replayable body. A permitted cross-origin hop sends POST without the body or its content headers. |

## QUERY Method Rules

| Status | Next request |
| --- | --- |
| 301, 302, 307, 308 | QUERY. The same origin receives the replayable body. A permitted cross-origin hop receives no body or content headers. |
| 303 | GET without the body or its content headers. |

A destination can reject a QUERY that arrived without the required body. If a
same-origin redirect requires resending a one-shot file or stream, FogHTTP
raises `RequestError`. Use a fresh-source factory for bodies you can safely
recreate. [Upload replayability](./upload-types.md#replayability) · [RFC 10008](https://www.rfc-editor.org/rfc/rfc10008.html)

## Security Policy

Same origin means the scheme, normalized host and effective port all match.
FogHTTP rejects HTTPS-to-HTTP downgrades. A permitted cross-origin redirect
drops the body even for an explicit body-bearing GET or HEAD.

| Headers on the previous request | On the next hop |
| --- | --- |
| `Host`, framing, proxy and connection fields, including names listed in `Connection` | Discarded. The transport derives routing, framing and proxy authorization for the new request. |
| `If-Match`, `If-None-Match`, `If-Modified-Since`, `If-Unmodified-Since`, `If-Range` | Removed because the validator describes the previous resource. |
| `Authorization`, `Cookie`, `Origin`, `Referer` | Preserved only for the same origin. Cookie jar selection is described below. |
| Headers supplied by callable auth | Refreshed on same-origin hops. Applied auth headers are removed on the first cross-origin hop. Auth stays disabled for the rest of that logical request. |
| `Content-*`, `Digest`, `Repr-Digest`, `Last-Modified` | Removed if the body is dropped. |
| Other caller headers, including custom credentials such as `X-API-Key` | Preserved. Follow redirects explicitly when these values must remain origin-scoped. |

A caller-owned header that took precedence over an auth update follows the
normal header rules. [Authentication](./auth.md)

## Proxy Policy

With an explicit `proxy=`, redirects use the same proxy. HTTP targets use
forwarding and HTTPS targets use CONNECT. With environment proxy policy
(`trust_env=True`), same-origin redirects can proceed. Cross-origin redirects
are blocked, even if both URLs would select the same proxy. See [Proxies](./proxies.md).

## Redirect Limit

`max_redirects` defaults to 20. Exceeding it raises `RequestError` with the
normalized origin, excluding credentials, path, query and fragment.

## Cookie Scope

With `cookies=True`, FogHTTP selects jar cookies against the target URL on
each hop. An explicit `Cookie` header takes precedence on the same origin and
is stripped across origins. A cookie from the jar may then match the target
independently, including on a different port of the same host. See [Cookies](./cookies.md).
