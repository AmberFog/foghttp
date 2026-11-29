# Prometheus and OpenMetrics

Install `foghttp[prometheus]` to export request metrics from lifecycle events
and capacity metrics from `client.stats()`. Create one registry per service
process.

## Configure a registry

Create one event sink per registry. Register one stats collector with the
`stats` methods of the clients whose capacity it should sum. This example
scrapes the registry in memory during the client lifetime.

```python
from prometheus_client import CollectorRegistry, generate_latest

import foghttp
from foghttp.prometheus import PrometheusTelemetrySink, PrometheusTransportStatsCollector

registry = CollectorRegistry()
sink = PrometheusTelemetrySink(registry=registry)
telemetry = foghttp.TelemetryConfig(sink=sink, on_hook_error="warn")

with foghttp.Client(telemetry=telemetry) as client:
    collector = PrometheusTransportStatsCollector(client.stats)
    registry.register(collector)
    try:
        client.get("https://api.example.com/health")
        metrics = generate_latest(registry)
    finally:
        registry.unregister(collector)
```

For several clients, reuse the same `telemetry` and pass their bound
`stats` methods to the collector constructor together. Registering another
sink or collector with the same metric names in that registry creates a
duplicate-series error. A stats provider error fails the scrape.

Choose histogram buckets when constructing the sink. `stream_duration_buckets`
applies to both stream histograms (defaults through one hour).
`pool_wait_buckets` defaults through one minute. Supply strictly increasing,
finite nonnegative seconds. The Prometheus client adds the infinity bucket.

## Expose the registry

For a service endpoint, mount `make_asgi_app(registry=registry)` or
`make_wsgi_app(registry=registry)` from `prometheus_client`. A standalone
process can use `start_http_server(port, addr="127.0.0.1", registry=registry)`.
Protect a remotely reachable endpoint with your service's access controls.

Keep the clients alive for the duration of scraping. Stop the server and
wait for its thread to finish before unregistering the collector and closing
the clients. Scrape one registry per process. These adapters do not support
`prometheus_client` multiprocess mode.

## Metric contract

These primary metric names are the stable early-adopter contract. Official
`prometheus_client` counters may additionally expose their standard `_created`
series.

| Metric | Type and labels | Source and meaning |
| --- | --- | --- |
| `foghttp_requests_total` | counter with `method`, `origin`, `status_class`, `outcome` | Terminal `request_finished` events. HTTP 4xx/5xx responses retain `outcome="success"`. Use `status_class` to classify HTTP responses. |
| `foghttp_request_failures_total` | counter with `method`, `origin`, `status_class`, `error_class` | Requests ending in `error` or `cancelled`, including validation and policy failures after telemetry starts. Intentional stream `closed` outcomes and HTTP error statuses are not failures. |
| `foghttp_response_body_bytes_total` | counter with `method`, `origin`, `outcome` | Final-response bytes read into FogHTTP's public body-consumption pipeline. Early stream close/error contributes only bytes already read from the native stream. A failure before a buffered `Response` is constructed, including a buffered-body read failure, contributes no sample. |
| `foghttp_retry_attempts_total` | counter with `method`, `origin`, `outcome` | Additional attempts that actually began after the initial attempt. A retry selected but cancelled during backoff is not counted. |
| `foghttp_stream_request_duration_seconds` | histogram with `method`, `origin`, `outcome` | Stream-only `request_elapsed_ns`, converted to seconds. |
| `foghttp_stream_response_body_duration_seconds` | histogram with `method`, `origin`, `outcome` | Stream-only `body_elapsed_ns`, converted to seconds. |
| `foghttp_pool_acquire_wait_seconds` | histogram with `outcome` | `pool_acquire_finished.elapsed_ns`, including immediate and queued acquire completions. Lower-level event delivery is best effort when the bounded native journal overflows. |
| `foghttp_timeouts_total` | counter with `method`, `origin`, `phase` | Terminal timeouts classified as `connection_acquire`, `pool_acquire`, `request_body`, `retry_backoff`, `response_headers`, or `response_body`. Missing diagnostics use `unknown`. |
| `foghttp_retry_decisions_total` | counter with `method`, `origin`, `attempt`, `decision`, `reason` | Typed retry decision records. Attempts above 10 use `attempt="10+"`. Terminal attempts without a decision do not emit this metric. |
| `foghttp_retries_scheduled_total` | counter with `method`, `origin`, `reason` | Delivered decisions that selected another retry. It measures scheduled retries, not proof that a later attempt began after backoff. Cancellation can abort the native task before its buffered decision records reach Python, so a retry selected immediately before a cancelled backoff may be absent. |
| `foghttp_active_requests` | gauge | Sum of current `TransportStats.active_requests`. |
| `foghttp_pending_requests` | gauge | Sum of current `TransportStats.pending_requests`. |
| `foghttp_pool_acquire_timeouts_total` | counter | Cumulative request-slot acquire timeouts from `TransportStats`. |
| `foghttp_connection_acquire_timeouts_total` | counter | Cumulative physical connection-slot acquire timeouts from `TransportStats`. |
| `foghttp_active_connections` | gauge | Sum of current active physical connections. |
| `foghttp_idle_connections` | gauge | Sum of current idle pooled connections. |
| `foghttp_connections_opened_total` | counter | Cumulative physical connections opened. |
| `foghttp_connection_open_failures_total` | counter | Cumulative physical connection open failures. |
| `foghttp_connections_closed_total` | counter | Cumulative physical connections closed. |
| `foghttp_connections_reused_total` | counter | Cumulative requests assigned an existing connection. |
| `foghttp_connections_aborted_total` | counter | Cumulative connections made non-reusable by abort or body failure. The typed contract has no separate `poisoned` state. |
| `foghttp_buffered_response_bytes` | gauge | Bytes currently reserved by buffered responses. This is resource pressure, distinct from delivered `foghttp_response_body_bytes_total`. |
| `foghttp_buffered_response_budget_rejections_total` | counter | Cumulative aggregate buffered-body budget rejections. |

`foghttp_response_body_bytes_total` is an API-boundary count, not a wire-byte
counter. Buffered responses contribute the decoded `response.content` length.
Streaming responses contribute bytes read into `iter_bytes()`, `iter_text()`,
or `iter_lines()`: encoded by default, decoded with `decode_content=True`.
A text/line iterator may still buffer part of a chunk after the
native stream has been read. Use transport-level instrumentation when encoded
wire volume is the required quantity.

## Label safety and cardinality

By default, `origin="all"`. If you need per-origin series, set
`origin_label_limit` on the sink **at construction**. The first distinct
normalized origins up to that limit keep their scheme, host and port.
Additional origins and origins over 512 characters use `other`. Malformed or
missing origins use `unknown`. Admitted labels do not expire.

The adapter strips userinfo, path, query and fragment. Custom methods use
`OTHER`. Status classes are `1xx` through `5xx`, `none` or `other`.
Unrecognized exceptions use `OtherError`. Each combination of admitted
labels still creates a separate series.

## Alert and diagnostic boundary

Use aggregate counters and gauges for capacity alerts. The event sink
observes only events delivered under the [telemetry contract](./telemetry.md).
Select `on_hook_error="warn"` or `"ignore"` if an observer failure should
allow the request to continue. Use the diagnostic dumps to investigate a
specific incident.
