__all__ = (
    "DEFAULT_MAX_STREAM_LINE_CHARS",
    "aiter_lines",
    "iter_lines",
    "validate_max_line_chars",
)

from collections.abc import AsyncIterator, Iterable, Iterator
from dataclasses import dataclass, field
from itertools import chain
import re

from ...errors import ResponseError
from .iterators import CloseStream, close_async_iterator, close_iterator, closing_stream


DEFAULT_MAX_STREAM_LINE_CHARS = 1024 * 1024
MAX_LINE_CHARS_INVALID = "max_line_chars must be greater than 0 or None"
_LINE_BREAK_PATTERN = re.compile(r"\r\n|\r|\n")
# Bound the temporary list even when the transport delivers many short lines at once.
_SHORT_CHUNK_CHARS = 1024
_WINDOW_CHARS = 4096
_MAX_WINDOW_LINES = 128


def iter_lines(
    text_chunks: Iterator[str],
    *,
    max_line_chars: int | None = DEFAULT_MAX_STREAM_LINE_CHARS,
    close: CloseStream | None = None,
) -> Iterator[str]:
    splitter = _LineSplitter(max_line_chars=max_line_chars)
    try:
        with closing_stream(close):
            for chunk in text_chunks:
                yield from splitter.feed(chunk)
            yield from splitter.flush()
    finally:
        close_iterator(text_chunks)


async def aiter_lines(
    text_chunks: AsyncIterator[str],
    *,
    max_line_chars: int | None = DEFAULT_MAX_STREAM_LINE_CHARS,
    close: CloseStream | None = None,
) -> AsyncIterator[str]:
    splitter = _LineSplitter(max_line_chars=max_line_chars)
    try:
        with closing_stream(close):
            async for chunk in text_chunks:
                for line in splitter.feed(chunk):
                    yield line
            for line in splitter.flush():
                yield line
    finally:
        await close_async_iterator(text_chunks)


@dataclass(slots=True)
class _LineSplitter:
    max_line_chars: int | None
    _pending_parts: list[str] = field(default_factory=list, init=False)
    _pending_chars: int = field(default=0, init=False)
    _deferred_cr: bool = field(default=False, init=False)

    def feed(self, text: str) -> Iterator[str]:
        if not text:
            return iter(())

        limit = self.max_line_chars
        # Scan incrementally when a line within this chunk could exceed the limit.
        if self._deferred_cr or (limit is not None and len(text) > limit) or "\r" in text:
            return self._scan_lines(text)
        if "\n" not in text:
            self._append_segment(text)
            return iter(())
        if self._pending_chars + len(text) <= _SHORT_CHUNK_CHARS:
            return self._split_short(text)
        return chain.from_iterable(self._lf_batches(text))

    def flush(self) -> Iterator[str]:
        if self._deferred_cr:
            self._deferred_cr = False
            yield self._take_line()
        if self._pending_parts:
            yield self._take_line()

    def _split_short(self, text: str) -> Iterator[str]:
        lines = text.split("\n")
        tail = lines.pop()
        if self._pending_parts:
            self._append_segment(lines[0])
            lines[0] = self._take_line()
        self._append_segment(tail)
        return iter(lines)

    def _lf_batches(self, text: str) -> Iterator[Iterable[str]]:
        start = 0
        while (end := text.find("\n", start)) >= 0:
            stop = min(start + _WINDOW_CHARS, len(text))
            if self._pending_parts or end >= stop:
                self._append_segment(text[start:end])
                start = end + 1
                yield self.flush()
            else:
                start, batch = _split_window(text, start, stop)
                yield batch
        self._append_segment(text[start:])

    def _scan_lines(self, text: str) -> Iterator[str]:
        text_start = 0
        if self._deferred_cr:
            self._deferred_cr = False
            yield self._take_line()
            if text.startswith("\n"):
                text_start = 1

        segment_start = text_start
        scan_end = len(text) - 1 if text.endswith("\r") else len(text)
        for line_break in _LINE_BREAK_PATTERN.finditer(text, text_start, scan_end):
            self._append_segment(text[segment_start : line_break.start()])
            yield self._take_line()
            segment_start = line_break.end()
        self._append_segment(text[segment_start:scan_end])
        if scan_end < len(text):
            self._deferred_cr = True

    def _append_segment(self, segment: str) -> None:
        if not segment:
            return
        next_line_chars = self._pending_chars + len(segment)
        _ensure_max_line_chars(next_line_chars, self.max_line_chars)
        self._pending_parts.append(segment)
        self._pending_chars = next_line_chars

    def _take_line(self) -> str:
        line = "".join(self._pending_parts)
        self._pending_parts.clear()
        self._pending_chars = 0
        return line


def _split_window(text: str, start: int, stop: int) -> tuple[int, Iterator[str]]:
    # At least one LF is inside the window. Resume after its last consumed LF.
    lines = text[start:stop].split("\n", _MAX_WINDOW_LINES)
    tail = lines.pop()
    return stop - len(tail), iter(lines)


def validate_max_line_chars(max_line_chars: int | None) -> int | None:
    if max_line_chars is None or max_line_chars > 0:
        return max_line_chars
    raise ValueError(MAX_LINE_CHARS_INVALID)


def _line_too_long(max_line_chars: int) -> ResponseError:
    return ResponseError(f"stream line exceeded max_line_chars={max_line_chars}")


def _ensure_max_line_chars(line_chars: int, max_line_chars: int | None) -> None:
    if max_line_chars is not None and line_chars > max_line_chars:
        raise _line_too_long(max_line_chars)
