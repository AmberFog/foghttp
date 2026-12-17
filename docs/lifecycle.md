# Client Lifecycle

Create one client per application owner, reuse it for related requests, and
close it when that owner stops. Use a context manager for a script or an
application lifespan. A live client can reuse connections across requests.

**Async**

```python
import foghttp

async with foghttp.AsyncClient(base_url="https://api.example.com") as client:
    response = await client.get("/users")
    response.raise_for_status()
```

**Sync**

```python
import foghttp

with foghttp.Client(base_url="https://api.example.com") as client:
    response = client.get("/users")
    response.raise_for_status()
```

## Explicit Client Ownership

Each client owns its transport, pool, request and stream state, limits,
diagnostics and optional cookie jar. FogHTTP sends requests through client
instances. Clients can share runtime workers while keeping their connections,
credentials, configuration and shutdown independent.

<details>
<summary>Contract for contributors designing convenience helpers</summary>

A helper may borrow a caller-owned client and must leave it usable on success
and failure. A helper that creates a client for one call must use
`runtime="dedicated", runtime_workers=1`. Buffered calls close that client
before returning. Streaming helpers expose a context manager in both ownership
models. On entry failure or exit they clean up any response first, then close
any client they created. No client or request state may persist between
helper-owned calls. Such calls pay transport and worker startup costs and
cannot pool connections across calls.

Tests must cover sync and async paths where applicable, success, errors,
timeouts, cancellation, partial reads, failed context entry and final
quiescence. Verify that borrowed clients remain usable and that an owned
client uses one worker without initializing a shared runtime, even with
`FOGHTTP_RUNTIME_WORKERS` set. Release any blocked callback and allow native
cancellation to take effect before checking for leaks. A process-global client
or shared pool would require a separate design decision on isolation,
credentials, limits, process and event-loop ownership, telemetry and shutdown.

</details>

## Lazy Transport Creation

The first request that reaches transport execution creates the transport.
Constructing or entering a client, calling `build_request()`, creating an
unentered stream context, reading diagnostics or closing an unused client
opens no sockets. Before the first send, diagnostics report zero pressure and
empty origin and proxy registries.

## Runtime Ownership

The default shared Tokio runtime starts when the first shared client needs
its transport. Its worker count follows detected process parallelism up to
16, with a fallback of four. Closing a client leaves the runtime available
for other sync and async clients in the process.

