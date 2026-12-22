# PyO3 Boundary Notes

Use this guide when you change native requests, Python callbacks or streaming in
[src/py/client](../src/py/client/). For the public client contract, refer to
[Client lifecycle](./lifecycle.md).

## Core Rules

| Operation | Required ownership and scheduling |
| --- | --- |
| Blocking Rust/Tokio work | Release the GIL with `py.detach(...)` for synchronous `runtime.block_on(...)` waits. Keep blocking shutdown off the event loop thread. |
| Python objects with a Rust mutex | Move the handle out or copy a Rust reference. Drop the guard. Then, attach to Python. Python access can occur when you bind, clone Python references, import modules, make objects or call or schedule callbacks. |
| Completion or cancellation of an asyncio future | Make the future on its event loop. From a Tokio worker, schedule delivery with `loop.call_soon_threadsafe(...)`. If close and completion occur at the same time, only one can change the state. |
| Request or stream shutdown | Collect active handles with the registry lock. Release the lock. Then, abort tasks or schedule cancellation. Release each permit one time. Update each counter one time. |

After a `loop.call_soon_threadsafe(...)` error, do this check without Rust locks.
If `type(error) is RuntimeError and loop.is_closed() and future.cancelled()`,
discard the notification. Send all other delivery errors to `sys.unraisablehook`.

## Core Error Boundary

`src/core` returns Rust errors. Header validation keeps the concrete
`hyper::http::Error` source. `ResponseBodyError` keeps decoder failures and
identifies size errors for one response or aggregate budget exhaustion. The Python
API raises `RequestError` for incorrect buffered content. The transport classifies
network errors before response headers to find which requests can have a retry.
Core error tests run without a Python attachment.

## Buffered Content Decoding

The transport releases the connection after it reads the encoded body. A different
request can use this connection during decoding. A subsequent decoder error must
not abort this connection.

The request task owns the decoder, intermediate bytes and reservations. Before
codec initialization, it gets a decoder slot on its runtime. Identity and opaque
bodies do not use a slot. The initial total deadline includes the slot wait, each
decoding layer and the raw deflate fallback.

