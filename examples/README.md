# FogHTTP Examples

Run an example with `uv` from the repository root. The scripts declare their
dependencies and use the local FogHTTP checkout, so building the native
extension requires a Rust toolchain. Most examples send requests to
`https://httpbin.org`.

```bash
uv run examples/sync_json_api.py
```

## Good Examples

| Task | Open |
| --- | --- |
| Send JSON, build a request, or inspect it before sending | [Sync JSON client](./sync_json_api.py), [builder options](./request_builder_compatibility.py), [prepared requests](./prepared_requests.py) |
| Send concurrent requests and inspect queue pressure or lifecycle state | [Async fan-out](./async_json_fanout.py), [resource limits](./async_resource_limits.py), [lifecycle diagnostics](./async_lifecycle_debug.py) |
| Stream a response or decode a buffered response | [Sync streaming](./sync_streaming.py), [async streaming](./async_streaming.py), [compressed response](./compressed_response.py) |
| Upload multipart files and supply replayable streams | [Multipart uploads](./multipart_uploads.py) |
| Authenticate requests and keep a cookie session | [Authentication](./authentication.py), [cookies](./cookies.py) |
| Inspect redirect history or retries | [Redirects](./redirects.py), [retry policy](./retry_policy.py) |
| Route via an HTTP proxy or restrict request destinations | [Proxy configuration](./http_proxy.py), [SSRF policy](./ssrf_policy.py) |
| Observe requests with events and spans | [Telemetry hooks](./telemetry_hooks.py), [OpenTelemetry tracing](./opentelemetry_tracing.py) |

<a id="limitations-to-keep-in-mind"></a>

The proxy example uses a direct connection by default. Set
`FOGHTTP_HTTP_PROXY` to an `http://` proxy and `FOGHTTP_PROXY_TARGET_URL`
to choose a destination. The tracing example takes an endpoint argument and
prints spans locally. Run the commands in separate terminals to try it
against a local server.

```bash
python -m http.server --bind 127.0.0.1 8000
```

```bash
uv run examples/opentelemetry_tracing.py http://127.0.0.1:8000/
```

## Smoke Check

Run the import checks against the local build.

```bash
uv run --extra dev pytest -q tests/examples
```

This check imports each script without running its network requests. The
release workflow also checks the imports against an installed wheel.
