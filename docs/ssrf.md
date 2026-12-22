# SSRF Protection

Use `SSRFPolicy` for URLs from untrusted sources. The default for SSRF protection
is off. `SSRFPolicy()` accepts HTTP and HTTPS to public destinations. It validates
redirects and DNS answers. The policy rejects the loopback address in this example
before it opens a connection.

```python
import foghttp

with foghttp.Client(ssrf=foghttp.SSRFPolicy()) as client:
    try:
        client.get("http://127.0.0.1/")
    except foghttp.SSRFError as error:
        print(error.reason.value)  # non_public_address
```

You can use the same policy with `AsyncClient`. The policy validates IPv4, IPv6
and recognized embedded IPv4 forms. With the default SSRF policy on, FogHTTP
rejects loopback, private, link-local, metadata, multicast, unspecified and
reserved destinations.

## Destination Allowlists

- `allowed_schemes` accepts a collection of schemes. The default collection
  contains `"http"` and `"https"`. You can select one of these schemes or the two
  schemes.
- For `allowed_origins`, the normalized scheme, host and effective port must be
  the same. Supply the scheme and authority (for example,
  `https://api.example.com`). A trailing slash is optional. FogHTTP rejects paths,
  query strings, fragments and ambiguous IP spellings.
- `allowed_domains` accepts bare DNS names. Each name matches the apex and
  subdomains on label boundaries. FogHTTP rejects wildcards, ports, IP literals
  and paths.

If the two lists are empty, FogHTTP accepts public destinations with permitted
schemes. If a list contains entries, the destination must match an origin **or** a
domain. FogHTTP also validates IP addresses for permitted DNS names.

You can set an exception for a private, loopback or link-local IP address in
`allowed_origins`. The scheme and port must also match. Use only trusted
application settings for exceptions. FogHTTP always rejects metadata, multicast,
unspecified and reserved addresses.

## Redirect And DNS Enforcement

FogHTTP validates the initial destination and each redirect it follows. For each
DNS answer, FogHTTP validates each address. If the policy rejects one address,
FogHTTP rejects the full answer. The connector uses the validated addresses
without a second lookup. The pool can use a validated connection again.

FogHTTP rejects the selected proxy route because the proxy can resolve the target.
If you must use a proxy or a custom address translator, use a network egress
policy. FogHTTP can reject new IPv6 ranges until the next registry update in the
library.

## Errors And Privacy

Catch `foghttp.SSRFError`, a `RequestError`. Examine `error.reason`. The values of
`SSRFViolationReason` include `DESTINATION_NOT_ALLOWED`, `NON_PUBLIC_ADDRESS`,
`PROXY_RESOLUTION_UNSUPPORTED` and `SCHEME_NOT_ALLOWED`. For `UNKNOWN`, no
classification is available. Diagnostics include only the normalized origin or DNS
hostname. They do not include userinfo, path, query, fragment or resolved
addresses.

FogHTTP uses the IANA
[IPv4 special-purpose](https://www.iana.org/assignments/iana-ipv4-special-registry/iana-ipv4-special-registry.xhtml),
[IPv6 special-purpose](https://www.iana.org/assignments/iana-ipv6-special-registry/iana-ipv6-special-registry.xhtml)
and
[IPv6 global-unicast](https://www.iana.org/assignments/ipv6-unicast-address-assignments/ipv6-unicast-address-assignments.xhtml)
registries for address classification. For network controls, refer to the
[OWASP SSRF Prevention Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html).