Use bounded steps without the GIL or state locks. Yield between steps. Examine the
deadline before you return the result. Cancellation drops the task and its
reservations. It cannot stop a codec call in progress. Refer to
[Decoding limits and errors](./limitations.md#buffered-content-decoding).

If `decoder.step()` and the next check of the total deadline return `Ok`, the
decoding future returns `Pending`. This includes the last codec step. A buffered
async request with one gzip layer on a multi-worker runtime can immediately wake
itself between steps. The submission must qualify for acceleration. After the
header policy and before the body read, the client must have only this active
request.

Each thread uses weak references to keep information about its last submission of
a buffered async request. If the last submission on this thread has a pending
native request on the same loop, FogHTTP uses standard scheduling. The next
submission on this loop also uses standard scheduling. This rule includes
different clients and runtimes that share a loop. The native request can complete
before the loop sends the result to the Python future.

Unless a new overlap occurs, the scheduling hint expires after one subsequent
submission. A change of loop or process starts a new history. Loops without weak
references use standard scheduling.

After each step, an accelerated decoder examines the number of buffered decoders
with slots on its runtime. The count includes all clients and codecs. If a
different decoder has a slot, use `yield_now` for this step and all subsequent
steps of the body.

The count is a scheduling hint. A short overlap can occur between checks. The
count does not include requests in the queue or bodies that bypass decoding. When
the decoder drops the permit, it decreases the count before it returns the slot.
This includes cancellation.

During acceleration, each fourth step and the last step use `yield_now` to let the
runtime process I/O and timers. Other buffered requests use `yield_now` after each
step. The work in each step and the streaming reads do not change.

## Upload Byte Ownership

The `RawClient` that gets a raw upload body must own it. The client has an
aggregate budget. Each logical upload also has one byte account for all retry
attempts. Standalone raw bodies have a private budget for channel operations.
Reserve queue space and bytes **before** you copy the data. A reservation stays
with the last `Bytes` owner across clones, slices and transport handoff.

- **Startup.** The start callback runs before the transport reads bytes. Inline
  sends can complete if capacity is available. If an inline send must wait,
  FogHTTP closes the attempt with `FogHttpLifecycleError` before transmission.
  This also occurs if the callback catches the error. For a producer that must
  wait, start a feeder.
- **Backpressure.** Blocking sends divide large chunks into fragments. The atomic
  operations `send_nowait` and `send_final_nowait` accept one bounded fragment or
  return `False`. The async feeder uses `send_part_nowait` with the initial bytes.
  It increases its offset only for the bytes that the operation accepts. Only the
  last fragment can complete the attempt.
- **Completion.** With no remaining bytes, `send_part_nowait` returns zero and
  keeps the attempt open, also with `final=True`. To complete an upload without
  more bytes, use `send_final(b"")` or `send_final_nowait(b"")`. Make sure that
  the operation returns `True`.

- **Cleanup.** Close drops queued data and wakes waiters. This also occurs after
  producer completion or failure. Call readiness callbacks without the queue and
  budget locks. For a response during upload, remove the connection from the pool
  **before** Python closes the producer. The response guard keeps ownership of the
  remaining body and the last abort.

These budgets are for native streaming fragments. Caller input, Python snapshots,
buffered request bodies and internal transport copies have different lifetimes.
[Upload limits](./timeouts.md#upload-byte-limits)

## Streaming Rules

Synchronous reads release the GIL while they wait for a chunk. After asynchronous
reads release the Rust locks, they schedule delivery on the applicable loop.
Identify clean EOF, manual close, timeout, transport failure, cancellation and
client shutdown independently. After a partial read or a read error, do not return
a poisoned connection to the pool. For measurements of the cost to copy a chunk
into Python, refer to the
[download boundary experiment](./streaming-boundary-measurements.md).

<a id="streaming-redirect-history-ownership"></a>

## Ownership of redirect history for streams

`RawStreamResponse.take_history()` transfers buffered history and reservations one
time. The history getter returns a copy without a transfer. After conversion,
public history keeps its bytes and metadata after EOF and close. Release each
reservation after you give Python the public bytes.

If a conversion error occurs, close the last stream. Release all transferred
reservations. This includes reservations for nested history entries. Propagate the
initial exception. A traceback must not keep the reservations active.

The native stream continues to own body reads, decoding, the permit and
cancellation. Retry traces capture redirect hops before transfer. Stream telemetry
uses the hop in `StreamState`.

<a id="internal-requestresponse-policy-seam"></a>

## Internal policy for requests and responses

[Core policy](../src/core/policy/) owns decisions. The transport owns sockets,
permits and response bodies. The optional bridge for PyO3 hooks gets immutable
snapshots. The default policy uses no Python callbacks or hook snapshots.

1. Before you send the request, select direct or proxy transport for the
   normalized URL.
2. At response headers, `RequestState::on_response_headers` first examines the
   redirect and then calls the `on_response_headers` hook. If the hook completes
   without error and there is no redirect, select retry or return. For a retry,
   drain the response. Then, record the retry decision. Wait for the retry
   interval. If the wait completes without error or cancellation, start the next
   attempt.
3. After you read a redirect body, examine the hop limit, replayability and
   environment proxy restrictions. Call `after_response_body`. If the hook
   completes without error, use the redirect policy to set the URL, method,
   headers and body.
4. If the policy rejects a status retry, buffered requests complete the attempt
   after body processing. Streaming requests complete it before Python gets the
   response.

Eligible network failures occur before headers. Timeouts, local provider
errors and connection-acquire failures have different classifications.
Policy diagnostics can include a normalized origin. Keep userinfo, paths,
query parameters and fragments private.

The bridge resolves callbacks at raw client creation and rejects return values
other than `None`. A synchronous close in a callback can cause a deadlock if it
waits for this request or telemetry drain. To prevent this, FogHTTP raises
`LifecycleError` before shutdown starts. This includes events from subsequent
stream reads. After shutdown, a `connection_closed` callback can call `close()`
again. [Public hook contract](./policy-hooks.md)

## Review Checklist

- Identify the owner of each Python reference, future, permit and byte
  reservation.
- Trace success, cancellation and close through the same locks. Make sure that a
  late completion cannot complete a future, release a permit or record metrics two
  times.
- Include blocked reads, timeouts and close before EOF in synchronous and
  asynchronous tests. Make sure that the event loop and other Python threads can
  continue.

<a id="current-audit-scope"></a>

## Regression Coverage

[Boundary tests](../tests/pyo3_boundary/) include GIL progress and asyncio future
delivery. Integration tests include [cancellation](../tests/client_cancellation/),
[client shutdown](../tests/client_lifecycle/) and
[streaming](../tests/client_streaming/). Keep tests of the native state machine
adjacent to the Rust implementation.
