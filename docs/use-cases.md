# Use Cases

<a id="works-well-today"></a>

## Applications

<a id="internal-json-api-clients"></a>

### Clients for internal JSON APIs

<a id="one-upstream-api-clients"></a>
<a id="cli-scripts-and-background-workers"></a>

Use one client with a base URL and default headers for each worker. Give it to
functions that make related requests. This example reads the query parameter that
the server sends back in JSON.

```python
import foghttp


def get_id(client: foghttp.Client, user_id: int) -> str:
    response = client.get("get", params={"id": user_id})
    response.raise_for_status()
    return response.json()["args"]["id"]


with foghttp.Client(base_url="https://httpbin.org", headers={"accept": "application/json"}) as client:
    print([get_id(client, user_id) for user_id in (1, 2)])  # ['1', '2']
```

If `/v1` is the last part of a base URL, FogHTTP keeps this prefix for `"items"`.
If the path starts with a slash (for example, `"/items"`), FogHTTP starts at the
origin root. [Request builder](./request-builder.md)

### Async Fan-Out

<a id="cancellable-async-requests"></a>

For requests that run independently, use one `AsyncClient` for all tasks in the
batch. Keep the task group in the client context. Thus, all tasks complete or
cancel before the client closes.

```python
import asyncio

import foghttp


async def fetch(client: foghttp.AsyncClient, url: str) -> bytes:
    response = await client.get(url)
    response.raise_for_status()
    return response.content


async def fetch_batch(urls: list[str]) -> list[bytes]:
    limits = foghttp.Limits(max_active_requests=20, max_active_requests_per_origin=5)
    async with foghttp.AsyncClient(limits=limits) as client:
        async with asyncio.TaskGroup() as group:
            tasks = [group.create_task(fetch(client, url)) for url in urls]
        return [task.result() for task in tasks]


urls = ["https://httpbin.org/get", "https://httpbin.org/json"]
print(len(asyncio.run(fetch_batch(urls))))  # 2
```

The transport limits do not control the number of Python tasks. For unbounded
input, use a fixed number of worker tasks. For queue pressure and `PoolTimeout`,
refer to the [resource limits example](../examples/async_resource_limits.py).

### Streaming Downloads

Read bytes, text or lines in the response context. For a file download, use
`iter_bytes()`. For a feed of lines, use `iter_lines()`. The async equivalents are
`aiter_bytes()` and `aiter_lines()`. For compressed streams, `decode_content=True`
enables decoding. [Response streaming](./streaming.md)

<a id="usable-with-constraints"></a>

## Applications with limits

| Task | Decision |
| --- | --- |
| <a id="basic-and-refreshable-authentication"></a>Call an authenticated service | Supply Basic credentials or a synchronous auth callable. A cross-origin redirect removes managed credentials and the body. FogHTTP does not use authentication again for this request. [Authentication](./auth.md) |
| <a id="buffered-streaming-and-multipart-uploads"></a>Send a file more than one time | Supply a zero-argument factory that opens a new source for each attempt. [Upload ownership and replayability](./upload-types.md) |
| <a id="redirect-aware-apis"></a>Follow and examine redirects | Enable `follow_redirects=True`. Read `response.url` for the last URL and `response.history` for the previous hops. [Redirects](./redirects.md) |
| <a id="inspecting-prepared-requests"></a>Examine a request before you send it | Use `client.build_request(...)`. Examine the request. Send it with `client.send(request)`. [Request builder](./request-builder.md) |
| <a id="debugging-client-behavior"></a><a id="simple-error-handling"></a>Examine unexpected responses or a saturated client | Call `response.raise_for_status()` for HTTP errors. Use `client.stats()` for counters and `client.dump_pool_diagnostics()` for current waiters. [Telemetry](./telemetry.md) |

<a id="not-a-good-fit-yet"></a>

<a id="functions-outside-foghttp"></a>

## Functions that FogHTTP does not have

If the service must use HTTP/2, SOCKS or TLS to the proxy endpoint, select a
different transport. FogHTTP can connect to HTTPS destinations through an HTTP
CONNECT proxy. The application must supply browser cookie policies and OAuth flows
for each provider if necessary. [Limitations](./limitations.md)
