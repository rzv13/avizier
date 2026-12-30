import hashlib
import logging

import aiohttp
import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.avizier.const import DOMAIN
from custom_components.avizier.diagnostics import async_get_config_entry_diagnostics

LOGIN = {"email": "a@b.ro", "password": "secretă"}


def make_entry(hass, units=("5_61", "5_62"), key="K", language="ro"):
    entry = MockConfigEntry(domain=DOMAIN, unique_id="77", title="a@b.ro",
        data={"email": "a@b.ro", "session_id": "SESIUNE", "two_factor_key": key},
        options={"units": list(units), "interval_hours": 12} | ({"language": language} if language else {}))
    entry.add_to_hass(hass)
    return entry


async def setup(hass, **kw):
    entry = make_entry(hass, **kw)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def eid(hass, uid, platform="sensor"):
    found = er.async_get(hass).async_get_entity_id(platform, DOMAIN, uid)
    assert found, uid
    return found


def state(hass, uid, platform="sensor"):
    return hass.states.get(eid(hass, uid, platform))


async def start(hass):
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    return await hass.config_entries.flow.async_configure(flow["flow_id"], LOGIN)


async def test_login_without_2fa(hass, server):
    r = await start(hass)
    assert r["step_id"] == "units"
    sent = server.calls("AppLogin")[0][1].query
    assert sent["pass_sha"] == hashlib.sha512("secretă".encode()).hexdigest()
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"units": ["5_61"], "language": "ro"})
    assert r["type"] == "create_entry"
    assert r["data"] == {"email": "a@b.ro", "session_id": "S", "two_factor_key": ""}


async def test_login_with_2fa_wrong_code_resend(hass, server):
    server.apply(AppLogin={"result": "ok_2fa", "session_id": "S"}, AppLogin2FA={"result": "nologin"})
    r = await start(hass)
    assert r["step_id"] == "code"
    go = hass.config_entries.flow.async_configure
    r = await go(r["flow_id"], {"code": "000", "resend": False})
    assert r["errors"] == {"code": "invalid_code"}
    r = await go(r["flow_id"], {"resend": False})
    assert r["errors"] == {"code": "invalid_code"}
    server.apply(AppLogin={"result": "ok_2fa", "session_id": "S2"}, AppLogin2FA={"result": "ok", "2fa_key": "K"})
    r = await go(r["flow_id"], {"resend": True})
    assert r["step_id"] == "code" and not r["errors"]
    r = await go(r["flow_id"], {"code": "123-456", "resend": False})
    assert server.calls("AppLogin2FA")[0][1].query["session_id"] == "S2"
    r = await go(r["flow_id"], {"units": [], "language": "auto"})
    assert r["errors"] == {"units": "pick_one"}
    r = await go(r["flow_id"], {"units": ["5_61", "5_62"], "language": "auto"})
    assert r["data"]["two_factor_key"] == "K"


@pytest.mark.parametrize(("reply", "error"), [
    ({"result": "nok_pass"}, "invalid_auth"), ({"result": "nok_nopass"}, "no_password"),
    ({"result": "msg", "message": "x"}, "login_refused"), ("mentenanta", "cannot_connect"),
    (aiohttp.ClientError("x"), "cannot_connect")])
async def test_login_errors(hass, server, reply, error):
    server.apply(AppLogin=reply)
    assert (await start(hass))["errors"] == {"base": error}


async def test_values(hass, server, freezer):
    freezer.move_to("2026-12-26 12:00:00+00:00")
    entry = await setup(hass)
    assert entry.state is ConfigEntryState.LOADED
    s = state(hass, "77_unit_5_61_amount_due")
    assert s.state == "130.11" and s.attributes["unit_of_measurement"] == "RON"
    assert s.attributes["datorii"] == [{"luna": "2026-11", "titlu": "Apa", "suma": 130.11}]
    assert float(state(hass, "77_unit_5_62_amount_due").state) == 0
    assert state(hass, "77_account_total_due").state == "130.11"
    m = state(hass, "77_unit_5_61_monthly_cost")
    assert m.state == "612.34" and m.attributes["luna"] == "2026-11"
    p = state(hass, "77_unit_5_61_last_payment")
    assert float(p.state) == 500 and p.attributes["data"] == "2026-12-02"
    assert state(hass, "77_unit_5_61_overdue_months").state == "1"
    assert state(hass, "77_unit_5_62_overdue_months").state == "unknown"
    assert state(hass, "77_unit_5_61_meter_121").state == "123.456"
    assert state(hass, "77_asoc_5_due_date").state == "2027-01-10"
    assert state(hass, "77_asoc_5_open_tickets").state == "1"
    assert state(hass, "77_asoc_5_readings_open", "binary_sensor").state == "on"
    assert server.calls("AppContoareGetIndex")[0][1].query["luna"] == "2026-12"
    assert len(server.calls("AppHomeGetAp")) == 1  # fără asociația inaccesibilă
    diag = str(await async_get_config_entry_diagnostics(hass, entry))
    assert "SESIUNE" not in diag and "a@b.ro" not in diag


