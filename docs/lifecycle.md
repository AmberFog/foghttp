# Client Lifecycle

Use one client for each application owner. Use that client for related requests.
When the owner stops, close the client. Use a context manager for a script or for
the application lifespan. An open client can use connections again.

**Async**

```python
import asyncio

import foghttp


async def main() -> None:
    async with foghttp.AsyncClient(base_url="https://httpbin.org") as client:
        response = await client.get("/get")
        response.raise_for_status()
        print(response.status_code)  # 200


asyncio.run(main())
```

**Sync**

```python
import foghttp

with foghttp.Client(base_url="https://httpbin.org") as client:
    response = client.get("/get")
    response.raise_for_status()
    print(response.status_code)  # 200
```

## Explicit Client Ownership

Each client owns its transport, pool, request and stream state, limits,
diagnostics and optional cookie jar. FogHTTP sends requests through client
instances. Clients can share runtime workers. Each client manages its connections,
credentials, configuration and shutdown independently.

<details>
<summary>Requirements for client helpers</summary>

A helper that borrows a client must let the caller use it again after success or
failure. A helper that makes a client for one call must use
`runtime="dedicated", runtime_workers=1`. Buffered helpers close that client
before they return.

Streaming helpers give the caller a context manager for each ownership model.
After a context entry error or at context exit, release the response first. Then,
close the client if the helper made it.

Do not keep client or request state between calls that own their clients. Each
call starts a transport and a worker. These calls cannot share a connection pool.

Do tests for the applicable synchronous and asynchronous paths. Include success,
errors, timeouts, cancellation, partial reads, context entry errors and the end of
all operations. Make sure that the caller can use a borrowed client again. Make
sure that a helper that owns a client starts one worker and no shared runtime.
Obey this rule also if you set `FOGHTTP_RUNTIME_WORKERS`.

Release each blocked callback. Before you do a leak check, let the native task
process the cancellation.

A process-global client or shared pool makes a new design decision necessary.
Include isolation, credentials, limits, process and event loop ownership,
telemetry and shutdown.

</details>

## Lazy Transport Creation

FogHTTP makes the transport when it starts transport execution for the initial
request. Client creation, context entry and `build_request()` open no sockets. A
stream context opens no sockets before entry. Diagnostic calls and shutdown before
the initial request open no sockets. Before the initial send, diagnostics show
zero pressure and empty origin and proxy registries.

## Runtime Ownership

With the default configuration, the shared Tokio runtime starts when a shared
client first uses the transport. FogHTTP uses process parallelism to select a
maximum of 16 workers. If the parallelism is unknown, FogHTTP uses four workers.
After you close a client, other synchronous and asynchronous clients in the
process can use the runtime.

