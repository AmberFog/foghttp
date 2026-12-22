# FogHTTP Examples

Install [uv and Rust](../CONTRIBUTING.md#development-setup). The minimum Rust version is 1.88.
From the repository root, use `uv run` with the path to a script.
`uv` installs the script dependencies and builds FogHTTP from this checkout.

```bash
uv run examples/sync_json_api.py
```

The scripts send test data to `https://httpbin.org`. Do not send secrets.
Each script closes its clients. The sequence of concurrent responses can change.

## Examples and results

| Script | Result for the test data |
| --- | --- |
| [sync_json_api.py](./sync_json_api.py) | Status 200 and JSON with `Ada Lovelace`. |
| [request_builder_compatibility.py](./request_builder_compatibility.py) | Two `tag` values, form fields, JSON and an error for the combination of `data` and `json`. |
| [prepared_requests.py](./prepared_requests.py) | Three POST requests with different `X-Trace` values. |
| [async_json_fanout.py](./async_json_fanout.py) | Three responses with status 200 and client statistics. |
| [async_resource_limits.py](./async_resource_limits.py) | Five results and pool diagnostics. A pool timeout can occur. |
| [async_lifecycle_debug.py](./async_lifecycle_debug.py) | A snapshot of active requests and three responses. |
| [sync_streaming.py](./sync_streaming.py), [async_streaming.py](./async_streaming.py) | 65536 bytes, three lines and a character count. |
| [compressed_response.py](./compressed_response.py) | `gzipped` is `true`. After FogHTTP decodes the response, `content-encoding` is `None`. |
| [multipart_uploads.py](./multipart_uploads.py) | Status 200 for a temporary file and a stream factory. |
| [authentication.py](./authentication.py) | `authenticated: True` for a test token. |
| [cookies.py](./cookies.py) | The cookie `foghttp-session` has the value `active`. |
| [redirects.py](./redirects.py) | The redirect history includes status 302. After status 303, the client sends a GET request for the POST redirect. |
| [retry_policy.py](./retry_policy.py) | Two retries, then `stop` and status 503. |
| [ssrf_policy.py](./ssrf_policy.py) | Status 200 for the permitted domain and `destination_not_allowed` for the other domain. |
| [telemetry_hooks.py](./telemetry_hooks.py) | Request events with a masked token and status 200. |
| [http_proxy.py](./http_proxy.py) | `direct` or `configured`, target origin, status and method. |
| [opentelemetry_tracing.py](./opentelemetry_tracing.py) | One client span on the console and status 200. |

<a id="limitations-to-keep-in-mind"></a>

The default for the proxy example is a direct connection. To use a proxy, set
`FOGHTTP_HTTP_PROXY` to the `http://` URL of the proxy. To change the destination,
set `FOGHTTP_PROXY_TARGET_URL`.

Use a URL with the tracing example. The example sends no data to a collector.

```bash
uv run examples/opentelemetry_tracing.py https://httpbin.org/get
```

<a id="smoke-check"></a>

## Script import test

```bash
uv run --locked --extra dev pytest -q tests/examples
```

These tests import the scripts without network requests.
The release workflow also imports the scripts with an installed wheel.
