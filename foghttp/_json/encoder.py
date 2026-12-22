__all__ = ("encode",)

from collections.abc import Mapping, Sequence
from dataclasses import fields, is_dataclass
from datetime import date, datetime, time
from enum import Enum
from functools import partial
import json
from math import isfinite
from typing import cast
from uuid import UUID
from weakref import proxy

from . import arrays, scalars
from .containers import CONTAINERS, ContainerPath, descend, stored_items, validate_key


_INTEGER_BITS = 64
_MAX_CACHED_WRAPPERS = 128
_MIN_ARRAY_SIZE = 24
_MIN_INTEGER = -(2 ** (_INTEGER_BITS - 1))
_MAX_INTEGER = 2**_INTEGER_BITS - 1
_MISSING = object()
_NAMESPACE = type.__dict__["__dict__"].__get__
_UNSUPPORTED_VALUE = "Unsupported value for JSON serialization"


def encode(value: object, /) -> bytes:
    try:
        # Release temporary containers before allocating the UTF-8 bytes.
        return _Normalizer().encode(value).encode()
    except (ValueError, RecursionError) as exc:
        msg = "Cannot encode value as UTF-8 JSON"
        raise TypeError(msg) from exc


class _Deferred:
    """Route a value through default() without changing its identity on a cycle."""

    __slots__ = ("value",)

    def __init__(self, value: object) -> None:
        self.value = value


class _References:
    """Track temporary values until json finishes their callback result."""

    __slots__ = ("_batch", "_cache", "_parents", "_paths", "_saved", "_siblings", "parent", "pending", "sources")

    def __init__(self) -> None:
        self.pending = 0
        self._siblings = 0
        self.parent: _Deferred | None = None
        self.sources: list[object] = []
        self._saved: list[tuple[int, int]] = []
        self._parents: list[tuple[int, _Deferred]] = []
        self._cache: dict[int, _Deferred] = {}
        self._batch: list[tuple[int, ContainerPath]] = []
        self._paths: list[tuple[int, ContainerPath]] = []

    def schedule(self, path: ContainerPath, count: int = 1, *, snapshot: bool) -> None:
        # Only wrappers with descendants can take part in a cycle.
        if self.parent is not None:
            self._parents.append((self.pending, self.parent))
            self.parent = None
        # Adjacent callbacks in the same container share one path.
        if snapshot:
            previous = self._batch[-1][1] if self._batch else None
            if path is not previous:
                self._batch.append((self.pending, path))
        self.pending += count

    def consume(self) -> ContainerPath:
        # Share wrappers within one result. Active ancestors are tracked separately.
        if self._cache:
            self._cache.clear()
        # json finishes a callback's descendants before the next sibling.
        # Release only the completed result, keeping its ancestors alive.
        self.parent = None
        while self._parents and self._parents[-1][0] == self.pending:
            self._parents.pop()
        if self.sources:
            self._trim_sources()
        if self.pending > self._siblings and (self._batch or self._paths):
            self._start_paths()
        self.pending -= 1
        self._siblings = self.pending
        if not self._paths:
            return None
        stop, path = self._paths[-1]
        if stop == self.pending:
            self._paths.pop()
        return path

    def wrap(self, value: object) -> _Deferred:
        identity = id(value)
        wrapper = self._cache.get(identity)
        if wrapper is not None:
            return wrapper
        for _, parent in self._parents:
            if parent.value is value:
                return parent
        wrapper = _Deferred(value)
        if len(self._cache) < _MAX_CACHED_WRAPPERS:
            self._cache[identity] = wrapper
        return wrapper

    def index(self, value: object) -> int:
        number = scalars.int_index(value)
        if number is not value:
            self.sources.append(value)
        return number

    def _start_paths(self) -> None:
        # json consumes a result's children in order, before its remaining
        # siblings. Store each run with the number still pending after it.
        stop = self._siblings
        for start, current in reversed(self._batch):
            self._paths.append((stop, current))
            stop = self._siblings + self.pending - start
        self._batch.clear()
        if stop < self.pending:
            self._paths.append((stop, None))

    def _trim_sources(self) -> None:
        # A result with children needs its sources until only its siblings remain.
        if self.pending > self._siblings:
            self._saved.append((self._siblings, len(self.sources)))
            return
        while self._saved and self._saved[-1][0] == self.pending:
            self._saved.pop()
        if self._saved:
            _, keep = self._saved[-1]
            while len(self.sources) > keep:
                self.sources.pop()
        else:
            self.sources.clear()


