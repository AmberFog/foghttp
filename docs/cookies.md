# Cookies

Pass `cookies=True` to keep an in-memory cookie jar for one client. Subsequent
requests through that client can send cookies set by the server. The default
`cookies=False` disables automatic storage and sending. An explicit `Cookie`
header still works.

```python
import foghttp

with foghttp.Client(base_url="https://api.example.com", cookies=True) as client:
    client.post("/session").raise_for_status()  # Server sets a session cookie.
    profile = client.get("/profile")
    profile.raise_for_status()
```

`AsyncClient` uses the same rules. Closing the client discards its jar.

## Matching And Storage

FogHTTP processes each `Set-Cookie` response field independently.

- host-only and `Domain` cookies use HTTP cookie domain matching
- `Path` matches at segment boundaries. A missing or relative value uses the
  request URL's default cookie path
- `Max-Age` takes precedence over `Expires`. Persistent lifetimes are capped at 400 days and expired cookies are removed
- `Secure` cookies are accepted and sent only for HTTPS or a trustworthy
  loopback origin
- an insecure origin cannot overwrite or delete a matching secure cookie
- `__Secure-` and `__Host-` name-prefix requirements are enforced
- malformed or rejected fields do not prevent valid sibling fields from being
  stored
- nameless fields such as `Set-Cookie: session-token` are returned without an
  equals sign, following the HTTP cookie retrieval algorithm

Matching cookies are sent with longer paths first, then by creation order.
Cookie values are opaque: supported ASCII header octets, including
percent-looking values, are preserved exactly rather than decoded or
canonicalized. Name/value pairs containing non-ASCII `obs-text` are ignored
rather than transcoded across the Python/Rust string boundary. Cookie scope
does not include the TCP port. Use ASCII punycode for international domain names.

Response headers update the jar before redirect or retry handling, before a
buffered body is read, and before a streaming response is exposed. A cookie set
on a retryable response can therefore be used by the next attempt. A body read
failure does not roll back a valid `Set-Cookie` already received in the response
headers.

## Header Precedence And Redirects

An explicit `Cookie` from the request, client defaults or auth takes
precedence over the jar for that hop. On each retry and redirect FogHTTP
selects managed cookies for the destination. Same-origin redirects keep an
explicit cookie. Cross-origin redirects strip it, after which the jar may
independently select cookies for the new URL. See [Redirects](./redirects.md#cookie-scope).

## Capacity And Expiration

- at most 4096 octets for the cookie name and value together
- at most 16 KiB for one `Set-Cookie` field
- at most 50 cookies per stored domain value
- at most 3000 cookies per client

Expired entries are removed first. When a domain limit is exceeded, non-secure
cookies are evicted before secure cookies. Equal-priority cookies and global
overflow are ordered by least recent access. Servers must tolerate cookie
eviction, as required for interoperable HTTP cookie use.

## Redaction

`Cookie` and `Set-Cookie` values are available through the normal header API,
but their values are redacted from request, response, redirect-history, and
header `repr()` output. Telemetry does not record request or response header
values. The native jar has no public debug or inspection representation and
does not log rejected cookie contents.

## V1 Boundaries

- no public-suffix list is applied. Only accept `Domain` cookies from services
  you trust not to set an overly broad suffix
- `SameSite`, `Partitioned`, and browser third-party-cookie policy are not
  enforced because FogHTTP has no browser top-level-site context
- there is no persistent storage, public jar mutation/inspection API, or
  automatic sharing between clients

Use a browser automation stack when those browser security and privacy
semantics are part of the application contract.
