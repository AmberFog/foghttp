# SSRF Protection

Enable `SSRFPolicy` on a client that accepts URLs from untrusted sources.
By default the option is off. Passing `SSRFPolicy()` allows HTTP and HTTPS
to public destinations and checks redirects and DNS answers.

```python
import foghttp

policy = foghttp.SSRFPolicy(
    allowed_schemes=("https",),
    allowed_origins=("https://api.example.com",),
    allowed_domains=("downloads.example.org",),
)

with foghttp.Client(ssrf=policy) as client:
    response = client.get("https://api.example.com/health")
    response.raise_for_status()
```

The same policy works with `AsyncClient`. The guard checks IPv4, IPv6 and
recognized embedded IPv4 forms. Loopback, private, link-local, metadata,
multicast, unspecified and reserved destinations are blocked by default.

## Destination Allowlists

- **Schemes.** Select HTTP, HTTPS or both. The default permits both.
- **Origins.** Match the exact normalized scheme, host and effective port.
  Supply an authority and optionally a trailing slash. Paths, query strings,
  fragments and ambiguous IP spellings are rejected.
- **Domains.** A bare DNS name matches the apex and subdomains on label
  boundaries. Wildcards, ports, IP literals and paths are rejected.

With both destination lists empty, public destinations on permitted schemes
are eligible. Otherwise the destination must match an origin **or** a domain.
Allowlisted DNS names still undergo IP validation.

An exact origin containing an IP literal can allow a trusted private
endpoint, including its specific port. Configure exceptions from trusted
application settings. Metadata, multicast, unspecified and reserved addresses
remain blocked even when listed.

## Redirect And DNS Enforcement

FogHTTP checks the initial destination and each redirect it follows. On
resolution it validates every returned address. One disallowed address
rejects the whole answer. The connector uses the validated addresses
without a second lookup. New resolutions repeat validation, and a pool may
reuse an already validated connection.

A selected proxy route is rejected because a proxy can resolve the target
itself. Use network egress policy when routing requires a proxy or a
deployment-specific address translator. Newly allocated IPv6 ranges can
remain blocked until the library's registry snapshot is updated.

## Errors And Privacy

Catch `foghttp.SSRFError`, a `RequestError`, and inspect `error.reason`.
`SSRFViolationReason` distinguishes `DESTINATION_NOT_ALLOWED`,
`NON_PUBLIC_ADDRESS`, `PROXY_RESOLUTION_UNSUPPORTED`, and
`SCHEME_NOT_ALLOWED`. `UNKNOWN` means a classification is unavailable.
Diagnostics include only the normalized origin or DNS hostname, excluding
userinfo, path, query, fragment and resolved-address details.

Address classification follows the IANA [IPv4 special-purpose](https://www.iana.org/assignments/iana-ipv4-special-registry/iana-ipv4-special-registry.xhtml),
[IPv6 special-purpose](https://www.iana.org/assignments/iana-ipv6-special-registry/iana-ipv6-special-registry.xhtml)
and [IPv6 global-unicast](https://www.iana.org/assignments/ipv6-unicast-address-assignments/ipv6-unicast-address-assignments.xhtml)
registries. For network-level controls, see the
[OWASP SSRF Prevention Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html).