async def test_only_chosen_units(hass, server):
    await setup(hass, units=["5_62"])
    assert not er.async_get(hass).async_get_entity_id("sensor", DOMAIN, "77_unit_5_61_amount_due")
    assert len(server.calls("AppHomeGetStatLuni")) == 1


async def test_error_is_unavailable_not_zero_and_no_secret_in_log(hass, server, caplog):
    entry = await setup(hass)
    # Codul integrării nu scrie URL-uri nici la nivel debug.
    caplog.clear()
    logging.getLogger("custom_components.avizier").setLevel(logging.DEBUG)
    server.apply(AppHomeGetAp=aiohttp.ClientError("https://x/?session_id=SESIUNE"))
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert state(hass, "77_unit_5_61_amount_due").state == "unavailable"
    assert "SESIUNE" not in caplog.text


async def test_secondary_failure_keeps_amount(hass, server):
    server.apply(**{n: {"result": "nologin"} for n in ("AppPlatesteGetAp", "AppContoareGetIndexLuni", "AppContactGetTickets", "AppHomeGetStatLuni", "AppIstoricPlatiGetPlati")})
    entry = await setup(hass)
    assert entry.state is ConfigEntryState.LOADED
    assert state(hass, "77_unit_5_61_amount_due").state == "130.11"
    assert state(hass, "77_unit_5_61_monthly_cost").state == "unknown"
    assert not hass.config_entries.flow.async_progress()


async def test_expired_session_reauth(hass, server):
    server.apply(AppGetInfo={"result": "nologin"})
    entry = await setup(hass)
    assert entry.state is ConfigEntryState.SETUP_ERROR
    [flow] = hass.config_entries.flow.async_progress()
    assert not server.calls("AppLogin")  # niciun cod trimis fără acord
    from conftest import INFO
    server.apply(AppGetInfo=INFO, AppLogin={"result": "ok_2fa", "session_id": "NOU"})
    go = hass.config_entries.flow.async_configure
    r = await go(flow["flow_id"], {"password": "p"})
    r = await go(r["flow_id"], {"code": "1", "resend": False})
    assert r["reason"] == "reauth_successful"
    await hass.async_block_till_done()
    assert entry.data["session_id"] == "NOU" and entry.state is ConfigEntryState.LOADED


async def press(hass, uid):
    await hass.services.async_call("button", "press", {"entity_id": eid(hass, uid, "button")}, blocking=True)


async def put(hass, uid, value):
    await hass.services.async_call("number", "set_value", {"entity_id": eid(hass, uid, "number"), "value": value}, blocking=True)


async def test_send_index(hass, server):
    await setup(hass)
    button, number = "77_unit_5_61_send_index_121", "77_unit_5_61_index_draft_121"
    with pytest.raises(HomeAssistantError, match="Completează"):
        await press(hass, button)
    await put(hass, number, 100)
    with pytest.raises(HomeAssistantError, match="mai mic"):
        await press(hass, button)
    assert not server.calls("AppContoareSetIndexes")
    await put(hass, number, 125.007)
    await press(hass, button)
    body = server.calls("AppContoareSetIndexes")[0][2]
    assert body["session_id"] == "SESIUNE" and body["2fa_key"] == "K"
    assert body["aIndex"][0]["index_nou"] == "125007"
    with pytest.raises(HomeAssistantError, match="Completează"):
        await press(hass, button)


@pytest.mark.parametrize(("change", "text"), [({"can_edit_index": "0"}, "Perioada"), ({"img_mandatory": "1"}, "fotografia")])
async def test_index_blocked(hass, server, change, text):
    from conftest import INDEX
    server.apply(AppContoareGetIndex={**INDEX, "aInfoIndex": [{**INDEX["aInfoIndex"][0], **change}]})
    await setup(hass)
    await put(hass, "77_unit_5_61_index_draft_121", 125)
    with pytest.raises(HomeAssistantError, match=text):
        await press(hass, "77_unit_5_61_send_index_121")
    assert not server.calls("AppContoareSetIndexes")


