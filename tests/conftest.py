import re

import pytest


@pytest.fixture(autouse=True)
def _custom(enable_custom_integrations):
    yield


INFO = {
    "result": "ok", "id_user": "77",
    "aInfoAsoc": [{"id": "5", "nume": "Asociatia Test", "nume_alias": "Test"}, {"id": "6", "nume": "Fara acces"}],
    **{f"aAccesPage{p}": [{"id_asoc": "5"}] for p in ("Home", "Plateste", "Index", "Contact")},
}
HOME = {
    "result": "ok", "luna": "2026-11", "data_scadenta": "2027-01-10",
    "indecsi_start": "2026-12-20", "indecsi_end": "2026-12-30",
    "aInfoAp": [
        {"id_ap": "61", "prefix": "", "eticheta": "Ap.", "ap": "12", "nr_pers": "3000", "total_plata": "13011", "right_edit_nr_pers": "1"},
        {"id_ap": "62", "prefix": "", "eticheta": "Ap.", "ap": "P7", "nr_pers": "0", "total_plata": "0", "right_edit_nr_pers": "0"},
    ],
}
INDEX = {
    "result": "ok",
    "aInfoContoare": [{"id_contor": "121", "titlu": "AR Baie", "tip": "1"}],
    "aInfoIndex": [{"id_ap": "61", "id_contor": "121", "index_vechi": "123456", "index_nou": "-999999999", "estimat": "0", "right_edit_index": "1", "can_edit_index": "1", "img_mandatory": "0"}],
}


class Server:
    """e-bloc.ro simulat, după formatul din documentație."""

    def __init__(self, mock):
        self.mock = mock
        self.replies = {
            "AppLogin": {"result": "ok", "session_id": "S", "2fa_key": ""},
            "AppLogin2FA": {"result": "ok", "2fa_key": "K"},
            "AppLogout": {"result": "ok"},
            "AppGetInfo": INFO, "AppHomeGetAp": HOME,
            "AppPlatesteGetAp": {"result": "ok", "aInfoAp": [{"id_ap": "61", "luni_restante": "1", "aDatAp": [{"luna": "2026-11", "titlu": "Apa", "suma": "13011"}]}]},
            "AppContoareGetIndexLuni": {"result": "ok", "aLuni": [{"luna": "2026-11"}, {"luna": "2026-12"}]},
            "AppContoareGetIndex": INDEX,
            "AppContoareSetIndexes": {"result": "ok"},
            "AppContactGetTickets": {"result": "ok", "aTickets": [{"id": "9", "titlu": "Lift", "open": "1"}, {"id": "8", "titlu": "x", "open": "0"}]},
            "AppHomeGetStatLuni": {"result": "ok", "aLuni": [{"luna": "2026-10", "suma": "50000"}, {"luna": "2026-11", "suma": "61234"}]},
            "AppIstoricPlatiGetPlati": {"result": "ok", "aChitante": [{"data": "2026-10-02", "suma": "100", "numar": "1"}, {"data": "2026-12-02", "suma": "50000", "numar": "2"}]},
            "AppHomeGetNrPers": {"result": "ok", "aLuna": [{"luna": "2027-02"}, {"luna": "2027-01"}]},
            "AppHomeSetNrPers": {"result": "ok"},
        }
        self.apply()

    def apply(self, **changes):
        self.replies.update(changes)
        self.mock.clear_requests()
        for name, reply in self.replies.items():
            url = re.compile(rf"https://www\.e-bloc\.ro/ajax/{name}\.php")
            kw = {"exc": reply} if isinstance(reply, Exception) else {"text": reply} if isinstance(reply, str) else {"json": reply}
            for verb in ("get", "post"):
                getattr(self.mock, verb)(url, **kw)

    def calls(self, name):
        return [c for c in self.mock.mock_calls if c[1].path.endswith(f"/{name}.php")]


@pytest.fixture
def server(aioclient_mock):
    return Server(aioclient_mock)


@pytest.fixture(scope="session")
def mock_bluetooth_adapters():
    """Integrarea nu folosește Bluetooth."""
    yield
