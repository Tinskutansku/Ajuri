"""Onko julkaistu ajolista vanhentunut? (ROADMAP S2, Tanjan päätös
issuessa #58, vaihtoehto C)

Optimointi tallentaa versioon (`ajolista_versio.syote_tiivisteet`)
jokaisesta optimoijalle annetusta tehtävästä ja kuskista lyhyen
tiivisteen niistä kentistä, joita optimoija käyttää. Lukuhetkellä samat
tiivisteet lasketaan nykyisestä datasta samalla funktiolla ja verrataan.
Ero = päivän dataa on muutettu tavalla, joka voisi muuttaa ajolistaa.

Mukana vain optimointiin vaikuttavat kentät (issue #58 kohta 1). Nimet,
huomiot, puhelinnumerot, toteutuneet ajat ja kuittaukset eivät vanhenna
versiota: ne näkyvät ajolistassa suoraan nykyisestä datasta.

Tiivisteissä ei ole osoitteita selväkielisenä, mutta koordinaateista
laskettu tiiviste on arvattavissa, joten anonymisointi tyhjentää ne
90 päivän kohdalla (app/services/anonymisointi.py).
"""

import hashlib
import json
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import (
    AjolistaVersio,
    Henkilo,
    Kuski,
    Kuvauspaiva,
    PaivaKuski,
    Tehtava,
    Tuotanto,
)
from app.services.vuorokausi import ikkuna_min, paivan_minuutit

Tiivisteet = dict[str, dict[str, str]]


def _tiiviste(arvot: list) -> str:
    data = json.dumps(arvot, separators=(",", ":"), sort_keys=True, default=str)
    return hashlib.sha256(data.encode()).hexdigest()[:16]


def _piste(lat: float | None, lon: float | None) -> list[float | None]:
    # Sama pyöristys kuin optimoinnissa (matka_cache.pyorista_piste):
    # alle 10 metrin siirto ei vanhenna ajolistaa.
    return [None if lat is None else round(lat, 4), None if lon is None else round(lon, 4)]


def tehtavan_tiiviste(teht: Tehtava, vaihto, henkilo_bufferi_min: int) -> str:
    nouto = ikkuna_min(teht.nouto_aikaisintaan, teht.nouto_viimeistaan, vaihto, ankkuri="aikaisintaan")
    perilla = ikkuna_min(
        teht.perilla_aikaisintaan, teht.perilla_viimeistaan, vaihto, ankkuri="viimeistaan"
    )
    arvot = [
        _piste(teht.mista_lat, teht.mista_lon),
        _piste(teht.mihin_lat, teht.mihin_lon),
        teht.henkiloita,
        list(nouto),
        list(perilla),
        teht.lukittu_kuski_id,
        teht.yksin,
        henkilo_bufferi_min,
    ]
    # T2: taksimerkintä vanhentaa julkaistun ajolistan (Tanjan päätös #59
    # kohta 4). Lisätään vain merkityille, jotta ennen T2:ta tallennettujen
    # versioiden tiivisteet pysyvät samoina eikä niistä tule turhaa varoitusta.
    if teht.taksilla:
        arvot.append("taksilla")
    return _tiiviste(arvot)


def kuskin_tiiviste(pk: PaivaKuski, tuotanto: Tuotanto, vaihto) -> str:
    kuski = pk.kuski
    tuntihinta = kuski.tuntihinta_eur if kuski.tuntihinta_eur is not None else tuotanto.tuntihinta_eur
    arvot = [
        pk.kuski_id,
        kuski.sopimus.value,
        tuntihinta,
        pk.ajoneuvo_id,
        pk.ajoneuvo.mukavuuspaikat if pk.ajoneuvo is not None else None,
        _piste(kuski.koti_lat, kuski.koti_lon),
        paivan_minuutit(pk.vuoro_aikaisintaan, vaihto),
        paivan_minuutit(pk.vuoro_viimeistaan, vaihto),
        kuski.pickup_bufferi_min,
    ]
    # V2: ahtaan kyydin lupa (tai sen peruminen) vanhentaa julkaistun
    # ajolistan (päätös #72 kohta 2A). Lisätään vain, kun lupa vaikuttaa
    # optimointiin, jotta vanhojen versioiden tiivisteet pysyvät samoina.
    auto = pk.ajoneuvo
    if pk.ahdas_sallittu and auto is not None and auto.max_paikat > auto.mukavuuspaikat:
        arvot.append(["ahdas", auto.max_paikat])
    return _tiiviste(arvot)


