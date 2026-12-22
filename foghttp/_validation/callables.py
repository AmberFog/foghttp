__all__ = ("is_async_callable", "lookup_special")

from collections.abc import Callable
from functools import partial, partialmethod
from inspect import isasyncgenfunction, iscoroutinefunction
import sys
from types import FunctionType, MethodType
from typing import cast


_MISSING = object()
_TYPE_MRO = type.__dict__["__mro__"].__get__
_NAMESPACE = type.__dict__["__dict__"].__get__
_PARTIAL_FUNC = partial.__dict__["func"].__get__
_PARTIAL_GET = getattr(partial, "__get__", None)
_CLASS_FUNC = classmethod.__dict__["__func__"].__get__
_STATIC_FUNC = staticmethod.__dict__["__func__"].__get__
_CLASSMETHOD_DELEGATES = sys.version_info < (3, 13)
_WRAPPERS = (partial, MethodType, staticmethod)


def lookup_special(kind: type, name: str, /) -> object:
    # Special method lookup ignores metaclass overrides of __mro__ and __dict__.
    for base in _TYPE_MRO(kind):
        member = _NAMESPACE(base).get(name, _MISSING)
        if member is not _MISSING:
            return member
    return None


def is_async_callable(value: Callable[..., object]) -> bool:
    target: object = value
    seen: set[int] | None = None
    kind = type(target)
    while kind is not FunctionType:
        # inspect follows partial.func even when a subclass replaces __call__.
        if not issubclass(kind, _WRAPPERS) and _is_async(target):
            return True
        target = _unwrap(target, kind)
        if target is None:
            return False
        kind = type(target)
        if kind is not FunctionType:
            seen = _track_wrapper(target, seen)
    return _is_async(target)


def _track_wrapper(target: object, seen: set[int] | None) -> set[int]:
    if seen is None:
        return {id(target)}
    if id(target) in seen:
        msg = "Circular reference in callable wrappers"
        raise TypeError(msg)
    seen.add(id(target))
    return seen


def _is_async(target: object) -> bool:
    return iscoroutinefunction(target) or isasyncgenfunction(target)


def _unwrap(value: object, kind: type) -> object:
    if kind is MethodType:
        return cast("MethodType", value).__func__
    if kind is partial:
        return _PARTIAL_FUNC(value)
    method = lookup_special(kind, "__call__")
    if method is partial.__call__ and issubclass(kind, partial):
        return _PARTIAL_FUNC(value)
    if method is staticmethod.__call__ and issubclass(kind, staticmethod):
        return _STATIC_FUNC(value)
    return _descriptor_target(method)


def _descriptor_target(method: object) -> object:
    seen: set[int] | None = None
    binding = _binding(method)
    # Before 3.13 classmethod delegates binding to the wrapped descriptor.
    while binding is partialmethod.__get__ or (binding is classmethod.__get__ and _CLASSMETHOD_DELEGATES):
        seen = _track_wrapper(method, seen)
        method = cast("partialmethod[object]", method).func if binding is partialmethod.__get__ else _CLASS_FUNC(method)
        binding = _binding(method)
    if binding is None or binding is _PARTIAL_GET:
        return method
    if binding is staticmethod.__get__:
        return _STATIC_FUNC(method)
    if binding is classmethod.__get__:
        return _CLASS_FUNC(method)
    # An arbitrary descriptor can bind to a different callable at runtime.
    return None


def _binding(method: object) -> object:
    kind = type(method)
    if kind is FunctionType or kind is MethodType:
        return None
    return lookup_special(kind, "__get__")
