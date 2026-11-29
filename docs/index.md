---
layout: "home"

hero:
  name: "FogHTTP"
  text: "Rust-powered HTTP client for Python"
  tagline: "Send and stream HTTP/1.1 requests from scripts, workers and asyncio services."
  actions:
    - theme: brand
      text: Quickstart
      link: ./quickstart
    - theme: alt
      text: Migrate from HTTPX
      link: ./httpx-migration
---

# FogHTTP Documentation

<a id="positioning"></a>
<a id="key-advantages"></a>

Use `Client` in synchronous code and `AsyncClient` in an asyncio application.
Keep the client open across requests to the same service. A context manager
closes it when the work is done.

## Start Here

<a id="good-fit-today"></a>

| To | Read |
| --- | --- |
| Install FogHTTP and send your first request | [Quickstart](./quickstart.md) |
| Adapt an existing HTTPX application | [HTTPX migration](./httpx-migration.md) |
| Choose a client pattern for a service, worker or download | [Use cases](./use-cases.md) and [runnable examples](../examples/README.md) |

## Request and response guides

<a id="key-features"></a>

| To | Read |
| --- | --- |
| Configure a base URL, build requests or send forms and files | [Request builder](./request-builder.md), [upload providers and replayability](./upload-types.md) |
| Add credentials or keep a session | [Authentication](./auth.md), [cookies](./cookies.md) |
| Download and decode a response incrementally | [Response streaming](./streaming.md) |
| Follow redirects or retry a failed request | [Redirects](./redirects.md), [retries](./retries.md) |
| Route requests through a proxy or trust a private CA | [Proxies](./proxies.md), [TLS trust](./tls.md) |
| Restrict destinations or apply application checks | [SSRF protection](./ssrf.md), [transport policy hooks](./policy-hooks.md) |

## Running a service

| To | Read |
| --- | --- |
| Share a client, bound resource use and shut down | [Client lifecycle](./lifecycle.md), [timeouts](./timeouts.md) |
| Collect events, trace requests and export metrics | [Telemetry and OpenTelemetry](./telemetry.md), [Prometheus and OpenMetrics](./prometheus.md) |
| Type client integrations | [Public typing contracts](./typing.md), [upload types](./upload-types.md) |
| Choose a Python version or platform | [Packaging and compatibility](./packaging.md) |
| Compare performance or inspect the native boundary | [Benchmarks](./benchmarks.md), [Python/Rust boundary](./pyo3-boundary.md) |

<a id="not-yet"></a>

For protocol coverage, resource defaults and known gaps, see
[Limitations](./limitations.md). Public interfaces may change before version 0.5.0.
