# Proxy and trust_env

For a fixed route, set `proxy=` on the client. To use the environment, set
`trust_env=True`. With `Client` and `AsyncClient`, you can send requests to HTTP
and HTTPS targets through an HTTP proxy.

## Explicit Proxy

Set `FOGHTTP_HTTP_PROXY` to the `http://` URL of a proxy that accepts
`CONNECT httpbin.org:443`. Use a proxy that you trust. FogHTTP does not encrypt
the connection to the proxy.

```python
import os

import foghttp

with foghttp.Client(proxy=os.environ["FOGHTTP_HTTP_PROXY"]) as client:
    response = client.get("https://httpbin.org/get")
    response.raise_for_status()
    print(response.status_code)  # 200
```

The proxy endpoint must use `http://`. It can include a port, userinfo and one
trailing slash. FogHTTP rejects other paths, queries and fragments. For an HTTP
target, the proxy gets the full target URL and a `Host` header with the target
name.

<a id="https-connect-tunnelling"></a>

## HTTPS CONNECT Tunneling

For an HTTPS target, FogHTTP sends `CONNECT host:port` to the proxy. After a 2xx
response, FogHTTP negotiates TLS for the target hostname with the trust roots of
the client. FogHTTP then sends the HTTPS request through the tunnel.
[TLS trust](./tls.md)

`Timeouts.connect` includes the connection to the proxy and the CONNECT exchange.
A non-2xx CONNECT response, a close before the full CONNECT response or a CONNECT
timeout causes `NetworkError`. FogHTTP does not try a direct connection. For a
plain HTTP target, a 407 is an HTTP response. Cancellation releases the request
slot. FogHTTP uses the connection limits for the target origin.

## Proxy Endpoint Diagnostics

`client.dump_proxy_diagnostics()["endpoints"]` gives counters for each proxy
endpoint. The endpoint keys (`scheme://host:port`) do not include credentials.
HTTP and HTTPS routes with the same endpoint use the same counters. Before the
initial transport request, the mapping is empty and `snapshot_sequence` is zero.

| field | meaning |
| --- | --- |
| `connection_attempts` | Physical connection attempts to the proxy endpoint. This includes attempts with errors or cancellation. |
| `connections_opened`, `connections_open_failed`, `connections_closed` | Connections that the transport opened, errors or cancellations during connection attempts and closures of monitored connections. |
| `active_connections` | Physical connections to the proxy that the transport monitors. |
| `tunnel_attempts`, `tunnels_established`, `tunnel_failures` | HTTPS `CONNECT` attempts and terminal outcomes after a physical proxy connection opens. |
| `tunnel_auth_failures`, `tunnel_timeouts`, `tunnel_early_closes` | Subsets of tunnel failures for HTTP 407, timeout, and proxy close before the full CONNECT response. |
| `active_tunnels` | Open CONNECT tunnels with a physical proxy connection that the transport monitors. |
| `last_activity_at_ns` | Monotonic time of the last counter change for the endpoint, relative to the start of Rust metrics collection. |

Use these snapshots to find the cause of a proxy failure. For aggregate capacity,
use `client.stats()`. For target origin diagnostics, use
`dump_transport_state()["origins"]`.

## Proxy Authentication

Use proxy URL userinfo for credentials. Percent-encode each component. Then,
password characters (for example, `@`, `/` or `#`) cannot change the endpoint. Use
a Basic username without a colon. Set `PROXY_AUTHORITY` to `host:port`. Set
`PROXY_USER` and `PROXY_PASSWORD` to the proxy credentials.

```python
import os
from urllib.parse import quote

import foghttp

user = quote(os.environ["PROXY_USER"], safe="")
password = quote(os.environ["PROXY_PASSWORD"], safe="")
host = os.environ["PROXY_AUTHORITY"]
proxy = f"http://{user}:{password}@{host}"
with foghttp.Client(proxy=proxy) as client:
    response = client.get("https://httpbin.org/get")
    response.raise_for_status()
    print(response.status_code)  # 200
```

For HTTP, FogHTTP sends `Proxy-Authorization` on the request to the proxy. For
HTTPS, FogHTTP sends it only on CONNECT. Public request metadata does not include
this header. FogHTTP rejects a `Proxy-Authorization` header that you set. Do not
record proxy URLs with credentials in logs.

## trust_env

The default is `False`. With `trust_env=True`, FogHTTP reads the environment one
time at client creation. It removes outer spaces. Nonempty lowercase values
override uppercase values. An explicit proxy overrides `NO_PROXY`. Incorrect
environment settings can also cause a configuration error with an explicit proxy.

| Variable | Current behavior |
|---|---|
| `HTTP_PROXY` / `http_proxy` | FogHTTP sends HTTP requests through the selected HTTP proxy. FogHTTP ignores uppercase `HTTP_PROXY` if `REQUEST_METHOD` has a nonempty value. |
| `HTTPS_PROXY` / `https_proxy` | FogHTTP uses `CONNECT` to tunnel `https://` requests through the selected HTTP proxy. |
| `ALL_PROXY` / `all_proxy` | If the scheme has no proxy, FogHTTP uses this proxy. It sends HTTP requests through the proxy and tunnels HTTPS requests with `CONNECT`. |
| `NO_PROXY` / `no_proxy` | Bypass rules for proxies from the environment. If you set `proxy=`, FogHTTP ignores `NO_PROXY` for route selection. |
| `SSL_CERT_FILE` / `ssl_cert_file` | If you do not set `tls=`, FogHTTP uses `TLSConfig(ca_certificates=(...))`. |
| `SSL_CERT_DIR` | FogHTTP ignores this variable. It does not load trust roots from a directory. |

## Redirects With Proxy Policy

If you set `proxy=`, FogHTTP uses this proxy for permitted redirects. This
includes HTTP to HTTPS. Without `proxy=`, the environment proxy policy is active
only with `trust_env=True` and a proxy from the environment. The variables are
`HTTP_PROXY`, `HTTPS_PROXY` and `ALL_PROXY`. The lowercase names are also
available.

This policy accepts same-origin redirects. It rejects cross-origin redirects, also
when `NO_PROXY` selects a direct connection. The settings `NO_PROXY` and
`SSL_CERT_FILE` cannot activate this policy without a proxy.

## NO_PROXY Rules

Use commas between entries. FogHTTP ignores whitespace around entries and empty
entries. You can use these forms.

- `*` for each target.
- A DNS name with an optional port. `example.com`, `.example.com` and
  `*.example.com` match the apex and its subdomains on DNS label boundaries.
- `localhost`, an IPv4 literal or a bracketed IPv6 literal (for example,
  `[::1]:8080`).

Use ports 1 thru 65535. At client creation, FogHTTP rejects incorrect entries,
CIDR ranges and brackets around hosts other than IPv6 literals.

## TLS Environment Boundary

If you supply a `TLSConfig` object in `tls=`, it overrides the CA settings in the
environment. For `SSL_CERT_FILE`, FogHTTP saves the file path at client creation.
It reads the file when the transport starts. FogHTTP validates the target hostname
and certificate chain. [TLS trust modes](./tls.md#trust-modes)

## SSRF Policy Compatibility

`SSRFPolicy` rejects requests that select a proxy. A proxy can resolve the target
without the DNS checks of the client. [SSRF protection](./ssrf.md)

<a id="not-implemented-yet"></a>

## Functions that are not available

FogHTTP has no SOCKS, TLS to the proxy, PAC/WPAD, platform proxy discovery,
per-route policies, proxy failover or proxy rotation.
