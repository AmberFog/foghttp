"""Visit JSON containers by identity and read their built-in storage."""

__all__ = ("CONTAINERS", "ContainerPath", "descend", "stored_items", "validate_key")

import builtins
from collections.abc import Iterator, Mapping
from typing import TypeAlias, cast


_FROZEN_DICT: type[Mapping[object, object]] = getattr(builtins, "frozendict", dict)
CONTAINERS = (dict, _FROZEN_DICT, list)
ContainerPath: TypeAlias = tuple[object, "ContainerPath"] | None


def descend(value: object, path: ContainerPath, sources: list[object] | None = None) -> ContainerPath:
    # Each child shares its parent's path. Only an ancestor can form a cycle.
    cursor = path
    while cursor is not None:
        parent, cursor = cursor
        if parent is value:
            msg = "Circular reference detected"
            raise ValueError(msg)
    if sources is not None:
        sources.append(value)
    return value, path


def validate_key(key: object) -> object:
    key_type = type(key)
    if key_type is not str:
        msg = f"JSON object keys must be plain strings, got {key_type.__name__}"
        raise TypeError(msg)
    return key


def stored_items(value: Mapping[object, object], kind: type) -> Iterator[tuple[object, object]]:
    if issubclass(kind, _FROZEN_DICT):
        items = _FROZEN_DICT.items(value)
    else:
        items = dict.items(cast("dict[object, object]", value))
    for key, item in items:
        yield validate_key(key), item
