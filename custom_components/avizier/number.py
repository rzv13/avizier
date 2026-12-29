"""Câmpuri în care pregătești o valoare. Nimic nu pleacă până nu apeși butonul."""

from __future__ import annotations

from decimal import Decimal

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import AvizierEntry
from .entity import MeterEntity, UnitEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: AvizierEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Doar unde contul are drept de editare."""
    coordinator = entry.runtime_data
    entities: list[NumberEntity] = []
    for unit in coordinator.data.units.values():
        if unit.can_set_persons:
            entities.append(PersonsDraft(coordinator, unit, "persons_draft"))
        entities += [
            IndexDraft(coordinator, unit, meter, "index_draft")
            for meter in (unit.meters or {}).values()
            if meter.allowed
        ]
    async_add_entities(entities)


class IndexDraft(MeterEntity, NumberEntity):
    """Index nou, netrimis."""

    _attr_mode = NumberMode.BOX
    _attr_native_min_value = 0
    _attr_native_max_value = 999_999.999
    _attr_native_step = 0.001

    @property
    def native_value(self) -> float | None:
        """Gol până îl completezi."""
        draft = self.coordinator.index_drafts.get((self._unit_key, self._meter_id))
        return None if draft is None else float(draft)

    async def async_set_native_value(self, value: float) -> None:
        """Reține valoarea."""
        draft = Decimal(str(value)).quantize(Decimal("0.001"))
        self.coordinator.index_drafts[self._unit_key, self._meter_id] = draft
        self.async_write_ha_state()


class PersonsDraft(UnitEntity, NumberEntity):
    """Număr de persoane, netrimis."""

    _attr_mode = NumberMode.BOX
    _attr_native_min_value = 0
    _attr_native_max_value = 20
    _attr_native_step = 1

    @property
    def native_value(self) -> int | None:
        """Gol până îl completezi."""
        return self.coordinator.person_drafts.get(self._unit_key)

    async def async_set_native_value(self, value: float) -> None:
        """Reține valoarea."""
        self.coordinator.person_drafts[self._unit_key] = int(value)
        self.async_write_ha_state()
