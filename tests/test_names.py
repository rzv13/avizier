from test_avizier import setup


async def test_names_ro(hass, server):
    hass.config.language = "ro"
    await setup(hass)
    names = {s.entity_id: (s.name, s.state) for s in hass.states.async_all()}
    assert names["sensor.ap_12_persoane_declarate"][1] == "3"
    assert "Asociația Test Termen de plată" in {n for n, _ in names.values()}
    shown = {n for n, _ in names.values()}
    assert "Ap. 12 De plată acum" in shown
    assert "Ap. 12 Trimite indexul la e-bloc AR Baie" in shown
