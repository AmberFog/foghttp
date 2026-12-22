"""Identify conversions that cannot change pending JSON values."""

__all__ = ("ScalarChecks", "int_index", "scalar_record")

from collections.abc import Callable, Sequence
from datetime import date, datetime, time, timezone
from enum import Enum, EnumType
import operator
from types import GetSetDescriptorType
from typing import Literal, cast
from uuid import UUID

from .arrays import distinct_members, is_scalar, many_members


_ATTR_HOOKS = frozenset(("__getattribute__", "__getattr__"))
_RECORD_HOOKS = _ATTR_HOOKS.union(("__slots__",))
_VALUE_HOOKS = _ATTR_HOOKS.union(("value", "_value_"))
_MISSING = object()
_ENUM_VALUE = Enum.__dict__.get("value")
_ENUM_GETTER = getattr(_ENUM_VALUE, "fget", None)
# Only additional metadata draws on the shared budget across callbacks.
_ENUM_FIELDS = 4
_MIXIN_BASES = 2
_MAX_METADATA_KEYS = 8192
_MIN_CACHE_LIMIT = 128
# A cached identity costs several times as much as one array reference.
_ITEMS_PER_CACHE_ENTRY = 16


# The caller checks the actual type. Avoid a typing.cast call for every integer.
int_index = cast("Callable[[object], int]", operator.index)


