"""Actualizarea periodică și acțiunile care scriu în e-bloc.ro."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .client import EblocClient, EblocError, RequestRefused, SessionExpired
from .const import CONF_INTERVAL_HOURS, CONF_SERIALS, CONF_UNITS, DEFAULT_INTERVAL_HOURS, DOMAIN
from .model import Account, Meter, Unit, read_account

_LOGGER = logging.getLogger(__name__)

type AvizierEntry = ConfigEntry[AvizierCoordinator]

_REFUSALS = {
    "lock_sync": "Asociația își sincronizează datele acum. Încearcă din nou mai târziu.",
    "readonly": "Contul nu are drept de modificare.",
}


class AvizierCoordinator(DataUpdateCoordinator[Account]):
    """Un cont e-bloc.ro."""

    config_entry: AvizierEntry

    def __init__(self, hass: HomeAssistant, entry: AvizierEntry, client: EblocClient) -> None:
        hours = entry.options.get(CONF_INTERVAL_HOURS, DEFAULT_INTERVAL_HOURS)
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(hours=hours),
        )
        self.client = client
        # Valorile tastate în HA, netrimise încă.
        self.index_drafts: dict[tuple[str, str], Decimal] = {}
        self.person_drafts: dict[str, int] = {}

    def serial(self, unit: Unit, meter: Meter) -> str:
        """Numărul contorului.

        Întâi `seria` din e-bloc, apoi ce ai scris în opțiuni, apoi `eticheta`: documentația
        nu o explică, dar pe un contor real s-a dovedit a fi chiar numărul de pe el.
        """
        typed = self.config_entry.options.get(CONF_SERIALS, {})
        return meter.serial or typed.get(f"{unit.key}_{meter.id}") or meter.tag

    async def _async_update_data(self) -> Account:
        try:
            return await read_account(self.client, self.config_entry.options[CONF_UNITS])
        except SessionExpired as err:
            raise ConfigEntryAuthFailed("Sesiunea e-bloc.ro a expirat") from err
        except EblocError as err:
            raise UpdateFailed(f"e-bloc.ro: {err}") from err

    async def send_index(self, unit: Unit, meter: Meter) -> None:
        """Trimite indexul tastat, după verificări."""
        draft = self.index_drafts.get((unit.key, meter.id))
        if draft is None:
            raise HomeAssistantError("Completează întâi indexul nou.")
        if meter.photo_required:
            raise HomeAssistantError(
                "Asociația cere fotografia contorului. Trimite indexul din aplicația e-bloc."
            )
        if not meter.open_now:
            raise HomeAssistantError("Perioada de citire nu este deschisă.")
        if meter.previous is not None and draft < meter.previous:
            raise HomeAssistantError(f"Indexul e mai mic decât cel vechi ({meter.previous}).")
        await self._write(
            self.client.submit_index(unit.id_asoc, unit.id, meter.id, int(draft.scaleb(3)))
        )
        del self.index_drafts[unit.key, meter.id]
        await self.async_request_refresh()

    async def send_persons(self, unit: Unit) -> None:
        """Declară numărul de persoane începând cu prima lună permisă."""
        draft = self.person_drafts.get(unit.key)
        if draft is None:
            raise HomeAssistantError("Completează întâi numărul de persoane.")
        ids = {"id_asoc": unit.id_asoc, "id_ap": unit.id}
        reply = await self._write(self.client.fetch("AppHomeGetNrPers", **ids))
        months = [str(m["luna"]) for m in reply.get("aLuna") or [] if m.get("luna")]
        if not months:
            raise HomeAssistantError("e-bloc.ro nu permite acum nicio declarație.")
        await self._write(
            self.client.fetch(
                "AppHomeSetNrPers", **ids, luna=min(months), nr_pers=str(draft * 1000)
            )
        )
        del self.person_drafts[unit.key]
        await self.async_request_refresh()

    async def _write(self, call):
        try:
            return await call
        except RequestRefused as err:
            raise HomeAssistantError(
                _REFUSALS.get(err.reason, "e-bloc.ro a refuzat valoarea.")
            ) from err
        except EblocError as err:
            # Răspuns pierdut: poate a ajuns, poate nu.
            raise HomeAssistantError(
                f"Nu am primit confirmarea de la e-bloc.ro ({err}). Verifică în aplicație."
            ) from err
