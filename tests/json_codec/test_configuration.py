import asyncio
from collections.abc import AsyncIterator, Iterator
from functools import partial, partialmethod
from inspect import CORO_CREATED, getcoroutinestate
import subprocess
import sys
from types import AsyncGeneratorType, CoroutineType, GeneratorType, MethodType, SimpleNamespace, coroutine
from unittest.mock import AsyncMock, Mock

import pytest

import foghttp
from foghttp.messages import BODY_PARAMETER_CONFLICT


class EncoderOnly(foghttp.JSONCodec):
    def encode(self, value: object, /) -> bytes:
        return str(value).encode()


class DecoderOnly(foghttp.JSONCodec):
    def decode(self, data: bytes, /) -> str:
        return data.decode()


class AsyncMethod:
    async def __call__(self, *_args: object) -> bytes:
        return b"{}"


class AsyncItems:
    async def __call__(self, _value: object) -> AsyncIterator[int]:
        yield 1


class InheritedPartial(partial[object]):
    """Keep the original partial call implementation."""


class InheritedPartialMethod(partialmethod[object]):
    """Keep the original descriptor binding."""


class PartialDecoder:
    __call__ = partial(AsyncMethod())


class BoundDecoder:
    __call__ = MethodType(partial(AsyncMethod()), object())


class NestedDecoder:
    __call__ = AsyncMethod()


class NestedEncoder:
    __call__ = AsyncItems()


class OuterDecoder:
    __call__ = NestedDecoder()


@pytest.mark.parametrize(("codec_type", "missing"), [(EncoderOnly, "decode"), (DecoderOnly, "encode")])
def test_explicit_codec_subclass_requires_both_methods(codec_type: type[foghttp.JSONCodec], missing: str) -> None:
    with pytest.raises(TypeError, match=missing):
        codec_type()


@pytest.mark.parametrize("client_type", [foghttp.Client, foghttp.AsyncClient])
@pytest.mark.parametrize(
    ("codec", "method"),
    [
        (object(), "encode"),
        (SimpleNamespace(encode=bytes), "decode"),
        (SimpleNamespace(encode=None, decode=str), "encode"),
        (SimpleNamespace(encode=bytes, decode="secret"), "decode"),
        (SimpleNamespace(encode=AsyncMock(), decode=str), "encode"),
        (SimpleNamespace(encode=bytes, decode=AsyncMock()), "decode"),
        (SimpleNamespace(encode=partial(AsyncMethod()), decode=str), "encode"),
        (SimpleNamespace(encode=bytes, decode=partial(AsyncMethod())), "decode"),
        (SimpleNamespace(encode=InheritedPartial(AsyncMethod()), decode=str), "encode"),
        (SimpleNamespace(encode=bytes, decode=partial(AsyncItems())), "decode"),
        (SimpleNamespace(encode=bytes, decode=MethodType(partial(AsyncMethod()), object())), "decode"),
        (SimpleNamespace(encode=bytes, decode=PartialDecoder()), "decode"),
        (SimpleNamespace(encode=bytes, decode=BoundDecoder()), "decode"),
        (SimpleNamespace(encode=bytes, decode=NestedDecoder()), "decode"),
        (SimpleNamespace(encode=bytes, decode=OuterDecoder()), "decode"),
        (SimpleNamespace(encode=NestedEncoder(), decode=str), "encode"),
    ],
)
def test_invalid_codec_fails_at_construction(
    client_type: type[foghttp.Client | foghttp.AsyncClient],
    codec: object,
    method: str,
) -> None:
    with pytest.raises(TypeError, match=rf"json_codec\.{method}") as error:
        client_type(json_codec=codec)

    assert "secret" not in str(error.value)


def test_codec_accepts_a_synchronous_partial_override() -> None:
    class SyncEncoder(partial[bytes]):
        def __call__(self, _value: object) -> bytes:
            return b"{}"

    target = AsyncMock()
    codec = SimpleNamespace(encode=SyncEncoder(target), decode=partial(bytes))
    with foghttp.Client(json_codec=codec) as client:
        request = client.build_request("POST", "https://example.invalid", json={})
    assert request.content == b"{}"
    target.assert_not_called()


