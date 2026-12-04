"""Henkilötietojen anonymisointi komentoriviltä (ROADMAP P2a).

Oletuksena kuiva-ajo: näyttää, mitä tehtäisiin, eikä muuta mitään.
Varsinainen ajo vaatii --vahvista.

    python -m app.anonymisoi --henkilo-id 12            # pyynnöstä, kuiva-ajo
    python -m app.anonymisoi --henkilo-id 12 --vahvista
    python -m app.anonymisoi --kuski-id 5 --vahvista    # osoite ja puhelin; nimi ja tunnit jäävät
    python -m app.anonymisoi --kayttaja-id 3 --vahvista # käyttäjätunnus
    python -m app.anonymisoi --erääntyneet              # 90 pv ja kanneaika täynnä

Mitä mihinkin kirjoitetaan: docs/tietosuoja.md kohta 4. Anonymisointi on
peruuttamaton, eikä se ulotu jo otettuihin varmuuskopioihin.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.anonymisointi import (
    AnonymisointiVirhe,
    Yhteenveto,
    anonymisoi_eraantyneet,
    anonymisoi_henkilo_pyynnosta,
    anonymisoi_kayttaja_pyynnosta,
    anonymisoi_kuski_pyynnosta,
)

logger = logging.getLogger("app.anonymisoi")


async def aja(
    db: AsyncSession,
    *,
    henkilo_id: int | None = None,
    kuski_id: int | None = None,
    kayttaja_id: int | None = None,
    eraantyneet: bool = False,
    vahvista: bool = False,
    tanaan: date | None = None,
) -> Yhteenveto:
    """Ajaa yhden tilan. Kuiva-ajo tekee samat muutokset istunnossa ja
    perii ne lopuksi, joten se näyttää täsmälleen saman tuloksen kuin
    oikea ajo."""
    valitut = [henkilo_id is not None, kuski_id is not None, kayttaja_id is not None, eraantyneet]
    if sum(valitut) != 1:
        raise AnonymisointiVirhe(
            "Anna täsmälleen yksi: --henkilo-id, --kuski-id, --kayttaja-id tai --erääntyneet."
        )
    tanaan = tanaan or date.today()

    try:
        if henkilo_id is not None:
            yv = await anonymisoi_henkilo_pyynnosta(db, henkilo_id)
        elif kuski_id is not None:
            yv = await anonymisoi_kuski_pyynnosta(db, kuski_id, tanaan)
        elif kayttaja_id is not None:
            yv = await anonymisoi_kayttaja_pyynnosta(db, kayttaja_id)
        else:
            yv = await anonymisoi_eraantyneet(db, tanaan)
    except BaseException:
        await db.rollback()
        raise

    if vahvista:
        await db.commit()
        # Kirjanpito siitä, milloin anonymisointi tehtiin (osoitusvelvollisuus,
        # docs/tietosuoja.md kohta 5). Vain id:t, ei nimiä eikä osoitteita.
        logger.warning("Anonymisointi ajettu: %s", "; ".join(yv.rivit()))
    else:
        await db.rollback()
    return yv


async def _main(args: argparse.Namespace) -> None:
    from app.database import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        yv = await aja(
            db,
            henkilo_id=args.henkilo_id,
            kuski_id=args.kuski_id,
            kayttaja_id=args.kayttaja_id,
            eraantyneet=args.eraantyneet,
            vahvista=args.vahvista,
        )

    otsikko = "ANONYMISOITU" if args.vahvista else "KUIVA-AJO (mitään ei muutettu)"
    print(otsikko)
    for rivi in yv.rivit():
        print(f"  {rivi}")
    if yv.on_tyhja():
        print("  Ei anonymisoitavaa.")
    elif not args.vahvista:
        print("Aja sama komento lisäämällä --vahvista, niin muutokset tallennetaan.")


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(
        description="Anonymisoi henkilötiedot (docs/tietosuoja.md). Oletuksena kuiva-ajo."
    )
    tila = parser.add_mutually_exclusive_group(required=True)
    tila.add_argument("--henkilo-id", type=int, metavar="N", help="henkilö pyynnöstä: kaikki tiedot")
    tila.add_argument("--kuski-id", type=int, metavar="N",
                      help="kuski pyynnöstä: osoite, koordinaatit ja puhelin (nimi ja tunnit jäävät)")
    tila.add_argument("--kayttaja-id", type=int, metavar="N", help="käyttäjätunnus pyynnöstä")
    tila.add_argument("--erääntyneet", "--eraantyneet", dest="eraantyneet", action="store_true",
                      help="kaikki, joiden 90 päivää tai kanneaika on täynnä")
    parser.add_argument("--vahvista", action="store_true",
                        help="tallenna muutokset (ilman tätä kuiva-ajo)")
    parser.add_argument("--kuiva-ajo", action="store_true",
                        help="oletus; näytä vain mitä tehtäisiin")
    args = parser.parse_args(argv)
    if args.vahvista and args.kuiva_ajo:
        parser.error("--vahvista ja --kuiva-ajo eivät käy yhdessä.")
    try:
        asyncio.run(_main(args))
    except AnonymisointiVirhe as e:
        print(f"Virhe: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