async def test_send_persons(hass, server):
    await setup(hass)
    await put(hass, "77_unit_5_61_persons_draft", 4)
    server.apply(AppHomeSetNrPers={"result": "readonly"})
    with pytest.raises(HomeAssistantError, match="drept"):
        await press(hass, "77_unit_5_61_send_persons")
    server.apply(AppHomeSetNrPers={"result": "ok"})
    await press(hass, "77_unit_5_61_send_persons")
    q = server.calls("AppHomeSetNrPers")[0][1].query
    assert (q["nr_pers"], q["luna"]) == ("4000", "2027-01")
    assert not er.async_get(hass).async_get_entity_id("button", DOMAIN, "77_unit_5_62_send_persons")


async def test_options_and_remove(hass, server):
    entry = await setup(hass)
    r = await hass.config_entries.options.async_init(entry.entry_id)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"units": ["5_61"], "language": "en", "interval_hours": 6})
    assert r["type"] == "create_entry"
    await hass.async_block_till_done()
    assert entry.runtime_data.update_interval.total_seconds() == 6 * 3600
    assert list(entry.runtime_data.data.units) == ["5_61"]
    await hass.config_entries.async_remove(entry.entry_id)
    assert server.calls("AppLogout")[0][1].query["session_id"] == "SESIUNE"


async def test_paid_unit_has_no_overdue_months(hass, server):
    server.apply(AppPlatesteGetAp={"result": "ok", "aInfoAp": [{"id_ap": "61", "luni_restante": "1"}, {"id_ap": "62", "luni_restante": "1"}]})
    await setup(hass)
    assert state(hass, "77_unit_5_61_overdue_months").state == "1"
    assert state(hass, "77_unit_5_62_overdue_months").state == "0"


def with_meter(row=None, title="APA RECE"):
    from conftest import INDEX
    return {**INDEX, "aInfoContoare": [{"id_contor": "121", "titlu": title, "tip": "1"}],
            "aInfoIndex": [{**INDEX["aInfoIndex"][0], **(row or {})}]}


async def test_meter_number_from_ebloc(hass, server):
    server.apply(AppContoareGetIndex=with_meter({"seria": "9001", "eticheta": "77"}))
    entry = await setup(hass, language="en")
    s = state(hass, "77_unit_5_61_meter_121")
    assert s.name == "Ap. 12 Meter reading Apa rece (9001)" and s.attributes["serie"] == "9001" and s.attributes["eticheta"] == "77"
    r = await hass.config_entries.options.async_init(entry.entry_id)
    assert not [k for k in r["data_schema"].schema if str(k).startswith("Meter number")]


async def test_meter_number_typed_and_cleared(hass, server):
    server.apply(AppContoareGetIndex=with_meter())
    entry = await setup(hass, language="en")
    before = eid(hass, "77_unit_5_61_meter_121")
    label = "Meter number: Ap. 12, Apa rece"
    for typed, serial in ((" 4455 ", "4455"), (None, None)):
        r = await hass.config_entries.options.async_init(entry.entry_id)
        assert label in r["data_schema"].schema
        data = {"units": ["5_61"], "language": "en", "interval_hours": 12} | ({label: typed} if typed else {})
        r = await hass.config_entries.options.async_configure(r["flow_id"], data)
        assert r["type"] == "create_entry"
        await hass.async_block_till_done()
        s = state(hass, "77_unit_5_61_meter_121")
        assert s.entity_id == before and s.attributes["serie"] == serial
        assert ("(4455)" in s.name) is bool(serial)


async def test_persons_is_integer(hass, server):
    await setup(hass)
    assert state(hass, "77_unit_5_61_persons").state == "3"
    assert state(hass, "77_unit_5_62_persons").state == "0"


async def test_meter_label_is_used_until_overridden(hass, server):
    server.apply(AppContoareGetIndex=with_meter({"seria": "", "eticheta": "142"}))
    entry = await setup(hass, language="en")
    assert state(hass, "77_unit_5_61_meter_121").name.endswith("Apa rece (142)")
    r = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(r["flow_id"], {
        "units": ["5_61"], "language": "en", "interval_hours": 12, "Meter number: Ap. 12, Apa rece": "999"})
    await hass.async_block_till_done()
    assert state(hass, "77_unit_5_61_meter_121").name.endswith("Apa rece (999)")
