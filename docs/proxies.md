# Proxy and trust_env

Set `proxy=` on a client for a fixed route, or use `trust_env=True` for
environment-based routing. Both clients support HTTP targets and HTTPS
targets through an HTTP proxy.

## Explicit Proxy

```python
import foghttp

with foghttp.Client(proxy="http://proxy.internal:8080") as client:
    response = client.get("https://api.internal/health")
    response.raise_for_status()
```

The proxy endpoint must use `http://`, optionally with a port, userinfo and
a single trailing slash. Other paths, queries and fragments are rejected.
For an HTTP target, the proxy receives the full target URL and a `Host`
header naming the target.

## HTTPS CONNECT Tunnelling

For an HTTPS target, FogHTTP sends `CONNECT host:port` to the proxy. After
a successful 2xx response, it negotiates TLS for the target hostname using
the client's configured trust roots. The HTTPS request then travels inside
the tunnel. [TLS trust](./tls.md)

A refused CONNECT, a 407 challenge or an early close raises `NetworkError`
without direct fallback. The client-level `Timeouts.connect` bounds tunnel
setup as part of the connection phase. Cancellation aborts the attempt and
releases the request slot. Connection limits are keyed by target origin.

## Proxy Endpoint Diagnostics

`client.dump_proxy_diagnostics()["endpoints"]` groups counters by
credential-free proxy endpoint (`scheme://host:port`). HTTP and HTTPS routes
using the same endpoint share counters. Before the first transport request
the mapping is empty and `snapshot_sequence` is zero.

| field | meaning |
| --- | --- |
| `connection_attempts` | Physical connection attempts to the proxy endpoint, including failed or cancelled attempts. |
| `connections_opened`, `connections_open_failed`, `connections_closed` | Successful opens, failed/cancelled opens, and tracked connection drops. |
| `active_connections` | Currently tracked physical connections to the proxy. |
| `tunnel_attempts`, `tunnels_established`, `tunnel_failures` | HTTPS `CONNECT` attempts and terminal outcomes after a physical proxy connection opens. |
| `tunnel_auth_failures`, `tunnel_timeouts`, `tunnel_early_closes` | Subsets of tunnel failures for HTTP 407, timeout, and proxy close before a complete CONNECT response. |
| `active_tunnels` | Established CONNECT tunnels whose physical proxy connection is still tracked. |
| `last_activity_at_ns` | Monotonic time of the latest endpoint counter change, relative to the current Rust metrics lifetime. |

These snapshots are useful for investigating a proxy failure. Use
`client.stats()` for aggregate capacity and `dump_transport_state()["origins"]`
for target-origin diagnostics.

## Proxy Authentication

Pass credentials as proxy URL userinfo. Percent-encode each component so
characters such as `@`, `/` or `#` in a password preserve the endpoint.
Use a Basic username without a colon.

```python
import os
from urllib.parse import quote

import foghttp

user = quote(os.environ["PROXY_USER"], safe="")
password = quote(os.environ["PROXY_PASSWORD"], safe="")
proxy = f"http://{user}:{password}@proxy.internal:8080"
with foghttp.Client(proxy=proxy) as client:
    response = client.get("https://api.internal/health")
```

FogHTTP supplies `Proxy-Authorization` to the HTTP proxy, on the forwarded
HTTP request or the initial CONNECT. It omits the header from the tunnelled
request and public request metadata. Supplying this header by hand is
rejected. Keep the credential-bearing proxy URL out of logs.

## trust_env

The default is `False`. With `trust_env=True`, values are read once at client
creation. Nonempty lowercase values take precedence over uppercase variants.

| Variable | Current behavior |
|---|---|
| `HTTP_PROXY` / `http_proxy` | Routes plain HTTP target URLs through the selected HTTP proxy endpoint. Uppercase `HTTP_PROXY` is ignored when `REQUEST_METHOD` is set to avoid HTTPoxy-style CGI leakage. |
| `HTTPS_PROXY` / `https_proxy` | Tunnels `https://` target URLs through the selected HTTP proxy endpoint via `CONNECT`. |
| `ALL_PROXY` / `all_proxy` | Fallback proxy when no scheme-specific proxy is set. Routes plain HTTP targets and tunnels `https://` targets via `CONNECT`. |
| `NO_PROXY` / `no_proxy` | Bypass rules for environment-derived proxy decisions. Explicit `proxy=` wins over `NO_PROXY`. |
| `SSL_CERT_FILE` / `ssl_cert_file` | Converted to `TLSConfig(ca_certificates=(...))` if `tls=` is not passed explicitly. |
| `SSL_CERT_DIR` | Ignored. Directory trust-store loading is not implemented. |

## Redirects With Proxy Policy

An explicit proxy stays in use across permitted redirects, including an
HTTP-to-HTTPS redirect that requires CONNECT. Environment routing permits a
same-origin redirect. A cross-origin redirect under environment proxy policy
is blocked because the proxy choice and its bypass rules would need to be
evaluated for the new origin.

## NO_PROXY Rules

Separate entries with commas. Whitespace around entries and empty entries
are ignored. The following forms are accepted.

- `*` for every target.
- A DNS name, optionally with a port. `example.com`, `.example.com` and
  `*.example.com` match the apex and its subdomains on DNS-label boundaries.
- `localhost`, an IPv4 literal or a bracketed IPv6 literal such as
  `[::1]:8080`.

Ports must be between 1 and 65535. Malformed entries, CIDR ranges and
brackets around non-IPv6 hosts invalidate the configuration at construction.

## TLS Environment Boundary

An explicit `tls=` overrides environment CA settings. With `SSL_CERT_FILE`,
the file path is snapshotted at construction and read when the transport
starts. The configured roots verify the target hostname.
[TLS trust modes](./tls.md#trust-modes)

## SSRF Policy Compatibility

`SSRFPolicy` rejects requests that select a proxy. A proxy can resolve the
target remotely, outside the client's DNS checks. [SSRF protection](./ssrf.md)

## Not Implemented Yet

SOCKS, TLS connections to the proxy itself, PAC/WPAD, platform proxy
discovery, per-route policies and proxy failover or rotation are unsupported.
