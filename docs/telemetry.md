# Telemetry Contract

| If you need | Use |
| --- | --- |
| Request rates, pool pressure or memory use | `client.stats()` or the [Prometheus adapter](./prometheus.md) |
| A trace for each logical request | `tracing=OpenTelemetryTracing(...)` |
| Typed lifecycle events or structured debug logs | `telemetry=TelemetryConfig(sink=...)` |
| Details about one target, a queue or a proxy | `dump_transport_state()`, `dump_pool_diagnostics()` or `dump_proxy_diagnostics()` |

## OpenTelemetry Tracing

### Installation and API

Install `foghttp[opentelemetry]` and configure your application's tracer
provider. The extra installs the OpenTelemetry API. The application owns the
SDK, sampling, processors and exporters. With no provider, the global API
acts as a no-op until the application supplies one.

```python
from foghttp import Client
from foghttp.opentelemetry import OpenTelemetryTracing

with Client(tracing=OpenTelemetryTracing()) as client:
    response = client.get("https://api.example.com/items")
```

An explicit `tracer_provider=` overrides the global provider. The same
integration can be shared by sync and async clients. Both default to
`tracing=None`. Creating spans and enabling event hooks are independent
options. To see local console output, install a compatible
`opentelemetry-sdk` and run the [console example](../examples/opentelemetry_tracing.py).

### Span lifetime and parent context

FogHTTP starts one `CLIENT` span when a request executes. Retries, redirects
and auth resends share that span. Building a request or creating an unentered
stream context starts no span.

| Operation | Span ends |
| --- | --- |
| Buffered | When the transport returns a buffered and decoded response. Later calls to `json()` and `raise_for_status()` are outside the span. |
| Streaming | When the transport returns the response head, before response-header hooks and body consumption. |
| Failure or cancellation before a response | When the request unwinds, before secondary error hooks. |

The current thread/task context at execution (or stream entry) supplies the
parent. FogHTTP leaves that parent active, so a nested request from a Python
hook ordinarily creates a sibling span. Subsequent hook or stream-body
failures cannot change an ended span. Await outstanding requests before
shutting down an application tracer provider.

### Attributes and privacy

The instrumentation scope is `foghttp`, versioned with the installed package,
using schema `https://opentelemetry.io/schemas/1.44.0`. At start, a span
carries the original target's `server.address`, `server.port`, `url.scheme`,
`http.request.method` and `foghttp.request.mode` (`buffered` or `stream`).
At completion it can also carry `http.response.status_code` and `error.type`.
The original target and method remain unchanged through redirects.

The span name is the known method, or `HTTP` for unknown methods
(`_OTHER` in the attribute). At construction,
`OTEL_INSTRUMENTATION_HTTP_KNOWN_METHODS` can replace `HTTP_METHODS` with
a comma-separated list of case-sensitive tokens. Empty or invalid tokens
raise `ConfigurationError`.

Host and port are visible to exporters. FogHTTP omits full URLs, paths,
queries, credentials, headers, bodies, extension data, exception messages
and stack traces. The restricted attribute set omits the standard `url.full`.
SDK resources and other instrumentation can add their own data.

### Status and errors

A returned 4xx/5xx sets status `ERROR` with the decimal status code as
`error.type`. Other returned statuses leave `UNSET`. Before a response,
an ordinary exception sets `ERROR`. FogHTTP selects the most specific of
`ConnectTimeout`, `ReadTimeout`, `WriteTimeout`, `PoolTimeout`, `TimeoutError`,
`ResponseBodyTooLargeError`, `ResponseBodyBudgetExceededError`,
`ResponseDecodingError`, `SSRFError`, `NetworkError`, `ClientClosedError`,
`ConfigurationError`, `RequestError`, `ResponseError`, `LifecycleError` or
`FogHTTPError`. Other exceptions use `_OTHER`. Cancellation, `KeyboardInterrupt`,
`SystemExit` and `GeneratorExit` leave `UNSET` without an error type.

