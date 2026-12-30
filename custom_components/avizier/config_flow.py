"""Adăugare cont, cod pe email, reautentificare și opțiuni."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    SOURCE_REAUTH,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .client import CodeRejected, EblocClient, EblocError, LoginRejected
from .const import (
    CONF_CODE,
    CONF_INTERVAL_HOURS,
    CONF_LANGUAGE,
    CONF_RESEND,
    CONF_SERIALS,
    CONF_SESSION_ID,
    CONF_TWO_FACTOR_KEY,
    CONF_UNITS,
    DEFAULT_INTERVAL_HOURS,
    DOMAIN,
    LANGUAGE_AUTO,
    LANGUAGES,
    MAX_INTERVAL_HOURS,
    MIN_INTERVAL_HOURS,
    PRESELECT_LIMIT,
)
from .coordinator import AvizierCoordinator
from .model import Account, read_overview

_PASSWORD = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
_LOGIN_ERRORS = {
    "nok_user": "invalid_auth",
    "nok_pass": "invalid_auth",
    # Conturi create cu Google / Facebook / Apple.
    "nok_nopass": "no_password",
}


def _language_field(chosen: str) -> dict[vol.Marker, Any]:
    return {
        vol.Required(CONF_LANGUAGE, default=chosen): SelectSelector(
            SelectSelectorConfig(
                options=LANGUAGES,
                translation_key=CONF_LANGUAGE,
                mode=SelectSelectorMode.DROPDOWN,
            )
        )
    }


def _units_field(account: Account, chosen: list[str]) -> dict[vol.Marker, Any]:
    options = [
        SelectOptionDict(value=key, label=f"{account.associations[u.id_asoc].name}: {u.label}")
        for key, u in account.units.items()
    ]
    # O unitate dispărută din cont nu trebuie să blocheze formularul.
    known = [key for key in chosen if key in account.units]
    return {
        vol.Required(CONF_UNITS, default=known): SelectSelector(
            SelectSelectorConfig(options=options, multiple=True, mode=SelectSelectorMode.LIST)
        )
    }


class AvizierConfigFlow(ConfigFlow, domain=DOMAIN):
    """Autentificarea. Parola trăiește doar cât e deschis formularul."""

    VERSION = 1

    def __init__(self) -> None:
        """Stare goală."""
        self._email = ""
        self._password = ""
        self._client: EblocClient | None = None
        self._account: Account | None = None

    @staticmethod
    @callback
    def async_get_options_flow(config_entry) -> AvizierOptionsFlow:
        """Opțiuni."""
        return AvizierOptionsFlow()

    async def _login(self) -> tuple[bool | None, str | None]:
        """(autentificat complet?, eroare)."""
        self._client = EblocClient(async_get_clientsession(self.hass))
        try:
            return await self._client.login(self._email, self._password), None
        except LoginRejected as err:
            return None, _LOGIN_ERRORS.get(err.reason, "login_refused")
        except EblocError:
            return None, "cannot_connect"

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Email și parolă."""
        errors: dict[str, str] = {}
        if user_input is not None:
            self._email = user_input[CONF_EMAIL].strip()
            self._password = user_input[CONF_PASSWORD]
            done, error = await self._login()
            if error is None:
                return await (self._logged_in() if done else self.async_step_code())
            errors["base"] = error
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_EMAIL, default=self._email): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.EMAIL)
                    ),
                    vol.Required(CONF_PASSWORD): _PASSWORD,
                }
            ),
            errors=errors,
        )

    async def async_step_code(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Codul primit pe email."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input.get(CONF_RESEND):
                done, error = await self._login()
                if done:
                    return await self._logged_in()
                if error:
                    errors["base"] = error
            elif not user_input.get(CONF_CODE, "").strip():
                errors[CONF_CODE] = "invalid_code"
            else:
                assert self._client is not None
                try:
                    await self._client.confirm_code(user_input[CONF_CODE].strip())
                except CodeRejected:
                    errors[CONF_CODE] = "invalid_code"
                except EblocError:
                    errors["base"] = "cannot_connect"
                else:
                    return await self._logged_in()
        return self.async_show_form(
            step_id="code",
            data_schema=vol.Schema(
                {
                    vol.Optional(CONF_CODE): str,
                    vol.Optional(CONF_RESEND, default=False): bool,
                }
            ),
            description_placeholders={"email": self._email},
            errors=errors,
        )

    async def _logged_in(self) -> ConfigFlowResult:
        assert self._client is not None and self._client.session is not None
        self._password = ""
        try:
            self._account, _ = await read_overview(self._client)
        except EblocError:
            return self.async_abort(reason="cannot_connect")
        await self.async_set_unique_id(self._account.user_id)
        if self.source == SOURCE_REAUTH:
            self._abort_if_unique_id_mismatch(reason="wrong_account")
            return self.async_update_reload_and_abort(
                self._get_reauth_entry(), data=self._entry_data()
            )
        self._abort_if_unique_id_configured()
        if not self._account.units:
            return self.async_abort(reason="no_units")
        return await self.async_step_units()

    def _entry_data(self) -> dict[str, str]:
        assert self._client is not None and self._client.session is not None
        return {
            CONF_EMAIL: self._email,
            CONF_SESSION_ID: self._client.session.session_id,
            CONF_TWO_FACTOR_KEY: self._client.session.two_factor_key,
        }

    async def async_step_units(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Alegerea unităților."""
        assert self._account is not None
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input[CONF_UNITS]:
                return self.async_create_entry(
                    title=self._email,
                    data=self._entry_data(),
                    options={
                        CONF_UNITS: user_input[CONF_UNITS],
                        CONF_INTERVAL_HOURS: DEFAULT_INTERVAL_HOURS,
                        CONF_LANGUAGE: user_input[CONF_LANGUAGE],
                    },
                )
            errors[CONF_UNITS] = "pick_one"
        units = list(self._account.units)
        preset = units if len(units) <= PRESELECT_LIMIT else []
        return self.async_show_form(
            step_id="units",
            data_schema=vol.Schema(
                _units_field(self._account, preset) | _language_field(LANGUAGE_AUTO)
            ),
            errors=errors,
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """Sesiunea a expirat."""
        self._email = entry_data[CONF_EMAIL]
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Parola, din nou. Codul pleacă pe email abia după confirmare."""
        errors: dict[str, str] = {}
        if user_input is not None:
            self._password = user_input[CONF_PASSWORD]
            done, error = await self._login()
            if error is None:
                return await (self._logged_in() if done else self.async_step_code())
            errors["base"] = error
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_PASSWORD): _PASSWORD}),
            description_placeholders={"email": self._email},
            errors=errors,
        )


