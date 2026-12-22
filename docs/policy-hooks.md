# Transport Policy Hooks

Use policy hooks to reject a request before FogHTTP sends it or a response after
FogHTTP gets the headers. For event data, use [telemetry](./telemetry.md). For DNS
and address checks, use [SSRF protection](./ssrf.md).

## Configuration

```python
import foghttp


def allow_service_origin(request: foghttp.TransportPolicyRequest) -> None:
    if foghttp.URL(request.url).origin != "https://httpbin.org":
        raise PermissionError("unexpected service origin")


hooks = foghttp.TransportPolicyHooks(before_send=allow_service_origin)
with foghttp.Client(policy_hooks=hooks) as client:
    response = client.get("https://httpbin.org/get")
    response.raise_for_status()
    print(response.status_code)  # 200
```

You can use these hooks with `Client` and `AsyncClient` for buffered and streaming
requests. Hooks must be synchronous and return `None`. If a hook raises an
exception, FogHTTP stops the operation. The caller gets the exception. Other
return values cause a `TypeError`. If `policy_hooks=None`, the transport makes no
hook snapshots.

<a id="stage-order"></a>

## Hook sequence

| Hook | When FogHTTP calls it |
| --- | --- |
| `before_send` | For each request attempt at each redirect hop, after route validation, authentication and cookie selection, before FogHTTP gets a request slot. |
| `on_response_headers` | After the cookie update and redirect classification, before the retry decision or body read. |
| `after_response_body` | Only after FogHTTP reads an intermediate redirect body. FogHTTP first validates the redirect limit, downgrade, replay and proxy conditions. |

Then, FogHTTP changes the URL and filters the headers. The SSRF policy validates
the new destination on the next hop. The last body does not cause a call to
`after_response_body`. This hook gets the response snapshot without the body
bytes.

## Snapshot Contract

`TransportPolicyRequest` contains the normalized uppercase `method`, full `url`,
body classification and zero-based `redirect_hop`. The `body` values are `empty`,
`replayable` or `non_replayable`. The snapshot also includes `extensions` from the
caller. `TransportPolicyResponse` adds `status_code` and header pairs to the
request snapshot. The pairs keep their sequence and can contain the same value
again.

The snapshots are immutable. Extension values are shallow references to objects of
the caller. Trusted callbacks can read raw URLs, header values and extensions.
This data can contain secrets. The snapshot `repr` masks URL userinfo and
specified query values. It does not show header values or extension data.

## Execution And Lifecycle

Transport workers can execute hooks inline at the same time. Keep the hooks fast
and thread-safe. Do not use blocking I/O. Make sure that the hook can operate
without an asyncio loop or thread-local state. Do not call FogHTTP from a hook.

The total deadline includes hook execution time. A FogHTTP timeout cannot stop a
callback. If a hook rejects a request, FogHTTP releases resources.

## Stability Boundary

The public interface includes `TransportPolicyHooks` and its request and response
views. Hooks cannot change transport state or retry decisions. Use typed telemetry
to examine retry and timeout results.