def test_codec_checks_the_actual_call_method(codec: Mock) -> None:
    class Mask(type):
        def __getattribute__(cls, name: str) -> object:
            if name == "__call__":
                return bytes if cls is Pending else AsyncMethod.__call__
            return super().__getattribute__(name)

    class Pending(AsyncMethod, metaclass=Mask):
        __slots__ = ()

    class Ready(metaclass=Mask):
        def __call__(self, _value: object) -> bytes:
            return b"{}"

    codec.encode = partial(Pending())
    with pytest.raises(TypeError, match=r"json_codec\.encode"):
        foghttp.Client(json_codec=codec)
    codec.encode = partial(Ready())
    with foghttp.Client(json_codec=codec) as client:
        assert client.build_request("POST", "https://example.invalid", json={}).content == b"{}"


@pytest.mark.parametrize("descriptor", [staticmethod, classmethod, partialmethod, InheritedPartialMethod])
def test_codec_rejects_wrapped_async_call_methods(descriptor: type, codec: Mock) -> None:
    class Wrapped:
        __call__ = descriptor(AsyncMethod.__call__)

    codec.decode = Wrapped()
    with pytest.raises(TypeError, match=r"json_codec\.decode"):
        foghttp.Client(json_codec=codec)


@pytest.mark.parametrize("descriptor", [staticmethod, classmethod, partial, partialmethod])
def test_codec_preserves_descriptor_binding(codec: Mock, descriptor: type) -> None:
    bound = Mock()

    class Descriptor(descriptor):
        def __get__(self, _instance: object, _owner: type) -> type[bytes]:
            bound()
            return bytes

    class Encoder:
        __call__ = Descriptor(AsyncMethod())

    class Wrapped:
        __call__ = Encoder()

    codec.encode = Wrapped()
    with foghttp.Client(json_codec=codec) as client:
        bound.assert_not_called()
        assert client.build_request("POST", "https://example.invalid", json=b"{}").content == b"{}"
    bound.assert_called_once_with()


@pytest.mark.parametrize("descriptor", [staticmethod, classmethod])
def test_codec_checks_the_callable_selected_by_binding(codec: Mock, descriptor: type) -> None:
    class Method(AsyncMethod):
        def __get__(self, _instance: object, _owner: type) -> type[bytes]:
            return bytes

    class Encoder:
        __call__ = descriptor(Method())

    codec.encode = Encoder()
    if descriptor is classmethod and sys.version_info < (3, 13):
        with foghttp.Client(json_codec=codec) as client:
            assert client.build_request("POST", "https://example.invalid", json=b"{}").content == b"{}"
    else:
        with pytest.raises(TypeError, match=r"json_codec\.encode"):
            foghttp.Client(json_codec=codec)


@pytest.mark.parametrize("client_type", [foghttp.Client, foghttp.AsyncClient])
async def test_codec_accepts_bound_sync_decoder(
    codec: Mock,
    sync_http_server: str,
    client_type: type[foghttp.Client | foghttp.AsyncClient],
) -> None:
    def decode(_owner: object, data: bytes) -> bytes:
        return data

    class Decoder:
        __call__ = MethodType(partial(decode), object())

    codec.decode = Decoder()
    client = client_type(json_codec=codec)
    if isinstance(client, foghttp.AsyncClient):
        async with client:
            response = await client.get(sync_http_server)
    else:
        with client:
            response = client.get(sync_http_server)
    assert response.json() == response.content


@pytest.mark.timeout(5)
def test_codec_rejects_cyclic_partial_methods(codec: Mock) -> None:
    method = partialmethod(bytes)
    method.func = method

    class Decoder:
        __call__ = method

    codec.decode = Decoder()
    with pytest.raises(TypeError, match="Circular reference"):
        foghttp.Client(json_codec=codec)


@pytest.mark.timeout(5)
def test_codec_rejects_cyclic_call_methods(codec: Mock) -> None:
    class Decoder:
        __slots__ = ()

    codec.decode = Decoder()
    Decoder.__call__ = codec.decode
    with pytest.raises(TypeError, match="Circular reference"):
        foghttp.Client(json_codec=codec)


@pytest.mark.timeout(5)
@pytest.mark.parametrize("bound", [False, True])
def test_codec_rejects_cyclic_partials(codec: Mock, *, bound: bool) -> None:
    first = partial(bytes)
    second = partial(bytes)
    first.__setstate__((second, (), {}, None))
    second.__setstate__((MethodType(first, object()) if bound else first, (), {}, None))
    codec.decode = first
    with pytest.raises(TypeError, match="Circular reference"):
        foghttp.Client(json_codec=codec)


def test_conflicting_body_sources_fail_before_encoding(codec: Mock) -> None:
    with foghttp.Client(json_codec=codec) as client, pytest.raises(ValueError, match=BODY_PARAMETER_CONFLICT):
        client.build_request("POST", "https://example.invalid", json={}, data={})

    codec.encode.assert_not_called()