Set `FOGHTTP_SHARED_RUNTIME_WORKERS` before starting the process to override
that count, for example `FOGHTTP_SHARED_RUNTIME_WORKERS=4 python app.py`.
Use an integer from 1 to 32 in ASCII digits, without signs or whitespace.
This setting also determines how many [buffered decoders](./timeouts.md#buffered-body-limit)
can be active across all clients sharing the runtime. Values above 16 can
increase CPU and memory use beyond the automatic limit.

When tuning this setting, measure both throughput and latency for small
requests alongside large responses. Each client keeps its own
[request limits](./timeouts.md#pool-timeout). When the pending queue is full,
any further request that needs to wait fails immediately with `PoolTimeout`.
Check `client.dump_pool_diagnostics()` and bound the number of requests your
application submits concurrently.

FogHTTP reads this variable when creating the shared runtime, regardless
of `trust_env`. An invalid value raises `ConfigurationError` on first transport
use. You can correct the value and retry. Once the runtime starts, changes
have no effect in that process, even after all clients close. A new client
after `fork()` uses the child process's setting.

Use `Client(runtime="dedicated", runtime_workers=4)` for an isolated runtime
with four workers. When `runtime` is omitted, setting `runtime_workers` or
`FOGHTTP_RUNTIME_WORKERS` selects a dedicated runtime, even if the shared
variable is set. Dedicated runtimes ignore `FOGHTTP_SHARED_RUNTIME_WORKERS`.
An explicit `runtime="shared"` ignores `FOGHTTP_RUNTIME_WORKERS` and cannot
be combined with `runtime_workers`.

After `fork()`, construct a new client in the child, even if the parent client
has never sent a request. Inherited clients reject transport and diagnostic
work with `LifecycleError`. Inherited open streams cannot be read in the
child. Closing either in the child abandons the inherited copy. The parent's
resources remain owned by the parent.

## Manual Close

When the application owns shutdown explicitly, call `client.close()` or
`await client.aclose()` in a `finally` block. Both are idempotent. An open
client collected by Python can emit an `UnclosedClientError` resource warning.

## Closed Client Behavior

Once close starts, new sends, stream entries, `stats()` and the transport,
pool and proxy diagnostic methods raise `ClientClosedError`. A closed client
cannot reopen. `build_request()` still works because it only constructs a
request.

## Sync Close Semantics

`Client.close()` waits for already admitted synchronous sends and stream
entries, then shuts down the transport and aborts any open streamed bodies.
Concurrent close calls wait for the same shutdown. Configure timeouts for
requests that might stall.

An inline callback cannot close the client if doing so would wait on its own
request or telemetry delivery. In that case `close()` raises `LifecycleError`
without starting shutdown. Close the client from its owner instead.

## Async Close And Cancellation

Cancelling a request task asks the transport to abort that request.
`AsyncClient.aclose()` cancels tracked requests and aborts open streams for
**all** users of that client.

Cancellation is cooperative. A synchronous auth or policy callback already
running can outlive the cancelled Python awaiter and even `aclose()`. Keep
these callbacks short. Code that needs final quiescence must let the callback
return and give the native task a chance to observe cancellation.

## Async Lifecycle Debug Mode

Enable strict lifecycle diagnostics to catch requests left open at shutdown.

```python
import foghttp

async with foghttp.AsyncClient(
    lifecycle_debug=foghttp.AsyncLifecycleDebugConfig(strict=True),
) as client:
    response = await client.get("https://api.example.com/users")
    response.raise_for_status()
    client.assert_no_lifecycle_leaks()
```

`dump_lifecycle_debug()` reports redacted active operations, their age,
transport pressure and whether the client is closed. Buffered operations stay
visible until they return or fail. Streamed operations stay visible until EOF,
close or failure. A debug-enabled unclosed client includes this context in its
resource warning.

Strict mode closes resources and then raises `LifecycleError` if shutdown
started with debug-visible work outstanding. On exceptional context exit the
original exception takes precedence. With debugging disabled, the assertion
can still detect transport pressure, but Python request handles are not
tracked.

## Sharing Clients

A synchronous `Client` supports sending from multiple threads. Share an
`AsyncClient` among tasks on one event loop. Give each process and each
independent async application owner its own client.

## Operational State

| Question | What to inspect |
| --- | --- |
| How many requests or connections are active? | `client.stats()`. Request slots and open sockets are counted separately. |
| Which origin is consuming capacity? | `client.dump_transport_state()["origins"]` uses normalized origins without paths or credentials. |
| Why are requests waiting? | `client.dump_pool_diagnostics()` reports queue depth, oldest wait and `blocked_by`. |
| Which proxy or tunnel is under pressure? | `client.dump_proxy_diagnostics()["endpoints"]` groups observations by proxy endpoint. |

A buffered response releases its request slot when its body finishes or aborts.
An open stream can retain a slot until its body finishes or closes. With
`decode_content=True`, HTTP EOF can already have released a reusable socket
while the stream still holds a slot and decoder memory for pending output.

Idle keep-alive sockets count toward connection caps. A positive
`Limits.idle_timeout` allows periodic cleanup, so a request for another origin
can still hit its pool timeout before capacity is released. With
`idle_timeout=0`, completed connections are not kept idle.

`connections_reused` counts assignments of existing connections, including
assignments that later fail. A body completing cleanly, a socket becoming
eligible for reuse and an actual later reuse are distinct events. Hyper may
replace an idle connection or recover an unstarted request internally. Its
recovery does not count as a FogHTTP retry. Snapshots are diagnostic
observations. `snapshot_sequence` orders them within a transport lifetime
and is zero before transport creation. Per-origin history can be pruned. See
[Telemetry](./telemetry.md), [Proxy diagnostics](./proxies.md) and
[Pool timeout](./timeouts.md#pool-timeout) for individual fields and limits.

## Current Boundaries

These connection and idle-pool counters describe HTTP/1.1. For the lifetime
of an individual response or upload provider, see
[Response streaming](./streaming.md) and [Upload ownership](./upload-types.md#ownership-and-cleanup).
