# TLS Trust

FogHTTP verifies the target hostname and certificate chain on every HTTPS
connection, including connections through a proxy. Configure the same
`TLSConfig` on `Client` or `AsyncClient`.

## Trust Modes

| Which certificates should the client accept? | Configuration |
| --- | --- |
| Public certificates | Default client with bundled WebPKI roots |
| Public certificates and a private CA | `TLSConfig(ca_certificates=ca_file)` |
| Only certificates issued by your chosen CAs | `TLSConfig(ca_certificates=ca_file, trust_webpki_roots=False)` |

## Default Trust

The default configuration uses bundled WebPKI roots. Installing a CA in
the operating-system trust store does not add it to FogHTTP.

## WebPKI Plus Custom CA

Pass a PEM file path or a sequence of paths. Files are read and validated
when FogHTTP creates the transport, typically on the first request.

```python
from pathlib import Path

import foghttp

ca_file = Path("/etc/company/ca.pem")
tls = foghttp.TLSConfig(ca_certificates=ca_file)
with foghttp.Client(tls=tls) as client:
    response = client.get("https://api.internal/health")
    response.raise_for_status()
```

## Custom-Only CA

To limit trust to the private CA in the example, set
`trust_webpki_roots=False` on the same configuration. Custom-only mode
requires at least one CA file.

## Native Roots And Environment

With `trust_env=True` and no explicit `tls=`, FogHTTP snapshots the
`SSL_CERT_FILE` path at client creation and adds those roots to WebPKI.
Explicit `tls=` takes precedence. `SSL_CERT_DIR` is ignored.
[Proxy and environment settings](./proxies.md#trust_env)

## Unsupported Unsafe Modes

Certificate and hostname verification are always enabled. FogHTTP offers no
`verify=False`, certificate fingerprint pinning or SPKI pinning.

## Current Boundaries

`TLSConfig` configures trust roots. It does not accept an arbitrary
`ssl.SSLContext` or configure a client certificate for mutual TLS.
