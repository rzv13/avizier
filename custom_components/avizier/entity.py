"""Baza entităților: cont, asociație, unitate, contor."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import AvizierCoordinator
from .model import Association, Meter, Unit

SITE = "https://www.e-bloc.ro"


class AvizierEntity(CoordinatorEntity[AvizierCoordinator]):
    """Entitate legată de un dispozitiv virtual."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: AvizierCoordinator, scope: str, key: str, name: str, device: str
    ) -> None:
        super().__init__(coordinator)
        account = coordinator.config_entry.unique_id
        self._attr_translation_key = key
        self._attr_unique_id = f"{account}_{scope}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{account}_{scope}")},
            name=coordinator.text(f"device.{device}.name", name=name),
            manufacturer="Xisoft",
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=SITE,
        )
        self._name_values: dict[str, str] = {}

    @property
    def name(self) -> str:
        """Numele în limba aleasă, nu neapărat cea din Home Assistant."""
        path = f"entity.{self.platform.domain}.{self.translation_key}.name"
        return self.coordinator.text(path, **self._name_values)


class AssociationEntity(AvizierEntity):
    """Ține de o asociație."""

    def __init__(self, coordinator: AvizierCoordinator, assoc: Association, key: str) -> None:
        super().__init__(coordinator, f"asoc_{assoc.id}", key, assoc.name, "association")
        self._assoc_id = assoc.id

    @property
    def assoc(self) -> Association | None:
        """Datele curente."""
        return self.coordinator.data.associations.get(self._assoc_id)

    @property
    def available(self) -> bool:
        """Doar cât timp asociația e în cont."""
        return super().available and self.assoc is not None


class UnitEntity(AvizierEntity):
    """Ține de un apartament, o parcare sau o boxă."""

    def __init__(self, coordinator: AvizierCoordinator, unit: Unit, key: str) -> None:
        super().__init__(coordinator, f"unit_{unit.key}", key, unit.label, "unit")
        self._unit_key = unit.key

    @property
    def unit(self) -> Unit | None:
        """Datele curente."""
        return self.coordinator.data.units.get(self._unit_key)

    @property
    def available(self) -> bool:
        """Doar cât timp unitatea e în cont."""
        return super().available and self.unit is not None


class MeterEntity(UnitEntity):
    """Ține de un contor."""

    def __init__(
        self, coordinator: AvizierCoordinator, unit: Unit, meter: Meter, key: str
    ) -> None:
        super().__init__(coordinator, unit, key)
        self._attr_unique_id = f"{self._attr_unique_id}_{meter.id}"
        serial = coordinator.serial(unit, meter)
        self._name_values = {
            "meter": f"{meter.title} ({serial})" if serial else meter.title
        }
        self._meter_id = meter.id

    @property
    def meter(self) -> Meter | None:
        """Datele curente."""
        unit = self.unit
        return (unit.meters or {}).get(self._meter_id) if unit else None

    @property
    def available(self) -> bool:
        """Doar cât timp contorul e citibil."""
        return super().available and self.meter is not None
