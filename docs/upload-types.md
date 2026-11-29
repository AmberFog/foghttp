# Upload Typing Contracts

Use `content=` for the entire upload body and `files=` for individual
multipart parts. Use a factory when FogHTTP needs to send the body again.
Who closes a provider depends on how you pass it.

## Public Types

Import upload contracts from `foghttp.types`.

```python
from collections.abc import Iterator

from foghttp.types import SyncByteStream, SyncByteStreamFactory


class Chunks:
    def __iter__(self) -> Iterator[bytes]:
        yield b"chunk"


def replayable_chunks() -> SyncByteStream:
    return Chunks()


stream: SyncByteStream = Chunks()
factory: SyncByteStreamFactory = replayable_chunks
```

| Type | Meaning |
|---|---|
| `BodyChunk` | A request body chunk: `bytes`, `bytearray`, or `memoryview`. |
| `SyncByteStream` | Sync iterable body provider yielding bytes-like chunks. |
| `AsyncByteStream` | Async iterable body provider yielding bytes-like chunks. |
| `SyncByteStreamFactory` | Callable that returns a fresh sync byte stream for each send attempt. |
| `AsyncByteStreamFactory` | Callable that returns a fresh async byte stream for each send attempt. |
| `BinaryFile` | Binary file-like object with `read(size: int = -1, /) -> bytes`. |
| `SyncMultipartFileContent` | Bytes-like chunk, binary file, sync byte stream, or sync byte-stream factory for a file part. |
| `SyncMultipartFileTuple` | `(filename, content)` or `(filename, content, content_type)` for sync multipart APIs. |
| `SyncMultipartFileValue` | Sync file content or sync file tuple. |
| `SyncMultipartFiles` | Mapping or repeated pairs of sync multipart file values. |
| `AsyncMultipartFileContent` | Bytes-like chunk, binary file, sync or async byte stream, or sync/async byte-stream factory for an async multipart file part. |
| `AsyncMultipartFileTuple` | `(filename, content)` or `(filename, content, content_type)` for async multipart APIs. |
| `AsyncMultipartFileValue` | Async file content or async file tuple. |
| `AsyncMultipartFiles` | Mapping or repeated pairs of async multipart file values. |

## Replayability

A direct stream or binary file is a one-shot source. A redirect that would
need to resend it fails. A [retry policy](./retries.md) skips the retry.
Buffered content and bytes-like multipart parts can be sent again. For a
streamed body, pass a zero-argument factory that returns an independent
provider with the same bytes each time. A multipart request may combine
factories with buffered parts, but mixing factories and direct one-shot parts
raises an error.

A callable object that also acts as a binary file or byte stream is treated as
a direct provider. A chunk must be `bytes`, `bytearray` or `memoryview`.
Mutable chunks are snapshotted before waiting for capacity. See
[Upload byte limits](./timeouts.md#upload-byte-limits) for native buffering.

## Ownership And Cleanup

| How you pass a source | Who closes it |
| --- | --- |
| Direct stream or binary file as `content=` | FogHTTP takes ownership on transport handoff, before pool admission or iteration. It schedules cleanup on success, timeout, cancellation, errors and client shutdown. |
| Direct stream or binary file as a multipart part in `files=` | The caller keeps ownership. Use a context manager or `finally` block to close it after the request. |
| Factory through `content=` or `files=` | The caller owns the factory. FogHTTP owns each provider it returns, including a multipart product whose stream type could not be determined. |
| Buffered `content=`, `data=` or bytes-like multipart parts | No external provider to close. Form fields are encoded when building the request. File-like objects and streaming providers are unsupported as `data=` and stay caller-owned. |

An unsent prepared request, failed pre-transport validation, or an unentered
stream context leaves a direct `content=` provider with the caller. This
includes a direct async provider rejected by a sync client.

FogHTTP invokes an owned provider's applicable `close()` or `aclose()` at
most once. Normal cleanup exceptions are suppressed. Control exceptions such
as `GeneratorExit` can propagate. Cancellation can interrupt the caller's
wait. When cleanup also fails after a factory failure, the factory exception
remains primary. Cleanup waits are bounded and work may continue afterward.
Async clients run synchronous close callbacks off the event loop. If a sync
client rejects an async product returned by a factory, a worker runs its
async cleanup.

### Cleanup Admission And Execution

All clients in a process share 4,096 reservation units and at most eight
executing cleanup callbacks. FogHTTP reserves capacity for a provider and a
possible distinct iterator before taking ownership or calling a factory. If
capacity is exhausted, it raises `LifecycleError`. A rejected factory is never
called. A rejected direct source remains caller-owned. Previously accepted
parts still receive cleanup.

When the iterator is known, it is cleaned up before its source. If creating an
iterator blocks, interruption may close the source first while capacity stays
reserved for a late iterator. Synchronous callbacks run on dedicated workers.
Async cleanup scheduled on an event loop stays on that loop. Cancelling a
request or reaching the wait timeout does not release capacity still in use.
A permanently blocked callback or an unfinished cleanup on a closed loop can
leave capacity unavailable. After a fork, a child has its own capacity and
leaves parent-owned resources alone.
