__all__ = ("JSONDecoder", "decode")

from collections.abc import Callable
import json
from math import isfinite
from typing import Any


JSONDecoder = Callable[[bytes], Any]
_END = object()


def _finite_number(token: str) -> float:
    number = float(token)
    if not isfinite(number):
        msg = "Non-finite JSON number"
        raise ValueError(msg)
    return number


def _validate_unicode(value: object) -> None:
    if isinstance(value, str):
        value.encode()
    elif isinstance(value, list):
        _validate_array(value)


def _validate_array(value: list[object]) -> None:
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


_DECODER = json.JSONDecoder(parse_float=_finite_number, parse_constant=_finite_number)
_ESCAPED_DECODER = json.JSONDecoder(
    parse_float=_finite_number,
    parse_constant=_finite_number,
    object_pairs_hook=_unicode_object,
)


def decode(data: bytes, /) -> Any:
    try:
        document = data.decode()
    except UnicodeDecodeError as exc:
        msg = "Invalid UTF-8"
        raise json.JSONDecodeError(msg, "", 0) from exc
    try:
        # Only an escape can introduce a surrogate after strict UTF-8 decoding.
        if r"\u" not in document:
            return _DECODER.decode(document)
        value = _ESCAPED_DECODER.decode(document)
        _validate_unicode(value)
    except json.JSONDecodeError:
        raise
    except (ValueError, RecursionError) as exc:
        msg = "Invalid JSON value"
        raise json.JSONDecodeError(msg, document, 0) from exc
    return value
