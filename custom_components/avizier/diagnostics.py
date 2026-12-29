"""Diagnostic fără date personale: doar structură și numărători."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from .const import CONF_INTERVAL_HOURS, CONF_TWO_FACTOR_KEY
from .coordinator import AvizierEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: AvizierEntry
) -> dict[str, Any]:
    """Raportul."""
    coordinator = entry.runtime_data
    return {
        "doi_pasi": bool(entry.data[CONF_TWO_FACTOR_KEY]),
        "interval_ore": entry.options[CONF_INTERVAL_HOURS],
        "ultima_actualizare_ok": coordinator.last_update_success,
        "asociatii": len(coordinator.data.associations),
        "unitati": [
            {
                "suma": u.amount_due is not None,
                "datorii": u.debts is not None,
                "istoric": u.monthly is not None,
                "plati": u.payments is not None,
                "tipuri_contoare": [m.kind for m in (u.meters or {}).values()],
            }
            for u in coordinator.data.units.values()
        ],
    }
