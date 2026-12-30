"""Limba aleasă, limba din Home Assistant și acoperirea traducerilor."""

import json
from pathlib import Path
from string import Formatter

import pytest
from homeassistant.exceptions import HomeAssistantError
from test_avizier import eid, press, setup, state

FOLDER = Path(__file__).parents[1] / "custom_components/avizier/translations"
RO = {"Ap. 12 De plată acum", "Ap. 12 Trimite indexul la e-bloc AR Baie", "Asociația Test Termen de plată", "Cont e-bloc Total de plată, toate proprietățile"}
EN = {"Ap. 12 To pay now", "Ap. 12 Send reading to e-bloc AR Baie", "Association Test Payment deadline", "e-bloc account Total to pay, all properties"}


def shown(hass):
    return {s.name for s in hass.states.async_all()}


@pytest.mark.parametrize(("system", "chosen", "expected", "error"), [
    ("en", "ro", RO, "Completează întâi"),
    ("ro", "en", EN, "Fill in the new reading"),
    ("ro", "auto", RO, "Completează întâi"),
    ("en", "auto", EN, "Fill in the new reading"),
    ("de", "auto", EN, "Fill in the new reading"),
    ("ro", None, RO, "Completează întâi"),  # instalare mai veche, fără opțiune
])
async def test_language(hass, server, system, chosen, expected, error):
    hass.config.language = system
    await setup(hass, language=chosen)
    assert expected <= shown(hass)
    with pytest.raises(HomeAssistantError, match=error):
        await press(hass, "77_unit_5_61_send_index_121")


async def test_switch_keeps_entity_ids(hass, server):
    entry = await setup(hass, language="ro")
    uid = "77_unit_5_61_amount_due"
    before = eid(hass, uid)
    r = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(
        r["flow_id"], {"units": ["5_61", "5_62"], "language": "en", "interval_hours": 12})
    await hass.async_block_till_done()
    assert eid(hass, uid) == before
    assert state(hass, uid).name == "Ap. 12 To pay now"
    assert not RO & shown(hass)


def flat(node, path=""):
    if isinstance(node, str):
        return {path: {f for _, f, _, _ in Formatter().parse(node) if f}}
    return {k: v for key, sub in node.items() for k, v in flat(sub, f"{path}.{key}").items()}


def test_same_keys_and_placeholders():
    ro, en = (json.loads((FOLDER / f"{lang}.json").read_text()) for lang in ("ro", "en"))
    assert flat(ro) == flat(en)