To change this count, set `FOGHTTP_SHARED_RUNTIME_WORKERS` before you start the
process (for example, `FOGHTTP_SHARED_RUNTIME_WORKERS=4 python app.py`). Use an
integer from 1 thru 32 in ASCII digits without signs or whitespace. This count
also sets the maximum number of active
[buffered decoders](./timeouts.md#buffered-body-limit) for all clients on this
runtime. Values of more than 16 can cause FogHTTP to use more CPU time and memory
than the automatic configuration.

When you adjust this setting, measure throughput and latency for small requests at
the same time as large responses. Each client has its
[request limits](./timeouts.md#pool-timeout). If the pending queue is full,
FogHTTP immediately raises `PoolTimeout` for a new request that must wait. Examine
`client.dump_pool_diagnostics()`. Set a maximum number of concurrent requests.

FogHTTP reads this variable at shared runtime creation with all values of
`trust_env`. An incorrect value causes `ConfigurationError` at initial transport
use. You can correct the value and retry. After the runtime starts, changes have
no effect in that process. This includes the time after all clients close. After
`fork()`, a new client uses the setting in the child process.

For a dedicated runtime with four workers, use
`Client(runtime="dedicated", runtime_workers=4)`. If you do not set `runtime`,
`runtime_workers` or `FOGHTTP_RUNTIME_WORKERS` selects a dedicated runtime.
Dedicated runtimes ignore `FOGHTTP_SHARED_RUNTIME_WORKERS`. If you set
`runtime="shared"`, FogHTTP ignores `FOGHTTP_RUNTIME_WORKERS`. You cannot use
`runtime_workers` with `runtime="shared"`.

After `fork()`, make a new client in the child process. Do this also if the parent
client sent no requests. Inherited clients reject transport and diagnostic
operations with `LifecycleError`. The child cannot read inherited open streams. If
you close an inherited client or stream in the child, FogHTTP discards the
inherited copy. The parent keeps its resources.

## Manual Close

If the application manages shutdown, call `client.close()` or
`await client.aclose()` in a `finally` block. The two methods are idempotent. If
Python finalizes an open client in the process that made it, FogHTTP can give an
`UnclosedClientError` resource warning.

## Closed Client Behavior

When shutdown starts, new sends, stream entries, `stats()` and the transport, pool
and proxy diagnostic methods raise `ClientClosedError`. You cannot open a closed
client again. You can use `build_request()` because it only makes a request
object.

## Sync Close Semantics

`Client.close()` waits for synchronous sends and stream entries that the client
accepted before shutdown. It then closes the transport and aborts open streams.
Concurrent calls to `close()` wait for transport shutdown. They can return
before the initial caller completes telemetry delivery.
Set timeouts for requests that can stall.

If a callback must wait for its own request or event delivery, `close()` raises
`LifecycleError` before shutdown starts. Close the client from its owner.

## Async Close And Cancellation

If you cancel a request task, the transport receives a cancellation request.
`AsyncClient.aclose()` cancels tracked requests and aborts open streams for
**all** users of that client.

Cancellation is cooperative. A synchronous authentication or policy callback in
progress can continue after task cancellation and after `aclose()`. Keep these
callbacks short. Before you do a check for active operations, let the callback
return and the native task process cancellation.

<a id="async-lifecycle-debug-mode"></a>

## Debug mode for async clients

Enable strict lifecycle diagnostics to find requests that stay open at shutdown.

```python
import asyncio

import foghttp


async def main() -> None:
    async with foghttp.AsyncClient(
        lifecycle_debug=foghttp.AsyncLifecycleDebugConfig(strict=True),
    ) as client:
        response = await client.get("https://httpbin.org/get")
        response.raise_for_status()
        client.assert_no_lifecycle_leaks()
        print(response.status_code)  # 200


asyncio.run(main())
```

`dump_lifecycle_debug()` shows active operations with redacted URLs, their age,
transport pressure and the client shutdown state. The snapshot shows buffered
operations until they return or cause an error. It shows streaming operations
until EOF, close or failure. With diagnostics on, the resource warning shows the
number of active requests and data for a maximum of 10 requests.

If the snapshot showed active operations at the start of shutdown, strict mode
closes resources and then raises `LifecycleError`. If an exception caused context
exit, FogHTTP keeps this exception. With diagnostics off, the assertion can find
transport pressure, but FogHTTP does not monitor Python request handles.

## Sharing Clients

A synchronous `Client` can send requests from more than one thread. Share an
`AsyncClient` between tasks on one event loop. Use a different client for each
process. If async applications operate independently, each application owner must
use a different client.

## Operational State

| Question | Diagnostic |
| --- | --- |
| How many requests or connections are active? | `client.stats()`. FogHTTP counts request slots and open sockets independently. |
| Which origin uses capacity? | `client.dump_transport_state()["origins"]` uses normalized origins without paths or credentials. |
| Why must requests wait? | `client.dump_pool_diagnostics()` shows queue depth, the longest elapsed time for a pending request and `blocked_by`. |
| Which proxy or tunnel uses capacity? | `client.dump_proxy_diagnostics()["endpoints"]` gives data for each proxy endpoint. |

A buffered response releases its slot when the operation stops. An open stream can
hold a request slot until EOF or close. At HTTP EOF, FogHTTP can release the
connection for reuse. With `decode_content=True`, the stream can then hold a
request slot and decoder memory. A subsequent content decoding error can increase
`failed_requests` without a change to `response_body_aborted`.

Connection limits include idle keep-alive sockets. If `Limits.idle_timeout` is
positive, cleanup occurs at intervals. A pool timeout for a different origin can
occur before cleanup releases capacity. With `idle_timeout=0`, FogHTTP does not
keep idle connections.

`connections_reused` counts assignments of connections that the transport can use
again. The count includes assignments with subsequent errors. Body completion,
connection availability and connection reuse are different events. Hyper can
replace an idle connection or recover a request before transmission. This recovery
does not count as a FogHTTP retry.

Diagnostic snapshots have a `snapshot_sequence` for each transport lifetime.
Before transport creation, the value is zero. FogHTTP can remove history for an
origin. For fields and limits, refer to [Telemetry](./telemetry.md),
[Proxy diagnostics](./proxies.md) and [Pool timeout](./timeouts.md#pool-timeout).

<a id="current-boundaries"></a>

## HTTP/1.1 counters

These connection and idle pool counters are for HTTP/1.1. For the lifetime of a
response or upload provider, refer to [Response streaming](./streaming.md) and
[Upload ownership](./upload-types.md#ownership-and-cleanup).
