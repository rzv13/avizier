"""Avizier: datele tale din e-bloc.ro în Home Assistant."""

from __future__ import annotations

from contextlib import suppress

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .client import EblocClient, EblocError, Session
from .const import CONF_SESSION_ID, CONF_TWO_FACTOR_KEY
from .coordinator import AvizierCoordinator, AvizierEntry

PLATFORMS = [Platform.BINARY_SENSOR, Platform.BUTTON, Platform.NUMBER, Platform.SENSOR]


def _client(hass: HomeAssistant, entry: AvizierEntry) -> EblocClient:
    session = Session(entry.data[CONF_SESSION_ID], entry.data[CONF_TWO_FACTOR_KEY])
    return EblocClient(async_get_clientsession(hass), session)


async def async_setup_entry(hass: HomeAssistant, entry: AvizierEntry) -> bool:
    """Pornește contul."""
    coordinator = AvizierCoordinator(hass, entry, _client(hass, entry))
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: AvizierEntry) -> bool:
    """Oprește contul."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: AvizierEntry) -> None:
    """La ștergere, închide și sesiunea de pe server."""
    # Dacă nu reușește, sesiunea expiră singură după 90 de zile.
    with suppress(EblocError):
        await _client(hass, entry).logout()