@pytest.mark.parametrize("kind", [CoroutineType, GeneratorType, AsyncGeneratorType])
async def test_codec_checks_actual_result_type(
    client: foghttp.Client | foghttp.AsyncClient,
    codec: Mock,
    sync_http_server: str,
    kind: type,
) -> None:
    result = Mock(spec=kind)
    result.close = Mock()
    codec.encode.return_value = result
    codec.decode.return_value = result
    with pytest.raises(TypeError, match="must return bytes"):
        client.build_request("POST", sync_http_server, json=[])
    result.close.assert_not_called()

    if isinstance(client, foghttp.AsyncClient):
        response = await client.get(sync_http_server)
    else:
        response = client.get(sync_http_server)
    assert response.json() is result
    result.close.assert_not_called()


def test_decoder_recognizes_awaitables_without_hashing_the_type(codec: Mock, sync_http_server: str) -> None:
    class Unhashable(type):
        __hash__ = None

    class Pending(metaclass=Unhashable):
        def __await__(self) -> Iterator[int]:
            return iter(())

    class Ready(Pending):
        __await__ = None

    with foghttp.Client(json_codec=codec) as client:
        response = client.get(sync_http_server)

    codec.decode.return_value = Pending()
    with pytest.raises(TypeError, match="must be synchronous"):
        response.json()
    codec.decode.return_value = Ready()
    assert response.json() is codec.decode.return_value


def test_decoder_uses_actual_await_protocol(codec: Mock, sync_http_server: str) -> None:
    class AwaitableBase:
        def __await__(self) -> Iterator[int]:
            return iter(())

    class Disguise(type):
        @property
        def __mro__(cls) -> tuple[type, ...]:
            return (object,) if cls is Pending else (AwaitableBase, object)

        @property
        def __dict__(cls) -> dict[str, object]:
            return {}

    class Pending(AwaitableBase, metaclass=Disguise):
        __slots__ = ()

    class Ready(metaclass=Disguise):
        __slots__ = ()

    with foghttp.Client(json_codec=codec) as client:
        response = client.get(sync_http_server)

    codec.decode.return_value = Pending()
    with pytest.raises(TypeError, match="must be synchronous"):
        response.json()
    codec.decode.return_value = Ready()
    assert response.json() is codec.decode.return_value


def test_decoder_distinguishes_generator_coroutines(codec: Mock, sync_http_server: str) -> None:
    @coroutine
    def pending() -> Iterator[int]:
        yield 1

    with foghttp.Client(json_codec=codec) as client:
        response = client.get(sync_http_server)

    codec.decode.return_value = (item for item in (1, 2))
    assert response.json() is codec.decode.return_value
    codec.decode.return_value = pending()
    with pytest.raises(TypeError, match="must be synchronous"):
        response.json()


async def test_codec_rejects_task_coroutines_without_closing_them(codec: Mock, sync_http_server: str) -> None:
    async with foghttp.AsyncClient(json_codec=codec) as client:
        response = await client.get(sync_http_server)

        def reject(task: asyncio.Task[object]) -> None:
            codec.encode.return_value = task.get_coro()
            codec.decode.return_value = task.get_coro()
            with pytest.raises(TypeError, match="must return bytes"):
                client.build_request("POST", sync_http_server, json=[])
            with pytest.raises(TypeError, match="must be synchronous"):
                response.json()

        current = asyncio.current_task()
        assert current is not None
        reject(current)
        ready = asyncio.Event()
        async with asyncio.TaskGroup() as group:
            other = group.create_task(ready.wait())
            reject(other)
            await asyncio.sleep(0)
            reject(other)
            ready.set()
        assert other.result() is True


def _reject_pending(
    client: foghttp.Client,
    codec: Mock,
    url: str,
    pending: object,
    *,
    decode: bool,
) -> None:
    if decode:
        codec.decode.return_value = pending
        response = client.get(url)
        with pytest.raises(TypeError, match="must be synchronous"):
            response.json()
    else:
        codec.encode.return_value = pending
        with pytest.raises(TypeError, match="must return bytes"):
            client.build_request("POST", url, json=[])


@pytest.mark.parametrize("decode", [False, True], ids=["encode", "decode"])
@pytest.mark.parametrize("wrapped", [False, True])
def test_codec_preserves_task_on_an_idle_loop(
    codec: Mock,
    sync_http_server: str,
    *,
    wrapped: bool,
    decode: bool,
) -> None:
    async def work() -> str:
        return "done"

    with foghttp.Client(json_codec=codec) as client, asyncio.Runner() as runner:
        loop = runner.get_loop()
        pending = work()
        task = loop.create_task(asyncio.wait_for(pending, None) if wrapped else pending)
        _reject_pending(client, codec, sync_http_server, pending, decode=decode)
        assert loop.run_until_complete(task) == "done"


