# Upload Typing Contracts

For the full upload body, use `content=`. For multipart parts, use `files=`. If
FogHTTP must send a stream again, use a factory. The source type and parameter
identify the owner of the provider.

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

assert list(stream) == list(factory()) == [b"chunk"]
```

| Type | Meaning |
|---|---|
| `BodyChunk` | A request body chunk (`bytes`, `bytearray` or `memoryview`). |
| `SyncByteStream` | A synchronous iterable that supplies bytes-like chunks. |
| `AsyncByteStream` | An asynchronous iterable that supplies bytes-like chunks. |
| `SyncByteStreamFactory` | Callable that returns a new `SyncByteStream` for each attempt. |
| `AsyncByteStreamFactory` | Synchronous callable that returns a new `AsyncByteStream` for each attempt. You can use an async generator function. You cannot use a coroutine function. |
| `BinaryFile` | Binary file-like object with `read(size: int = -1, /) -> bytes`. |
| `SyncMultipartFileContent` | Bytes-like chunk, binary file, sync byte stream, or sync byte-stream factory for a file part. |
| `SyncMultipartFileTuple` | `(filename, content)` or `(filename, content, content_type)` for sync multipart APIs. |
| `SyncMultipartFileValue` | Sync file content or sync file tuple. |
| `SyncMultipartFiles` | A mapping or a sequence of pairs. Each pair contains a field name and a `SyncMultipartFileValue`. |
| `AsyncMultipartFileContent` | Bytes-like chunk, binary file, sync or async byte stream, or sync/async byte-stream factory for a file part in an async request. |
| `AsyncMultipartFileTuple` | `(filename, content)` or `(filename, content, content_type)` for async multipart APIs. |
| `AsyncMultipartFileValue` | Async file content or async file tuple. |
| `AsyncMultipartFiles` | A mapping or a sequence of pairs. Each pair contains a field name and an `AsyncMultipartFileValue`. |

## Replayability

FogHTTP cannot send a direct stream or binary file again. If a redirect makes this
necessary, FogHTTP raises `RequestError`. A [retry policy](./retries.md) does not
start a retry. FogHTTP can send buffered content and bytes-like multipart parts
again.

For a stream, use a zero-argument factory that supplies a new source with the same
bytes for each attempt. You can use factories with buffered parts. If you use a
factory with a direct stream or binary file in one multipart body, FogHTTP raises
`TypeError`.

FogHTTP identifies a callable object with a binary file or byte stream interface
as a direct provider. A chunk must be `bytes`, `bytearray` or `memoryview`. For
buffered `content=`, use `bytes` or `str`. FogHTTP copies mutable chunks before it
waits for capacity. For native buffering, refer to
[Upload byte limits](./timeouts.md#upload-byte-limits).

## Ownership And Cleanup

| Source | Who closes it |
| --- | --- |
| Direct stream or binary file as `content=` | FogHTTP takes ownership on transport handoff, before pool admission or iteration. It schedules cleanup on success, timeout, cancellation, errors and client shutdown. |
| Direct stream or binary file as a multipart part in `files=` | You must close the source after the request. FogHTTP closes a different iterator if the source supplies one. |
| Factory through `content=` or `files=` | The caller owns the factory. FogHTTP owns each provider that the factory returns. This includes a provider with an unknown stream type for a multipart request. |
| Buffered `content=`, `data=` or bytes-like multipart parts | There is no external provider to close. FogHTTP encodes form fields when it builds the request. FogHTTP rejects file-like objects and streaming providers in `data=`. The caller keeps ownership. |

You keep ownership of a direct `content=` provider until transport handoff. This
includes unsent prepared requests, validation errors before handoff and stream
contexts that you do not enter. You also keep ownership if a synchronous client
rejects a direct async provider.

For each provider that FogHTTP owns, it calls the applicable `close()` or
`aclose()` a maximum of one time. FogHTTP suppresses ordinary cleanup exceptions.
Control exceptions (for example, `GeneratorExit`) can propagate. Cancellation can
stop the wait for cleanup. If a factory and its cleanup each raise an exception,
FogHTTP keeps the factory exception. Cleanup can continue after the wait timeout.

Async clients use worker threads for synchronous close callbacks. If a synchronous
client rejects an async product from a factory, a worker runs its async cleanup.

### Cleanup Admission And Execution

All clients in a process share 4,096 reservation units and a maximum of eight
active cleanup callbacks. Before FogHTTP takes ownership or calls a factory, it
reserves capacity for a provider and a possible different iterator. If capacity is
not sufficient, FogHTTP raises `LifecycleError`. It does not call a rejected
factory. The caller keeps ownership of a rejected direct source. FogHTTP does the
cleanup for parts that it accepted before the error.

If FogHTTP has the iterator, it closes the iterator before the source. If iterator
creation blocks, an interruption can close the source first. FogHTTP keeps
capacity for the iterator until creation completes.

Synchronous callbacks run on dedicated workers. Async cleanup that starts on an
event loop stays on that loop. Request cancellation and wait timeouts do not
release capacity that cleanup uses. A permanently blocked callback or cleanup that
cannot complete on a closed loop can prevent release. After a fork, the child has
its own capacity. It does not change resources in the parent process.
