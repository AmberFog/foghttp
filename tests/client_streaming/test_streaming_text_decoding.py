from collections.abc import AsyncIterator

import pytest

import foghttp
from foghttp._streaming.text.async_chunks import aiter_text_chunks
from foghttp._streaming.text.lines import DEFAULT_MAX_STREAM_LINE_CHARS, aiter_lines, iter_lines
from foghttp._streaming.text.sync_chunks import iter_text_chunks
from tests.client_streaming.text_codec_cases import NON_TEXT_CODECS
from tests.client_streaming.text_decoding_sources import (
    AsyncClosableByteIterator,
    ClosableByteIterator,
)


async def _async_chunks(chunks: tuple[str, ...]) -> AsyncIterator[str]:
    for chunk in chunks:
        yield chunk


def test_streaming_line_decoder_ignores_empty_byte_chunks() -> None:
    byte_chunks = iter((b"", b"alpha\n", b"", b"beta"))
    text_chunks = iter_text_chunks(byte_chunks, encoding="utf-8", errors="replace")

    assert list(iter_lines(text_chunks)) == ["alpha", "beta"]


def test_streaming_line_decoder_rejects_overlong_line() -> None:
    with pytest.raises(foghttp.ResponseError, match="max_line_chars=4"):
        list(iter_lines(iter(("alpha",)), max_line_chars=4))


def test_streaming_line_decoder_rejects_overlong_line_across_chunks() -> None:
    with pytest.raises(foghttp.ResponseError, match="max_line_chars=4"):
        list(iter_lines(iter(("al", "pha")), max_line_chars=4))


def test_streaming_line_decoder_allows_exact_max_line_chars_across_chunks() -> None:
    assert list(iter_lines(iter(("al", "pha")), max_line_chars=5)) == ["alpha"]


@pytest.mark.parametrize(
    ("text_chunks", "expected_lines"),
    [
        pytest.param(
            ("firs", "t\nnext"),
            ["first", "next"],
            id="lf-delimiter",
        ),
        pytest.param(("café", "s\n\n"), ["cafés", ""], id="unicode-and-empty-line"),
        pytest.param(
            ("firs", "t\r", "\nnext"),
            ["first", "next"],
            id="split-crlf-delimiter",
        ),
    ],
)
def test_streaming_line_decoder_allows_exact_max_line_chars_before_delimiter(
    text_chunks: tuple[str, ...],
    expected_lines: list[str],
) -> None:
    assert list(iter_lines(iter(text_chunks), max_line_chars=5)) == expected_lines


@pytest.mark.parametrize(
    "text_chunks",
    [
        pytest.param(("first\n",), id="lf-delimiter"),
        pytest.param(("firs", "t\n"), id="lf-after-pending-fragment"),
        pytest.param(("firs", "t\r\n"), id="split-crlf-delimiter"),
    ],
)
def test_streaming_line_decoder_rejects_overlong_line_before_delimiter(
    text_chunks: tuple[str, ...],
) -> None:
    with pytest.raises(foghttp.ResponseError, match="max_line_chars=4"):
        list(iter_lines(iter(text_chunks), max_line_chars=4))


@pytest.mark.parametrize("chunk", ["ok\nalpha\n", "ok\nalpha"])
async def test_line_limit_error_follows_valid_lines_in_the_same_chunk(chunk: str) -> None:
    sync_lines = iter_lines(iter((chunk,)), max_line_chars=4)
    async_lines = aiter_lines(_async_chunks((chunk,)), max_line_chars=4)
    assert next(sync_lines) == "ok"
    assert await anext(async_lines) == "ok"
    with pytest.raises(foghttp.ResponseError, match="max_line_chars=4"):
        next(sync_lines)
    with pytest.raises(foghttp.ResponseError, match="max_line_chars=4"):
        await anext(async_lines)


def test_streaming_line_decoder_handles_many_small_chunks_as_one_pending_line() -> None:
    assert list(iter_lines(iter(("x",) * 128), max_line_chars=128)) == ["x" * 128]


def test_streaming_line_decoder_allows_disabling_the_default_limit() -> None:
    line = "x" * DEFAULT_MAX_STREAM_LINE_CHARS
    chunks = (line, "y\n")
    with pytest.raises(foghttp.ResponseError, match=f"max_line_chars={DEFAULT_MAX_STREAM_LINE_CHARS}"):
        list(iter_lines(iter(chunks)))
    assert list(iter_lines(iter(chunks), max_line_chars=None)) == [f"{line}y"]


def test_streaming_line_decoder_preserves_non_http_line_separators() -> None:
    content = "a\v\f\x1c\x1d\x1e\x85\u2028\u2029b"
    assert list(iter_lines(iter((f"{content}\n\n{content}",)))) == [content, "", content]


def test_streaming_line_decoder_keeps_short_and_long_lines_in_order() -> None:
    short_lines = ["short", ""] * 512
    lines = ["first", *short_lines, "x" * 1024, "y" * 4096, "", "last"]
    text = "\n".join(lines)
    assert list(iter_lines(iter((text,)))) == lines