class AvizierOptionsFlow(OptionsFlowWithReload):
    """Unități, limbă, interval și numerele de contor pe care e-bloc nu le are."""

    def _serial_fields(self, coordinator: AvizierCoordinator) -> dict[str, str]:
        """Etichetă vizibilă → cheia contorului, doar pentru cele fără serie."""
        prefix = coordinator.text("common.meter_number")
        return {
            f"{prefix}: {unit.label}, {meter.title}": f"{unit.key}_{meter.id}"
            for unit in coordinator.data.units.values()
            for meter in (unit.meters or {}).values()
            if not meter.serial
        }

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Singurul pas."""
        errors: dict[str, str] = {}
        coordinator = getattr(self.config_entry, "runtime_data", None)
        fields = self._serial_fields(coordinator) if coordinator else {}
        typed = dict(self.config_entry.options.get(CONF_SERIALS, {}))
        if user_input is not None:
            for label, key in fields.items():
                typed[key] = user_input.pop(label, "").strip()
            user_input[CONF_SERIALS] = {k: v for k, v in typed.items() if v}
            if user_input[CONF_UNITS]:
                user_input[CONF_INTERVAL_HOURS] = int(user_input[CONF_INTERVAL_HOURS])
                return self.async_create_entry(data=user_input)
            errors[CONF_UNITS] = "pick_one"
        if coordinator is None:
            return self.async_abort(reason="cannot_connect")
        try:
            account, _ = await read_overview(coordinator.client)
        except EblocError:
            return self.async_abort(reason="cannot_connect")
        options = self.config_entry.options
        schema = _units_field(account, options[CONF_UNITS])
        schema |= _language_field(options.get(CONF_LANGUAGE, LANGUAGE_AUTO))
        schema[vol.Required(CONF_INTERVAL_HOURS, default=options[CONF_INTERVAL_HOURS])] = (
            NumberSelector(
                NumberSelectorConfig(
                    min=MIN_INTERVAL_HOURS,
                    max=MAX_INTERVAL_HOURS,
                    unit_of_measurement="h",
                    mode=NumberSelectorMode.BOX,
                )
            )
        )
        for label, key in fields.items():
            schema[vol.Optional(label, description={"suggested_value": typed.get(key)})] = str
        return self.async_show_form(step_id="init", data_schema=vol.Schema(schema), errors=errors)
