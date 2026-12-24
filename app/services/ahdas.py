"""Ahdas-merkintä keikoille (ROADMAP V2c, Tanjan päätös #72 kohta 3A).

Keikka on ahdas, jos auton kyydissä on keikan aikana enemmän henkilöitä
kuin auton mukavuuspaikkoja. Merkintä ("AHDAS 4/3") kertoo suurimman
henkilömäärän keikan aikana ja auton mukavuuspaikat.

Merkintää ei tallenneta kantaan, vaan se lasketaan vastaushetkellä
version keikoista: saman päivän kuskin (= saman auton) keikat ovat
kyydissä aikavälillä [nouto, jättö), ja henkilömäärä on tehtävän
`henkiloita` (tavarakeikka 0). Auton mukavuuspaikat luetaan päivän kuskin
nykyisestä autosta. Auton vaihto vanhentaa julkaistun ajolistan (S2),
joten koordinaattori näkee silloin muutenkin, että ajolista on
laskettava uudelleen.

Merkintä tulee myös hyväksymättömästä ahtaasta kyydistä (esim. käsin
siirretty keikka), koska kuski tarvitsee tiedon joka tapauksessa.
Optimoija itse ei ahda autoa ilman lupaa (V2a).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Hashable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import AjolistaVersio, Keikka, PaivaKuski, Tehtava
from app.schemas import AhdasMerkinta
from app.services.vuorokausi import VUOROKAUSI_MIN, paivan_minuutit


@dataclass
class KeikanKuorma:
    """Yksi keikka laskentaa varten. `auto` ryhmittelee saman auton keikat
    (esim. (versio_id, paiva_kuski_id))."""

    avain: Hashable
    auto: Hashable
    nouto_min: int
    jatto_min: int
    henkiloita: int


def _valin_loppu(k: KeikanKuorma) -> int:
    """Kyydin loppu. Nollan mittainen keikka on kyydissä noutohetkellä,
    ja vanha yön yli menevä keikka ilman vuorokauden vaihtoa käännetään."""
    loppu = k.jatto_min
    if loppu < k.nouto_min:
        loppu += VUOROKAUSI_MIN
    return max(loppu, k.nouto_min + 1)


def laske_ahtaat(
    keikat: list[KeikanKuorma], mukavuuspaikat: dict[Hashable, int | None]
) -> dict[Hashable, AhdasMerkinta]:
    """avain -> merkintä niille keikoille, joiden aikana autossa on
    enemmän henkilöitä kuin mukavuuspaikkoja. Auto, jonka paikkamäärää ei
    tiedetä (None tai puuttuu), ei saa merkintöjä."""
    autoittain: dict[Hashable, list[KeikanKuorma]] = defaultdict(list)
    for k in keikat:
        autoittain[k.auto].append(k)

    tulos: dict[Hashable, AhdasMerkinta] = {}
    for auto, auton_keikat in autoittain.items():
        paikat = mukavuuspaikat.get(auto)
        if paikat is None:
            continue
        valit = [(k.nouto_min, _valin_loppu(k), k.henkiloita) for k in auton_keikat]

        def kuorma(hetki: int) -> int:
            return sum(h for alku, loppu, h in valit if alku <= hetki < loppu)

        for k, (alku, loppu, _) in zip(auton_keikat, valit):
            # Kuorma muuttuu vain noutohetkinä, joten suurin kuorma keikan
            # aikana löytyy sen omasta noudosta tai välin muista noudoista.
            hetket = {alku} | {a for a, _, _ in valit if alku <= a < loppu}
            suurin = max(kuorma(h) for h in hetket)
            if suurin > paikat:
                tulos[k.avain] = AhdasMerkinta(henkiloita=suurin, mukavuuspaikat=paikat)
    return tulos


async def keikkojen_ahdas_merkinnat(
    db: AsyncSession, keikat: list[Keikka]
) -> dict[int, AhdasMerkinta]:
    """keikka_id -> merkintä annetuille keikoille. Kuorma lasketaan
    kaikista saman version saman päivän kuskin keikoista, myös niistä,
    joita ei pyydetty (esim. yksittäisen keikan kuittaus)."""
    ryhmat = {(k.versio_id, k.paiva_kuski_id) for k in keikat}
    if not ryhmat:
        return {}
    versio_idt = {v for v, _ in ryhmat}
    pk_idt = {pk for _, pk in ryhmat}

    rivit = (
        await db.execute(
            select(Keikka, Tehtava.henkiloita)
            .join(Tehtava, Tehtava.id == Keikka.tehtava_id)
            .where(Keikka.versio_id.in_(versio_idt), Keikka.paiva_kuski_id.in_(pk_idt))
        )
    ).all()
    versiot = (
        await db.execute(
            select(AjolistaVersio)
            .where(AjolistaVersio.id.in_(versio_idt))
            .options(selectinload(AjolistaVersio.paiva))
        )
    ).scalars().all()
    vaihto_by_versio = {v.id: v.paiva.vuorokausi_vaihtuu for v in versiot}
    paiva_kuskit = (
        await db.execute(
            select(PaivaKuski)
            .where(PaivaKuski.id.in_(pk_idt))
            .options(selectinload(PaivaKuski.ajoneuvo))
        )
    ).scalars().all()
    paikat_by_pk = {
        pk.id: pk.ajoneuvo.mukavuuspaikat if pk.ajoneuvo is not None else None
        for pk in paiva_kuskit
    }

    kuormat: list[KeikanKuorma] = []
    for keikka, henkiloita in rivit:
        ryhma = (keikka.versio_id, keikka.paiva_kuski_id)
        if ryhma not in ryhmat:
            continue
        vaihto = vaihto_by_versio.get(keikka.versio_id)
        kuormat.append(
            KeikanKuorma(
                avain=keikka.id,
                auto=ryhma,
                nouto_min=paivan_minuutit(keikka.nouto_klo, vaihto),
                jatto_min=paivan_minuutit(keikka.jatto_klo, vaihto),
                henkiloita=henkiloita,
            )
        )
    mukavuus = {(v, pk): paikat_by_pk.get(pk) for v, pk in ryhmat}
    return laske_ahtaat(kuormat, mukavuus)