async def laske_tiivisteet(db: AsyncSession, paiva: Kuvauspaiva) -> Tiivisteet:
    """Päivän optimointisyötteiden tiivisteet nykyisestä datasta: aktiiviset
    tehtävät ja tarjolla olevat aktiiviset kuskit, kuten optimoinnissa."""
    tuotanto = await db.get(Tuotanto, paiva.tuotanto_id)
    vaihto = paiva.vuorokausi_vaihtuu

    tehtavat = (
        await db.execute(
            select(Tehtava).where(Tehtava.paiva_id == paiva.id, Tehtava.aktiivinen.is_(True))
        )
    ).scalars().all()
    henkilo_ids = {t.henkilo_id for t in tehtavat if t.henkilo_id is not None}
    bufferit: dict[int, int] = {}
    if henkilo_ids:
        bufferit = dict(
            (
                await db.execute(
                    select(Henkilo.id, Henkilo.nouto_bufferi_min).where(Henkilo.id.in_(henkilo_ids))
                )
            ).all()
        )

    kuskit = (
        await db.execute(
            select(PaivaKuski)
            .join(Kuski, PaivaKuski.kuski_id == Kuski.id)
            .where(
                PaivaKuski.paiva_id == paiva.id,
                PaivaKuski.tarjolla.is_(True),
                Kuski.aktiivinen.is_(True),
            )
            .options(selectinload(PaivaKuski.kuski), selectinload(PaivaKuski.ajoneuvo))
        )
    ).scalars().all()

    return {
        "paiva": {"vuorokausi_vaihtuu": _tiiviste([paivan_minuutit(vaihto, None)])},
        "tehtavat": {
            str(t.id): tehtavan_tiiviste(t, vaihto, bufferit.get(t.henkilo_id, 0) if t.henkilo_id else 0)
            for t in tehtavat
        },
        "kuskit": {str(pk.id): kuskin_tiiviste(pk, tuotanto, vaihto) for pk in kuskit},
    }


@dataclass
class Vanhentuneisuus:
    vanhentunut: bool = False
    syyt: list[str] = field(default_factory=list)


def _erot(vanha: dict[str, str], uusi: dict[str, str]) -> tuple[list[int], list[int], list[int]]:
    """(lisätyt, poistetut, muuttuneet) id:t."""
    lisatyt = sorted(int(k) for k in uusi.keys() - vanha.keys())
    poistetut = sorted(int(k) for k in vanha.keys() - uusi.keys())
    muuttuneet = sorted(int(k) for k in vanha.keys() & uusi.keys() if vanha[k] != uusi[k])
    return lisatyt, poistetut, muuttuneet


async def vertaa(db: AsyncSession, vanha: Tiivisteet | None, nyt: Tiivisteet) -> Vanhentuneisuus:
    """Versioon tallennettujen tiivisteiden vertailu nykyisiin. Versio, jolla
    tiivisteitä ei ole (luotu ennen S2:ta), ei ole vanhentunut."""
    if not vanha:
        return Vanhentuneisuus()

    syyt: list[str] = []
    if vanha.get("paiva") != nyt.get("paiva"):
        syyt.append("kuvauspäivän vuorokauden vaihto muuttunut")

    t_lis, t_poi, t_muu = _erot(vanha.get("tehtavat", {}), nyt.get("tehtavat", {}))
    t_idt = set(t_lis) | set(t_poi) | set(t_muu)
    tehtava_nimi: dict[int, str] = {}
    if t_idt:
        tehtava_nimi = dict(
            (await db.execute(select(Tehtava.id, Tehtava.nimi).where(Tehtava.id.in_(t_idt)))).all()
        )

    def _t(i: int) -> str:
        return tehtava_nimi.get(i, f"#{i}")

    syyt += [f"uusi tehtävä {_t(i)}" for i in t_lis]
    syyt += [f"tehtävä {_t(i)} poistettu" for i in t_poi]
    syyt += [f"tehtävää {_t(i)} muutettu" for i in t_muu]

    k_lis, k_poi, k_muu = _erot(vanha.get("kuskit", {}), nyt.get("kuskit", {}))
    k_idt = set(k_lis) | set(k_poi) | set(k_muu)
    kuski_nimi: dict[int, str] = {}
    if k_idt:
        kuski_nimi = dict(
            (
                await db.execute(
                    select(PaivaKuski.id, Kuski.nimi)
                    .join(Kuski, PaivaKuski.kuski_id == Kuski.id)
                    .where(PaivaKuski.id.in_(k_idt))
                )
            ).all()
        )

    def _k(i: int) -> str:
        # Päivän kuskirivi on voitu poistaa kokonaan (DELETE /paiva-kuskit).
        return kuski_nimi.get(i, "(poistettu päivältä)")

    syyt += [f"kuski {_k(i)} lisätty" for i in k_lis]
    syyt += [f"kuski {_k(i)} pois tarjolta" for i in k_poi]
    syyt += [f"kuskin {_k(i)} vuoro, auto tai tiedot muuttuneet" for i in k_muu]

    return Vanhentuneisuus(vanhentunut=bool(syyt), syyt=syyt)


async def versioiden_vanhentuneisuus(
    db: AsyncSession, versiot: list[AjolistaVersio]
) -> dict[int, Vanhentuneisuus]:
    """versio_id -> vanhentuneisuus. Nykyiset tiivisteet lasketaan kerran
    päivää kohden."""
    nykyiset: dict[int, Tiivisteet] = {}
    tulos: dict[int, Vanhentuneisuus] = {}
    for v in versiot:
        if not v.syote_tiivisteet:
            tulos[v.id] = Vanhentuneisuus()
            continue
        if v.paiva_id not in nykyiset:
            paiva = await db.get(Kuvauspaiva, v.paiva_id)
            nykyiset[v.paiva_id] = await laske_tiivisteet(db, paiva)
        tulos[v.id] = await vertaa(db, v.syote_tiivisteet, nykyiset[v.paiva_id])
    return tulos
