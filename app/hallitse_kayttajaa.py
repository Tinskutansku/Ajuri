"""Komentorivityökalu olemassa olevan tunnuksen hallintaan (ROADMAP L5).

Käyttö:
    python -m app.hallitse_kayttajaa --email koordi@example.com --sulje
    python -m app.hallitse_kayttajaa --email koordi@example.com --avaa
    python -m app.hallitse_kayttajaa --email koordi@example.com --vaihda-salasana

Sulkeminen ja salasanan vaihto katkaisevat käyttäjän istunnot heti.
Sulkeminen on peruttavissa (--avaa), toisin kuin anonymisointi
(app/anonymisoi.py). Salasana kysytään piilotettuna, ei komentorivillä.

Kuskin tunnusta ei tarvitse sulkea täällä, kun kuski poistetaan
rekisteristä: se lakkaa toimimasta itsestään (app/rooli.py).
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import SALASANAN_MIN_PITUUS, hashaa_salasana
from app.luo_kayttaja import LuontiVirhe, kysy_salasana
from app.models import Kayttaja
from app.rooli import tunnus_kaytossa


class HallintaVirhe(Exception):
    """Käyttäjälle näytettävä virhe (ei tracebackia)."""


async def _hae(db: AsyncSession, email: str) -> Kayttaja:
    email = email.strip().lower()
    kayttaja = (
        await db.execute(select(Kayttaja).where(func.lower(Kayttaja.email) == email))
    ).scalar_one_or_none()
    if kayttaja is None:
        raise HallintaVirhe(f"Käyttäjää {email} ei ole.")
    return kayttaja


async def sulje(db: AsyncSession, email: str) -> Kayttaja:
    kayttaja = await _hae(db, email)
    kayttaja.aktiivinen = False
    await db.commit()
    return kayttaja


async def avaa(db: AsyncSession, email: str) -> Kayttaja:
    kayttaja = await _hae(db, email)
    kayttaja.aktiivinen = True
    if not await tunnus_kaytossa(db, kayttaja):
        await db.rollback()
        raise HallintaVirhe("Tunnuksen kuski on poistettu rekisteristä, joten tunnusta ei voi avata.")
    await db.commit()
    return kayttaja


async def vaihda_salasana(db: AsyncSession, email: str, salasana: str) -> Kayttaja:
    kayttaja = await _hae(db, email)
    if len(salasana) < SALASANAN_MIN_PITUUS:
        raise HallintaVirhe(f"Salasanan pitää olla vähintään {SALASANAN_MIN_PITUUS} merkkiä.")
    kayttaja.salasana_hash = hashaa_salasana(salasana)
    await db.commit()
    return kayttaja


async def _main(args: argparse.Namespace) -> None:
    from app.database import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        if args.sulje:
            await sulje(db, args.email)
            print("Tunnus suljettu.")
        elif args.avaa:
            await avaa(db, args.email)
            print("Tunnus avattu.")
        else:
            await _hae(db, args.email)  # virhe ennen salasanan kysymistä
            await vaihda_salasana(db, args.email, kysy_salasana())
            print("Salasana vaihdettu.")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Sulje tai avaa AJURI-tunnus tai vaihda sen salasana.")
    parser.add_argument("--email", required=True)
    toiminto = parser.add_mutually_exclusive_group(required=True)
    toiminto.add_argument("--sulje", action="store_true", help="tunnus lakkaa toimimasta heti")
    toiminto.add_argument("--avaa", action="store_true", help="suljettu tunnus takaisin käyttöön")
    toiminto.add_argument("--vaihda-salasana", action="store_true", help="kysyy uuden salasanan")
    args = parser.parse_args(argv)
    try:
        asyncio.run(_main(args))
    except (HallintaVirhe, LuontiVirhe) as e:
        print(f"Virhe: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
