---
layout: "home"

hero:
  name: "FogHTTP"
  text: "HTTP client for Python that uses Rust"
  tagline: "You can send and stream HTTP/1.1 requests from scripts, workers and asyncio services."
  actions:
    - theme: brand
      text: Installation and examples
      link: ./quickstart
    - theme: alt
      text: HTTPX migration
      link: ./httpx-migration
---

# FogHTTP Documentation

<a id="positioning"></a>
<a id="key-advantages"></a>

Use `Client` in synchronous code. Use `AsyncClient` with asyncio. Use the same
client for related requests. The context manager closes the client at the end of
the block.

## Start Here

<a id="good-fit-today"></a>

| To | Read |
| --- | --- |
| Install FogHTTP and send a request | [Installation and examples](./quickstart.md) |
| Adapt your HTTPX application | [HTTPX migration](./httpx-migration.md) |
| Select a client pattern for a service, worker or download | [Use cases](./use-cases.md) and [example scripts](../examples/README.md) |

## Request and response guides

<a id="key-features"></a>

| To | Read |
| --- | --- |
| Set a base URL, prepare requests or send forms and files | [Request builder](./request-builder.md), [upload providers and replayability](./upload-types.md) |
| Use credentials or keep a session | [Authentication](./auth.md), [cookies](./cookies.md) |
| Download and decode a response in parts | [Response streaming](./streaming.md) |
| Follow redirects or send a request again | [Redirects](./redirects.md), [retries](./retries.md) |
| Send requests through a proxy or trust a private CA | [Proxies](./proxies.md), [TLS trust](./tls.md) |
| Set the permitted destinations or use application checks | [SSRF protection](./ssrf.md), [transport policy hooks](./policy-hooks.md) |

<a id="running-a-service"></a>

## Service operation

| To | Read |
| --- | --- |
| Set resource limits and close the client | [Client lifecycle](./lifecycle.md), [timeouts](./timeouts.md) |
| Collect events, record request traces and export metrics | [Telemetry and OpenTelemetry](./telemetry.md), [Prometheus and OpenMetrics](./prometheus.md) |
| Use type annotations for clients and uploads | [Public typing contracts](./typing.md), [upload types](./upload-types.md) |
| Select a Python version or platform | [Packaging and compatibility](./packaging.md) |
| Compare performance or examine the interface between Python and Rust | [Benchmarks](./benchmarks.md), [Python/Rust boundary](./pyo3-boundary.md) |

<a id="not-yet"></a>

For information about protocols, resource defaults and functions that are not
available, refer to [Protocols and limits](./limitations.md). The public API can change
before version 0.5.0.
