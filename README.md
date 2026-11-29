<p align="center">
  <img src="https://raw.githubusercontent.com/AmberFog/foghttp/main/logo.png" alt="FogHTTP logo" width="260">
</p>

<h1 align="center">FogHTTP</h1>

<a id="why-foghttp"></a>

FogHTTP is an HTTP/1.1 client for Python services, workers and scripts. It has
sync and asyncio APIs backed by Rust and `hyper`. Reuse one client across
requests to share connections and set limits on concurrency and buffered data.

## Install

```bash
python -m pip install foghttp
```

FogHTTP 0.4.2 targets GIL-enabled CPython 3.11 through 3.15. On Linux,
the minimum glibc version for binary dependencies is 2.17 on Python 3.11-3.14
and 2.39 on Python 3.15. [Wheel availability and platform requirements](https://github.com/AmberFog/foghttp/blob/main/docs/packaging.md)

## Quick Start

```python
import foghttp

with foghttp.Client(base_url="https://httpbin.org") as client:
    response = client.get("get", params={"limit": 10})
    response.raise_for_status()
    print(response.json()["args"])  # {'limit': '10'}
```

The asyncio client uses the same request parameters.

```python
import asyncio

import foghttp


async def main() -> None:
    async with foghttp.AsyncClient(base_url="https://httpbin.org") as client:
        response = await client.get("get", params={"limit": 10})
        response.raise_for_status()
        print(response.json()["args"])


asyncio.run(main())
```

## What Works Today

- Send JSON, forms, byte streams or multipart files. Set a base URL, headers
  and query parameters once for a service client.
- Read a buffered response or stream bytes, text and lines. Both APIs support
  gzip, deflate and Brotli decoding.
- Configure timeouts, connection limits, redirects and retries. Inspect
  request history and pool statistics, or export metrics and traces with the
  optional Prometheus and OpenTelemetry integrations.

## Current Limitations

FogHTTP supports HTTP/1.1. For HTTP/2, browser cookie policies or
provider-specific OAuth flows, see the [feature boundaries](https://github.com/AmberFog/foghttp/blob/main/docs/limitations.md).
Public interfaces may change before version 0.5.0.

## Documentation

- [Quickstart and documentation index](https://github.com/AmberFog/foghttp/blob/main/docs/index.md)
- [Migrating from HTTPX](https://github.com/AmberFog/foghttp/blob/main/docs/httpx-migration.md)
- [Runnable examples](https://github.com/AmberFog/foghttp/tree/main/examples)
- [Benchmarks](https://github.com/AmberFog/foghttp/blob/main/docs/benchmarks.md)

## Development

For the Rust toolchain, local build command and test suite, see
[Development setup](https://github.com/AmberFog/foghttp/blob/main/CONTRIBUTING.md#development-setup).
