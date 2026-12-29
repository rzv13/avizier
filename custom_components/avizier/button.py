"""Butoanele care trimit valorile pregătite."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import AvizierEntry
from .entity import MeterEntity, UnitEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: AvizierEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Doar unde contul are drept de editare."""
    coordinator = entry.runtime_data
    entities: list[ButtonEntity] = []
    for unit in coordinator.data.units.values():
        if unit.can_set_persons:
            entities.append(SendPersons(coordinator, unit, "send_persons"))
        entities += [
            SendIndex(coordinator, unit, meter, "send_index")
            for meter in (unit.meters or {}).values()
            if meter.allowed
        ]
    async_add_entities(entities)


class SendIndex(MeterEntity, ButtonEntity):
    """Trimite indexul."""

    async def async_press(self) -> None:
        """Apăsare."""
        if self.unit and self.meter:
            await self.coordinator.send_index(self.unit, self.meter)


class SendPersons(UnitEntity, ButtonEntity):
    """Trimite numărul de persoane."""

    async def async_press(self) -> None:
        """Apăsare."""
        if self.unit:
            await self.coordinator.send_persons(self.unit)
