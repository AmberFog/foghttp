__all__ = ("encode",)

from collections.abc import Sequence
from dataclasses import fields, is_dataclass
from datetime import date, datetime, time
from enum import Enum
import json
from math import isfinite
from uuid import UUID


_INTEGER_BITS = 64
_MIN_INTEGER = -(2 ** (_INTEGER_BITS - 1))
_MAX_INTEGER = 2**_INTEGER_BITS - 1
_MISSING = object()


def encode(value: object, /) -> bytes:
    try:
        return _ENCODER.encode(_normalize(value)).encode()
    except (ValueError, RecursionError) as exc:
        msg = "Cannot encode value as UTF-8 JSON"
        raise TypeError(msg) from exc


def _normalize(value: object) -> object:
    if isinstance(value, dict):
        return _normalize_object(value)
    # json encodes tuple and float subclasses without calling the default handler.
    kind = type(value)
    if issubclass(kind, (tuple, float)) and kind not in (tuple, float):
        return _normalize_special(value)
    if isinstance(value, (list, tuple)):
        return _normalize_array(value)
    if isinstance(value, int) and not _MIN_INTEGER <= value <= _MAX_INTEGER:
        msg = "JSON integer exceeds 64-bit range"
        raise TypeError(msg)
    if isinstance(value, float) and not isfinite(value):
        return None
    return value


def _validate_key(key: object) -> None:
    key_type = type(key)
    if key_type is not str:
        msg = f"JSON object keys must be plain strings, got {key_type.__name__}"
        raise TypeError(msg)


def _normalize_object(value: dict[object, object]) -> dict[object, object]:
    # Only copy containers on paths to non-finite floats. Never mutate the caller's payload.
    normalized = None
    for key, item in value.items():
        _validate_key(key)
        child = _normalize(item)
        if child is not item:
            if normalized is None:
                normalized = dict(value)
            normalized[key] = child
    return value if normalized is None else normalized


def _normalize_array(value: Sequence[object]) -> Sequence[object]:
    normalized = None
    for index, item in enumerate(value):
        child = _normalize(item)
        if child is not item:
            if normalized is None:
                normalized = list(value)
            normalized[index] = child
    return value if normalized is None else normalized


def _normalize_special(value: object) -> object:
    if isinstance(value, Enum):
        return _normalize(value.value)
    kind = type(value)
    if kind is UUID:
        return str(value)
    if isinstance(value, date) and kind in (date, datetime):
        return value.isoformat()
    if isinstance(value, time) and kind is time and value.tzinfo is None:
        return value.isoformat()
    return _normalize_dataclass(value)


def _normalize_dataclass(value: object) -> dict[str, object]:
    if isinstance(value, type) or not is_dataclass(value):
        msg = "Unsupported value for JSON serialization"
        raise TypeError(msg)
    # Ordinary dataclasses serialize instance attributes, never unset class defaults.
    attributes = getattr(value, "__dict__", None)
    if attributes is None or "__slots__" in type(value).__dict__:
        attributes = {
            field.name: getattr(value, field.name, _MISSING)
            for field in fields(value)
            if not field.name.startswith("_")
        }
    result = {}
    for name, item in attributes.items():
        _validate_key(name)
        if not name.startswith("_") and item is not _MISSING:
            result[name] = _normalize(item)
    return result


_ENCODER = json.JSONEncoder(
    ensure_ascii=False,
    allow_nan=False,
    separators=(",", ":"),
    default=_normalize_special,
)
