"""Senzori."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory, UnitOfEnergy, UnitOfVolume
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import AvizierCoordinator, AvizierEntry
from .entity import AssociationEntity, AvizierEntity, MeterEntity, UnitEntity
from .model import Association, Meter, Unit

type Value = str | int | date | Decimal | None

# `tip` nu e explicat în documentație; valorile sunt cele întâlnite în practică.
METER_KINDS = {
    "1": (SensorDeviceClass.WATER, UnitOfVolume.CUBIC_METERS),
    "2": (SensorDeviceClass.WATER, UnitOfVolume.CUBIC_METERS),
    "3": (SensorDeviceClass.GAS, UnitOfVolume.CUBIC_METERS),
    "4": (SensorDeviceClass.ENERGY, UnitOfEnergy.KILO_WATT_HOUR),
}


@dataclass(frozen=True, kw_only=True)
class Description[T](SensorEntityDescription):
    """Cum se calculează un senzor."""

    value: Callable[[T], Value]
    extra: Callable[[T], dict[str, Any]] = lambda _: {}


def _whole(value: Decimal | None) -> int | Decimal | None:
    """3.000 → 3. O valoare fracționară, dacă apare, nu se rotunjește pe ascuns."""
    return int(value) if value is not None and value == int(value) else value


def _first(rows: Any) -> Any:
    return next(iter(rows or ()), None)


UNIT_SENSORS = (
    Description[Unit](
        key="amount_due",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="RON",
        suggested_display_precision=2,
        value=lambda u: u.amount_due,
        extra=lambda u: {"datorii": u.debts},
    ),
    Description[Unit](
        key="monthly_cost",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="RON",
        suggested_display_precision=2,
        value=lambda u: _first((u.monthly or {}).values()),
        extra=lambda u: {
            "luna": _first(u.monthly),
            "istoric": {m: float(v) for m, v in list((u.monthly or {}).items())[:24]},
        },
    ),
    Description[Unit](
        key="overdue_months",
        value=lambda u: u.overdue_months,
    ),
    Description[Unit](
        key="last_payment",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="RON",
        suggested_display_precision=2,
        value=lambda u: (_first(u.payments) or {}).get("suma"),
        extra=lambda u: {
            "data": (_first(u.payments) or {}).get("data"),
            "plati": u.payments,
        },
    ),
    Description[Unit](
        key="persons",
        value=lambda u: _whole(u.persons),
    ),
)

_ADDRESS = ("adr_strada", "adr_nr", "adr_bloc", "adr_scara", "adr_oras")

ASSOCIATION_SENSORS = (
    Description[Association](
        key="due_date", device_class=SensorDeviceClass.DATE, value=lambda a: a.due
    ),
    Description[Association](key="displayed_month", value=lambda a: a.month),
    Description[Association](
        key="open_tickets",
        value=lambda a: None if a.open_tickets is None else len(a.open_tickets),
        extra=lambda a: {"tichete": a.open_tickets},
    ),
    Description[Association](
        key="association",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value=lambda a: str(a.info.get("nume") or a.name)[:255],
        extra=lambda a: {
            "adresa": ", ".join(str(a.info[k]) for k in _ADDRESS if a.info.get(k)),
            "cui": a.info.get("cui"),
            "telefon": a.info.get("adr_telefon"),
            "email": a.info.get("email"),
            "incasari": a.info.get("locul_incasarilor"),
            "avertisment": a.info.get("msg_warning"),
        },
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: AvizierEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Creează senzorii."""
    coordinator = entry.runtime_data
    account = coordinator.data
    entities: list[SensorEntity] = [TotalDueSensor(coordinator, entry.title)]
    for assoc in account.associations.values():
        entities += [AssociationSensor(coordinator, assoc, d) for d in ASSOCIATION_SENSORS]
    for unit in account.units.values():
        entities += [UnitSensor(coordinator, unit, d) for d in UNIT_SENSORS]
        entities += [MeterSensor(coordinator, unit, m) for m in (unit.meters or {}).values()]
    async_add_entities(entities)


class TotalDueSensor(AvizierEntity, SensorEntity):
    """Suma pentru toate unitățile alese."""

    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_native_unit_of_measurement = "RON"
    _attr_suggested_display_precision = 2

    def __init__(self, coordinator: AvizierCoordinator, title: str) -> None:
        super().__init__(coordinator, "account", "total_due", title, "account")

    @property
    def native_value(self) -> Decimal | None:
        """Totalul."""
        return self.coordinator.data.total_due


class _Described(SensorEntity):
    entity_description: Description

    @property
    def _source(self) -> Any:
        raise NotImplementedError

    @property
    def native_value(self) -> Value:
        """Valoarea."""
        return self.entity_description.value(self._source)

    @property
    def extra_state_attributes(self) -> Mapping[str, Any]:
        """Detalii."""
        return self.entity_description.extra(self._source)


class UnitSensor(UnitEntity, _Described):
    """Senzor de unitate."""

    def __init__(self, coordinator: AvizierCoordinator, unit: Unit, desc: Description) -> None:
        super().__init__(coordinator, unit, desc.key)
        self.entity_description = desc

    @property
    def _source(self) -> Unit | None:
        return self.unit


class AssociationSensor(AssociationEntity, _Described):
    """Senzor de asociație."""

    def __init__(
        self, coordinator: AvizierCoordinator, assoc: Association, desc: Description
    ) -> None:
        super().__init__(coordinator, assoc, desc.key)
        self.entity_description = desc

    @property
    def _source(self) -> Association | None:
        return self.assoc


class MeterSensor(MeterEntity, SensorEntity):
    """Ultimul index."""

    _attr_state_class = SensorStateClass.TOTAL_INCREASING

    def __init__(self, coordinator: AvizierCoordinator, unit: Unit, meter: Meter) -> None:
        super().__init__(coordinator, unit, meter, "meter")
        self._attr_device_class, self._attr_native_unit_of_measurement = METER_KINDS.get(
            meter.kind, (None, None)
        )

    @property
    def native_value(self) -> Decimal | None:
        """Indexul."""
        return self.meter.value if self.meter else None

    @property
    def extra_state_attributes(self) -> Mapping[str, Any]:
        """Detalii."""
        if (meter := self.meter) is None or self.unit is None:
            return {}
        return {
            "index_vechi": None if meter.previous is None else float(meter.previous),
            "index_nou": None if meter.current is None else float(meter.current),
            "estimat": meter.estimated,
            "serie": self.coordinator.serial(self.unit, meter) or None,
            "eticheta": meter.tag or None,
            "se_poate_trimite": meter.allowed and meter.open_now,
            "cere_fotografie": meter.photo_required,
        }
