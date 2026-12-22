"""Handle enum arrays without materializing unnecessary member dictionaries."""

__all__ = ("distinct_members", "float_values", "is_scalar", "many_members")

from collections.abc import Callable, Iterable, Iterator, Sequence
from typing import TYPE_CHECKING, cast


if TYPE_CHECKING:
    from enum import Enum


_MAX_ENUM_MEMBERS = 1024
# Bound both references and container allocations in mixed snapshots.
_MAX_MIXED_ITEMS = 16_384
_MAX_GROUPS = 128
_GROUP = object()


def float_values(
    items: Sequence[object],
    normalized: list[object] | None,
    visit: Callable[[object], object],
) -> list[object]:
    # Work in the encoder's private list. The native encoder would ignore .value.
    result = normalized or list(items)
    for index, member in enumerate(cast("Sequence[Enum]", items)):
        result[index] = visit(member._value_)
    return result


def is_scalar(value: object) -> bool:
    if value is None:
        return True
    kind = type(value)
    if kind is int or kind is str or kind is float or kind is bool:
        return True
    return issubclass(kind, (int, str))


def distinct_members(items: Sequence[object], kind: type) -> bool:
    # A full enumeration usually exceeds the budget in its first batch.
    # Check every type before scheduling the entire array for default().
    if len(items) <= _MAX_ENUM_MEMBERS or len(kind.__dict__) <= _MAX_ENUM_MEMBERS:
        return False
    prefix = items[: _MAX_ENUM_MEMBERS + 1]
    if len(set(map(id, prefix))) <= _MAX_ENUM_MEMBERS:
        return False
    return all(candidate is kind for candidate in map(type, items))


def many_members(root: object, kind: type) -> bool:
    # A shallow copy costs less than materializing thousands of member dictionaries.
    # Avoid forcing copies of unrelated containers in the same request.
    if len(kind.__dict__) <= _MAX_ENUM_MEMBERS:
        return False
    seen: set[int] = set()
    remaining = _MAX_GROUPS
    for index, member in enumerate(_array_items(_candidate_root(root, kind))):
        if index >= _MAX_MIXED_ITEMS:
            return False
        member_type = type(member)
        if member_type is kind:
            if len(seen) <= _MAX_ENUM_MEMBERS:
                seen.add(id(member))
            continue
        remaining -= _group_cost(member)
        if remaining < 0:
            return False
    return len(seen) > _MAX_ENUM_MEMBERS


def _group_cost(value: object) -> int:
    if value is _GROUP:
        return 1
    if is_scalar(value):
        return 0
    kind = type(value)
    if kind is dict:
        mapping = cast("dict[object, object]", value)
        if len(mapping) < _MAX_GROUPS and all(map(is_scalar, mapping.values())):
            return 1 + len(mapping)
    return _MAX_GROUPS + 1


def _candidate_root(root: object, kind: type) -> object:
    # A callback may have introduced a cycle into the original request.
    seen: set[int] = set()
    storage = type(root)
    while storage is dict and id(root) not in seen:
        mapping = cast("dict[object, object]", root)
        if len(mapping) != 1:
            break
        seen.add(id(root))
        root = next(iter(mapping.values()))
        storage = type(root)
    if storage is not list and storage is not tuple:
        return root
    # A uniform prefix can prove that a bounded set covers the entire array.
    root = cast("Sequence[object]", root)
    prefix = root[:_MAX_ENUM_MEMBERS]
    if not all(candidate is kind for candidate in map(type, prefix)):
        return root
    if len(root) <= _MAX_ENUM_MEMBERS:
        return None
    return None if set(map(id, prefix)).issuperset(map(id, root)) else root


def _array_items(root: object) -> Iterator[object]:
    # Only inspect built-in storage, including arrays grouped in batches.
    items: Iterable[object]
    storage = type(root)
    if storage is dict:
        items = cast("dict[object, object]", root).values()
    elif storage is list or storage is tuple:
        items = cast("Sequence[object]", root)
    else:
        return
    for member in items:
        member_type = type(member)
        if member_type is list or member_type is tuple:
            yield _GROUP
            yield from cast("Sequence[object]", member)
        else:
            yield member
