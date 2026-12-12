# Transport Policy Hooks

Use client-level policy hooks to reject a request before send or reject a
response after its headers arrive. For observation, use [telemetry](./telemetry.md).
For DNS and address enforcement, use [SSRF protection](./ssrf.md).

## Configuration

```python
import foghttp


def allow_service_origin(request: foghttp.TransportPolicyRequest) -> None:
    if foghttp.URL(request.url).origin != "https://api.example.com":
        raise PermissionError("unexpected service origin")


hooks = foghttp.TransportPolicyHooks(before_send=allow_service_origin)
with foghttp.Client(policy_hooks=hooks) as client:
    response = client.get("https://api.example.com/resource")
```

Both clients support these hooks for buffered and streaming requests. Hooks
must be synchronous and return `None`. Raising rejects the current operation
and propagates that exception to the caller. Other return values raise
`TypeError`. With `policy_hooks=None` the transport creates no hook snapshots.

## Stage Order

| Hook | When it runs |
| --- | --- |
| `before_send` | On the first attempt, retries and redirect hops, after route validation and before request-slot acquisition. |
| `on_response_headers` | On each response attempt, after redirect classification and before the body is consumed or returned. |
| `after_response_body` | Only after FogHTTP consumes an intermediate redirect body. The next redirect must pass limit, replayability, scheme, header and proxy checks before this hook runs. The final response body does not trigger it. |

## Snapshot Contract

`TransportPolicyRequest` contains the normalized uppercase `method`, full
`url`, `body` classification (`empty`, `replayable` or `non_replayable`),
zero-based `redirect_hop` and the caller's `extensions`.
`TransportPolicyResponse` adds `status_code` and ordered header pairs,
including repeated values, to the request snapshot.

The snapshots are immutable. Extension values are shallow references to
caller-owned objects. Raw URLs, header values and extensions are visible to
trusted callbacks and may contain secrets. The snapshot repr redacts URL
secrets and omits header values and extension contents.

## Execution And Lifecycle

Hooks run inline and may run concurrently on transport worker threads.
Keep them fast and thread-safe. Avoid blocking I/O, relying on an asyncio
loop or thread-local context, or re-entering FogHTTP. Hook time counts
toward later total-time checks, but a running callback cannot be preempted
by a FogHTTP timeout. A hook rejection follows normal resource cleanup.

## Stability Boundary

The supported interface is `TransportPolicyHooks` and its request/response
views. Hooks cannot mutate transport state or override retry decisions.
Inspect retry and timeout outcomes through typed telemetry.