class _Normalizer:
    def __init__(self) -> None:
        # Only the C encoder handles nested integers without consulting __class__.
        self._native = getattr(json.encoder, "c_make_encoder", None) is not None
        self._snapshot = False
        self._refs = _References()
        self._sources: list[object] | None = None
        self._index = scalars.int_index
        # Repeated references to an immutable integer need only one range check.
        self._last_integer: object = None
        self._last_number: object = None

    def encode(self, value: object) -> str:
        self._checks = scalars.ScalarChecks(value)
        result = self._visit(value)
        # JSONEncoder.encode checks isinstance(value, str) even in native mode.
        kind = type(result)
        if kind is not int and kind is not bool and issubclass(kind, int):
            result = scalars.int_index(result)
        if not self._refs.pending:
            return _ENCODER.encode(result)
        # Use stored values only for plain enums verified during traversal.
        self._enum_key = "value" if self._snapshot else "_value_"
        # Only callbacks that can run user code need temporary sources kept alive.
        if self._snapshot:
            self._sources = self._refs.sources
        if not self._native:
            self._index = self._refs.index
        # The Python encoder retains default in a cycle of nested functions.
        # Keep the bound method alive only for this synchronous encode call.
        callback = self._default
        return _make_encoder(default=callback if self._native else proxy(callback)).encode(result)

    def _default(self, value: object) -> object:
        kind = type(value)
        path = None
        if self._sources is not None:
            path = self._refs.consume()
            self._last_integer = None
            self._last_number = None
            self._snapshot = False
            self._checks.clear()
        if kind is _Deferred:
            self._refs.parent = cast("_Deferred", value)
            value = self._refs.parent.value
            kind = type(value)
        if issubclass(kind, Enum):
            return self._visit(getattr(value, self._enum_key), path)
        if kind is UUID:
            return str(value)
        if kind is time and cast("time", value).tzinfo is not None:
            raise TypeError(_UNSUPPORTED_VALUE)
        if kind is date or kind is datetime or kind is time:
            return cast("date | time", value).isoformat()
        if self._sources is None:
            return scalars.scalar_record(value, self._visit)
        # Release temporary attribute storage before validating the collected values.
        result = _dataclass_attributes(value, kind)
        for name in result:
            result[name] = self._visit(result[name], path)
        # A root record has no pending siblings. Its verified fields can share checks.
        if value is self._checks.root and not self._snapshot:
            self._sources = None
        return result

    def _visit(self, value: object, path: ContainerPath = None) -> object:
        if value is self._last_integer:
            return self._last_number
        kind = type(value)
        if kind is int or (issubclass(kind, int) and kind is not bool):
            number = self._index(value)
            if not _MIN_INTEGER <= number <= _MAX_INTEGER:
                msg = "JSON integer exceeds 64-bit range"
                raise TypeError(msg)
            self._last_integer = value
            # Keep IntEnum members in native containers to avoid copying them.
            self._last_number = value if self._native else number
            return self._last_number
        if kind is dict:
            return self._object(cast("dict[object, object]", value), descend(value, path))
        if kind is list or kind is tuple:
            return self._array(cast("Sequence[object]", value), descend(value, path))
        return value if kind is str else self._other(value, kind, path)

    def _other(self, value: object, kind: type, path: ContainerPath) -> object:
        if kind is bool or value is None or issubclass(kind, str):
            return value
        if kind is float:
            return value if isfinite(cast("float", value)) else None
        if issubclass(kind, CONTAINERS):
            # Check the original before copying a subclass's built-in storage.
            path = descend(value, path, self._sources)
            if issubclass(kind, list):
                copied = list.copy(cast("list[object]", value))
                result: object = self._array(copied, path, copied)
            else:
                result = self._object(cast("Mapping[object, object]", value), path, kind)
            return result
        if not self._snapshot:
            self._snapshot = not self._checks.is_safe(value, kind, native=self._native)
        # The C encoder skips default() for float and tuple subclasses. Only a
        # verified float enum can be converted here without running user code.
        native_wrap = issubclass(kind, (float, tuple))
        if native_wrap and not self._snapshot:
            return self._visit(cast("Enum", value)._value_)
        self._refs.schedule(path, snapshot=self._snapshot)
        wrap = (native_wrap or value is self._checks.root) if self._native else self._snapshot
        return self._refs.wrap(value) if wrap else value

    def _object(
        self,
        value: Mapping[object, object],
        path: ContainerPath,
        kind: type = dict,
    ) -> Mapping[object, object]:
        if kind is not dict:
            return {key: self._visit(item, path) for key, item in stored_items(value, kind)}
        normalized = None
        for key, item in value.items():
            key_type = type(key)
            if key_type is not str:
                validate_key(key)
            child = self._visit(item, path)
            if child is not item:
                if normalized is None:
                    normalized = dict(value)
                normalized[key] = child
        if normalized is not None:
            return normalized
        return dict(value) if self._snapshot else value

    def _array(
        self,
        value: Sequence[object],
        path: ContainerPath,
        normalized: list[object] | None = None,
    ) -> Sequence[object]:
        mode = None
        if self._native and not self._snapshot and len(value) >= _MIN_ARRAY_SIZE:
            mode = self._checks.array_mode(value)
        if mode == "floats":
            return arrays.float_values(value, normalized, self._visit)
        if mode is not None:
            self._snapshot = mode == "snapshot"
            self._refs.schedule(path, len(value), snapshot=self._snapshot)
            return tuple(value) if self._snapshot else value
        for index, item in enumerate(value):
            child = self._visit(item, path)
            if child is not item:
                if normalized is None:
                    normalized = list(value)
                normalized[index] = child
        if normalized is not None:
            return normalized
        return tuple(value) if self._snapshot else value


def _dataclass_attributes(value: object, dataclass_type: type) -> dict[str, object]:
    if issubclass(dataclass_type, type) or not is_dataclass(dataclass_type):
        raise TypeError(_UNSUPPORTED_VALUE)
    # Ordinary dataclasses serialize instance attributes, never unset class defaults.
    attributes = None if "__slots__" in _NAMESPACE(dataclass_type) else getattr(value, "__dict__", None)
    if attributes is None:
        attributes = {
            field.name: getattr(value, field.name, _MISSING)
            for field in fields(dataclass_type)
            if not field.name.startswith("_")
        }
    # A dict subclass can hide stored attributes behind an overridden items().
    attributes = dict.items(attributes) if issubclass(type(attributes), dict) else attributes.items()
    result = {}
    for name, item in attributes:
        name_type = type(name)
        if name_type is not str:
            validate_key(name)
        if not name.startswith("_") and item is not _MISSING:
            result[name] = item
    return result


_make_encoder = partial(json.JSONEncoder, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
_ENCODER = _make_encoder()