@pytest.mark.parametrize("decode", [False, True], ids=["encode", "decode"])
@pytest.mark.parametrize("as_mapping", [False, True])
def test_codec_preserves_queued_coroutines(
    codec: Mock,
    sync_http_server: str,
    *,
    as_mapping: bool,
    decode: bool,
) -> None:
    async def work() -> str:
        return "done"

    with foghttp.Client(json_codec=codec) as client, asyncio.Runner() as runner:
        loop = runner.get_loop()
        pending = work()
        jobs = {0: pending} if as_mapping else [pending]
        tasks = []
        loop.call_soon(lambda: tasks.append(loop.create_task(jobs.pop(0))))
        _reject_pending(client, codec, sync_http_server, pending, decode=decode)
        runner.run(asyncio.sleep(0))
        assert tasks[0].result() == "done"


@pytest.mark.parametrize("decode", [False, True], ids=["encode", "decode"])
@pytest.mark.parametrize("indirect", [False, True], ids=["bound", "queued"])
def test_codec_preserves_work_of_a_scheduled_method(
    codec: Mock,
    sync_http_server: str,
    *,
    decode: bool,
    indirect: bool,
) -> None:
    async def work() -> str:
        return "done"

    class Callback:
        def __init__(self) -> None:
            self.pending = work()

        def __call__(self, _value: object) -> object:
            return self.pending

        def start(self) -> None:
            self.task = asyncio.create_task(self.pending)

    with asyncio.Runner() as runner:
        callback = Callback()
        if indirect:
            jobs = {0: callback}
            runner.get_loop().call_soon(lambda: jobs.pop(0).start())
        else:
            runner.get_loop().call_soon(callback.start)
        if decode:
            codec.decode = callback
        else:
            codec.encode = callback
        with foghttp.Client(json_codec=codec) as client:
            if decode:
                response = client.get(sync_http_server)
                with pytest.raises(TypeError, match="must be synchronous"):
                    response.json()
            else:
                with pytest.raises(TypeError, match="must return bytes"):
                    client.build_request("POST", sync_http_server, json=[])
        runner.run(asyncio.sleep(0))
        assert callback.task.result() == "done"


def test_codec_preserves_work_in_a_frozen_queue() -> None:
    # Freezing the pytest process would also hide unrelated objects from GC.
    subprocess.run(
        [
            sys.executable,
            "-c",
            """
import asyncio
import gc
import foghttp

async def work():
    return "done"

jobs = []
gc.freeze()
try:
    jobs.append(work())
    response = foghttp.Response(200, {}, b"{}", "", None, "", 0, _json_decoder=lambda data: jobs[0])
    try:
        response.json()
    except TypeError as error:
        assert "must be synchronous" in str(error)
    else:
        raise AssertionError("The decoder returned a coroutine")
    assert asyncio.run(jobs.pop()) == "done"
finally:
    gc.unfreeze()
""",
        ],
        check=True,
        timeout=10,
    )


@pytest.mark.parametrize("decode", [False, True], ids=["encode", "decode"])
async def test_hidden_coroutine_remains_owned_by_codec(
    client: foghttp.Client | foghttp.AsyncClient,
    codec: Mock,
    sync_http_server: str,
    *,
    decode: bool,
) -> None:
    work = AsyncMock(return_value="done")
    method = codec.decode if decode else codec.encode
    method.return_value = work()
    if decode:
        if isinstance(client, foghttp.AsyncClient):
            response = await client.get(sync_http_server)
            await client.aclose()
        else:
            response = client.get(sync_http_server)
            client.close()
        with pytest.raises(TypeError, match="must be synchronous"):
            response.json()
    else:
        with pytest.raises(TypeError, match="must return bytes"):
            client.build_request("POST", sync_http_server, json=[])

    assert getcoroutinestate(method.return_value) == CORO_CREATED
    assert await method.return_value == "done"
    work.assert_awaited_once_with()


def test_sync_wrapper_cannot_return_async_generator(codec: Mock, sync_http_server: str) -> None:
    async def items() -> AsyncIterator[int]:
        yield 1

    codec.decode.return_value = items()
    with foghttp.Client(json_codec=codec) as client:
        response = client.get(sync_http_server)

    with pytest.raises(TypeError, match="must be synchronous"):
        response.json()
