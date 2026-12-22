<p align="center">
  <img src="https://raw.githubusercontent.com/AmberFog/foghttp/main/logo.png" alt="FogHTTP logo" width="260">
</p>

<h1 align="center">FogHTTP</h1>

<a id="why-foghttp"></a>

FogHTTP is an HTTP/1.1 client for Python services, workers and scripts. The
synchronous and asyncio APIs use Rust and `hyper`. Use the same client for related
requests. This lets FogHTTP use connections again. Set limits for active requests
and buffered response data.

## Install

```bash
python -m pip install foghttp
```

This command does not include a version number. These instructions are for FogHTTP
0.4.3 with CPython 3.11 thru 3.15 and the GIL. For x86_64 and aarch64, the Linux
wheel target is `manylinux2014` (glibc 2.17).
[Available wheels and platform requirements](https://github.com/AmberFog/foghttp/blob/main/docs/packaging.md)

<a id="quick-start"></a>

## GET requests

```python
import foghttp

with foghttp.Client(base_url="https://httpbin.org") as client:
    response = client.get("get", params={"limit": 10})
    response.raise_for_status()
    print(response.json()["args"])  # {'limit': '10'}
```

Use `AsyncClient` with asyncio.

```python
import asyncio

import foghttp


async def main() -> None:
    async with foghttp.AsyncClient(base_url="https://httpbin.org") as client:
        response = await client.get("get", params={"limit": 10})
        response.raise_for_status()
        print(response.json()["args"])  # {'limit': '10'}


asyncio.run(main())
```

<a id="what-works-today"></a>

## Client functions

- Send JSON, forms, byte streams or multipart files. Set a base URL, headers
  and query parameters for a service client.
- Read a buffered response or read bytes, text and lines from a stream. The two
  APIs can decode gzip, deflate and Brotli.
- Set timeouts, connection limits, redirects and retries.
  Use `response.history` for redirects and `response.retry_trace` for retries.
- Export metrics with Prometheus or traces with OpenTelemetry.

<a id="current-limitations"></a>

## Protocols and API compatibility

FogHTTP uses HTTP/1.1. For information about HTTP/2, browser cookie policies and
OAuth flows for each provider, refer to
[Protocols and limits](https://github.com/AmberFog/foghttp/blob/main/docs/limitations.md).
The public API can change before version 0.5.0.

## Documentation

- [Installation, examples and documentation index](https://github.com/AmberFog/foghttp/blob/main/docs/index.md)
- [HTTPX migration](https://github.com/AmberFog/foghttp/blob/main/docs/httpx-migration.md)
- [Example scripts](https://github.com/AmberFog/foghttp/tree/main/examples)
- [Benchmarks](https://github.com/AmberFog/foghttp/blob/main/docs/benchmarks.md)

## Development

For the Rust toolchain, local build command and test suite, refer to
[Development setup](https://github.com/AmberFog/foghttp/blob/main/CONTRIBUTING.md#development-setup).