### Propagation, SDK ownership and failures

FogHTTP creates local spans. It does not inject or extract `traceparent`,
baggage or vendor headers. Manually supplied headers follow the regular
auth and redirect rules. Configure propagation and sensitive-host filtering
in the application.

The application flushes and shuts down the SDK. Processors can run inline,
so avoid blocking or exporting through the traced client itself.
Configuration errors are reported before network work. Ordinary runtime SDK
exceptions leave the HTTP outcome intact, with at most one safe diagnostic
per integration. An end failure is not retried. Control-flow exceptions
propagate unless another primary error is already in flight.

## Event Hooks

Enable one sink per client to observe immutable lifecycle events. The
default client builds no events. This example logs completed requests using
only the normalized origin, status and outcome.

```python
import logging

from foghttp import Client, TelemetryConfig, TelemetryEvent, TelemetryEventType

logger = logging.getLogger(__name__)


class RequestLog:
    def emit(self, event: TelemetryEvent) -> None:
        if event.event_type == TelemetryEventType.REQUEST_FINISHED:
            logger.info("%s %s %s", event.origin, event.status_code, event.outcome)


with Client(telemetry=TelemetryConfig(sink=RequestLog(), on_hook_error="warn")) as client:
    client.get("https://api.example.com/items")
```

Callbacks run inline on the request thread or async event loop. Concurrent
sync requests can call the same sink at once. Keep sinks fast and thread-safe.
An exporter can enqueue work for a separate worker. Synchronous reentrant
`close()` raises `LifecycleError` if it would wait on the hook's own request
or event delivery. [Sync close semantics](./lifecycle.md#sync-close-semantics)

`on_hook_error="raise"` (default) raises `TelemetryHookError` from the sink
exception. `"warn"` emits a `RuntimeWarning` and `"ignore"` suppresses the
exception. Cleanup preserves a primary request error or cancellation. Event
URLs retain paths and query components outside the redaction policy. Avoid
using them as unrestricted log fields or metric labels.

| field | meaning |
| --- | --- |
| `schema_version` | Version of the telemetry event shape. The current version is `4`. |
| `event_sequence` | Monotonic Python-side sequence within the current client event dispatcher. |
| `observed_at_ns` | Monotonic observation timestamp, not Unix epoch. |
| `request_id` | Client-local ID on request events, otherwise `None`. |
| `mode` | `buffered` or `stream` for request-scoped events. |
| `method`, `origin`, `redacted_url` | Safe request surface when applicable. URLs are redacted before they reach the hook. |
| `status_code`, `elapsed_ns`, `redirect_hop` | Response/redirect context when applicable. `elapsed_ns` keeps its existing header- or native-phase-oriented meaning and is always `None` on stream completion events. |
| `body_elapsed_ns` | Monotonic stream-body duration on `response_body_finished`, otherwise `None` (including buffered requests). |
| `request_elapsed_ns` | Monotonic stream-request duration on `request_finished`, otherwise `None` (including buffered requests). |
| `response_body_bytes` | Bytes delivered to the final body reader. Buffered responses count decoded content. Streams count bytes before text/line buffering, encoded by default or decoded with `decode_content=True`. Completion events carry the count if a buffered response exists or a stream has terminated. Earlier failures use `None`. |
| `retry_attempts` | Additional attempts that started, recorded on `request_finished` when a completed `RetryTrace` is available. Cancellation can leave it `None`. |
| `timeout_phase` | Typed `TimeoutDiagnostic.phase` on terminal timeout events when diagnostics are available, otherwise `None`. |
| `retry_attempt`, `retry_decision`, `retry_reason`, `retry_backoff_ns` | Structured opt-in retry decision context. Attempts start at `1`. Backoff is in nanoseconds. |
| `outcome`, `error_type` | Completion outcome and public error class name when applicable. |

### Streaming duration semantics

`request_elapsed_ns` starts at request-context creation. `body_elapsed_ns`
starts at stream handoff after response-header hooks. Both end at the first
terminal state before completion hooks run. They include caller pauses and
backpressure after handoff. Their difference includes inline work, so it
cannot isolate network latency.

| Terminal state | Event outcome |
| --- | --- |
| Clean EOF | `success` |
| Explicit close, early exit or ordinary application exception in the stream block | `closed` |
| Cancelled body read or cancellation escaping the async stream block | `cancelled` with `CancelledError` |
| Read timeout or body transport failure | `error` with the public exception type |

Failure before handoff emits `request_finished` with request duration and
no `response_body_finished`. An explicit close before the first read
still has a body duration. Successful EOF and explicit close honor the sink
error policy. Byte EOF callbacks precede final text-decoder flushing.

## Structured debug logging

`StructuredLoggingTelemetrySink` emits connection lifecycle, redirect, retry
and terminal timeout events to the standard logger `foghttp.lifecycle`.
Enable DEBUG on that logger and attach an application handler.

```python
import logging

from foghttp import Client, StructuredLoggingTelemetrySink, TelemetryConfig

logging.basicConfig(level=logging.INFO)
logging.getLogger("foghttp.lifecycle").setLevel(logging.DEBUG)

with Client(telemetry=TelemetryConfig(sink=StructuredLoggingTelemetrySink())) as client:
    client.get("https://api.example.com/items")
```

Log records contain the following `extra` fields, with `None` for fields
that do not apply. Only the normalized origin is included for the URL.

| field | meaning |
| --- | --- |
| `foghttp_event_type` | Typed lifecycle event name. |
| `foghttp_schema_version` | Telemetry event schema version. |
| `foghttp_event_sequence`, `foghttp_observed_at_ns` | Client-local ordering and monotonic observation time. |
| `foghttp_request_id`, `foghttp_mode`, `foghttp_method` | Request correlation fields when applicable. |
| `foghttp_origin` | Normalized scheme, host and port. |
| `foghttp_status_code`, `foghttp_elapsed_ns`, `foghttp_redirect_hop` | Response or lifecycle phase context when applicable. |
| `foghttp_retry_attempt`, `foghttp_retry_decision`, `foghttp_retry_reason`, `foghttp_retry_backoff_ns` | Retry decision context. |
| `foghttp_outcome`, `foghttp_error_type`, `foghttp_timeout_phase` | Terminal outcome and typed error/timeout context. |

Pool and connection events originate in a bounded native journal (4,096
records). Python drains events for the owning request, plus pending
client-scoped events, at request and stream boundaries. Client close drains
the remainder. Overflow is reported at close using the hook error policy.
A client-scoped `raise` failure is deferred to close so an unrelated request
can continue. A warning promoted to an exception during primary-error cleanup
can also be deferred. The first pending client failure takes precedence.

| event | scope and fields |
| --- | --- |
| `pool_acquire_started` | Request-scoped marker with `elapsed_ns` and `outcome` set to `None`. |
| `pool_acquire_finished` | Request-scoped completion with acquire duration and `success`, `error`, or `cancelled` outcome. |
| `connection_opened` | Client-scoped successful physical connection acquisition/open with duration, including connection-cap wait. Hyper may begin a physical connection speculatively while a pooled connection is also eligible, so this event is intentionally not owned by a logical request. |
| `connection_open_failed` | Client-scoped failed or cancelled physical connection acquisition/open with duration and error context. |
| `connection_reused` | Request-scoped marker emitted when Hyper assigns an existing connection, before response headers arrive. |
| `connection_aborted` | Request-scoped outcome. Explicit close uses `closed`, cancellation uses `cancelled` with `CancelledError`, and failures use `error` with a public category. |
| `connection_closed` | Client-scoped close marker. `request_id`, `mode`, `method`, and `redirect_hop` are `None`. The origin remains available. |

Native `elapsed_ns` measures the transport phase. Python assigns
`observed_at_ns` and `event_sequence` on delivery. Concurrent callbacks may
arrive out of sequence. Use `request_id` to correlate one request.

## Snapshot Metadata

`stats()` and all three diagnostic snapshots use schema version 4.
`snapshot_sequence` is shared by all snapshots within one client transport.
A snapshot before the first transport starts has sequence zero. Real
snapshots start at one, increasing to a saturated unsigned 64-bit maximum.
The sequence orders observations at the source. Concurrent callers can
receive results in a different order.

## Guarantees

`stats()` exposes aggregate counters and current gauges from the transport.
Use the field's type when selecting a rate or a saturation threshold.

| field group | kind | alert/export guidance |
| --- | --- | --- |
| `schema_version`, `snapshot_sequence` | schema marker, monotonic sequence | Useful for parser compatibility and observation ordering. |
| `total_requests`, `failed_requests` | cumulative counters | Suitable for rates and error ratios. |
| `pool_acquire_attempts`, `pool_acquire_immediate`, `pool_acquire_waited`, `pool_acquire_timeouts` | cumulative counters | Suitable for rates and pressure indicators. |
| `pool_acquire_wait_time_total_ns`, `pool_acquire_wait_time_max_ns`, `pool_acquire_wait_time_last_ns` | cumulative total, max sample, last sample | Use the total for aggregate wait and maximum for peak wait. A single last sample is diagnostic only. |
| `connection_acquire_attempts`, `connection_acquire_immediate`, `connection_acquire_waited`, `connection_acquire_timeouts` | cumulative counters | Suitable for physical connection-limit pressure indicators. |
| `connection_acquire_wait_time_total_ns`, `connection_acquire_wait_time_max_ns`, `connection_acquire_wait_time_last_ns` | cumulative total, max sample, last sample | Same interpretation as request-slot acquire wait timing, but for physical connection caps. |
| `response_body_reuse_eligible`, `response_body_closed`, `response_body_aborted` | cumulative counters | Suitable for lifecycle rates and regression alerts. |
| `connections_opened`, `connections_open_failed`, `connections_closed`, `connections_reused`, `connections_aborted`, `idle_timeout_evictions` | cumulative counters | Suitable for connection lifecycle rates. |
| `active_requests`, `pending_requests`, `active_connections`, `idle_connections`, `buffered_response_bytes` | current gauges | Suitable for capacity and saturation alerts. |
| `peak_pending_requests`, `buffered_response_budget_rejections` | peak gauge, cumulative counter | Useful for pressure and memory-budget alerting. |
| `stream_decoder_reserved_bytes` | current client-wide gauge | Client-wide decoder reservations including output retained after EOF. Track RSS separately. |

## Exporter Rules

Use cumulative counters for rates and current gauges for saturation. Bound
origin labels explicitly and omit paths. The optional [Prometheus
adapters](./prometheus.md) use aggregate stats and typed events. A pending
waiter's age or the last observed wait is useful for diagnosis, not a
latency distribution.

## Practical Guidance

| During an incident, inspect | What it shows |
| --- | --- |
| `dump_transport_state()` | Aggregate and per-target activity. `last_used_at_ns` and legacy `last_activity_at_ns` are relative to this transport. `idle_age_ns` is zero unless the origin has tracked idle connections. Idle origins can be pruned. |
| `dump_pool_diagnostics()` | Pending waiters, oldest observed wait, queue fullness and the current blocking reason. |
| `dump_proxy_diagnostics()` | Connections and CONNECT tunnels grouped by credential-free proxy endpoint, separate from target-origin capacity. [Proxy diagnostics](./proxies.md#proxy-endpoint-diagnostics) |

The dumps are observations of a changing transport. A sequence number does
not give them transaction-level consistency.
