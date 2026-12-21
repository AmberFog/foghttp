import builtins
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, tzinfo
from enum import Enum, IntEnum
from http import HTTPStatus
import json
import operator
import subprocess
import sys
from types import new_class
import weakref

import pytest

import foghttp
from tests.json_codec.allocation_probe import ITEM_COUNT


_URL = "https://example.invalid"
_MAX_RETAINED_BYTES = 16_384


class EqualMeta(type):
    __hash__ = type.__hash__

    def __eq__(cls, other: object) -> bool:
        return True


class FakeEnum:
    __class__ = Enum
    value = 7


@dataclass
class Record:
    __class__ = Enum
    label: str
    _secret: str

    @property
    def value(self) -> str:
        return self._secret


class Reading(float, Enum):
    NORMAL = 2.5


class Number(IntEnum):
    __class__ = str
    ACTIVE = 1000


class WrappedNumber(float, Enum):
    ACTIVE = 1.0

    @property
    def value(self) -> Number:
        return Number.ACTIVE


@pytest.fixture(params=[foghttp.Client, foghttp.AsyncClient], ids=["sync", "async"])
async def default_client(request: pytest.FixtureRequest) -> AsyncIterator[foghttp.Client | foghttp.AsyncClient]:
    if request.param is foghttp.Client:
        with foghttp.Client() as client:
            yield client
    else:
        async with foghttp.AsyncClient() as async_client:
            yield async_client


@pytest.mark.parametrize(
    ("base", "args"),
    [(tuple, ((1, 2),)), (float, (1.5,)), (date, (2026, 1, 1)), (datetime, (2026, 1, 1))],
)
def test_metaclass_equality_cannot_bypass_scalar_rules(
    default_client: foghttp.Client | foghttp.AsyncClient,
    base: type,
    args: tuple[object, ...],
) -> None:
    scalar = new_class("CustomScalar", (base,), {"metaclass": EqualMeta})(*args)
    with pytest.raises(TypeError):
        default_client.build_request("POST", _URL, json={"items": [scalar]})


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param(FakeEnum(), id="object"),
        pytest.param(new_class("FakeFloat", (FakeEnum, float))(1.5), id="float"),
        pytest.param({"items": [new_class("FakeTuple", (FakeEnum, tuple))((1, 2))]}, id="nested-tuple"),
    ],
)
def test_spoofed_enum_class_is_rejected(
    default_client: foghttp.Client | foghttp.AsyncClient,
    payload: object,
) -> None:
    with pytest.raises(TypeError):
        default_client.build_request("POST", _URL, json=payload)


def test_only_real_enums_are_encoded_by_value(default_client: foghttp.Client | foghttp.AsyncClient) -> None:
    payload = [Reading.NORMAL, Record("ok", "hidden")]
    assert default_client.build_request("POST", _URL, json=payload).content == b'[2.5,{"label":"ok"}]'


def test_float_enum_respects_an_inherited_value_getter(
    default_client: foghttp.Client | foghttp.AsyncClient,
) -> None:
    class Label:
        @property
        def value(self) -> str:
            return "ready"

    class Sensor(Label, float, Enum):
        ON = 1.0

    request = default_client.build_request("POST", _URL, json=[Sensor.ON] * 32)
    assert json.loads(request.content) == ["ready"] * 32


def test_float_enum_uses_stored_value_in_arrays_and_records(
    default_client: foghttp.Client | foghttp.AsyncClient,
) -> None:
    class Sensor(float, Enum):
        ON = 1.0
        MISSING = float("nan")

    @dataclass
    class Row:
        reading: Sensor

    Sensor.ON._value_ = 42
    states = [Sensor.ON, Sensor.MISSING] * 32
    request = default_client.build_request("POST", _URL, json=[states, Row(Sensor.ON)])
    assert request.content == b"[[" + b"42,null," * 31 + b'42,null],{"reading":42}]'
    Sensor.ON._value_ = 2**64
    with pytest.raises(TypeError, match="64-bit"):
        default_client.build_request("POST", _URL, json=states)
    with pytest.raises(TypeError, match="64-bit"):
        default_client.build_request("POST", _URL, json=[Row(Sensor.ON)] * 32)


@pytest.mark.parametrize("replace_getter", [False, True], ids=["descriptor", "getter"])
def test_plain_enum_respects_replaced_value_descriptor(
    default_client: foghttp.Client | foghttp.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    *,
    replace_getter: bool,
) -> None:
    class State(Enum):
        ON = 1
        OFF = 0

    pending = [1]

    def replaced_value(member: Enum) -> str:
        pending[0] = 2**64
        return member.name

    states = [State.ON, State.OFF] * 32
    with monkeypatch.context() as patch:
        if replace_getter:
            patch.setattr(Enum.__dict__["value"], "fget", replaced_value)
        else:
            patch.setattr(Enum, "value", property(replaced_value), raising=False)
        request = default_client.build_request("POST", _URL, json=[states, pending])
    assert pending == [2**64]
    assert json.loads(request.content) == [["ON", "OFF"] * 32, [1]]
    assert json.loads(default_client.build_request("POST", _URL, json=states).content) == [1, 0] * 32