class ScalarChecks:
    def __init__(self, root: object) -> None:
        self.root = root
        self._checked: dict[int, object] = {}
        self.kinds: set[type] = set()
        self._remaining = _MAX_METADATA_KEYS
        self._limit = _MIN_CACHE_LIMIT

    def clear(self) -> None:
        if self.kinds:
            self.kinds.clear()
            self._checked.clear()

    def is_safe(self, value: object, kind: type, *, native: bool) -> bool:
        if kind is UUID:
            integer = type(cast("UUID", value).int)
            return integer is int
        if kind is datetime:
            zone = cast("datetime", value).tzinfo
            zone_type = type(zone)
            return zone is None or zone_type is timezone
        if kind is date or kind is time:
            return True
        if not native:
            return False
        return id(value) in self._checked or (
            self._remaining > 0 and self._plain_type(kind) and self._scalar_member(value, kind)
        )

    def array_mode(self, items: Sequence[object]) -> Literal["reuse", "snapshot", "floats"] | None:
        """Return None when the sequence requires individual visits."""
        kind = type(items[0])
        # Direct Enum subclasses always use default(). Their callbacks may
        # mutate the array, so keep a snapshot when skipping member checks.
        meta = type(kind)
        direct_enum = meta is EnumType and kind.__base__ is Enum
        if items is self.root and direct_enum and distinct_members(items, kind):
            return "snapshot"
        if self._can_batch(items, kind):
            return "floats" if issubclass(kind, float) else "reuse"
        return None

    def _can_batch(self, items: Sequence[object], kind: type) -> bool:
        # Members may be direct elements or fields in a large array of objects.
        self._limit = max(self._limit, min(_MAX_METADATA_KEYS, len(items) // _ITEMS_PER_CACHE_ENTRY))
        first = items[0]
        if issubclass(kind, (date, time, UUID)):
            # Only exact built-in conversions can bypass the per-item visit here.
            return all(self.is_safe(item, type(item), native=False) for item in items)
        if is_scalar(first) or not self._plain_type(kind):
            return False
        meta = type(kind)
        if meta is type:
            return _scalar_records(items, kind, self)
        # One or two repeating members need no dictionary lookups in the loop.
        previous = first
        for member in items:
            if member is first or member is previous:
                continue
            if not self._scalar_member(member, kind):
                return False
            previous = member
        return self._scalar_member(first, kind)

    def _plain_type(self, kind: type) -> bool:
        meta = type(kind)
        if meta is not type and meta is not EnumType:
            return False
        # Only the standard metaclasses are safe to hash. Charge each class once.
        if kind in self.kinds:
            return True
        if issubclass(kind, (list, dict, tuple)):
            return False
        self._remaining -= len(kind.__dict__)
        if meta is EnumType and self._remaining >= 0 and many_members(self.root, kind):
            self._remaining = -1
        if self._remaining < 0 or not _plain_storage(kind, meta):
            return False
        self.kinds.add(kind)
        return True

    def _scalar_member(self, member: object, kind: type) -> bool:
        # Cache by identity only until a conversion can run user code.
        member_type = type(member)
        if member_type is not kind:
            return False
        if id(member) in self._checked:
            return True
        attributes = member.__dict__
        storage = type(attributes)
        if storage is not dict:
            return False
        meta = type(kind)
        if meta is EnumType:
            self._remaining -= max(0, len(attributes) - _ENUM_FIELDS)
            valid = self._remaining >= 0 and _scalar_values(attributes)
        else:
            self._remaining -= len(attributes)
            valid = self._remaining >= 0 and _scalar_values(attributes, self)
        if not valid:
            return False
        if len(self._checked) < self._limit or (
            # Charge extra metadata only once per member.
            meta is EnumType and len(attributes) > _ENUM_FIELDS
        ):
            self._checked[id(member)] = member
        return True


def _plain_storage(kind: type, meta: type) -> bool:
    # Inspect class storage before any attribute lookup can invoke a descriptor.
    hooks = _VALUE_HOOKS if meta is EnumType else _RECORD_HOOKS
    namespace = kind.__dict__
    for name in namespace:
        name_type = type(name)
        if name_type is not str or name in hooks:
            return False
    if meta is EnumType:
        return _enum_storage(kind)
    fields_type = type(namespace.get("__dataclass_fields__"))
    return kind.__base__ is object and fields_type is dict and _plain_dict(kind)


def _enum_storage(kind: type) -> bool:
    # The descriptor can keep its identity while its getter is replaced.
    if Enum.__dict__.get("value") is not _ENUM_VALUE or getattr(_ENUM_VALUE, "fget", None) is not _ENUM_GETTER:
        return False
    bases = kind.__bases__
    if len(bases) == 1:
        return bases[0] is Enum and "__dict__" not in kind.__dict__
    if len(bases) != _MIXIN_BASES:
        return False
    return bases[0] is float and bases[1] is Enum and _plain_dict(kind)


def _plain_dict(kind: type) -> bool:
    descriptor = kind.__dict__.get("__dict__")
    descriptor_type = type(descriptor)
    if descriptor_type is not GetSetDescriptorType:
        return False
    # CPython 3.15 shares the instance dictionary descriptor across plain classes.
    return (
        descriptor is ScalarChecks.__dict__["__dict__"] or cast("GetSetDescriptorType", descriptor).__objclass__ is kind
    )


def scalar_record(record: object, visit: Callable[[object], object]) -> dict[str, object]:
    # The field names and storage were checked before handing the array to json.
    # Only numbers still need range checks or conversion before native encoding.
    result = {}
    for name, item in record.__dict__.items():
        if not name.startswith("_"):
            kind = type(item)
            if kind is not float and issubclass(kind, float):
                result[name] = visit(item._value_)
            else:
                result[name] = visit(item) if issubclass(kind, (int, float)) else item
    return result


def _scalar_records(items: Sequence[object], kind: type, checks: ScalarChecks) -> bool:
    # These fields must be visited once per row anyway. Avoid using the
    # metadata budget and identity cache for each record in a uniform array.
    for record in items:
        record_type = type(record)
        if record_type is not kind:
            return False
        attributes = record.__dict__
        storage = type(attributes)
        if storage is not dict or not _scalar_values(attributes, checks):
            return False
    return True


def _scalar_values(attributes: dict[str, object], checks: ScalarChecks | None = None) -> bool:
    # Check every key before looking up an enum value. Even comparisons can
    # trigger user code. Records additionally need their public fields checked.
    for name, item in attributes.items():
        name_type = type(name)
        if name_type is not str:
            return False
        if checks is None or is_scalar(item) or name.startswith("_"):
            continue
        kind = type(item)
        # Restrict nested checks to scalar types. Records can refer to themselves.
        if not issubclass(kind, (Enum, date, time, UUID)):
            return False
        if not checks.is_safe(item, kind, native=True):
            return False
    return checks is not None or is_scalar(attributes.get("_value_", _MISSING))
