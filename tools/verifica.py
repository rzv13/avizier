"""Test rapid, fără Home Assistant: python3 tools/verifica.py  (cere: pip install aiohttp)

Doar citește. Afișează suma de plată, apoi închide sesiunea. Nu salvează nimic.
"""

import asyncio
from getpass import getpass
import importlib
from pathlib import Path
import sys
import types

import aiohttp

# Încarcă modulele fără __init__.py, care are nevoie de Home Assistant.
package = types.ModuleType("avizier")
package.__path__ = [str(Path(__file__).parents[1] / "custom_components" / "avizier")]
sys.modules["avizier"] = package
client_module = importlib.import_module("avizier.client")
model = importlib.import_module("avizier.model")


async def main() -> None:
    async with aiohttp.ClientSession() as http:
        client = client_module.EblocClient(http)
        if not await client.login(input("Email: ").strip(), getpass("Parola: ")):
            await client.confirm_code(input("Codul primit pe email: "))
        try:
            overview, _ = await model.read_overview(client)
            account = await model.read_account(client, list(overview.units)[:10])
            for unit in account.units.values():
                assoc = account.associations[unit.id_asoc]
                print(f"{unit.label}: {unit.amount_due} lei, scadenta {assoc.due}")
                for month, amount in list((unit.monthly or {}).items())[:3]:
                    print(f"  intretinere {month}: {amount} lei")
                for meter in (unit.meters or {}).values():
                    print(f"  {meter.title} (tip {meter.kind}): {meter.value}")
            print(f"Total: {account.total_due} lei")
        finally:
            await client.logout()


try:
    asyncio.run(main())
except client_module.EblocError as err:
    sys.exit(f"Eroare: {type(err).__name__}: {err}")
