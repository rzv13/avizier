"""Datele e-bloc.ro, traduse din șirurile API-ului în tipuri Python."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
import logging
from typing import Any

from .client import EblocClient, EblocError

_LOGGER = logging.getLogger(__name__)

NO_INDEX = -999_999_999
type Json = dict[str, Any]


def scaled(raw: Any, places: int) -> Decimal | None:
    """„13011” cu 2 zecimale implicite → 130.11. Ce nu e număr devine None, nu 0."""
    try:
        return Decimal(int(raw)).scaleb(-places)
    except (TypeError, ValueError):
        return None


def money(raw: Any) -> Decimal | None:
    """Sumă în lei."""
    return scaled(raw, 2)


def reading(raw: Any) -> Decimal | None:
    """Index de contor."""
    return None if str(raw) == str(NO_INDEX) else scaled(raw, 3)


def day(raw: Any) -> date | None:
    """Dată YYYY-MM-DD."""
    try:
        return date.fromisoformat(str(raw)[:10])
    except ValueError:
        return None


def flag(raw: Any) -> bool:
    """„1” = da."""
    return str(raw) == "1"


@dataclass(slots=True)
class Association:
    """O asociație de proprietari."""

    id: str
    name: str
    info: Json
    month: str | None = None
    due: date | None = None
    readings_from: date | None = None
    readings_to: date | None = None
    open_tickets: list[Json] | None = None

    def readings_open(self, today: date) -> bool | None:
        """Suntem în perioada de citire a contoarelor?"""
        if self.readings_from is None or self.readings_to is None:
            return None
        return self.readings_from <= today <= self.readings_to


@dataclass(slots=True)
class Meter:
    """Un contor al unei unități."""

    id: str
    title: str
    kind: str
    serial: str
    tag: str
    previous: Decimal | None
    current: Decimal | None
    estimated: bool
    allowed: bool
    open_now: bool
    photo_required: bool

    @property
    def value(self) -> Decimal | None:
        """Ultimul index cunoscut."""
        return self.previous if self.current is None else self.current


@dataclass(slots=True)
class Unit:
    """Apartament, parcare sau boxă."""

    id: str
    id_asoc: str
    label: str
    amount_due: Decimal | None
    persons: Decimal | None
    can_set_persons: bool
    overdue_months: int | None = None
    debts: list[Json] | None = None
    monthly: dict[str, Decimal] | None = None
    payments: list[Json] | None = None
    meters: dict[str, Meter] | None = None

    @property
    def key(self) -> str:
        """Cheie unică în cont."""
        return f"{self.id_asoc}_{self.id}"


@dataclass(slots=True)
class Account:
    """Tot ce s-a citit într-o actualizare."""

    user_id: str
    associations: dict[str, Association] = field(default_factory=dict)
    units: dict[str, Unit] = field(default_factory=dict)

    @property
    def total_due(self) -> Decimal | None:
        """Totalul; necunoscut dacă lipsește suma oricărei unități."""
        amounts = [unit.amount_due for unit in self.units.values()]
        if not amounts or None in amounts:
            return None
        return sum((a for a in amounts if a is not None), Decimal(0))


def _pages(info: Json, page: str) -> set[str]:
    return {str(row["id_asoc"]) for row in info.get(f"aAccesPage{page}") or []}


def _unit(id_asoc: str, row: Json) -> Unit:
    parts = (str(row.get(k) or "").strip() for k in ("prefix", "eticheta", "ap"))
    return Unit(
        id=str(row["id_ap"]),
        id_asoc=id_asoc,
        label=" ".join(p for p in parts if p) or f"Unitatea {row['id_ap']}",
        amount_due=money(row.get("total_plata")),
        persons=scaled(row.get("nr_pers"), 3),
        can_set_persons=flag(row.get("right_edit_nr_pers")),
    )


async def read_overview(client: EblocClient) -> tuple[Account, Json]:
    """Contul, asociațiile și unitățile cu suma de plată.

    Orice eroare iese de aici: fără aceste date nu avem ce afișa.
    """
    info = await client.fetch("AppGetInfo")
    account = Account(user_id=str(info.get("id_user") or ""))
    allowed = _pages(info, "Home")
    for row in info.get("aInfoAsoc") or []:
        id_asoc = str(row["id"])
        if id_asoc not in allowed:
            continue
        home = await client.fetch("AppHomeGetAp", id_asoc=id_asoc)
        account.associations[id_asoc] = Association(
            id=id_asoc,
            name=row.get("nume_alias") or row.get("titlu") or row.get("nume") or id_asoc,
            info=row,
            month=home.get("luna") or None,
            due=day(home.get("data_scadenta")),
            readings_from=day(home.get("indecsi_start")),
            readings_to=day(home.get("indecsi_end")),
        )
        for ap in home.get("aInfoAp") or []:
            unit = _unit(id_asoc, ap)
            account.units[unit.key] = unit
    return account, info


async def read_account(client: EblocClient, wanted: Iterable[str]) -> Account:
    """Citire completă pentru unitățile alese."""
    account, info = await read_overview(client)
    chosen = set(wanted)
    account.units = {k: u for k, u in account.units.items() if k in chosen}
    used = {u.id_asoc for u in account.units.values()}
    account.associations = {k: a for k, a in account.associations.items() if k in used}

    for id_asoc, assoc in account.associations.items():
        units = {u.id: u for u in account.units.values() if u.id_asoc == id_asoc}
        if id_asoc in _pages(info, "Plateste"):
            await _add_debts(client, id_asoc, units)
        if id_asoc in _pages(info, "Index"):
            await _add_meters(client, id_asoc, units)
        if id_asoc in _pages(info, "Contact"):
            await _add_tickets(client, assoc)
        for unit in units.values():
            await _add_history(client, unit)
    return account


async def _optional(client: EblocClient, script: str, **params: str) -> Json | None:
    """Date secundare: dacă lipsesc, suma de plată rămâne totuși disponibilă."""
    try:
        return await client.fetch(script, **params)
    except EblocError as err:
        _LOGGER.debug("Date secundare indisponibile (%s): %s", script, err)
        return None


async def _add_debts(client: EblocClient, id_asoc: str, units: dict[str, Unit]) -> None:
    reply = await _optional(client, "AppPlatesteGetAp", id_asoc=id_asoc)
    for row in (reply or {}).get("aInfoAp") or []:
        if unit := units.get(str(row.get("id_ap"))):
            months = scaled(row.get("luni_restante"), 0)
            # e-bloc raportează 1 și când totul e plătit; fără sumă de plată nu există restanță.
            if unit.amount_due == 0:
                months = 0
            unit.overdue_months = None if months is None else int(months)
            unit.debts = [
                {"luna": d.get("luna"), "titlu": d.get("titlu"), "suma": _num(money(d.get("suma")))}
                for d in row.get("aDatAp") or []
            ]


async def _add_history(client: EblocClient, unit: Unit) -> None:
    ids = {"id_asoc": unit.id_asoc, "id_ap": unit.id}
    if reply := await _optional(client, "AppHomeGetStatLuni", **ids):
        months = {str(r.get("luna")): money(r.get("suma")) for r in reply.get("aLuni") or []}
        unit.monthly = {m: v for m, v in sorted(months.items(), reverse=True) if v is not None}
    if reply := await _optional(client, "AppIstoricPlatiGetPlati", **ids):
        rows = sorted(
            reply.get("aChitante") or [], key=lambda r: str(r.get("data")), reverse=True
        )
        unit.payments = [
            {"data": r.get("data"), "suma": _num(money(r.get("suma"))), "numar": r.get("numar")}
            for r in rows[:12]
        ]


async def _add_tickets(client: EblocClient, assoc: Association) -> None:
    if reply := await _optional(client, "AppContactGetTickets", id_asoc=assoc.id, all="0"):
        assoc.open_tickets = [
            {"id": f"X{t.get('id')}", "titlu": t.get("titlu")}
            for t in reply.get("aTickets") or []
            if flag(t.get("open"))
        ]


async def _add_meters(client: EblocClient, id_asoc: str, units: dict[str, Unit]) -> None:
    calendar = await _optional(client, "AppContoareGetIndexLuni", id_asoc=id_asoc)
    months = [str(r["luna"]) for r in (calendar or {}).get("aLuni") or [] if r.get("luna")]
    if not months:
        return
    reply = await _optional(client, "AppContoareGetIndex", id_asoc=id_asoc, luna=max(months))
    if reply is None:
        return
    catalog = {str(c.get("id_contor")): c for c in reply.get("aInfoContoare") or []}
    for unit in units.values():
        unit.meters = {}
    for row in reply.get("aInfoIndex") or []:
        unit = units.get(str(row.get("id_ap")))
        if unit is None or unit.meters is None:
            continue
        ident = str(row.get("id_contor"))
        about = catalog.get(ident, {})
        unit.meters[ident] = Meter(
            id=ident,
            title=_readable(about.get("titlu")) or ident,
            kind=str(about.get("tip") or ""),
            serial=str(row.get("seria") or "").strip(),
            tag=str(row.get("eticheta") or "").strip(),
            previous=reading(row.get("index_vechi")),
            current=reading(row.get("index_nou")),
            estimated=flag(row.get("estimat")),
            allowed=flag(row.get("right_edit_index")),
            open_now=flag(row.get("can_edit_index")),
            photo_required=flag(row.get("img_mandatory")),
        )


def _readable(title: Any) -> str:
    """„APA RECE” → „Apa rece”; titlurile scrise normal rămân neschimbate."""
    text = str(title or "").strip()
    return text.capitalize() if len(text) > 3 and text.isupper() else text


def _num(value: Decimal | None) -> float | None:
    return None if value is None else float(value)
