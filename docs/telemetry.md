# Telemetry Contract

| Data | Use |
| --- | --- |
| Request rates, pool pressure or memory use | `client.stats()` or the [Prometheus adapter](./prometheus.md) |
| A trace for each logical request | `tracing=OpenTelemetryTracing(...)` |
| Typed lifecycle events or structured debug logs | `telemetry=TelemetryConfig(sink=...)` |
| Information about one target, a queue or a proxy | `dump_transport_state()`, `dump_pool_diagnostics()` or `dump_proxy_diagnostics()` |

## OpenTelemetry Tracing

### Installation and API

Install `foghttp[opentelemetry]`. Configure the tracer provider for your
application. The extra installs the OpenTelemetry API. The application owns the
SDK, sampling, processors and exporters. Until the application supplies a
provider, the global API does not record spans.

```python
from foghttp import Client
from foghttp.opentelemetry import OpenTelemetryTracing

with Client(tracing=OpenTelemetryTracing()) as client:
    response = client.get("https://httpbin.org/get")
    response.raise_for_status()
    print(response.status_code)  # 200
```

If you supply a provider with `tracer_provider=`, FogHTTP uses this provider. With
`None`, FogHTTP uses the global provider. Synchronous and asynchronous clients can
use the same integration. The default for each client is `tracing=None`. You can
enable spans and event hooks independently.

