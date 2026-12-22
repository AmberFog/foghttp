# TLS Trust

FogHTTP validates the target hostname and certificate chain for each HTTPS
connection. FogHTTP also does these checks for connections through a proxy. Use
the same `TLSConfig` with `Client` or `AsyncClient`.

## Trust Modes

| Certificates that the client accepts | Configuration |
| --- | --- |
| Public certificates | Default client with WebPKI roots from FogHTTP |
| Public certificates and certificates from a private CA | `TLSConfig(ca_certificates=ca_file)` |
| Only certificates from the CAs that you select | `TLSConfig(ca_certificates=ca_file, trust_webpki_roots=False)` |

## Default Trust

The default configuration uses the WebPKI roots that FogHTTP supplies. FogHTTP
does not automatically use the system trust store.

## WebPKI Plus Custom CA

Set `CA_FILE` to the path of a PEM file with one or more CA certificates. You can
also give FogHTTP a sequence of paths. FogHTTP reads the files when it starts the
transport, usually at the initial request. A missing file or incorrect PEM data
can cause `ConfigurationError`. This example keeps the WebPKI roots.

```python
import os

import foghttp

ca_file = os.environ["CA_FILE"]
tls = foghttp.TLSConfig(ca_certificates=ca_file)
with foghttp.Client(tls=tls) as client:
    response = client.get("https://httpbin.org/get")
    response.raise_for_status()
    print(response.status_code)  # 200
```

## Custom-Only CA

To accept only certificates from the CAs in your files, set
`trust_webpki_roots=False` in the same configuration. In this mode, a minimum of
one CA certificate is necessary. If you disable the WebPKI roots, the file must
contain a trust root for the target.

## Native Roots And Environment

If you use `trust_env=True` without `tls=`, FogHTTP records the `SSL_CERT_FILE`
path at client creation. In this configuration, FogHTTP adds the roots from this
file to the WebPKI roots. If you give FogHTTP a `TLSConfig` object in `tls=`,
FogHTTP ignores `SSL_CERT_FILE`. FogHTTP ignores `SSL_CERT_DIR`. Refer to
[Proxy and environment settings](./proxies.md#trust_env).

<a id="unsupported-unsafe-modes"></a>

## Certificate And Hostname Checks

FogHTTP always validates the certificate and the hostname. You cannot use
`verify=False`, certificate fingerprint pinning or SPKI pinning with FogHTTP.

<a id="current-boundaries"></a>

## TLS Configuration

Use `TLSConfig` to set the trust roots. `TLSConfig` does not accept an
`ssl.SSLContext` or set a client certificate for mutual TLS.