def test_fallback_converts_dates_before_custom_values(
    default_client: foghttp.Client | foghttp.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(json.encoder, "c_make_encoder", None)
    payload = [date(2026, 1, 1), Reading.NORMAL, date(2026, 1, 2)]
    request = default_client.build_request("POST", _URL, json=payload)
    assert request.content == b'["2026-01-01",2.5,"2026-01-02"]'


@pytest.mark.parametrize("use_fallback", [False, True])
def test_repeated_float_enum_is_converted_for_each_record(
    default_client: foghttp.Client | foghttp.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    *,
    use_fallback: bool,
) -> None:
    if use_fallback:
        monkeypatch.setattr(json.encoder, "c_make_encoder", None)
    readings = iter((1, 2, 3, 2**64))

    class Sensor(float, Enum):
        ACTIVE = 1.5

        @property
        def value(self) -> int:
            return next(readings)

    @dataclass
    class Row:
        reading: Sensor

    rows = [Row(Sensor.ACTIVE), Row(Sensor.ACTIVE)]
    request = default_client.build_request("POST", _URL, json=rows)
    assert request.content == b'[{"reading":1},{"reading":2}]'
    with pytest.raises(TypeError, match="64-bit"):
        default_client.build_request("POST", _URL, json=rows)


@pytest.mark.parametrize("use_fallback", [False, True])
@pytest.mark.parametrize("nested", [False, True])
def test_dataclass_cycles_do_not_repeat_conversions(
    default_client: foghttp.Client | foghttp.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    *,
    use_fallback: bool,
    nested: bool,
) -> None:
    if use_fallback:
        monkeypatch.setattr(json.encoder, "c_make_encoder", None)
    calls = []

    class State(Enum):
        ON = 1

        @property
        def value(self) -> int:
            calls.append(self)
            if len(calls) > 1:
                pytest.fail("A cycle must be rejected before visiting the same node twice")
            return 1

    @dataclass
    class Node:
        state: State = State.ON
        child: object = None

    node = Node()
    node.child = node
    with pytest.raises(TypeError):
        default_client.build_request("POST", _URL, json=[node] if nested else node)
    assert calls == [State.ON]

    shared = Record("ok", "hidden")
    request = default_client.build_request("POST", _URL, json=[shared, shared])
    assert request.content == b'[{"label":"ok"},{"label":"ok"}]'


@pytest.mark.parametrize("use_fallback", [False, True])
@pytest.mark.parametrize("record", [False, True], ids=["enum", "dataclass"])
def test_callback_cannot_reenter_an_active_container(
    default_client: foghttp.Client | foghttp.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    *,
    use_fallback: bool,
    record: bool,
) -> None:
    if use_fallback:
        monkeypatch.setattr(json.encoder, "c_make_encoder", None)
    calls = []

    class State(Enum):
        COUNTER = 1
        LINK = 2

        @property
        def value(self) -> object:
            if self is State.COUNTER:
                calls.append(self)
                return 1
            return items

    @dataclass
    class Link:
        child: object

    items: list[object] = [State.COUNTER]
    request = default_client.build_request("POST", _URL, json=[items, items])
    assert request.content == b"[[1],[1]]"
    assert calls == [State.COUNTER, State.COUNTER]
    calls.clear()
    items.append(Link(items) if record else State.LINK)
    with pytest.raises(TypeError) as error:
        default_client.build_request("POST", _URL, json=[{"first": State.COUNTER}, items])
    assert isinstance(error.value.__cause__, ValueError)
    assert calls == [State.COUNTER, State.COUNTER]


@pytest.mark.parametrize("use_fallback", [False, True])
def test_plain_containers_reject_cycles_on_the_active_path(
    default_client: foghttp.Client | foghttp.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    *,
    use_fallback: bool,
) -> None:
    if use_fallback:
        monkeypatch.setattr(json.encoder, "c_make_encoder", None)
    items: list[object] = [1, 2]
    record: dict[str, object] = {"values": items}
    pair = (record, record)
    request = default_client.build_request("POST", _URL, json=pair)
    assert request.content == b'[{"values":[1,2]},{"values":[1,2]}]'

    items.append(pair)
    direct: list[object] = []
    direct.append(direct)
    mapping: dict[str, object] = {}
    mapping["parent"] = mapping
    for payload in (pair, direct, mapping):
        with pytest.raises(TypeError) as error:
            default_client.build_request("POST", _URL, json=payload)
        assert isinstance(error.value.__cause__, ValueError)


@pytest.mark.parametrize("base", [list, dict])
def test_container_subclass_rejects_cycles_before_recursing(
    default_client: foghttp.Client | foghttp.AsyncClient,
    base: type,
) -> None:
    container = new_class("Container", (base,))
    value = container([1]) if base is list else container(number=1)
    shared = [value, {"alias": value}]
    request = default_client.build_request("POST", _URL, json=shared)
    assert json.loads(request.content) == shared

    if base is list:
        value.append(shared)
    else:
        value["parent"] = shared
    with pytest.raises(TypeError) as error:
        default_client.build_request("POST", _URL, json=value)
    assert isinstance(error.value.__cause__, ValueError)


@pytest.mark.parametrize("use_fallback", [False, True])
@pytest.mark.parametrize("nested_dates", [False, True])
def test_cycle_after_many_distinct_wrapped_records(
    default_client: foghttp.Client | foghttp.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    *,
    use_fallback: bool,
    nested_dates: bool,
) -> None:
    if use_fallback:
        monkeypatch.setattr(json.encoder, "c_make_encoder", None)

    record_type = dataclass(init=False)(new_class("ReadingRecord", (float,)))

    @dataclass
    class Link:
        parent: object

    records = [record_type(number) for number in range(256)]
    last = records[-1]
    last.child = 42
    request = default_client.build_request("POST", _URL, json=[*records, last])
    assert json.loads(request.content) == [{}] * 255 + [{"child": 42}] * 2
    last.child = Link(last)
    if nested_dates:
        last.child = [[date(2026, 1, 1), date(2026, 1, 2)], last.child]
    with pytest.raises(TypeError) as error:
        default_client.build_request("POST", _URL, json=records)
    assert isinstance(error.value.__cause__, ValueError)


@pytest.mark.parametrize("base", [list, dict])
def test_container_cycle_after_replacing_a_child(
    default_client: foghttp.Client | foghttp.AsyncClient,
    base: type,
) -> None:
    child = new_class("Child", (list,))([float("nan")])
    value = [child] if base is list else {"child": child}
    request = default_client.build_request("POST", _URL, json=[value, value])
    expected = [[None]] if base is list else {"child": [None]}
    assert json.loads(request.content) == [expected, expected]
    if base is list:
        value.append(value)
    else:
        value["cycle"] = value
    with pytest.raises(TypeError) as error:
        default_client.build_request("POST", _URL, json=value)
    assert isinstance(error.value.__cause__, ValueError)


@pytest.mark.parametrize("use_fallback", [False, True])
def test_shared_wrapped_records_with_multiple_callbacks(
    default_client: foghttp.Client | foghttp.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    *,
    use_fallback: bool,
) -> None:
    if use_fallback:
        monkeypatch.setattr(json.encoder, "c_make_encoder", None)
    record_type = dataclass(init=False)(new_class("ReadingRecord", (float,)))
    records = [record_type(index) for index in range(256)]
    last = records[-1]
    last.start = date(2026, 1, 1)
    last.end = date(2026, 1, 2)
    request = default_client.build_request("POST", _URL, json=[*records, last])
    assert json.loads(request.content) == [{}] * 255 + [{"start": "2026-01-01", "end": "2026-01-02"}] * 2


def test_slotted_dataclass_uses_normal_attribute_lookup(
    default_client: foghttp.Client | foghttp.AsyncClient,
) -> None:
    @dataclass(slots=True)
    class Row:
        masked: int
        pending: int = field(init=False)
        missing: int = field(init=False)

        def __getattribute__(self, name: str) -> object:
            if name == "masked":
                return -1
            return object.__getattribute__(self, name)

        def __getattr__(self, name: str) -> int:
            if name == "pending":
                return 42
            raise AttributeError(name)

    request = default_client.build_request("POST", _URL, json=Row(55))
    assert request.content == b'{"masked":-1,"pending":42}'


def test_slotted_dataclass_ignores_inherited_dict_property(
    default_client: foghttp.Client | foghttp.AsyncClient,
) -> None:
    class Base:
        @property
        def __dict__(self) -> dict[str, object]:
            pytest.fail("A slotted dataclass must use its fields")

    @dataclass(slots=True)
    class Child(Base):
        count: int

    request = default_client.build_request("POST", _URL, json=Child(2))
    assert request.content == b'{"count":2}'


@pytest.mark.parametrize("use_fallback", [False, True])
def test_dataclass_uses_actual_slot_declaration(
    default_client: foghttp.Client | foghttp.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    *,
    use_fallback: bool,
) -> None:
    if use_fallback:
        monkeypatch.setattr(json.encoder, "c_make_encoder", None)

    class Disguise(type):
        @property
        def __dict__(cls) -> object:
            if cls.mask is None:
                return type.__dict__["__dict__"].__get__(cls)
            return cls.mask

    class Base(metaclass=Disguise):
        mask = None

    @dataclass
    class Plain(Base):
        count: int
        missing: str = field(init=False, default="unset")

    @dataclass(slots=True)
    class Slotted(Base):
        count: int

    plain = Plain(1)
    plain.extra = 3
    slotted = Slotted(2)
    slotted.extra = 4
    Plain.mask = {"__slots__": ()}
    Slotted.mask = {}
    request = default_client.build_request("POST", _URL, json=[plain, slotted])
    assert request.content == b'[{"count":1,"extra":3},{"count":2}]'


def test_dataclass_uses_stored_attributes_even_if_items_is_overridden(
    default_client: foghttp.Client | foghttp.AsyncClient,
) -> None:
    class Attributes(dict[str, object]):
        def items(self) -> Iterator[tuple[str, object]]:
            return iter([("other", 2)])

    record = Record("ok", "hidden")
    record.__dict__ = Attributes(record.__dict__)
    request = default_client.build_request("POST", _URL, json=record)
    assert request.content == b'{"label":"ok"}'
    record.extra = 2**64
    with pytest.raises(TypeError, match="64-bit"):
        default_client.build_request("POST", _URL, json=record)
    record.__dict__ = Attributes({1: "not a field name"})
    with pytest.raises(TypeError, match="plain strings"):
        default_client.build_request("POST", _URL, json=record)


def test_dataclass_attributes_are_collected_before_validation(
    default_client: foghttp.Client | foghttp.AsyncClient,
) -> None:
    class Attributes:
        def items(self) -> Iterator[tuple[str, object]]:
            numbers = [1]
            yield "numbers", numbers
            numbers[0] = 2**64
            yield "other", 2

    @dataclass
    class DynamicRecord:
        @property
        def __dict__(self) -> Attributes:
            return Attributes()

    with pytest.raises(TypeError, match="64-bit"):
        default_client.build_request("POST", _URL, json=DynamicRecord())


def test_temporary_dataclass_storage_is_released_before_validation(
    default_client: foghttp.Client | foghttp.AsyncClient,
) -> None:
    class Attributes(dict[str, list[int]]):
        """A temporary dictionary that supports weak references."""

    @dataclass
    class DynamicRecord:
        @property
        def __dict__(self) -> Attributes:
            numbers = [1]
            attributes = Attributes(numbers=numbers)
            weakref.finalize(attributes, numbers.append, 2**64)
            return attributes

    with pytest.raises(TypeError, match="64-bit"):
        default_client.build_request("POST", _URL, json=DynamicRecord())


@pytest.mark.parametrize("use_fallback", [False, True])
def test_temporary_integer_cannot_change_a_validated_array(
    default_client: foghttp.Client | foghttp.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    *,
    use_fallback: bool,
) -> None:
    if use_fallback:
        monkeypatch.setattr(json.encoder, "c_make_encoder", None)
    numbers = [123]

    temporary = new_class("Temporary", (int,))

    class Owner:
        """Object owned only by the temporary integer."""

    class Item(Enum):
        FIRST = 1
        SECOND = 2

        @property
        def value(self) -> object:
            if self is Item.SECOND:
                return numbers
            number = temporary(7)
            number.owner = Owner()
            weakref.finalize(number.owner, operator.setitem, numbers, 0, 2**64)
            return number

    with pytest.raises(TypeError, match="64-bit"):
        default_client.build_request("POST", _URL, json=[Item.FIRST, Item.SECOND])


@pytest.mark.parametrize("use_fallback", [False, True])
@pytest.mark.parametrize("base", [list, dict, int])
@pytest.mark.parametrize("record", [False, True], ids=["enum", "dataclass"])
def test_temporary_values_survive_nested_conversion(
    default_client: foghttp.Client | foghttp.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    base: type,
    *,
    record: bool,
    use_fallback: bool,
) -> None:
    if use_fallback:
        monkeypatch.setattr(json.encoder, "c_make_encoder", None)
    numbers = [100]
    temporary = new_class("Temporary", (base,))

    def values() -> list[object]:
        child = temporary()
        child.owner = Record("ok", "hidden")
        weakref.finalize(child.owner, operator.setitem, numbers, 0, 2**64)
        return [date(2026, 1, 1), numbers, child]

    class Item(Enum):
        FIRST = 1

        @property
        def value(self) -> list[object]:
            return values()

    @dataclass
    class DynamicRecord:
        @property
        def __dict__(self) -> dict[str, object]:
            return {"values": values()}

    payload = DynamicRecord() if record else Item.FIRST
    expected = ["2026-01-01", [100], base()]
    request = default_client.build_request("POST", _URL, json=payload)
    expected_body = {"values": expected} if record else expected
    assert json.loads(request.content) == expected_body
    assert numbers == [2**64]


@pytest.mark.parametrize("use_fallback", [False, True])
@pytest.mark.parametrize("base", [list, dict, int])
@pytest.mark.parametrize("outer", [list, new_class("Items", (list,))])
def test_temporary_values_are_released_between_siblings(
    default_client: foghttp.Client | foghttp.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    base: type,
    outer: type,
    *,
    use_fallback: bool,
) -> None:
    if use_fallback:
        monkeypatch.setattr(json.encoder, "c_make_encoder", None)
    temporary = new_class("Temporary", (base,))
    owners = []

    class Item(Enum):
        FIRST = 1

        @property
        def value(self) -> list[object]:
            # The previous result and its nested date have been written.
            if owners:
                assert owners[-1]() is None
            child = temporary()
            child.owner = Record("ok", "hidden")
            owners.append(weakref.ref(child.owner))
            return [date(2026, 1, 1), child]

    @dataclass
    class Batch:
        items: list[Item]

    request = default_client.build_request("POST", _URL, json=Batch(outer([Item.FIRST] * 256)))
    assert json.loads(request.content) == {"items": [["2026-01-01", base()]] * 256}
    assert owners[-1]() is None


@pytest.mark.parametrize("use_fallback", [False, True])
def test_wrapped_results_are_released_between_siblings(
    default_client: foghttp.Client | foghttp.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    *,
    use_fallback: bool,
) -> None:
    if use_fallback:
        monkeypatch.setattr(json.encoder, "c_make_encoder", None)
    record_type = dataclass(init=False)(new_class("ReadingRecord", (float,)))
    owners = []

    class Zone(tzinfo):
        def utcoffset(self, _dt: datetime | None) -> timedelta:
            return timedelta(0)

    class Item(Enum):
        FIRST = 1

        @property
        def value(self) -> object:
            if owners:
                assert owners[-1]() is None
            child = record_type(3)
            zone = Zone()
            owners.append(weakref.ref(zone))
            child.at = datetime(2026, 1, 1, tzinfo=zone)
            return child

    request = default_client.build_request("POST", _URL, json=[Item.FIRST] * 256)
    assert json.loads(request.content) == [{"at": "2026-01-01T00:00:00+00:00"}] * 256
    assert owners[-1]() is None


@pytest.mark.parametrize("use_fallback", [False, True])
def test_integer_storage_in_root_and_nested_values(
    default_client: foghttp.Client | foghttp.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    *,
    use_fallback: bool,
) -> None:
    if use_fallback:
        monkeypatch.setattr(json.encoder, "c_make_encoder", None)
    for scalar in (Number.ACTIVE, WrappedNumber.ACTIVE):
        assert default_client.build_request("POST", _URL, json=scalar).content == b"1000"
    payload = [Number.ACTIVE, {"value": Number.ACTIVE}, True, False]
    assert default_client.build_request("POST", _URL, json=payload).content == b'[1000,{"value":1000},true,false]'


def test_fallback_releases_request_values(
    default_client: foghttp.Client | foghttp.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(json.encoder, "c_make_encoder", None)
    record = Record("ok", "hidden")
    reference = weakref.ref(record)
    request = default_client.build_request("POST", _URL, json={"data": [record]})
    assert request.content == b'{"data":[{"label":"ok"}]}'
    del record
    assert reference() is None


@pytest.mark.parametrize("number", [200, HTTPStatus.OK], ids=["int", "int-enum"])
@pytest.mark.parametrize(
    ("shape", "expected"),
    [
        ("list", b"[200,3.0]"),
        ("nested-list", b"[[200],3.0]"),
        ("nested-dict", b'[{"code":200},3.0]'),
    ],
    ids=["list", "nested-list", "nested-dict"],
)
@pytest.mark.parametrize("use_fallback", [False, True], ids=["native", "fallback"])
def test_enum_value_cannot_replace_validated_integers(
    default_client: foghttp.Client | foghttp.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    number: int,
    shape: str,
    expected: bytes,
    *,
    use_fallback: bool,
) -> None:
    if use_fallback:
        monkeypatch.setattr(json.encoder, "c_make_encoder", None)
    items: list[object] = [number]
    record = {"code": number}

    class MutatingReading(float, Enum):
        ACTIVE = 1.5

        @property
        def value(self) -> float:
            items[0] = 2**64
            record["code"] = -(2**63) - 1
            return 3.0

    payloads: dict[str, list[object]] = {"list": items, "nested-list": [items], "nested-dict": [record]}
    payload = payloads[shape]
    payload.append(MutatingReading.ACTIVE)
    request = default_client.build_request("POST", _URL, json=payload)
    assert request.content == expected
    assert items[0] == 2**64
    assert record["code"] == -(2**63) - 1


@pytest.mark.skipif(sys.version_info < (3, 15), reason="frozendict was added in Python 3.15")
def test_frozen_objects_obey_dict_rules(default_client: foghttp.Client | foghttp.AsyncClient) -> None:
    frozen = builtins.frozendict
    for invalid in ({1: "bad key"}, {"number": 2**64}):
        with pytest.raises(TypeError):
            default_client.build_request("POST", _URL, json=[frozen(invalid)])
    payload = frozen({"values": [Number.ACTIVE, float("nan")]})
    assert default_client.build_request("POST", _URL, json=payload).content == b'{"values":[1000,null]}'


@pytest.mark.parametrize(("container", "expected"), [(list, b"[1]"), (dict, b'{"code":1}')])
def test_enum_cannot_resize_its_encoded_parent(
    default_client: foghttp.Client | foghttp.AsyncClient,
    container: type,
    expected: bytes,
) -> None:
    class ClearingValue(Enum):
        ACTIVE = 1

        @property
        def value(self) -> int:
            payload.clear()
            return 1

    payload = [ClearingValue.ACTIVE] if container is list else {"code": ClearingValue.ACTIVE}
    assert default_client.build_request("POST", _URL, json=payload).content == expected
    assert not payload


@pytest.mark.parametrize("use_fallback", [False, True])
def test_pending_values_are_isolated_from_enum_conversions(
    default_client: foghttp.Client | foghttp.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    *,
    use_fallback: bool,
) -> None:
    if use_fallback:
        monkeypatch.setattr(json.encoder, "c_make_encoder", None)
    items: list[object] = [200]

    class Replacement(Enum):
        INSERTED = 1
        ORIGINAL = 2

        @property
        def value(self) -> int:
            if self is Replacement.INSERTED:
                pytest.fail("The injected conversion must not run")
            items[0] = Replacement.INSERTED
            return 2

    payload = [items, Replacement.ORIGINAL, {"again": items}]
    request = default_client.build_request("POST", _URL, json=payload)
    assert request.content == b'[[200],2,{"again":[200]}]'
    assert items[0] is Replacement.INSERTED


@pytest.mark.parametrize("in_array", [False, True])
def test_custom_timezone_cannot_replace_pending_values(
    default_client: foghttp.Client | foghttp.AsyncClient,
    *,
    in_array: bool,
) -> None:
    items = [1]

    class ChangingZone(tzinfo):
        def utcoffset(self, _dt: datetime | None) -> timedelta:
            items[0] = 2**64
            return timedelta(0)

    at = datetime(2026, 1, 1, tzinfo=ChangingZone())
    payload = {"at": [date(2026, 1, 1)] * 31 + [at] if in_array else at, "data": items}
    request = default_client.build_request("POST", _URL, json=payload)
    if in_array:
        expected = ["2026-01-01"] * 31 + ["2026-01-01T00:00:00+00:00"]
        assert json.loads(request.content) == {"at": expected, "data": [1]}
    else:
        assert request.content == b'{"at":"2026-01-01T00:00:00+00:00","data":[1]}'
    assert items == [2**64]


def test_record_arrays_validate_the_last_value(
    default_client: foghttp.Client | foghttp.AsyncClient,
) -> None:
    @dataclass
    class Row:
        count: int

    records = [Row(index) for index in range(256)]
    request = default_client.build_request("POST", _URL, json=records)
    assert json.loads(request.content) == [{"count": index} for index in range(256)]
    records[-1].count = 2**64
    with pytest.raises(TypeError, match="64-bit"):
        default_client.build_request("POST", _URL, json=records)
    with pytest.raises(TypeError, match="64-bit"):
        default_client.build_request("POST", _URL, json=[*records[:-1], 2**64])
    records[-1].__dict__ = {1: "not a field name"}
    with pytest.raises(TypeError, match="plain strings"):
        default_client.build_request("POST", _URL, json=records)


@pytest.mark.parametrize("size", [1000, 10_000], ids=["cached", "over-budget"])
def test_dataclass_enum_metadata_does_not_change_validation(
    default_client: foghttp.Client | foghttp.AsyncClient,
    size: int,
) -> None:
    class State(Enum):
        ON = 1
        OFF = 0
        INVALID = 2**64

    @dataclass
    class Row:
        state: State
        previous: State

    State.ON.__dict__.update({f"label_{index}": index for index in range(size)})
    rows = [Row(State.ON, State.OFF) for _ in range(64)]
    request = default_client.build_request("POST", _URL, json=rows)
    assert json.loads(request.content) == [{"state": 1, "previous": 0}] * len(rows)
    rows[-1].state = State.INVALID
    with pytest.raises(TypeError, match="64-bit"):
        default_client.build_request("POST", _URL, json=rows)


def test_record_array_rejects_unsafe_enum_shortcut(default_client: foghttp.Client | foghttp.AsyncClient) -> None:
    class State(Enum):
        ON = 1

    class Change(Enum):
        EDIT = 2

        @property
        def value(self) -> int:
            items[0] = 2**64
            return 2

    @dataclass
    class Row:
        state: State | Change

    items = [1]
    rows = [Row(State.ON) for _ in range(64)] + [Row(Change.EDIT)]
    request = default_client.build_request("POST", _URL, json=[rows, items])
    assert json.loads(request.content) == [[{"state": 1}] * 64 + [{"state": 2}], [1]]
    assert items == [2**64]


def test_enum_conversions_recheck_changed_members(default_client: foghttp.Client | foghttp.AsyncClient) -> None:
    items = [3]

    class State(Enum):
        ON = 1

    class Change(Enum):
        EDIT = 2

        @property
        def value(self) -> int:
            items[0] = 2**64
            return 2

    class Outer(Enum):
        WRAP = 3

        @property
        def value(self) -> list[object]:
            State.ON._value_ = Change.EDIT
            return [State.ON, items]

    request = default_client.build_request("POST", _URL, json=[State.ON, Outer.WRAP])
    assert request.content == b"[1,[2,[3]]]"
    assert items == [2**64]


@pytest.mark.parametrize("hook", ["__dict__", "__dataclass_fields__"])
def test_dataclass_descriptor_cannot_change_pending_values(
    default_client: foghttp.Client | foghttp.AsyncClient,
    hook: str,
) -> None:
    items = [3]

    @dataclass
    class Metadata:
        count: int

    class Change:
        def __get__(self, instance: object, owner: type) -> dict[str, int]:
            items[0] = 2**64
            return {"count": 1}

    if hook == "__dict__":

        @dataclass
        class Custom:
            __dict__ = Change()

        record = Custom()
    else:
        record = Metadata(1)
        Metadata.__dataclass_fields__ = Change()

    request = default_client.build_request("POST", _URL, json=[record, items])
    assert request.content == b'[{"count":1},[3]]'
    assert items == [2**64]


@pytest.mark.skipif(getattr(json.encoder, "c_make_encoder", None) is None, reason="Requires native JSON encoding")
@pytest.mark.parametrize("tracing", [False, True], ids=["normal", "already-tracing"])
def test_scalar_conversions_do_not_copy_arrays_or_records(monkeypatch: pytest.MonkeyPatch, *, tracing: bool) -> None:
    if tracing:
        monkeypatch.setenv("PYTHONTRACEMALLOC", "1")
    else:
        monkeypatch.delenv("PYTHONTRACEMALLOC", raising=False)
    result = subprocess.run(
        [sys.executable, "-m", "tests.json_codec.allocation_probe"],
        capture_output=True,
        check=True,
        text=True,
        timeout=10,
    )
    metrics = json.loads(result.stdout)
    assert metrics["same_body"]
    # Startup allocations in the baseline would mask extra array copies.
    assert metrics["int_peak"] <= metrics["int_enum_peak"] + 2 * ITEM_COUNT, metrics
    # Allow allocator noise, but less than one additional reference per element.
    assert metrics["int_enum_peak"] <= metrics["int_peak"] + 2 * ITEM_COUNT, metrics
    assert metrics["enum_peak"] <= metrics["int_peak"] + 2 * ITEM_COUNT, metrics
    assert metrics["detailed_peak"] <= metrics["int_peak"] + 2 * ITEM_COUNT, metrics
    assert metrics["nested_peak"] <= metrics["int_peak"] + 2 * ITEM_COUNT, metrics
    assert metrics["dated_peak"] <= metrics["rows_peak"] + 16_384, metrics
    assert metrics["records_peak"] <= metrics["rows_peak"] + 16_384, metrics
    assert metrics["same_records"]
    assert metrics["same_reading"]
    assert metrics["reading_peak"] <= metrics["float_peak"] + 16_384, metrics
    assert metrics["same_fallback"]
    assert metrics["event_peak"] <= metrics["fallback_peak"] + 65_536, metrics
    assert metrics["same_enums"]
    assert metrics["members_peak"] <= metrics["codes_peak"] + 2 * ITEM_COUNT, metrics
    assert metrics["nested_records_peak"] <= metrics["flat_peak"] + 2 * ITEM_COUNT, metrics
    assert metrics["same_ordered_values"]
    assert metrics["same_cold"]
    assert metrics["same_mixed"]
    assert metrics["same_prefix"]
    assert metrics["same_groups"]
    assert metrics["groups_peak"] <= metrics["groups_baseline"] + 655_360, metrics
    assert metrics["mixed_retained"] <= _MAX_RETAINED_BYTES, metrics
    assert metrics["mixed_peak"] <= metrics["mixed_baseline"] + 98_304, metrics
    assert metrics["retained"] <= _MAX_RETAINED_BYTES, metrics
    assert metrics["first_use_peak"] <= metrics["codes_baseline"] + 98_304, metrics
    assert metrics["cold_nested"] <= metrics["nested_baseline"] + 98_304, metrics
    assert metrics["cold_mixed"] <= metrics["cold_table"] + 131_072, metrics
    assert metrics["cold_peak"] <= metrics["unique_codes_peak"] + 81_920, metrics
    assert metrics["unique_peak"] <= metrics["unique_codes_peak"] + 16_384, metrics
    for metric in ("grouped_peak", "cycled_peak"):
        assert metrics[metric] <= metrics["table_peak"] + 32_768, metrics
    assert metrics["detail_peak"] <= metrics["table_peak"] + 65_536, metrics
    assert metrics["same_classes"]
    assert metrics["interleaved_peak"] <= metrics["two_classes_peak"] + 16_384, metrics
    assert metrics["many_peak"] <= metrics["simple_peak"] + 16_384, metrics
    for metric in ("first_peak", "last_peak", "wide_peak", "private_peak", "metadata_enum_peak", "metadata_code_peak"):
        assert metrics[metric] <= metrics["plain_peak"] + 16_384, metrics


def test_tuple_enum_array_uses_member_values(default_client: foghttp.Client | foghttp.AsyncClient) -> None:
    class Pair(tuple, Enum):
        __slots__ = ()

        READY = (1, 2)
        INVALID = (2**64, 3)

        @property
        def value(self) -> int:
            return self[0]

    pairs = [Pair.READY] * 64
    request = default_client.build_request("POST", _URL, json=pairs)
    assert json.loads(request.content) == [1] * 64
    with pytest.raises(TypeError, match="64-bit"):
        default_client.build_request("POST", _URL, json=[*pairs, Pair.INVALID])


def test_plain_enum_array_obeys_scalar_rules(default_client: foghttp.Client | foghttp.AsyncClient) -> None:
    class Scalar(Enum):
        EMPTY = None
        OFF = False
        TEXT = "ready"
        MISSING = float("nan")
        MAX = 2**64 - 1
        TOO_LARGE = 2**64

    values = [Scalar.EMPTY, Scalar.OFF, Scalar.TEXT, Scalar.MISSING, Scalar.MAX] * 64
    expected = [None, False, "ready", None, 2**64 - 1] * 64
    request = default_client.build_request("POST", _URL, json=values)
    assert request.content == json.dumps(expected, separators=(",", ":")).encode()
    with pytest.raises(TypeError, match="64-bit"):
        default_client.build_request("POST", _URL, json=[*values, Scalar.TOO_LARGE])


@pytest.mark.parametrize("number", [1000, Number.ACTIVE], ids=["int", "int-enum"])
def test_large_numeric_array_checks_the_last_value(
    default_client: foghttp.Client | foghttp.AsyncClient,
    number: int,
) -> None:
    values = [number] * 64
    request = default_client.build_request("POST", _URL, json=[*values, True, False])
    assert request.content == b"[" + b"1000," * 64 + b"true,false]"
    with pytest.raises(TypeError, match="64-bit"):
        default_client.build_request("POST", _URL, json=[*values, 2**64])


@pytest.mark.parametrize("size", [32, 128], ids=["shorter-than-namespace", "longer-than-namespace"])
def test_enum_array_only_validates_present_members(
    default_client: foghttp.Client | foghttp.AsyncClient,
    size: int,
) -> None:
    codes = Enum("Codes", {f"BIT_{bit}": 1 << bit for bit in range(65)})
    values = [codes.BIT_0] * size
    request = default_client.build_request("POST", _URL, json=values)
    assert request.content == b"[" + b"1," * (size - 1) + b"1]"
    with pytest.raises(TypeError, match="64-bit"):
        default_client.build_request("POST", _URL, json=[*values, codes.BIT_64])


def test_many_enum_members_still_validate_late_values(default_client: foghttp.Client | foghttp.AsyncClient) -> None:
    codes = Enum("Codes", {f"VALUE_{number}": number for number in range(256)})
    values = list(codes) * 2
    request = default_client.build_request("POST", _URL, json=values)
    assert json.loads(request.content) == list(range(256)) * 2
    last = codes.VALUE_255
    last.__dict__.update({f"label_{index}": index for index in range(256)})
    last._value_ = 2**64
    with pytest.raises(TypeError, match="64-bit"):
        default_client.build_request("POST", _URL, json=values)


def test_large_enum_result_ignores_cycle_added_to_original_request(
    default_client: foghttp.Client | foghttp.AsyncClient,
) -> None:
    states = Enum("States", {f"STATE_{number}": number for number in range(1100)})

    class Change(Enum):
        ON = 1

        @property
        def value(self) -> list[Enum]:
            payload["state"] = payload
            return [states.STATE_0, states.STATE_1]

    payload: dict[str, object] = {"state": Change.ON}
    request = default_client.build_request("POST", _URL, json=payload)
    assert request.content == b'{"state":[0,1]}'
    assert payload["state"] is payload


def test_large_enum_keeps_validation_across_array_shapes(default_client: foghttp.Client | foghttp.AsyncClient) -> None:
    states = Enum("States", {f"STATE_{number}": number for number in range(1100)})
    members = list(states)
    codes = list(range(len(members)))
    assert default_client.build_request("POST", _URL, json=members[0]).content == b"0"
    for payload, expected in (
        (members[:1024], codes[:1024]),
        (members[:2] * 600, [0, 1] * 600),
        (members[:512] * 8, codes[:512] * 8),
        (members, codes),
        ([0, *members], [0, *codes]),
        ([members[:500], members[500:]], [codes[:500], codes[500:]]),
        ({"states": members, "data": [{"count": 1}]}, {"states": codes, "data": [{"count": 1}]}),
    ):
        request = default_client.build_request("POST", _URL, json=payload)
        assert json.loads(request.content) == expected

    with pytest.raises(TypeError, match="64-bit"):
        default_client.build_request("POST", _URL, json=[*members, 2**64])
    members[-1]._value_ = 2**64
    with pytest.raises(TypeError, match="64-bit"):
        default_client.build_request("POST", _URL, json=members)


def test_mixed_enum_array_validates_a_late_record(default_client: foghttp.Client | foghttp.AsyncClient) -> None:
    class State(Enum):
        ON = 1

    @dataclass
    class Row:
        count: int

    row = Row(1)
    payload = [State.ON] * 64 + [row]
    request = default_client.build_request("POST", _URL, json=payload)
    assert json.loads(request.content) == [1] * 64 + [{"count": 1}]
    row.count = 2**64
    with pytest.raises(TypeError, match="64-bit"):
        default_client.build_request("POST", _URL, json=payload)


@pytest.mark.parametrize("nested", [False, True])
def test_enum_array_cannot_mutate_pending_values(
    default_client: foghttp.Client | foghttp.AsyncClient,
    *,
    nested: bool,
) -> None:
    class Change(Enum):
        EDIT = 1
        KEEP = 2

        @property
        def value(self) -> int:
            if self is Change.EDIT:
                payload[-1] = 2**64
                return 1
            return 2

    class Wrapper(Enum):
        EDIT = Change.EDIT
        KEEP = 2

    member = Wrapper if nested else Change
    payload = [member.KEEP] * 64 + [member.EDIT, member.KEEP]
    request = default_client.build_request("POST", _URL, json=payload)
    assert request.content == b"[" + b"2," * 64 + b"1,2]"
    assert payload[-1] == 2**64


def test_enum_array_does_not_iterate_custom_member_storage(
    default_client: foghttp.Client | foghttp.AsyncClient,
) -> None:
    class Attributes(dict[str, object]):
        def __iter__(self) -> Iterator[str]:
            pytest.fail("Inspecting custom member storage can mutate the input")

    class State(Enum):
        ON = 1

    State.ON.__dict__ = Attributes(State.ON.__dict__)
    body = default_client.build_request("POST", _URL, json=[State.ON] * 64).content
    assert body == b"[" + b"1," * 63 + b"1]"


def test_enum_storage_lookup_cannot_change_pending_values(
    default_client: foghttp.Client | foghttp.AsyncClient,
) -> None:
    class State(Enum):
        ON = 1
        OFF = 0

    class Key:
        def __hash__(self) -> int:
            return hash("_value_")

        def __eq__(self, other: object) -> bool:
            if other == "_value_":
                payload[-1] = 2**64
                return True
            return False

    payload = [State.ON, State.OFF] * 64
    attributes = dict(State.ON.__dict__)
    del attributes["_value_"]
    State.ON.__dict__ = {Key(): 1, **attributes}
    request = default_client.build_request("POST", _URL, json=payload)
    assert request.content == b"[" + b"1,0," * 63 + b"1,0]"
    assert payload[-1] == 2**64
