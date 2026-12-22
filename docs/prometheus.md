# Prometheus and OpenMetrics

Install `foghttp[prometheus]` to export request metrics from lifecycle events and
capacity metrics from `client.stats()`. Make one registry for each service
process.

## Configure a registry

Make one event sink for each registry. Register one stats collector with the
`stats` methods of the clients to include in the total. This example scrapes the
registry in memory during the client lifetime.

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
        client.get("https://httpbin.org/get").raise_for_status()
        metrics = generate_latest(registry)
        print(b"foghttp_requests_total{" in metrics)  # True
    finally:
        registry.unregister(collector)
```

For more than one client, use the same `telemetry`. Give the bound `stats` methods
of all clients to the collector constructor together. A second sink or collector
with the same metric names in this registry causes a duplicate-series error. A
stats provider error stops the scrape.

Select histogram buckets when you make the sink. The two stream histograms use
`stream_duration_buckets` (maximum finite default of one hour). For
`pool_wait_buckets`, the maximum finite default is one minute. Use finite values
of zero or more seconds. Each value after the first must be larger than the value
immediately before it. The Prometheus client adds the infinity bucket.

<a id="expose-the-registry"></a>

## Access to the registry

For a service endpoint, mount `make_asgi_app(registry=registry)` or
`make_wsgi_app(registry=registry)` from `prometheus_client`. A standalone process
can use `start_http_server(port, addr="127.0.0.1", registry=registry)`. For remote
access to the endpoint, use the access controls of the service.

Keep the clients open while Prometheus reads the registry. Stop the server. Wait
for the server thread to stop. Unregister the collector. Close the clients.

Use one registry for each process. You cannot use the adapters with
`prometheus_client` multiprocess mode.

## Metric contract

These primary metric names are stable in this release. Standard
`prometheus_client` counters can also have a `_created` series.

| Metric | Type and labels | Source and meaning |
| --- | --- | --- |
| `foghttp_requests_total` | counter with `method`, `origin`, `status_class`, `outcome` | The `request_finished` events that the sink receives. An HTTP 4xx or 5xx status does not automatically change `success` to `error`. Use `status_class` to classify HTTP responses. |
| `foghttp_request_failures_total` | counter with `method`, `origin`, `status_class`, `error_class` | Requests with the outcome `error` or `cancelled`. This includes validation and policy failures after telemetry starts. A `closed` outcome does not increase this counter. If a close aborts a stream, `client.stats().failed_requests` can increase. |
| `foghttp_response_body_bytes_total` | counter with `method`, `origin`, `outcome` | Bytes that FogHTTP reads from the last response for the public body API. If a stream stops before EOF, only bytes that the Python byte iterator got from the native reader count. If an error occurs before FogHTTP makes a buffered `Response`, the sink adds no sample. This includes errors when FogHTTP reads a buffered body. |
| `foghttp_retry_attempts_total` | counter with `method`, `origin`, `outcome` | Retry attempts that started. Cancellation during the delay can prevent an attempt. If `retry_attempts` is `None`, the sink adds no sample. |
| `foghttp_stream_request_duration_seconds` | histogram with `method`, `origin`, `outcome` | Stream-only `request_elapsed_ns` in seconds. |
| `foghttp_stream_response_body_duration_seconds` | histogram with `method`, `origin`, `outcome` | Stream-only `body_elapsed_ns` in seconds. |
| `foghttp_pool_acquire_wait_seconds` | histogram with `outcome` | `pool_acquire_finished.elapsed_ns` for requests with and without a queue wait. If the native journal overflows, the sink does not always get all events. |
| `foghttp_timeouts_total` | counter with `method`, `origin`, `phase` | Terminal timeouts with phase `connection_acquire`, `pool_acquire`, `request_body`, `retry_backoff`, `response_headers`, or `response_body`. Missing diagnostics use `unknown`. |
| `foghttp_retry_decisions_total` | counter with `method`, `origin`, `attempt`, `decision`, `reason` | Records of typed retry decisions. If the attempt number is more than 10, the label is `attempt="10+"`. Terminal attempts without a decision do not emit this metric. |
| `foghttp_retries_scheduled_total` | counter with `method`, `origin`, `reason` | Decisions that the sink got for a subsequent retry. A scheduled retry can stop before the next attempt. Cancellation can prevent delivery of a decision to Python. |
| `foghttp_active_requests` | gauge | Sum of current `TransportStats.active_requests`. |
| `foghttp_pending_requests` | gauge | Sum of current `TransportStats.pending_requests`. |
| `foghttp_pool_acquire_timeouts_total` | counter | Total timeouts for request slots from `TransportStats`. |
| `foghttp_connection_acquire_timeouts_total` | counter | Total timeouts for physical connection slots from `TransportStats`. |
| `foghttp_active_connections` | gauge | Total number of active physical connections. |
| `foghttp_idle_connections` | gauge | Total number of idle connections in the pools. |
| `foghttp_connections_opened_total` | counter | Total number of physical connections that FogHTTP opened. |
| `foghttp_connection_open_failures_total` | counter | Total failures to open a physical connection. |
| `foghttp_connections_closed_total` | counter | Total number of physical connections that FogHTTP closed. |
| `foghttp_connections_reused_total` | counter | Total assignments of connections for reuse. |
| `foghttp_connections_aborted_total` | counter | Total connections that FogHTTP cannot use again after an abort or body failure. The typed contract has no `poisoned` state. |
| `foghttp_buffered_response_bytes` | gauge | Bytes that buffered responses reserve. This gauge measures memory pressure. For byte delivery, use `foghttp_response_body_bytes_total`. |
| `foghttp_buffered_response_budget_rejections_total` | counter | Total rejections for the aggregate budget of buffered bodies. |

`foghttp_response_body_bytes_total` counts `response_body_bytes` from
`request_finished`. If the value is `None`, the sink adds no sample. For buffered
responses, the count is `len(response.content)`. For unknown content codings, the
bytes can stay encoded.

For streams, the count includes bytes that the text or line iterator holds. With
the default settings, FogHTTP counts encoded bytes. With `decode_content=True`, it
counts decoded bytes. To measure network traffic, use transport instrumentation.

## Label safety and cardinality

If `origin_label_limit` is zero (the default), all origins use `origin="all"`. For
a series for each origin, set a positive limit when you make the sink. With this
limit, the sink keeps the scheme and host for each new normalized origin until the
count is equal to the limit. The label includes the port only if it is different
from the default port.

With a positive limit, incorrect or missing origins use `unknown`. Normalized
origins with more than 512 characters use `other`. After the limit, new origins
use `other`. The sink keeps the labels for origins that it accepted before this
limit.

The adapter removes userinfo, path, query and fragment. Custom methods use
`OTHER`. Status classes are `1xx` thru `5xx`, `none` or `other`. Unknown
exceptions use `OtherError`. Each combination of labels that the sink accepts
makes a different series.

## Alert and diagnostic boundary

Use aggregate counters and gauges for capacity alerts. The event sink gets only
events that FogHTTP sends as specified in the
[telemetry contract](./telemetry.md). To continue a request after an observer
failure, select `on_hook_error="warn"` or `"ignore"`. A Python warning filter can
change a `RuntimeWarning` into an exception. Use the diagnostic dumps to find the
cause of an incident.
