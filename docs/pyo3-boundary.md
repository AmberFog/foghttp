# PyO3 Boundary Notes

Use this guide when changing native requests, Python callbacks or streaming
in [src/py/client](../src/py/client/). The public client contract is in
[Client lifecycle](./lifecycle.md).

## Core Rules

| Operation | Required ownership and scheduling |
| --- | --- |
| Blocking Rust/Tokio work | Release the GIL with `py.detach(...)` around synchronous `runtime.block_on(...)` waits. Keep blocking shutdown off the event-loop thread. |
| Python objects under a Rust mutex | Move the handle out or copy a Rust-owned reference, drop the guard, then attach to Python. Binding, cloning Python references, importing, constructing objects, invoking callbacks and scheduling them can all touch Python. |
| Completing or cancelling an asyncio future | Create it on its owning loop. From a Tokio worker, schedule delivery with `loop.call_soon_threadsafe(...)`. Use a single-winner state transition when close and completion race. |
| Closing requests or streams | Collect active handles under the registry lock, release it, then abort tasks or schedule cancellation. Finish permits and counters once. |

After a `loop.call_soon_threadsafe(...)` error, do this check without Rust locks.
If `type(error) is RuntimeError and loop.is_closed() and future.cancelled()`,
discard the notification. Send all other delivery errors to `sys.unraisablehook`.

## Core Error Boundary

`src/core` returns Rust errors. Header validation retains the concrete
`hyper::http::Error` source. `ResponseBodyError` preserves decoder failures
and distinguishes per-response size from aggregate budget exhaustion.
Translate these at the binding boundary: malformed buffered content maps
to a request error, and pre-header transport failures have their own retry
classification. Core error tests run without attaching to Python.

## Buffered Content Decoding

Transport releases the connection use when the encoded body is complete.
A later decoding failure must leave a healthy, possibly reassigned connection
alone. The request task owns the decoder, intermediate bytes and reservations.
It takes a shared runtime decoder slot before creating codec state; identity
and opaque bodies bypass this gate.

