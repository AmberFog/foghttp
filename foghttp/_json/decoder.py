__all__ = ("JSONDecoder", "decode", "validate_decoded")

from collections.abc import Callable
from functools import partial
from inspect import isawaitable
import json.scanner
from math import isfinite
import re
from types import AsyncGeneratorType, GeneratorType
from typing import Any

from .._validation.callables import lookup_special


JSONDecoder = Callable[[bytes], Any]
_END = object()
_PYTHON_SCANNER = getattr(json.scanner, "c_make_scanner", None) is None
# Skip pairs of backslashes before checking a real Unicode escape.
_ESCAPES = re.compile(r"\\\\|\\u(?![0-9A-Fa-f]{4})")


def validate_decoded(value: object, /) -> None:
    """Reject asynchronous results without taking ownership of them."""
    kind = type(value)
    if kind is GeneratorType:
        if not isawaitable(value):
            return
    elif kind is not AsyncGeneratorType and lookup_special(kind, "__await__") is None:
        return
    msg = "json_codec.decode() must be synchronous"
    raise TypeError(msg)


def _ascii_number(parse: Callable[[str], int | float], token: str) -> int | float:
    # The Python scanner in 3.11 also matches non-ASCII decimal digits.
    if not token.isascii():
        msg = "Invalid JSON number"
        raise ValueError(msg)
    return parse(token)


def _finite_number(token: str) -> float:
    number = float(token)
    if not isfinite(number):
        msg = "Non-finite JSON number"
        raise ValueError(msg)
    return number


def _validate_unicode(value: object) -> None:
    if isinstance(value, str):
        value.encode()
    if not isinstance(value, list):
        return
    # Match the scanner's nesting limit without recursing once per array.
    pending = [iter(value)]
    while pending:
        item = next(pending[-1], _END)
        if item is _END:
            pending.pop()
        elif isinstance(item, list):
            pending.append(iter(item))
        elif isinstance(item, str):
            item.encode()


def _unicode_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    # Validate each value before a duplicate key can overwrite it.
    for key, item in pairs:
        key.encode()
        _validate_unicode(item)
    return dict(pairs)


def _check_escapes(document: str) -> None:
    for match in _ESCAPES.finditer(document):
        if match[0] == r"\u":
            msg = "Invalid Unicode escape"
            raise json.JSONDecodeError(msg, document, match.start())


_make_decoder = partial(
    json.JSONDecoder,
    parse_int=partial(_ascii_number, int) if _PYTHON_SCANNER else int,
    parse_float=partial(_ascii_number, _finite_number) if _PYTHON_SCANNER else _finite_number,
    parse_constant=_finite_number,
)
_DECODER = _make_decoder()
_ESCAPED_DECODER = _make_decoder(object_pairs_hook=_unicode_object)


def decode(data: bytes, /) -> Any:
    try:
        document = bytes.decode(data)
    except UnicodeDecodeError as exc:
        msg = "Invalid UTF-8"
        raise json.JSONDecodeError(msg, "", 0) from exc
    try:
        # Only an escape can introduce a surrogate after strict UTF-8 decoding.
        if r"\u" not in document:
            return _DECODER.decode(document)
        if _PYTHON_SCANNER:
            _check_escapes(document)
        value = _ESCAPED_DECODER.decode(document)
        _validate_unicode(value)
    except json.JSONDecodeError:
        raise
    except (ValueError, RecursionError) as exc:
        msg = "Invalid JSON value"
        raise json.JSONDecodeError(msg, document, 0) from exc
    return value
