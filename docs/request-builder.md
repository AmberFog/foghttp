# Building requests

`Client` and `AsyncClient` use the same rules for method shortcuts, `request()`,
`stream()` and `build_request()`. Prepare a request when you need to inspect
or change it before sending. See the [runnable example](../examples/request_builder_compatibility.py)
or the [HTTPX migration guide](./httpx-migration.md).

## Client Ownership When Migrating

Use an explicitly owned client and reuse it across related requests. Its
defaults and connection pool belong to that client. See
[Explicit client ownership](./lifecycle.md#explicit-client-ownership).

## Compatibility Matrix

| To set | Use |
| --- | --- |
| Method and URL | `request(method, url)`. Methods normalize to uppercase. Relative URLs need a client `base_url`. Put query values in `params=`. A base URL with a query or fragment is rejected. |
| Query parameters | `params=` accepts mappings, repeated pairs or raw query strings. |
| Headers | `headers=` accepts mappings, pairs or `foghttp.Headers`. Lookups are case-insensitive and repeated values are preserved. |
| Request body | Choose `json=`, `content=`, `data=` or `files=`. [Body combinations](#body-conflict-matrix) |
| Request-scoped metadata | `extensions=` travels with the request and its policy hooks without being serialized. |
| Timeout | `timeout=Timeouts(...)` replaces request timeouts. Set the connector timeout on the [client](./timeouts.md#client-defaults-and-request-overrides). |
| Session behavior | Configure [auth](./auth.md), [cookies](./cookies.md), [proxy routing](./proxies.md) and [redirects](./redirects.md) on the client. |

`get()` and `head()` omit body parameters. If your endpoint requires a body on
these methods, use `request("GET", ..., content=...)` or its HEAD equivalent.

## HTTP QUERY

Use `client.query(url, json=...)` or pass `"QUERY"` to the generic methods.
A QUERY's content and media type identify the query. For opaque `content=` or
raw `data=`, set `Content-Type` explicitly. Read `Accept-Query` through
`response.headers` if needed.

QUERY is safe and idempotent and is eligible for opt-in retries when its body
can be replayed. See [QUERY redirects](./redirects.md#query-method-rules) and
[RFC 10008](https://www.rfc-editor.org/rfc/rfc10008.html). FogHTTP provides no
HTTP cache. An application cache for QUERY must account for the request content
and its metadata as well as the URL.

## Merge Order

- **URL.** Resolve against `base_url`, keep the URL's existing query, then
  append client parameters and per-request parameters in order. Repeated keys
  remain present.
- **Headers.** Client defaults have lowest priority, followed by auth headers,
  then per-request or body-generated headers. Overriding a name replaces all
  its default values case-insensitively. Later changes to a prepared header
  remain authoritative.

## Accept-Encoding Negotiation

Set `auto_accept_encoding=True` to advertise `gzip, deflate, br` on buffered
requests or streams opened with `decode_content=True`. Automatic advertisement
defaults to off. Raw streams preserve explicit headers and never add this
header automatically. Negotiation and [content decoding](./streaming.md#content-decoding)
are separate settings.

On send, an explicit boolean `send(..., auto_accept_encoding=...)` wins over
the request's stored value, then the sending client's default. A built request
stores the constructing client's resolved setting, including `False`. A direct
`Request(..., auto_accept_encoding=None)` inherits the sending client instead.
Generating a header for that send leaves the prepared request unchanged.

An explicit header, including an empty value, repeated fields or `q=0`, wins.
Auth sees the generated default before signing and can replace it. A recorded
removal is respected. Omitting the header permits the server to choose an
encoding. Use `Accept-Encoding: identity` to request the unencoded
representation for ranges. Decoding compressed `206` responses is unsupported.
Request and send overrides accept only booleans or `None` for inheritance.

## Request Extensions

Use a namespaced key such as `extensions={"example.request_id": "request-42"}`.
Keys must be nonempty strings. FogHTTP reserves the case-insensitive `foghttp.*`
namespace. FogHTTP takes a shallow immutable snapshot. Values remain references,
so store small, stable values and keep sockets, clients and tasks with their owners.

Read the metadata from `request.extensions`, a policy hook's request, or
`response.request.extensions`, including redirect history. It is excluded
from headers, the URL, the body and default representations.

## Sync Example

```python
import foghttp

with foghttp.Client(base_url="https://api.example.com/v1", params={"api-version": "1"}) as client:
    response = client.post(
        "users?debug=1",
        params=[("role", "admin"), ("role", "operator")],
        json={"name": "Ada"},
    )
    response.raise_for_status()
```

The resulting query is `debug=1&api-version=1&role=admin&role=operator`.

## Async Example

```python
import foghttp

async with foghttp.AsyncClient(base_url="https://api.example.com/v1") as client:
    response = await client.post("users", json={"name": "Ada"})
    response.raise_for_status()
```

## Form Data

Pass a mapping or repeated pairs to `data=` for a buffered
`application/x-www-form-urlencoded` body. Raw `str` and `bytes` are sent as
already encoded content. They receive no inferred media type.

## Multipart Files

```python
import foghttp

with foghttp.Client(base_url="https://api.example.com") as client:
    with open("avatar.png", "rb") as avatar:
        response = client.post(
            "profile/avatar",
            data={"description": "profile"},
            files={"file": ("avatar.png", avatar, "image/png")},
        )
    response.raise_for_status()
```

FogHTTP generates the multipart boundary. If setting `Content-Type` explicitly,
use `multipart/form-data` without a boundary parameter. Field names,
filenames and part content types must be printable ASCII. A direct file passed
through `files=` remains caller-owned. See [Upload ownership](./upload-types.md#ownership-and-cleanup).

## Prepared Requests

```python
import foghttp

with foghttp.Client(base_url="https://api.example.com/v1") as client:
    request = client.build_request("POST", "users", json={"name": "Ada"})
    request.headers["x-trace"] = "create-user"
    response = client.send(request)
    response.raise_for_status()
```

Building a request opens no sockets and takes no pool slots. Sending it
through another client does not reapply that client's builder defaults.

## JSON codecs

`Client` and `AsyncClient` accept a `json_codec` with synchronous `encode` and
`decode` methods. The default (`None`) uses Python's `json` module with the
compatibility rules below. See [JSONCodec](./typing.md#jsoncodec) for a custom
object and an example using `msgspec.json`.

If you use `json=None`, FogHTTP does not call `encode()` or prepare a JSON
body. You can use `content=`, `data=` or `files=` for the request body.
When FogHTTP prepares a body from `json=`, it calls `encode()` one time.
If you send the request through another client, retry it or follow a redirect
that preserves the body, FogHTTP reuses the prepared bytes.

The sending client supplies the decoder for the response
and for buffered redirect history, including history on streaming responses.
Each call to `response.json()` gives the decoder `response.content`.
You can also use `response.json()` after `client.close()` or `await client.aclose()`.
A manually constructed `Response` uses the default.

Custom codec errors propagate directly. FogHTTP never retries a failed
conversion or switches codecs.

### Migrating from 0.4.2

| Input | 0.4.2 | 0.4.3 default |
| --- | --- | --- |
| `json=1e-7` | `1e-7` | `1e-07`. Python's float formatting can change the bytes of a finite number. |
| `NaN`, `Infinity`, `-Infinity` in requests | `null` | `null`, also in arrays and objects |
| `datetime`, `date`, `time` with `tzinfo=None`, `UUID` | ISO date/time strings and canonical UUID strings | Same for ordinary values, including `+00:00` for UTC. `datetime.isoformat()` also preserves offset seconds previously rounded to minutes. |
| Dataclass instance | Public entries in the instance's `__dict__`, or public declared fields if the class defines its own `__slots__` or the instance has no `__dict__` | Same selection. When the encoder selects declared fields, it uses `getattr()`. If attribute lookup raises `AttributeError`, the encoder does not include the field. |
| Enum, tuple | Enum value, array | Same |
| Subclasses of `tuple` (including `NamedTuple`), `float`, date/time types or `UUID` that are neither enums nor dataclasses | `TypeError` | `TypeError` |
| `2**64`, integers below `-2**63`, keys other than plain `str` (including `StrEnum`), unpaired surrogates in requests | `TypeError` | `TypeError` |
| Unicode strings | Compact UTF-8 | Compact UTF-8 |
| Malformed JSON, invalid UTF-8, BOM, unpaired surrogates, non-finite numbers or `1e400` in responses | `orjson.JSONDecodeError` | `json.JSONDecodeError` |
| Large response integers | Exact within the supported 64-bit range. Larger values could lose precision as floats. | Python integers up to the interpreter's configured decimal digit limit. Exceeding it raises `json.JSONDecodeError`. |

Both versions serialize subclasses of `str`, `int`, `list` and `dict` using
their built-in storage, even for dataclasses and enums with a different
`.value`. Overriding `items()` or `__iter__()` does not filter the request
body. Build a plain dictionary or list to send only selected entries.

For ordinary dataclasses, public attributes added after construction are
included. A class default that was never assigned to the instance is omitted.
If a subclass has a `__dict__` and only inherits slots, fields stored in those
slots are omitted. Pass an explicit dictionary to include them.
`repr=False` does not exclude an assigned attribute from JSON. Build an
explicit dictionary of allowed fields when the object holds sensitive data.

Catch `json.JSONDecodeError` for the default decoder. The maximum nesting
depth now depends on the interpreter and its JSON scanner. Deep documents
accepted in 0.4.2 can fail on CPython 3.11. If your application depends on a
specific nesting limit, select a codec that supports it.

Sign `request.content` after building the request. If the
server requires a specific byte representation, supply a compatible codec or
send pre-encoded `content=` with an explicit `Content-Type: application/json`.

## Body Conflict Matrix

| Input | Body |
| --- | --- |
| All four arguments (`json`, `data`, `content`, `files`) are omitted or set to `None` | No request body. |
| `json=` | JSON via the client's codec, including `False`, `0`, `{}` and `[]`. Sets `application/json` unless overridden. |
| `content=` | Buffered bytes or UTF-8 text, a binary file, a bytes-like stream or a zero-argument factory. Async streams require `AsyncClient`. |
| `data={}` or `data=[]` | Empty form body. Iterators of body chunks are unsupported here. |
| `files={}` or `files=[]` | Empty multipart body. |
| `files=` and a mapping or repeated pairs in `data=` | Multipart file parts and form fields. Raw `data=` with files raises `TypeError`. |
| Other competing body sources | `ValueError`. |

An empty string or empty bytes through `content=` is an empty buffered body.
FogHTTP owns `Content-Length` and `Transfer-Encoding`. A binary source has a
known remaining length only for unmodified standard-library `BytesIO`,
`FileIO`, or `BufferedReader`/`BufferedRandom` directly over unmodified
`FileIO` for a regular file. Other readers stream with unknown length,
including wrappers and subclasses. The same rules apply to multipart parts.
For resend behavior, see [Replayability](./upload-types.md#replayability).

## Intentional Differences

FogHTTP requires verified TLS and supports synchronous callable auth and
Basic credentials. For OAuth flows or an asynchronous token provider, arrange
credentials outside the request path. See [Authentication](./auth.md) and
[HTTPX migration](./httpx-migration.md).
