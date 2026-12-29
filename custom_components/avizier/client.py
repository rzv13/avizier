"""Client pentru API-ul public e-bloc.ro.

Scris după documentația Xisoft: https://www.xisoft.net/articol_api_ebloc.php
Nu depinde de Home Assistant.

Hash-ul parolei și sesiunea circulă în query string, așa că URL-urile nu ajung
niciodată în loguri sau în mesajele excepțiilor.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from typing import Any

import aiohttp

API_ROOT = "https://www.e-bloc.ro/ajax/"
TIMEOUT = aiohttp.ClientTimeout(total=30)
# Ne prezentăm onest; numele apare în lista de sesiuni din contul e-bloc.
CLIENT_INFO = {
    "device_brand": "Home Assistant",
    "device_model": "Avizier",
    "device_type": "0",
}


class EblocError(Exception):
    """Serverul nu a dat un răspuns utilizabil."""


class SessionExpired(EblocError):
    """Sesiunea nu (mai) e validă pentru cererea făcută."""


class LoginRejected(EblocError):
    """Autentificare refuzată; `reason` e valoarea `result` din răspuns."""

    def __init__(self, reason: str, message: str = "") -> None:
        super().__init__(message or reason)
        self.reason = reason
        self.message = message


class CodeRejected(EblocError):
    """Cod de verificare greșit sau expirat."""


class RequestRefused(EblocError):
    """Serverul a înțeles cererea, dar a refuzat-o; `reason` = `result`."""

    def __init__(self, reason: str) -> None:
        super().__init__(f"răspuns „{reason}”")
        self.reason = reason


@dataclass(slots=True)
class Session:
    """Ce trebuie păstrat între reporniri. Parola nu e aici."""

    session_id: str
    two_factor_key: str = ""


class EblocClient:
    """Apeluri către e-bloc.ro, câte unul pe rând."""

    def __init__(self, http: aiohttp.ClientSession, session: Session | None = None) -> None:
        self._http = http
        self.session = session

    async def login(self, user: str, password: str) -> bool:
        """Autentifică. True = gata; False = a plecat un cod pe email."""
        reply = await self._send(
            "AppLogin",
            {
                "user": user,
                "pass_sha": hashlib.sha512(password.encode()).hexdigest(),
                **CLIENT_INFO,
            },
        )
        outcome = reply.get("result", "")
        if outcome not in ("ok", "ok_2fa") or not reply.get("session_id"):
            raise LoginRejected(outcome, reply.get("message") or "")
        self.session = Session(reply["session_id"], reply.get("2fa_key") or "")
        return outcome == "ok"

    async def confirm_code(self, code: str) -> None:
        """Încheie autentificarea cu codul primit pe email."""
        if self.session is None:
            raise CodeRejected
        reply = await self._send(
            "AppLogin2FA", {"session_id": self.session.session_id, "2fa_cod": code}
        )
        if reply.get("result") != "ok" or not reply.get("2fa_key"):
            raise CodeRejected
        self.session.two_factor_key = reply["2fa_key"]

    async def logout(self) -> None:
        """Închide sesiunea pe server."""
        if self.session is not None:
            await self._send("AppLogout", {"session_id": self.session.session_id})
            self.session = None

    async def fetch(self, script: str, **params: str) -> dict[str, Any]:
        """Cerere GET autentificată."""
        return self._accept(await self._send(script, {**self._credentials(), **params}))

    async def submit_index(self, id_asoc: str, id_ap: str, id_contor: str, raw: int) -> None:
        """Trimite un index (`raw` are trei zecimale implicite), fără fotografie."""
        entry = {
            "id_asoc": id_asoc,
            "id_ap": id_ap,
            "id_contor": id_contor,
            "index_nou": str(raw),
            "img_guid": "",
            "img_data": "",
        }
        self._accept(
            await self._send(
                "AppContoareSetIndexes", body={**self._credentials(), "aIndex": [entry]}
            )
        )

    def _credentials(self) -> dict[str, str]:
        if self.session is None:
            raise SessionExpired
        return {
            "session_id": self.session.session_id,
            "2fa_key": self.session.two_factor_key,
        }

    @staticmethod
    def _accept(reply: dict[str, Any]) -> dict[str, Any]:
        match reply.get("result"):
            case "ok":
                return reply
            case "nologin":
                raise SessionExpired("sesiune respinsă")
            case other:
                raise RequestRefused(str(other))

    async def _send(
        self,
        script: str,
        params: dict[str, str] | None = None,
        *,
        body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        verb = "GET" if body is None else "POST"
        try:
            async with self._http.request(
                verb, f"{API_ROOT}{script}.php", params=params, json=body, timeout=TIMEOUT
            ) as response:
                status = response.status
                text = await response.text()
        except (aiohttp.ClientError, TimeoutError, UnicodeDecodeError) as err:
            # `from None`: excepțiile aiohttp pot conține URL-ul cu tot cu secrete.
            raise EblocError(f"{script}: {type(err).__name__}") from None
        if status != 200:
            raise EblocError(f"{script}: HTTP {status}")
        try:
            reply = json.loads(text)
        except ValueError:
            raise EblocError(f"{script}: răspunsul nu e JSON") from None
        if not isinstance(reply, dict):
            raise EblocError(f"{script}: răspuns neașteptat")
        return reply
