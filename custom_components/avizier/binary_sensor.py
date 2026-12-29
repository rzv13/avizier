"""Perioada de citire a contoarelor."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import AvizierEntry
from .entity import AssociationEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: AvizierEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Unul per asociație."""
    coordinator = entry.runtime_data
    async_add_entities(
        ReadingsOpen(coordinator, a, "readings_open")
        for a in coordinator.data.associations.values()
    )


class ReadingsOpen(AssociationEntity, BinarySensorEntity):
    """Pornit cât timp se pot declara indecșii."""

    @property
    def is_on(self) -> bool | None:
        """Azi e în interval?"""
        return self.assoc.readings_open(dt_util.now().date()) if self.assoc else None

    @property
    def extra_state_attributes(self) -> Mapping[str, Any]:
        """Intervalul."""
        if self.assoc is None:
            return {}
        return {"de_la": self.assoc.readings_from, "pana_la": self.assoc.readings_to}
