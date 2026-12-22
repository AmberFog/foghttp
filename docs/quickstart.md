<a id="getting-started"></a>

# Installation and examples

## Install

```bash
python -m pip install foghttp
```

These instructions are for FogHTTP 0.4.3 with CPython 3.11 thru 3.15 and the GIL.
This command installs a FogHTTP release. For the available wheels, refer to
[Packaging](./packaging.md).

<a id="install-for-development"></a>

For this checkout, install [Rust](../CONTRIBUTING.md#development-setup).
In a new virtual environment, use `python -m pip install .` from the repository root.
For all Python examples in these guides, use
`python -m pip install ".[prometheus,opentelemetry]" msgspec`.

## Examples

Save each Python block in a different file (for example, `demo.py`).
Use `python demo.py` in the environment with FogHTTP.
The examples send test data to `https://httpbin.org`. Do not send secrets.
For full programs, refer to [Examples](../examples/README.md).

<a id="basic-request"></a>

## GET request

<a id="base-url"></a>
<a id="query-parameters"></a>

Send a GET request. Before you use `response.json()`, use
`response.raise_for_status()`. For status codes 400 thru 599,
`response.raise_for_status()` raises `HTTPStatusError`. If you set `base_url`,
FogHTTP uses the specified service for relative paths (for example, `"get"`).

**Client**

```python
import foghttp

with foghttp.Client(base_url="https://httpbin.org") as client:
    response = client.get("get", params={"page": 1})
    response.raise_for_status()
    print(response.json()["args"])  # {'page': '1'}
```

**AsyncClient**

```python
import asyncio

import foghttp


async def main() -> None:
    async with foghttp.AsyncClient(base_url="https://httpbin.org") as client:
        response = await client.get("get", params={"page": 1})
        response.raise_for_status()
        print(response.json()["args"])  # {'page': '1'}


asyncio.run(main())
```

<a id="client-lifecycle"></a>

Use the same client for all related requests. After the last request, exit the
client context. [Client lifecycle](./lifecycle.md)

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

For form fields, use `data=`. For raw bodies or streaming bodies, use `content=`.
For multipart uploads, use `files=`. FogHTTP cannot send a direct stream again.
For retries or redirects that send the body again, use a stream factory.
[Request body types](./request-builder.md) ·
[Upload ownership and replayability](./upload-types.md)

<a id="streaming-response"></a>

## Response streaming

Use `stream()` to read the body in parts. Read the body in the `with` block. If
you stop before the end of the body, the context manager closes the stream when
you exit the block.

```python
import foghttp

with foghttp.Client() as client:
    with client.stream("GET", "https://httpbin.org/stream/3") as response:
        response.raise_for_status()
        for line in response.iter_lines():
            print(line)  # The example prints three JSON records.
```

<a id="buffered-response-decoding"></a>

In async code, use `async with client.stream(...)`.
Use `async for` with `response.aiter_lines()`. For gzip, deflate or Brotli streams, use
`decode_content=True`. [Response streaming](./streaming.md)

## Next steps

| To | Read |
| --- | --- |
| <a id="default-headers"></a><a id="default-query-parameters"></a><a id="headers"></a><a id="prepared-requests"></a><a id="url"></a>Set default headers and parameters, use a key more than one time or prepare a request | [Request builder](./request-builder.md) |
| <a id="request-metadata"></a>Examine the last URL, method or redirect history | [Redirects](./redirects.md) |
| <a id="transport-limits-and-stats"></a><a id="runtime-workers"></a>Set concurrency limits, set timeouts or examine how the client uses the pool | [Client lifecycle](./lifecycle.md), [timeouts](./timeouts.md), [telemetry](./telemetry.md) |
| <a id="custom-ca-certificates"></a>Trust a private CA or send requests through a proxy | [TLS trust](./tls.md), [proxies](./proxies.md) |
| <a id="http-version-selection"></a>Find the resource limits and the HTTP versions that FogHTTP can use | [Protocols and limits](./limitations.md) |
| <a id="status-codes"></a>Find method and status constants | [HTTP methods](../foghttp/methods.py), [status codes](../foghttp/status_codes/) |
