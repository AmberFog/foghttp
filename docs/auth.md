# Authentication

Set `auth=` on `Client` or `AsyncClient` for Basic auth or for a synchronous
callback that computes credentials per attempt. For one request with a bearer
token, pass `headers={"Authorization": f"Bearer {token}"}` directly.

## Basic Authentication

```python
import os

import foghttp

credentials = (os.environ["SERVICE_USER"], os.environ["SERVICE_PASSWORD"])
with foghttp.Client(auth=credentials) as client:
    response = client.get("https://api.example.com/me")
    response.raise_for_status()
```

Use HTTPS. Basic auth sends the UTF-8 `username:password` string encoded in
Base64. A password can contain a colon, but the username cannot.

## Callable Authentication

The callback receives the current method, URL, immutable header pairs,
zero-based redirect hop and request extensions. Return headers as a mapping,
an iterable of pairs or `Headers`. Returning `None` or an empty collection
removes the previous attempt's auth contribution.

```python
import os

import foghttp


def authenticate(request: foghttp.AuthRequest) -> dict[str, str]:
    token = os.environ["SERVICE_TOKEN"]
    return {"Authorization": f"Bearer {token}"}


with foghttp.Client(auth=authenticate) as client:
    response = client.get("https://api.example.com/me")
```

Each attempt, including a retry or same-origin redirect, restores the
auth-free headers before invoking the callback. It runs inline on a
transport worker before request-slot acquisition. Concurrent requests may
call it at once. Use a fast, thread-safe credential source. Keep network I/O,
event-loop-local state and calls to the same client out of the callback.

A hook exception propagates before send without an auth retry. A timeout
or cancellation cannot preempt a running callback. If cancellation occurs
while it runs, the aborted request does not acquire a slot or send bytes
afterward. A valid signature must tolerate any subsequent acquire wait.

## Header Order And Prepared Requests

Client defaults have the lowest precedence, followed by auth headers, then
explicit per-request and body-generated headers. FogHTTP also preserves edits
or deletions on a prepared request. An enabled `auto_accept_encoding`
supplies its default before auth runs. Explicit values and recorded removals
take precedence over automatic insertion.

Callbacks cannot set transport-owned headers such as `Host`, `Content-Length`
or `Proxy-Authorization`. An explicit auth-supplied `Cookie` takes
precedence over the jar for that hop. [Cookies](./cookies.md)

## Redirect Scope

Same-origin redirects refresh auth for the new method and URL. On the first
cross-origin redirect FogHTTP strips auth-managed headers, including custom
signatures, and disables the callback for the rest of that logical request,
even on a return to the original origin. The redirect policy also removes
explicit `Authorization`. [Redirects](./redirects.md)

## Redaction And Scope

Auth configuration repr omits credentials, and `AuthRequest` repr omits
header values and extension contents. Auth-managed headers are marked
sensitive in request and history representations. Trusted hook code can
still read raw values and controls its own exception messages.

FogHTTP does not implement async auth flows, OAuth/provider SDKs, Digest
auth or `httpx.Auth`. Manage those flows separately.