@pytest.mark.parametrize("line_count", [127, 128, 129])
async def test_line_batch_preserves_empty_line_and_split_tail(line_count: int) -> None:
    lines = [f"line-{index:04d}" for index in range(line_count - 1)]
    chunks = ("\n".join([*lines, "", "par"]), "tial\nlast")
    expected = [*lines, "", "partial", "last"]

    assert list(iter_lines(iter(chunks))) == expected
    assert [line async for line in aiter_lines(_async_chunks(chunks))] == expected


@pytest.mark.parametrize("line_chars", [4095, 4096, 4097])
async def test_line_window_resumes_after_a_split_prefix(line_chars: int) -> None:
    long_line = "λ" * line_chars
    chunks = ("pre", f"fix\n{long_line}\n\nlast")
    expected = ["prefix", long_line, "", "last"]

    assert list(iter_lines(iter(chunks))) == expected
    assert [line async for line in aiter_lines(_async_chunks(chunks))] == expected


@pytest.mark.parametrize("total_chars", [1023, 1024, 1025])
async def test_line_limit_counts_pending_characters_across_chunk_sizes(total_chars: int) -> None:
    suffix = "x\n"
    prefix = "é" * (total_chars - len(suffix))
    chunks = (prefix, suffix)
    expected = f"{prefix}x"
    limit = len(expected)

    assert list(iter_lines(iter(chunks), max_line_chars=limit)) == [expected]
    assert [line async for line in aiter_lines(_async_chunks(chunks), max_line_chars=limit)] == [expected]
    with pytest.raises(foghttp.ResponseError, match=f"max_line_chars={limit - 1}"):
        next(iter_lines(iter(chunks), max_line_chars=limit - 1))
    with pytest.raises(foghttp.ResponseError, match=f"max_line_chars={limit - 1}"):
        await anext(aiter_lines(_async_chunks(chunks), max_line_chars=limit - 1))


def test_streaming_line_decoder_handles_split_carriage_return_line_endings() -> None:
    text_chunks = iter(("alpha\r", "\nbeta\r", "gamma"))

    assert list(iter_lines(text_chunks)) == ["alpha", "beta", "gamma"]


@pytest.mark.parametrize(
    ("text_chunks", "expected_lines"),
    [
        pytest.param(("", ""), [], id="empty-input"),
        pytest.param(("a\n\nb\n\n",), ["a", "", "b", ""], id="empty-lines-and-trailing-lf"),
        pytest.param(("a\r", ""), ["a"], id="deferred-cr-at-eof"),
        pytest.param(
            ("alpha\nbeta\r\ngamma\rdone",),
            ["alpha", "beta", "gamma", "done"],
            id="mixed-line-endings-one-chunk",
        ),
        pytest.param(
            ("alpha\r", "", "\nbeta"),
            ["alpha", "beta"],
            id="deferred-cr-through-empty-chunk",
        ),
        pytest.param(
            ("\r", "\n", "\r", "tail"),
            ["", "", "tail"],
            id="empty-lines-across-split-crlf",
        ),
    ],
)
def test_streaming_line_decoder_handles_line_ending_matrix(
    text_chunks: tuple[str, ...],
    expected_lines: list[str],
) -> None:
    assert list(iter_lines(iter(text_chunks))) == expected_lines


async def test_async_streaming_line_decoder_matches_sync_line_endings() -> None:
    async def text_source() -> AsyncIterator[str]:
        for chunk in ("alpha\r", "", "\nbeta\n"):
            yield chunk

    assert [line async for line in aiter_lines(text_source())] == ["alpha", "beta"]


@pytest.mark.parametrize("encoding", ["foghttp-unknown-codec", *NON_TEXT_CODECS])
@pytest.mark.parametrize("errors", ["replace", "strict"])
def test_text_decoder_closes_sync_source_when_decoder_setup_fails(encoding: str, errors: str) -> None:
    byte_chunks = ClosableByteIterator((b"alpha",))
    text_chunks = iter_text_chunks(byte_chunks, encoding=encoding, errors=errors)
    assert not byte_chunks.closed
    assert byte_chunks.read_count == 0

    with pytest.raises(LookupError):
        next(text_chunks)

    assert byte_chunks.closed
    assert byte_chunks.read_count == 0


@pytest.mark.parametrize("encoding", ["foghttp-unknown-codec", *NON_TEXT_CODECS])
@pytest.mark.parametrize("errors", ["replace", "strict"])
async def test_text_decoder_closes_async_source_when_decoder_setup_fails(encoding: str, errors: str) -> None:
    byte_chunks = AsyncClosableByteIterator((b"alpha",))
    text_chunks = aiter_text_chunks(byte_chunks, encoding=encoding, errors=errors)
    assert not byte_chunks.closed
    assert byte_chunks.read_count == 0

    with pytest.raises(LookupError):
        await anext(text_chunks)

    assert byte_chunks.closed
    assert byte_chunks.read_count == 0