For local console output, install a compatible `opentelemetry-sdk`. Use the
[console example](../examples/README.md#examples-and-results).

### Span lifetime and parent context

FogHTTP starts one `CLIENT` span for each logical request. Retries, redirects
and authentication resends use the same span. `build_request()` does not
start a span. A stream starts a span only when you enter its context.

| Operation | Span completion |
| --- | --- |
| Buffered | The transport returns the buffered response after applicable decoding. The span does not include subsequent calls to `json()` and `raise_for_status()`. |
| Streaming | The transport returns the stream response. FogHTTP completes the span before it sends `response_headers_received` and before the application reads the body. |
| Error or cancellation before a response | FogHTTP completes the span before it sends the error events. |

The span includes the time for the `on_response_headers` policy hook. FogHTTP does
not make the request span active.

The thread or task context at execution (or stream entry) supplies the parent. If
an inline telemetry hook starts a request with the same active parent, the two
spans are siblings. Subsequent failures in hooks or stream bodies cannot change a
completed span. Before you stop the tracer provider, wait for all active requests
to complete.

### Attributes and privacy

The instrumentation scope is `foghttp` with the installed package version and
schema `https://opentelemetry.io/schemas/1.44.0`. At the start, a span has
`server.address`, `server.port`, `url.scheme`, `http.request.method` and
`foghttp.request.mode` (`buffered` or `stream`). At the end, it can also have
`http.response.status_code` and `error.type`. The initial target and method in the
span do not change during redirects.

The span name is the known method or `HTTP` for unknown methods (`_OTHER` in the
attribute). At construction, `OTEL_INSTRUMENTATION_HTTP_KNOWN_METHODS` can replace
`HTTP_METHODS` with a comma-separated list of case-sensitive tokens. For empty or
incorrect tokens, FogHTTP raises `ConfigurationError`.

Exporters get the host and port. FogHTTP does not include full URLs, paths,
queries, credentials, headers, bodies, extension data, exception messages or stack
traces. The attribute set does not include the standard `url.full`. SDK resources
and other instrumentation can add data.

### Status and errors

For a recording span, HTTP status codes 400 thru 599 set the span status to
`ERROR`. FogHTTP uses the decimal status code for `error.type`. Other status codes
keep the span status at `UNSET`.

Before a response, an ordinary exception sets `ERROR`. For `error.type`, FogHTTP
selects the first applicable class in this sequence. The classes are
`ConnectTimeout`, `ReadTimeout`, `WriteTimeout`, `PoolTimeout`, `TimeoutError`,
`ResponseBodyTooLargeError`, `ResponseBodyBudgetExceededError`,
`ResponseDecodingError`, `SSRFError`, `NetworkError`, `ClientClosedError`,
`ConfigurationError`, `RequestError`, `ResponseError`, `LifecycleError` and
`FogHTTPError`. Other ordinary exceptions use `_OTHER`. Cancellation,
`KeyboardInterrupt`, `SystemExit` and `GeneratorExit` keep `UNSET` without an
error type.

### Propagation, SDK ownership and failures

FogHTTP makes local spans. It does not inject or extract `traceparent`, baggage or
vendor headers. FogHTTP uses the usual authentication and redirect rules for
headers that you supply. Configure propagation and sensitive host filters in the
application.

The application flushes and stops the SDK. Processors can run inline. Do not block
the request thread. Do not use the same client for exports.

FogHTTP gives configuration errors before network operations start. At runtime,
ordinary SDK exceptions do not change the HTTP result. FogHTTP gives a maximum of
one safe diagnostic for each integration. If the SDK cannot complete a span,
FogHTTP does not try again. Control exceptions propagate unless a primary error is
in progress.

## Event Hooks

To get immutable lifecycle events, enable one sink for each client. The default
client makes no events. This example records completed requests with only the
normalized origin, status and result.

```python
import logging

from foghttp import Client, TelemetryConfig, TelemetryEvent, TelemetryEventType

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class RequestLog:
    def emit(self, event: TelemetryEvent) -> None:
        if event.event_type == TelemetryEventType.REQUEST_FINISHED:
            logger.info("%s %s %s", event.origin, event.status_code, event.outcome)


with Client(telemetry=TelemetryConfig(sink=RequestLog(), on_hook_error="warn")) as client:
    client.get("https://httpbin.org/get").raise_for_status()
```

Callbacks run inline on the request thread or async event loop. Concurrent
synchronous requests can call the same sink at the same time. Keep sinks fast and
thread-safe. An exporter can enqueue work for a different worker. If a reentrant
synchronous `close()` must wait for the same request or event delivery, it raises
`LifecycleError`. [Sync close semantics](./lifecycle.md#sync-close-semantics)

`on_hook_error="raise"` (default) raises `TelemetryHookError` from the sink
exception. `"warn"` gives a `RuntimeWarning` and `"ignore"` suppresses the
exception. Cleanup keeps a primary request error or cancellation. Event URLs keep
paths and query components that the redaction policy does not remove. Do not put
these URLs in log fields or metric labels without access controls.

With `on_hook_error="raise"`, a sink exception during `request_started` causes
`TelemetryHookError`. If the span records data, FogHTTP sets `ERROR` and
`error.type="FogHTTPError"`. The span has no `http.response.status_code`. FogHTTP
does not send `request_finished` for this error. If a sink error occurs during
`response_headers_received`, the completed span keeps the HTTP result.

| field | meaning |
| --- | --- |
| `schema_version` | Version of the structure of telemetry events. The current version is `4`. |
| `event_sequence` | Monotonic Python sequence in the event dispatcher of this client. |
| `observed_at_ns` | Monotonic observation time. The timer does not use the Unix epoch. |
| `request_id` | Client-local ID for request events. Other events use `None`. |
| `mode` | `buffered` or `stream` for request-scoped events. |
| `method`, `origin`, `redacted_url` | `redacted_url` can contain the path and query values that the redaction policy does not remove. |
| `status_code`, `elapsed_ns`, `redirect_hop` | Response or redirect data if applicable. For buffered responses, `elapsed_ns` includes body processing. For streams, it gives the time to response headers. Other events can give the time to a retry decision or the time for a transport phase. For stream completion events, the value is always `None`. |
| `body_elapsed_ns` | Time for the stream body on a monotonic clock on `response_body_finished`. For other events and buffered requests, the value is `None`. |
| `request_elapsed_ns` | Time for the stream request on a monotonic clock on `request_finished`. For other events and buffered requests, the value is `None`. |
| `response_body_bytes` | For buffered responses, the count is `len(response.content)`. For unknown codings, `response.content` can contain encoded bytes. Streams count bytes before text or line buffering. FogHTTP counts encoded bytes unless you set `decode_content=True`. Completion events include the count for a buffered response or a stream that stopped. For failures before this point, the value is `None`. |
| `retry_attempts` | Retry attempts that started. The `request_finished` event includes this count if a completed `RetryTrace` is available. After cancellation, the value can be `None`. |
| `timeout_phase` | `TimeoutDiagnostic.phase` on terminal timeout events with diagnostics. For other events, the value is `None`. |
| `retry_attempt`, `retry_decision`, `retry_reason`, `retry_backoff_ns` | Data about decisions from the optional retry policy. Attempts start at `1`. Backoff is in nanoseconds. |
| `outcome`, `error_type` | Completion outcome and name of the public error class when applicable. |

### Streaming duration semantics

The `request_elapsed_ns` timer starts when FogHTTP makes the request context. The
`body_elapsed_ns` timer starts after the sink gets `response_headers_received`.
FogHTTP stops the two timers before it sends the completion events. The times
include application pauses and backpressure after stream handoff. Their difference
includes inline callbacks.

After byte EOF, a close, an application exception or cancellation cannot change
the outcome.

| Terminal state | Event outcome |
| --- | --- |
| Clean EOF | `success` |
| Explicit close, exit before EOF or ordinary application exception in the stream block | `closed` |
| Canceled body read or cancellation that propagates from the async stream block | `cancelled` with `CancelledError` |
| Read timeout, body transport failure, content decoding error, more decoded bytes than the permitted maximum for a layer or a byte counter overflow | `error` with the public exception type |

Before byte EOF, a text decoding error or a line length error closes the
stream with the outcome `closed`. After byte EOF, the outcome stays `success`.

For a transport error after `request_started` but before handoff, only
`request_finished` gives the request duration. There is no
`response_body_finished`. If a telemetry exception prevents handoff after the
transport returns a response, FogHTTP closes the response. It sends no completion
events.

With `decode_content=True`, the native reader can record an error before
Python receives it. A subsequent close or cancellation keeps the `error`
outcome and the recorded error type.

An explicit close before the first read includes a body duration. At byte EOF,
FogHTTP sends the completion events before `decoder.decode(b"", final=True)`.
FogHTTP uses the sink error policy at EOF and when you close the stream. An
exception in `response_body_finished` can stop delivery of `request_finished`.

## Structured debug logging

`StructuredLoggingTelemetrySink` sends connection lifecycle, redirect, retry and
terminal timeout events to the standard logger `foghttp.lifecycle`. Enable DEBUG
for this logger. Attach an application handler.

```python
import logging

from foghttp import Client, StructuredLoggingTelemetrySink, TelemetryConfig

logging.basicConfig(level=logging.INFO)
logging.getLogger("foghttp.lifecycle").setLevel(logging.DEBUG)

with Client(telemetry=TelemetryConfig(sink=StructuredLoggingTelemetrySink())) as client:
    client.get("https://httpbin.org/get").raise_for_status()
```

Log records contain these `extra` fields. Fields that are not applicable have the
value `None`. For the URL, FogHTTP includes only the normalized origin.

| field | meaning |
| --- | --- |
| `foghttp_event_type` | Name of the typed lifecycle event. |
| `foghttp_schema_version` | Schema version for telemetry events. |
| `foghttp_event_sequence`, `foghttp_observed_at_ns` | Client-local ordering and monotonic observation time. |
| `foghttp_request_id`, `foghttp_mode`, `foghttp_method` | Request correlation fields when applicable. |
| `foghttp_origin` | Normalized scheme and host, with the port only if it is different from the default port. |
| `foghttp_status_code`, `foghttp_elapsed_ns`, `foghttp_redirect_hop` | Response or lifecycle phase context when applicable. |
| `foghttp_retry_attempt`, `foghttp_retry_decision`, `foghttp_retry_reason`, `foghttp_retry_backoff_ns` | Retry decision context. |
| `foghttp_outcome`, `foghttp_error_type`, `foghttp_timeout_phase` | Terminal outcome and typed error/timeout context. |

Pool and connection events start in a native journal with a limit of 4,096
records. Python drains events for the applicable request and pending client events
at request and stream boundaries. Client close drains the remaining events. At
close, FogHTTP reports overflow with the hook error policy.

FogHTTP keeps a client-level `raise` error until close. Thus, a different request
can continue. During cleanup for a primary error, FogHTTP can also keep a warning
that became an exception until close. FogHTTP gives the first pending error for
the client.

| event | scope and fields |
| --- | --- |
| `pool_acquire_started` | Request-scoped marker with `elapsed_ns` and `outcome` set to `None`. |
| `pool_acquire_finished` | Request-scoped completion with acquire duration and `success`, `error`, or `cancelled` outcome. |
| `connection_opened` | The client opened a physical connection. The time includes the wait for connection capacity. Hyper can start a connection attempt while a pooled connection is available. Thus, this event has no request owner. |
| `connection_open_failed` | The client could not open a physical connection, or cancellation stopped the operation. The event includes the time and error data. |
| `connection_reused` | Request event when Hyper assigns a connection for reuse, before the client gets the response headers. |
| `connection_aborted` | Request-scoped outcome. Explicit close uses `closed`, cancellation uses `cancelled` with `CancelledError`, and failures use `error` with a public category. |
| `connection_closed` | The client records this event when a connection closes. `request_id`, `mode`, `method` and `redirect_hop` are `None`. The origin stays available. |

Native `elapsed_ns` measures the transport phase. Python assigns `observed_at_ns`
and `event_sequence` on delivery. Concurrent callbacks can run out of sequence.
Use `request_id` to correlate one request.

## Snapshot Metadata

`stats()` and all three diagnostic snapshots use schema version 4. All snapshots
for one client transport share `snapshot_sequence`. Before transport startup, the
sequence is zero. Transport snapshots start at one. The sequence stops at the
maximum value for an unsigned 64-bit integer. Concurrent callers can get results
in a different sequence from the source.

## Guarantees

`stats()` gives aggregate counters and current gauges from the transport. To
select a rate or a saturation threshold, use the field type.

| field group | type | alert/export guidance |
| --- | --- | --- |
| `schema_version`, `snapshot_sequence` | schema marker, monotonic sequence | Use for parser compatibility and observation sequence. |
| `total_requests`, `failed_requests` | cumulative counters | If you close a stream before EOF and abort the body, `failed_requests` increases. The [Prometheus sink](./prometheus.md#metric-contract) does not count `closed` as a failure. |
| `pool_acquire_attempts`, `pool_acquire_immediate`, `pool_acquire_waited`, `pool_acquire_timeouts` | cumulative counters | Use for rates and pressure indicators. |
| `pool_acquire_wait_time_total_ns`, `pool_acquire_wait_time_max_ns`, `pool_acquire_wait_time_last_ns` | cumulative total, max sample, last sample | Use the total for aggregate wait and the maximum for peak wait. Use the last sample only for diagnosis. |
| `connection_acquire_attempts`, `connection_acquire_immediate`, `connection_acquire_waited`, `connection_acquire_timeouts` | cumulative counters | Use for pressure indicators at the physical connection limit. |
| `connection_acquire_wait_time_total_ns`, `connection_acquire_wait_time_max_ns`, `connection_acquire_wait_time_last_ns` | cumulative total, max sample, last sample | Use the same rules as for request slots. These times are for physical connection limits. |
| `response_body_reuse_eligible`, `response_body_closed`, `response_body_aborted` | cumulative counters | Use for lifecycle rates and regression alerts. |
| `connections_opened`, `connections_open_failed`, `connections_closed`, `connections_reused`, `connections_aborted`, `idle_timeout_evictions` | cumulative counters | Use for connection lifecycle rates. |
| `active_requests`, `pending_requests`, `active_connections`, `idle_connections`, `buffered_response_bytes` | current gauges | Use for capacity and saturation alerts. |
| `peak_pending_requests`, `buffered_response_budget_rejections` | peak gauge, cumulative counter | Use for pressure and memory budget alerts. |
| `stream_decoder_reserved_bytes` | current client-wide gauge | Decoder reservations for the client. This includes output in memory after EOF. Monitor RSS independently. |

## Exporter Rules

Use cumulative counters for rates and current gauges for saturation. Set a limit
for origin labels. Do not include paths. The optional
[Prometheus adapters](./prometheus.md) use aggregate statistics and typed events.
The age of a pending waiter or the last wait gives one diagnostic value. A latency
distribution is necessary for percentiles.

## Practical Guidance

| During an incident, examine | Data |
| --- | --- |
| `dump_transport_state()` | Aggregate activity and activity for each target. `last_used_at_ns` and `last_activity_at_ns` are relative to this transport. If the origin has no monitored idle connections, `idle_age_ns` is zero. FogHTTP can remove idle origins. |
| `dump_pool_diagnostics()` | Pending waiters, the longest wait for a pending request and queue fullness. FogHTTP uses the causes that it recorded at queue admission to set `blocked_by`. |
| `dump_proxy_diagnostics()` | Connections and CONNECT tunnels for each proxy endpoint. The endpoint keys do not include credentials. For target capacity, use the origin data. [Proxy diagnostics](./proxies.md#proxy-endpoint-diagnostics) |

The transport can change between snapshots. A sequence number does not give
transaction-level consistency.