Drive the core decoder in bounded steps outside the GIL and state locks.
Waiting for a slot, decoding additional layers and raw-deflate fallback all
consume the original total deadline. Yield between steps and check before
returning the result. Cancellation drops the task and its reservations.
Individual codec calls cannot be interrupted. [Decoding limits and errors](./limitations.md#buffered-content-decoding)

If `decoder.step()` and the next total deadline check return `Ok`,
the decoding future returns `Pending`. This includes the last codec step.
Buffered async requests with a single gzip layer
on a multi-worker runtime can wake themselves immediately between steps.
This applies when the current request is the client's only active request
at response headers and its submission was eligible for acceleration.

Each submitting thread remembers one previous buffered async submission
using weak references. If the previous submission used the same asyncio
loop and its native request is still pending, the current submission and
its immediate successor on that loop use ordinary scheduling. The native
request can finish before the loop delivers the result to the Python future.
This also covers separate clients and runtimes sharing a loop.
The hint expires after one successor unless a new overlap occurs. Changing
loops or processes starts a new history. Loops without weak reference
support use ordinary scheduling.

After each step, an accelerated decoder checks how many buffered decoders hold slots on its
runtime, across all clients and codecs. If it sees another decoder, it uses
`yield_now` from that step through the end of the body.

The count is a scheduling hint. A brief overlap can go unnoticed. Waiting
requests and bodies that bypass decoding do not count. Dropping the decoder
permit decrements the count before returning the slot, including on cancellation.

During acceleration, every fourth step and the final step use `yield_now` to give the
runtime opportunities to service I/O and timers. Other buffered requests
use `yield_now` after every step. Work per step and streaming reads are
unchanged.

## Upload Byte Ownership

A raw upload body must belong to the receiving `RawClient`. A logical upload
shares one byte account across retry attempts, in addition to the client's
aggregate budget. Standalone raw bodies have a private budget for channel
operations. Reserve queue space and bytes **before** copying. A reservation
stays with the final `Bytes` owner across clones, slices and transport handoff.

- **Startup.** The start callback runs before transport consumes bytes. Inline
  sends can succeed if capacity is available. A send that would wait closes
  the attempt with `FogHttpLifecycleError` before the request goes out, even
  if the callback catches it. Start a feeder for a producer that needs to wait.
- **Backpressure.** Blocking sends fragment large chunks. Whole-chunk
  `send_nowait` and `send_final_nowait` accept one bounded fragment atomically
  or return `False`. The async feeder uses `send_part_nowait` with the original
  bytes and advances its offset only by the accepted count. Only the final
  fragment can finish the attempt. An empty chunk does not signal EOF.
- **Cleanup.** Close drops queued data and wakes waiters even after producer
  completion or failure. Invoke readiness callbacks outside queue and budget
  locks. An early response to an incomplete upload excludes the connection from
  the pool **before** Python closes the producer. The response guard still owns
  its remaining body and final abort.

The budgets cover native streaming fragments. Caller input, Python snapshots,
buffered request bodies and internal transport copies have separate lifetimes.
[Upload limits](./timeouts.md#upload-byte-limits)

## Streaming Rules

Sync reads release the GIL while waiting for a chunk. Async reads arrange
delivery on the owning loop after releasing Rust locks. Distinguish clean EOF
from manual close, timeout, transport failure, cancellation and client shutdown.
A partial or failed read must never return a poisoned connection to the pool.
For the measured cost of copying a chunk into Python, see the
[download boundary experiment](./streaming-boundary-measurements.md).

## Streaming Redirect History Ownership

`RawStreamResponse.take_history()` transfers buffered history and reservations
once. The non-consuming history getter returns a copy. After conversion,
public history retains its bytes and metadata across EOF and close. Release
each reservation after handing off its public bytes. If conversion fails,
release transferred siblings and nested entries, close the final stream and
propagate the original exception even if its traceback remains live.

The native stream continues to own body reads, decoding, the permit and
cancellation. Retry traces capture redirect hops before transfer; stream
telemetry uses the hop already stored in `StreamState`.

## Internal Request/Response Policy Seam

[Core policy](../src/core/policy/) owns decisions. The transport owns sockets,
permits and response bodies. The optional PyO3 hook bridge receives immutable
snapshots. The default policy path avoids Python callbacks and hook snapshots.

1. Before sending, select direct or proxy transport for the normalized URL.
2. On response headers, `RequestState::on_response_headers` considers a
   redirect first, then invokes the `on_response_headers` hook. If the hook
   succeeds and there is no redirect, choose retry or return. For a retry,
   drain the response before recording it and starting the next attempt.
3. After consuming a redirect body, check the hop limit, replayability and
   environment proxy restrictions. Invoke `after_response_body` and, if it
   succeeds, apply the URL, method, header and body changes to the next request.
4. If a status retry is declined, buffered requests finalize that attempt
   after body processing. Streaming requests finalize it before handing the
   response to Python.

Eligible network failures occur before headers. Timeouts, local provider
errors and connection-acquire failures have different classifications.
Policy diagnostics may include a normalized origin. Keep userinfo, paths,
query parameters and fragments private.

The bridge resolves callbacks at raw client creation and rejects non-`None` returns.
Synchronous close from a callback raises `LifecycleError` before changing
shutdown state if waiting would deadlock on that request or telemetry drain.
This includes events from later stream reads. A `connection_closed` callback
after shutdown has completed may call `close()` again. [Public hook contract](./policy-hooks.md)

## Review Checklist

- Identify the owner of every Python reference, future, permit and byte reservation.
- Trace success, cancellation and close through the same locks. Verify that a
  late completion cannot finish a future, release a permit or record metrics twice.
- Exercise blocked reads, timeouts and early close in both sync and async
  tests. Check that the event loop and other Python threads can still progress.

<a id="current-audit-scope"></a>

## Regression Coverage

[Boundary tests](../tests/pyo3_boundary/) cover GIL progress and asyncio future
delivery. Integration tests exercise [cancellation](../tests/client_cancellation/),
[client shutdown](../tests/client_lifecycle/) and [streaming](../tests/client_streaming/).
Keep native state-machine tests next to the Rust implementation.
