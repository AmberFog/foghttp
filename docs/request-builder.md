<a id="building-requests"></a>

# Request builder

`Client` and `AsyncClient` use the same rules for method shortcuts, `request()`,
`stream()` and `build_request()`. To examine or change a request before you send
it, use `build_request()`. Refer to the
[example script](../examples/request_builder_compatibility.py) or the
[HTTPX migration guide](./httpx-migration.md).

<a id="client-ownership-when-migrating"></a>

## Client ownership

Use one client with a specified owner for related requests. Each client has its
defaults and connection pool. Refer to
[Explicit client ownership](./lifecycle.md#explicit-client-ownership).

## Compatibility Matrix

| To set | Use |
| --- | --- |
| Method and URL | `request(method, url)`. FogHTTP changes method names to uppercase. For relative URLs, set `base_url` on the client. Put query values in `params=`. FogHTTP rejects a base URL with a query or fragment. |
| Query parameters | `params=` accepts mappings, key-value pairs or raw query strings. Different pairs can have the same key. |
| Headers | `headers=` accepts mappings, pairs or `foghttp.Headers`. Header lookups ignore letter case. FogHTTP keeps all values for each header. |
| Request body | Select `json=`, `content=`, `data=` or `files=`. [Body combinations](#body-conflict-matrix) |
| Request-scoped metadata | The request and its policy hooks have access to `extensions=`. FogHTTP does not serialize this metadata. |
| Timeout | Set `timeout=Timeouts(...)` on `request()`, `stream()`, `send()` or a method shortcut. `build_request()` does not accept `timeout`. Set the connector timeout on the [client](./timeouts.md#client-defaults-and-request-overrides). |
| Session behavior | Set [auth](./auth.md), [cookies](./cookies.md), [proxy routing](./proxies.md) and [redirects](./redirects.md) on the client. |

`get()` and `head()` do not accept body parameters. For a GET request with a body,
use `request("GET", ..., content=...)`. For HEAD with a body, use the same method
with `"HEAD"`.

## HTTP QUERY

Use `client.query(url, json=...)` or use `"QUERY"` with the generic methods. The
content and media type of a QUERY request identify the query. For opaque
`content=` or raw `data=`, set `Content-Type`. If necessary, read `Accept-Query`
from `response.headers`.

QUERY is safe and idempotent. If you enable retries, FogHTTP can retry QUERY only
if it can send the body again. Refer to
[QUERY redirects](./redirects.md#query-method-rules) and
[RFC 10008](https://www.rfc-editor.org/rfc/rfc10008.html).

FogHTTP has no HTTP cache. An application cache for QUERY must use the URL,
request content and request metadata.

<a id="merge-order"></a>

## Merge sequence

- **URL.** FogHTTP uses `base_url` to resolve the path. It keeps the query in the
  URL. It adds client parameters first and then request parameters. It keeps
  duplicate keys.
- **Headers.** FogHTTP first uses client defaults. Authentication headers override
  these defaults. Request headers and headers from the body override
  authentication headers and defaults. For each header name, FogHTTP ignores
  letter case and replaces all default values. FogHTTP keeps subsequent changes to
  prepared headers.

## Accept-Encoding Negotiation

To advertise `gzip, deflate, br` for buffered requests or streams with
`decode_content=True`, set `auto_accept_encoding=True`. The default for automatic
negotiation is off. Raw streams keep the headers you set. FogHTTP does not
automatically add this header to raw streams. You can set negotiation and
[content decoding](./streaming.md#content-decoding) independently.

FogHTTP first uses a Boolean value in `send(..., auto_accept_encoding=...)`. If
there is no Boolean override, FogHTTP uses the value in the request, then the
client default. `build_request()` saves the value that its client selects. This
includes `False`. A direct `Request(..., auto_accept_encoding=None)` uses the
default of the client that sends it. An automatic header for one send does not
change the prepared request.

A request header overrides automatic negotiation. This rule includes empty values,
fields with the same name and `q=0`. An authentication hook can replace a client
default or the automatic header.

If the client that builds the request has `auth`, FogHTTP records header removals.
If the client has no `auth`, automatic negotiation can add a removed header again.
To prevent automatic generation for one send, use
`send(request, auto_accept_encoding=False)`. This keeps explicit headers and
headers from authentication. Overrides accept only booleans or `None`.

If you do not set the header, the server can select an encoding.
For a range request, use `Accept-Encoding: identity`.
A decoded stream rejects a compressed `206` response. A raw stream gives you
the encoded bytes. For a buffered response, FogHTTP tries to decode known
content codings.

## Request Extensions

Use a namespaced key (for example,
`extensions={"example.request_id": "request-42"}`). Keys must be nonempty strings.
FogHTTP reserves the case-insensitive `foghttp.*` namespace.

FogHTTP copies the mapping. You cannot change the copy. It keeps the same
Python objects as values. Keep sockets, clients and tasks with their owners.

Read the metadata from `request.extensions`, the request in a policy hook or
`response.request.extensions`. You can also read this metadata in redirect
history. FogHTTP does not include it in headers, the URL, the body or default
representations.

## Sync Example

```python
import foghttp

with foghttp.Client(base_url="https://httpbin.org", params={"api-version": "1"}) as client:
    response = client.post(
        "post?debug=1",
        params=[("role", "admin"), ("role", "operator")],
        json={"name": "Ada"},
    )
    response.raise_for_status()
    print(response.json()["args"]["role"])  # ['admin', 'operator']
```

The query is `debug=1&api-version=1&role=admin&role=operator`.

## Async Example

```python
import asyncio

import foghttp


async def main() -> None:
    async with foghttp.AsyncClient(base_url="https://httpbin.org") as client:
        response = await client.post("post", json={"name": "Ada"})
        response.raise_for_status()
        print(response.json()["json"])  # {'name': 'Ada'}


asyncio.run(main())
```

## Form Data

For a buffered `application/x-www-form-urlencoded` body, use a mapping or
key-value pairs in `data=`. Different pairs can have the same key. For raw
`data=`, FogHTTP encodes `str` as UTF-8 and sends `bytes` without conversion. It
does not add a media type.

## Multipart Files

```python
import foghttp

with foghttp.Client() as client:
    response = client.post(
        "https://httpbin.org/post",
        data={"description": "report"},
        files={"file": ("report.txt", b"Total: 7", "text/plain")},
    )
    response.raise_for_status()
    print(response.json()["files"])  # {'file': 'Total: 7'}
```

FogHTTP sets the multipart boundary. If you set `Content-Type`, use
`multipart/form-data` without a boundary parameter. Field names, filenames and
part content types must use printable ASCII (`0x20` thru `0x7E`). Supply a
nonempty filename. Without a tuple, FogHTTP uses the last component of the file
name or the field name.

Close direct files in `files=`. Refer to
[Upload ownership](./upload-types.md#ownership-and-cleanup).

## Prepared Requests

```python
import foghttp

with foghttp.Client(base_url="https://httpbin.org") as client:
    request = client.build_request("POST", "post", json={"name": "Ada"})
    request.headers["x-trace"] = "create-user"
    response = client.send(request)
    response.raise_for_status()
    print(response.request.headers["x-trace"])  # create-user
```

`build_request()` opens no sockets and uses no pool slots. If a different client
sends the request, it does not use its builder defaults again.

## JSON codecs

`Client` and `AsyncClient` accept a `json_codec` with synchronous `encode` and
`decode` methods. The default (`None`) uses the Python `json` module with the
compatibility rules that follow. Refer to [JSONCodec](./typing.md#jsoncodec) for a
custom object and an example with `msgspec.json`.

If you use `json=None`, FogHTTP does not call `encode()` or prepare a JSON body.
You can use `content=`, `data=` or `files=` for the request body. When FogHTTP
prepares a body from `json=`, it calls `encode()` one time. FogHTTP uses the
prepared bytes again for a different client, a retry or a redirect that keeps the
body.

The client that sends the request supplies the decoder for the response and for
buffered redirect history. This includes history for streaming responses. Each
call to `response.json()` gives the decoder `response.content`. You can also use
`response.json()` after `client.close()` or `await client.aclose()`. A `Response`
that you make directly uses the default.

Custom codec errors propagate directly. FogHTTP does not retry the conversion or
change codecs. If a method returns a coroutine, FogHTTP raises `TypeError`.
FogHTTP does not close the coroutine. The codec must do the cleanup.

<a id="migrating-from-042"></a>

### Migration from 0.4.2

| Input | 0.4.2 | 0.4.3 default |
| --- | --- | --- |
| `json=1e-7` | `1e-7` | `1e-07`. Python float formatting can change the bytes of a finite number. |
| `NaN`, `Infinity`, `-Infinity` in requests | `null` | `null`, also in arrays and objects |
| `datetime`, `date`, `time` with `tzinfo=None`, `UUID` | ISO date/time strings and canonical UUID strings | Same for values of these types. This includes `+00:00` for UTC. `datetime.isoformat()` also keeps offset seconds that 0.4.2 rounded to minutes. |
| Dataclass instance | Public entries in the instance dictionary (`__dict__`). If the class declares `__slots__` or the instance has no `__dict__`, the encoder uses public declared fields. | Same selection. For declared fields, the encoder uses `getattr()`. If attribute lookup raises `AttributeError`, the encoder does not include the field. |
| Enum, tuple | Enum value, array | Same |
| Subclasses of `tuple` (also `NamedTuple`), `float`, date/time types or `UUID` that are not enums or dataclasses | `TypeError` | `TypeError` |
| `2**64`, integers less than `-2**63`, keys other than plain `str` (also `StrEnum`), unpaired surrogates in requests | `TypeError` | `TypeError` |
| Unicode strings | Compact UTF-8 | Compact UTF-8 |
| Malformed JSON, invalid UTF-8, BOM, unpaired surrogates, non-finite numbers or `1e400` in responses | `orjson.JSONDecodeError` | `json.JSONDecodeError` |
| Large response integers | No change in precision in the 64-bit range. If version 0.4.2 converts larger integers to floats, precision can decrease. | The interpreter sets the maximum number of decimal digits for Python integers. If the count is more than this limit, FogHTTP raises `json.JSONDecodeError`. |

Request integers must be in the range `-2**63` thru `2**64 - 1`. A `time` with
`tzinfo` other than `None` causes `TypeError`. A `datetime` can have `tzinfo`.

The two versions use built-in storage to serialize subclasses of `str`, `int`,
`list` and `dict`. This includes dataclasses and enums with a different `.value`.
Overrides of `items()` or `__iter__()` do not filter the request body. To send
only selected entries, make a plain dictionary or list.

For dataclasses that use the instance dictionary, FogHTTP includes public
attributes that you add after construction. FogHTTP ignores a class default if the
instance has no assignment for it. If a subclass has a `__dict__` and only
inherits slots, FogHTTP ignores fields in these slots. To include them, supply a
dictionary.

The option `repr=False` does not prevent serialization of a public field. If the
object contains sensitive data, make a dictionary of permitted fields.

Catch `json.JSONDecodeError` for the default decoder. The interpreter and its JSON
scanner set the maximum nesting depth. For JSON documents with many nested levels,
CPython 3.11 can reject input that FogHTTP 0.4.2 accepted. If a specified nesting
limit is necessary, select a codec with this limit.

After you build the request, sign `request.content`. If a specified byte
representation is necessary for the server, supply a compatible codec. You can
also send pre-encoded `content=` with `Content-Type: application/json`.

## Body Conflict Matrix

| Input | Body |
| --- | --- |
| For each of `json`, `data`, `content` and `files`, you supply no value or `None` | No request body. |
| `json=` | JSON with the client codec. This includes `False`, `0`, `{}` and `[]`. FogHTTP sets `application/json` unless you override it. |
| `content=` | Buffered bytes or UTF-8 text, a binary file, a bytes-like stream or a zero-argument factory. For async streams, use `AsyncClient`. |
| `data={}` or `data=[]` | Empty form body. FogHTTP does not accept iterators of body chunks here. |
| `files={}` or `files=[]` | Multipart body with a closing boundary and no parts if you do not supply `data=`. |
| `files=` and a mapping or key-value pairs in `data=` | Multipart file parts and form fields. Raw `data=` with files raises `TypeError`. |
| Other competing body sources | `ValueError`. |

An empty string or empty bytes in `content=` give an empty buffered body. Do not
set `Content-Length` or `Transfer-Encoding`. FogHTTP selects the framing headers.

For binary sources, FogHTTP knows the remaining length only for these standard
library types without modifications.

- `BytesIO` or `FileIO`

- `BufferedReader` or `BufferedRandom` directly on an unmodified `FileIO` for a
  regular file.

Other readers have unknown length. This includes wrappers and subclasses. FogHTTP
uses the same rules for multipart parts. If one part has an unknown length, the
total length is unknown. For replay, refer to
[Replayability](./upload-types.md#replayability).

## Intentional Differences

TLS verification is mandatory in FogHTTP. You can use synchronous callable
authentication or Basic credentials. For OAuth flows or an asynchronous token
provider, prepare credentials before the request. Refer to
[Authentication](./auth.md) and [HTTPX migration](./httpx-migration.md).
