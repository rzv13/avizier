"""Actualizarea periodică și acțiunile care scriu în e-bloc.ro."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.translation import async_get_translations
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .client import EblocClient, EblocError, RequestRefused, SessionExpired
from .const import (
    CONF_INTERVAL_HOURS,
    CONF_LANGUAGE,
    CONF_SERIALS,
    CONF_UNITS,
    DEFAULT_INTERVAL_HOURS,
    DOMAIN,
    LANGUAGE_AUTO,
)
from .model import Account, Meter, Unit, read_account

_LOGGER = logging.getLogger(__name__)

type AvizierEntry = ConfigEntry[AvizierCoordinator]

# `result` din API → cheia mesajului.
_REFUSALS = {"lock_sync": "sync_in_progress", "readonly": "read_only"}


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
        self._texts: dict[str, str] = {}

    @property
    def language(self) -> str:
        """Limba aleasă în opțiuni sau, pe automat, cea din Home Assistant."""
        chosen = self.config_entry.options.get(CONF_LANGUAGE, LANGUAGE_AUTO)
        if chosen != LANGUAGE_AUTO:
            return chosen
        return "ro" if self.hass.config.language.startswith("ro") else "en"

    async def _async_setup(self) -> None:
        """Încarcă textele, o singură dată la pornire."""
        for category in ("common", "device", "entity", "exceptions"):
            self._texts |= await async_get_translations(
                self.hass, self.language, category, [DOMAIN]
            )

    def text(self, path: str, **values: str) -> str:
        """Un text din translations/, în limba aleasă."""
        return self._texts[f"component.{DOMAIN}.{path}"].format(**values)

    def _error(self, key: str, **values: str) -> HomeAssistantError:
        return HomeAssistantError(self.text(f"exceptions.{key}.message", **values))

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
            raise ConfigEntryAuthFailed("The e-bloc.ro session has expired") from err
        except EblocError as err:
            raise UpdateFailed(f"e-bloc.ro: {err}") from err

    async def send_index(self, unit: Unit, meter: Meter) -> None:
        """Trimite indexul tastat, după verificări."""
        draft = self.index_drafts.get((unit.key, meter.id))
        if draft is None:
            raise self._error("no_reading")
        if meter.photo_required:
            raise self._error("photo_required")
        if not meter.open_now:
            raise self._error("readings_closed")
        if meter.previous is not None and draft < meter.previous:
            raise self._error("reading_too_small", previous=str(meter.previous))
        await self._write(
            self.client.submit_index(unit.id_asoc, unit.id, meter.id, int(draft.scaleb(3)))
        )
        del self.index_drafts[unit.key, meter.id]
        await self.async_request_refresh()

    async def send_persons(self, unit: Unit) -> None:
        """Declară numărul de persoane începând cu prima lună permisă."""
        draft = self.person_drafts.get(unit.key)
        if draft is None:
            raise self._error("no_persons")
        ids = {"id_asoc": unit.id_asoc, "id_ap": unit.id}
        reply = await self._write(self.client.fetch("AppHomeGetNrPers", **ids))
        months = [str(m["luna"]) for m in reply.get("aLuna") or [] if m.get("luna")]
        if not months:
            raise self._error("persons_closed")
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
            raise self._error(_REFUSALS.get(err.reason, "refused")) from err
        except EblocError as err:
            # Răspuns pierdut: poate a ajuns, poate nu.
            raise self._error("not_confirmed", error=str(err)) from err
