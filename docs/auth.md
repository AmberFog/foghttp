# Authentication

Use `auth=` with `Client` or `AsyncClient` for Basic authentication or a
synchronous callback. For one request, you can set `Authorization` in `headers=`.

Use HTTPS. The examples use public test credentials. Do not send credentials to
`httpbin.org` unless they are test credentials.

## Basic Authentication

```python
import foghttp

with foghttp.Client(auth=("demo", "test")) as client:
    response = client.get("https://httpbin.org/basic-auth/demo/test")
    response.raise_for_status()
    print(response.json()["authenticated"])  # True
```

FogHTTP encodes `username:password` as UTF-8 bytes. Then, FogHTTP encodes these
bytes with Base64. A password can contain a colon. A username cannot contain a
colon.

## Callable Authentication

The callback gets the method, URL, immutable header pairs, `redirect_hop` and
request extensions. The initial hop is 0. A retry does not change the hop. Return
a mapping, an iterable of pairs or `Headers`.

```python
import foghttp


def authenticate(request: foghttp.AuthRequest) -> dict[str, str]:
    return {"Authorization": "Bearer demo"}


with foghttp.Client(auth=authenticate) as client:
    response = client.get("https://httpbin.org/bearer")
    response.raise_for_status()
    print(response.json()["authenticated"])  # True
```

Before each request attempt, FogHTTP removes the changes from the last callback.
If the callback returns `None` or an empty collection, FogHTTP keeps the initial
headers for this hop. After authentication, FogHTTP selects cookies from the
cookie jar.

A transport worker calls the callback before FogHTTP gets a request slot.
Different requests can call the same callback at the same time. Use a fast,
thread-safe source of credentials. Do not use network I/O, event loop state or the
same client in the callback.

A callback exception stops the request before transmission. FogHTTP does not retry
the request.

A timeout or cancellation cannot stop the callback. If cancellation occurs during
the callback, FogHTTP gets no request slot and sends no bytes. Make sure that the
signatures stay correct while FogHTTP waits for a request slot.

<a id="header-order-and-prepared-requests"></a>

## Header Precedence And Prepared Requests

Authentication can replace the default client headers and the automatic
`Accept-Encoding` value. It cannot replace headers that you set for the request or
headers from the request body. FogHTTP keeps header changes and recorded deletions
in a prepared request. Refer to
[Header generation](./request-builder.md#accept-encoding-negotiation).

Callbacks cannot set headers that the transport manages. For example, callbacks
cannot set `Host`, `Content-Length` or `Proxy-Authorization`. If authentication
sets `Cookie`, FogHTTP does not use cookies from the jar for this hop. Refer to
[Cookies](./cookies.md).

## Redirect Scope

For a same-origin redirect, FogHTTP uses active authentication again with the
method and URL for the next hop. At the initial cross-origin redirect, FogHTTP
removes `Authorization` and all headers that authentication set in previous
request attempts. Authentication stays off for all subsequent hops of this
request. This includes redirects to the initial origin. Refer to
[Redirects](./redirects.md#security-policy) for other custom headers.

## Redaction And Scope

The `repr` of the authentication configuration does not show credentials. The
`repr` of `AuthRequest` does not show header values or extension data. In request
and history representations, FogHTTP identifies headers from authentication as
sensitive headers. Trusted hook code can read the raw values. The hook code sets
its exception messages.

FogHTTP has no asynchronous authentication flows, OAuth provider SDKs, Digest
authentication or `httpx.Auth`. Manage these authentication flows independently.
