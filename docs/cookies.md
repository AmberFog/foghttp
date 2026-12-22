# Cookies

Use `cookies=True` to keep a cookie jar in memory for one client. With the default
configuration, FogHTTP does not keep cookies. You can set `Cookie` directly.

```python
import foghttp

with foghttp.Client(base_url="https://httpbin.org", cookies=True, follow_redirects=True) as client:
    client.get("/cookies/set", params={"session": "demo"}).raise_for_status()
    response = client.get("/cookies")
    response.raise_for_status()
    print(response.json()["cookies"])  # {'session': 'demo'}
```

`AsyncClient` uses the same rules. FogHTTP discards the jar when you close the client.

## Matching And Storage

FogHTTP processes each `Set-Cookie` field independently. An incorrect field does
not prevent storage of other cookies.

- Host-only cookies match one host. A `Domain` cookie can also match subdomains.
  Use ASCII punycode for international domain names. The port has no effect.
- FogHTTP matches `Path` at segment boundaries. For a missing path or a relative
  path, FogHTTP uses the default cookie path for the request URL.
- If `Max-Age` is correct, FogHTTP ignores `Expires`. The maximum cookie life is
  400 days.
- The jar accepts and sends `Secure` cookies only for HTTPS, loopback IP
  addresses, `localhost` and names with the suffix `.localhost`.
- An insecure origin cannot replace or remove a matching secure cookie. FogHTTP
  uses the prefix rules for `__Secure-` and `__Host-`.
- FogHTTP sends cookies with no name without an equals sign. For example,
  `Set-Cookie: session-token` sets a cookie with no name. FogHTTP does not change
  ASCII values or decode percent escapes. FogHTTP ignores name-value pairs that
  contain non-ASCII `obs-text`.

FogHTTP sends cookies with longer paths first. If the paths have the same length,
FogHTTP uses the creation sequence.

FogHTTP updates the jar before `on_response_headers`, redirects, retries, buffered
body reads or stream delivery. The next request attempt can use the cookie. A
subsequent error in a hook or in the body does not remove a cookie that the jar
accepted.

## Header Precedence And Redirects

For each retry and redirect, FogHTTP selects cookies from the jar only if the
request has no `Cookie` header. The request, client defaults or authentication can
supply this header.

For a same-origin redirect, FogHTTP keeps a `Cookie` header from the request or
client defaults. If the authentication callback is active, FogHTTP calls it again.
For a cross-origin redirect, FogHTTP removes the header and disables
authentication. The jar can then select cookies for the destination URL. Refer to
[Redirects](./redirects.md#cookie-scope).

## Capacity And Expiration

| Item | Maximum |
| --- | --- |
| Cookie name and value together | 4096 octets |
| One `Set-Cookie` field | 16 KiB |
| Attribute value | 1024 octets |
| Cookies for each stored domain value | 50 |
| Cookies for each client | 3000 |

FogHTTP ignores an attribute if the length of its value is more than 1024 octets.

FogHTTP removes expired cookies first. If a domain has more than 50 cookies,
FogHTTP removes non-secure cookies before secure cookies. For cookies with the
same eviction priority, FogHTTP uses least-recently-used (LRU) eviction. FogHTTP
uses LRU eviction if the client has more than 3000 cookies.

For HTTP cookie interoperability, servers must operate correctly after cookie
eviction.

## Redaction

You can read `Cookie` and `Set-Cookie` values with the header API. FogHTTP does
not show these values in `repr()` output for requests, responses, redirect history
or headers. Telemetry does not record header values for requests or responses. The
native jar has no public representation for debugging or inspection. The jar does
not record the contents of rejected cookies in the log.

## V1 Boundaries

- FogHTTP does not use a public-suffix list. Accept `Domain` cookies only from
  trusted services that do not set suffixes for more domains than necessary.
- FogHTTP has no browser context for the top-level site. Thus, FogHTTP ignores
  `SameSite`, `Partitioned` and browser policy for third-party cookies.
- FogHTTP has no persistent storage or public API to change or examine the jar.
  FogHTTP does not automatically share cookies between clients.

If browser security and privacy rules are necessary for your application, use a
browser automation stack.
