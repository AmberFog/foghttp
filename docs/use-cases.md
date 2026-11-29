# Use Cases

## Works Well Today

### Internal JSON API Clients

<a id="one-upstream-api-clients"></a>
<a id="cli-scripts-and-background-workers"></a>

Give a worker or service one client with a base URL and default headers.
Pass it into functions that make requests so that successive calls reuse
connections. This example reads the `name` field from a JSON user profile.

```python
import foghttp


def get_user_name(client: foghttp.Client, user_id: int) -> str:
    response = client.get(f"users/{user_id}")
    response.raise_for_status()
    return response.json()["name"]


with foghttp.Client(
    base_url="https://api.example.com/v1",
    headers={"accept": "application/json"},
) as client:
    for user_id in (1, 2):
        print(get_user_name(client, user_id))
```

A base URL ending in `/v1` preserves that prefix for `"items"`. A path
starting with `"/items"` starts at the origin root. [Request builder](./request-builder.md)

### Async Fan-Out

<a id="cancellable-async-requests"></a>

For a batch of independent requests, share one `AsyncClient` between tasks.
Keep the task group inside the client context so all tasks finish or cancel
before the client closes.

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
```

The limits bound active transport requests. For an unbounded input, feed a
fixed number of worker tasks to bound the number of pending Python tasks too.
See the [resource limits example](../examples/async_resource_limits.py) for
queue pressure and `PoolTimeout` handling.

### Streaming Downloads

Consume bytes, text or lines inside the response context. Use `iter_bytes()`
for a file download and `iter_lines()` for a line-oriented feed. Their async
counterparts are `aiter_bytes()` and `aiter_lines()`. For compressed streams,
`decode_content=True` enables decoding. [Response streaming](./streaming.md)

## Usable With Constraints

| Task | Decision |
| --- | --- |
| <a id="basic-and-refreshable-authentication"></a>Call an authenticated service | Supply Basic credentials or a synchronous auth callable. FogHTTP strips managed credentials on cross-origin redirects. [Authentication](./auth.md) |
| <a id="buffered-streaming-and-multipart-uploads"></a>Upload a file that may need to be resent | Provide a zero-argument factory that opens a fresh source for each attempt. [Upload ownership and replayability](./upload-types.md) |
| <a id="redirect-aware-apis"></a>Follow and inspect redirects | Enable `follow_redirects=True`. Read `response.url` for the final URL and `response.history` for the preceding hops. [Redirects](./redirects.md) |
| <a id="inspecting-prepared-requests"></a>Inspect a request before sending | Call `client.build_request(...)`, inspect the result and pass it to `client.send(request)`. [Request builder](./request-builder.md) |
| <a id="debugging-client-behavior"></a><a id="simple-error-handling"></a>Investigate unexpected responses or a saturated client | Call `response.raise_for_status()` for HTTP errors. Use `client.stats()` for counters and `client.dump_pool_diagnostics()` for current waiters. [Telemetry](./telemetry.md) |

## Not A Good Fit Yet

Choose another transport if the service requires HTTP/2, SOCKS or TLS to
the proxy endpoint. FogHTTP supports HTTPS destinations through an HTTP
CONNECT proxy. Applications that need browser-grade cookie policies or
provider-specific OAuth flows must supply those separately. [Limitations](./limitations.md)
