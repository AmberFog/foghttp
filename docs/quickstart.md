# Getting Started

## Install

```bash
python -m pip install foghttp
```

These docs cover FogHTTP 0.4.2 on GIL-enabled CPython 3.11 through 3.15.
Pip installs the latest compatible published release. The examples below
call `httpbin.org`, which echoes what it receives.

<a id="install-for-development"></a>

To build a source checkout, follow [Development setup](../CONTRIBUTING.md#development-setup).
For wheel availability, see [Packaging](./packaging.md).

## Basic Request

<a id="base-url"></a>
<a id="query-parameters"></a>

Open a client, send a GET and check the status before parsing the JSON.
With `base_url` set, a relative path such as `"get"` uses that service.

**Sync**

```python
import foghttp

with foghttp.Client(base_url="https://httpbin.org") as client:
    response = client.get("get", params={"page": 1})
    response.raise_for_status()
    print(response.json()["args"])  # {'page': '1'}
```

**Async**

```python
import asyncio

import foghttp


async def main() -> None:
    async with foghttp.AsyncClient(base_url="https://httpbin.org") as client:
        response = await client.get("get", params={"page": 1})
        response.raise_for_status()
        print(response.json()["args"])


asyncio.run(main())
```

<a id="client-lifecycle"></a>

Reuse the client for the lifetime of a script, worker or application.
Leave its context when all requests have finished. [Client lifecycle](./lifecycle.md)

## JSON Body

```python
import foghttp

with foghttp.Client(base_url="https://httpbin.org") as client:
    response = client.post("post", json={"name": "Ada"})
    response.raise_for_status()
    print(response.json()["json"])  # {'name': 'Ada'}
```

<a id="request-body-matrix"></a>
<a id="form-data"></a>
<a id="raw-content"></a>

Use `data=` for form fields, `content=` for raw or streaming bodies and
`files=` for multipart uploads. A direct stream is consumed once. If the
retry or redirect policy permits replay, a factory can provide a fresh
stream for each attempt. [Body options](./request-builder.md) · [Upload ownership and replayability](./upload-types.md)

## Streaming Response

Use `stream()` when the body should be consumed incrementally. Read inside
the response context so that leaving early also releases the request slot.

```python
import foghttp

with foghttp.Client() as client:
    with client.stream("GET", "https://httpbin.org/stream/3") as response:
        response.raise_for_status()
        for line in response.iter_lines():
            print(line)
```

<a id="buffered-response-decoding"></a>

In async code use `async with client.stream(...)` and `async for` over
`response.aiter_lines()`. For gzip, deflate or Brotli streams, pass
`decode_content=True`. [Response streaming](./streaming.md)

## Next steps

| To | Read |
| --- | --- |
| <a id="default-headers"></a><a id="default-query-parameters"></a><a id="headers"></a><a id="prepared-requests"></a><a id="url"></a>Set default headers and parameters, handle repeated keys or prepare a request | [Request builder](./request-builder.md) |
| <a id="request-metadata"></a>Inspect the final URL, method or redirect history | [Redirects](./redirects.md) |
| <a id="transport-limits-and-stats"></a><a id="runtime-workers"></a>Limit concurrency, set timeouts or inspect pool usage | [Client lifecycle](./lifecycle.md), [timeouts](./timeouts.md), [telemetry](./telemetry.md) |
| <a id="custom-ca-certificates"></a>Trust a private CA or route requests through a proxy | [TLS trust](./tls.md), [proxies](./proxies.md) |
| <a id="http-version-selection"></a>Check HTTP version support and resource limits | [Limitations](./limitations.md) |
| <a id="status-codes"></a>Look up method and status constants | [HTTP methods](../foghttp/methods.py), [status codes](../foghttp/status_codes/) |
