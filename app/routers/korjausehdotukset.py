"""POST /versiot/{versio_id}/korjausehdotukset (ROADMAP R1).

Etsii sijoittamatta jääneille tehtäville korjausehdotuksia: "ota Kalle
käyttöön, sijoittaa 2/2, +88 €". Laskenta on
`app/services/korjausehdotukset.py`:ssä, ja se kutsuu olemassa olevaa
optimoijaa. Reitti ei tallenna mitään.

Ehdokkaat:
- päivän tarjolla olevat kuskit, joiden autossa max_paikat > mukavuuspaikat
  ja ahtaan kyydin lupaa ei vielä ole (V2b, `toimenpide="salli_ahdas"`).
  Kokeilussa kuskin rivi korvataan luvallisella, eikä kuskia lisätä.
- päivän kuskit, joilla `tarjolla=false` (oma ajoneuvo päivältä)
- rekisterin aktiiviset kuskit, jotka eivät ole päivällä. Pariksi vapaa
  kuljetusauto: autolistan jakso kattaa päivän, ei osaston auto, eikä
  kenenkään päivän kuskin auto. Vapaista valitaan se, jossa on eniten
  paikkoja.

Ehdokas, jota ei voi kokeilla (ei autoa, ei koti-koordinaatteja, tai yli
`MAX_KOKEILTAVIA`), kerrotaan vastauksen `hylatyt`-listassa syineen.

Rajaus: ehdotukset lasketaan koko päivälle kuten tavallinen optimointi.
Reoptimoinnin nyt-hetkeä ja lukittuja keikkoja ei huomioida.
"""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.models import (
    Ajoneuvo,
    Kayttaja,
    Keikka,
    Kuski,
    Kuvauspaiva,
    PaivaKuski,
    SopimusTyyppi,
    TehtavaTyyppi,
    Tuotanto,
)
from app.omistus import hae_versio
from app.rajoitukset import kayttajan_avain, limiter, raja_optimointi
from app.rooli import kirjautunut_kayttaja
from app.routers.optimointi import (
    ahdas_max_paikat,
    hae_aktiiviset_tehtavat,
    hae_henkiloiden_bufferit,
    hae_tarjolla_olevat_kuskit,
    kuskin_tuntihinta,
    rakenna_tehtava_rivi,
)
from app.schemas import (
    HylattyEhdokas,
    Korjausehdotus,
    KorjausehdotuksetVastaus,
    SijoitettuTehtava,
)
from app.services.korjausehdotukset import Ehdokas, arvioi_ehdokkaat
from app.services.laskenta import aja_prosessissa, paivan_lukko
from app.services.matka_cache import hae_ajoajat, pyorista_piste
from app.services.optimoija import KuskiRow, OptimointiParametrit
from app.services.router_client import RouterClient, get_router_client
from app.services.taksi import taksien_summa
from app.services.viikkosaldo import viikkoa_jaljella_min, viikon_kaytetyt_minuutit
from app.services.vuorokausi import YOPAIVAN_NOUTO_VIIMEISTAAN_MIN, paivan_minuutit

# Yhden ehdokkaan ratkaisun aikaraja. OR-Tools käyttää aikarajan aina
# loppuun, joten koko haku kestää noin MAX_KOKEILTAVIA x tämä.
KORJAUS_AIKARAJA_S = 2
MAX_KOKEILTAVIA = 10

router = APIRouter(tags=["optimointi"])

_SOPIMUS_JARJESTYS = {SopimusTyyppi.KUUKAUSI: 0, SopimusTyyppi.PAIVA: 1, SopimusTyyppi.TUNTI: 2}


def _kuski_rivi(
    paiva_kuski_id: int, kuski: Kuski, ajoneuvo: Ajoneuvo, tuotanto: Tuotanto, paiva: Kuvauspaiva,
    vuoro_aikaisintaan=None, vuoro_viimeistaan=None, viikolla_kaytetty_min: int = 0,
    max_paikat: int | None = None,
) -> KuskiRow:
    vaihto = paiva.vuorokausi_vaihtuu
    return KuskiRow(
        paiva_kuski_id=paiva_kuski_id,
        kuski_id=kuski.id,
        nimi=kuski.nimi,
        sopimus=kuski.sopimus,
        tuntihinta=kuskin_tuntihinta(kuski, tuotanto),
        paikkoja=ajoneuvo.mukavuuspaikat,
        aloitus=pyorista_piste((kuski.koti_lat, kuski.koti_lon)),
        vuoro_aikaisintaan=paivan_minuutit(vuoro_aikaisintaan, vaihto),
        vuoro_viimeistaan=paivan_minuutit(vuoro_viimeistaan, vaihto),
        pickup_bufferi_min=kuski.pickup_bufferi_min,
        # U2: sama viikkosaldo kuin optimoinnissa, jotta ehdotuksen hinta
        # vastaa optimoinnin hintaa.
        viikkoa_jaljella_min=viikkoa_jaljella_min(kuski.sopimus, viikolla_kaytetty_min),
        # V2: päivälle annettu ahtaan kyydin lupa kuten optimoinnissa.
        max_paikat=max_paikat,
    )


def _ajoneuvo_kaytossa(ajoneuvo: Ajoneuvo, pvm: date) -> bool:
    if ajoneuvo.kaytossa_alkaen is not None and ajoneuvo.kaytossa_alkaen > pvm:
        return False
    if ajoneuvo.kaytossa_asti is not None and ajoneuvo.kaytossa_asti < pvm:
        return False
    return True


async def _kokoa_ehdokkaat(
    db: AsyncSession, paiva: Kuvauspaiva, tuotanto: Tuotanto, viikolla_kaytetty: dict[int, int]
) -> tuple[list[Ehdokas], list[HylattyEhdokas]]:
    paivan_kuskit = (
        (
            await db.execute(
                select(PaivaKuski)
                .where(PaivaKuski.paiva_id == paiva.id)
                .options(selectinload(PaivaKuski.kuski), selectinload(PaivaKuski.ajoneuvo))
                .order_by(PaivaKuski.id)
            )
        )
        .scalars()
        .all()
    )
    paivan_kuski_idt = {pk.kuski_id for pk in paivan_kuskit}
    varatut_autot = {pk.ajoneuvo_id for pk in paivan_kuskit if pk.ajoneuvo_id is not None}

    ehdokkaat: list[Ehdokas] = []
    hylatyt: list[HylattyEhdokas] = []

    def _hylkaa(kuski: Kuski, syy: str) -> None:
        hylatyt.append(HylattyEhdokas(kuski_id=kuski.id, nimi=kuski.nimi, syy=syy))

    # 0) V2b: tarjolla olevat kuskit, joiden autolle voisi sallia ahtaan
    # kyydin. Ensin, koska ne eivät vaadi uutta kuskia (päätös #72 kohta 4A).
    for pk in paivan_kuskit:
        auto = pk.ajoneuvo
        if (
            not pk.tarjolla
            or not pk.kuski.aktiivinen
            or pk.ahdas_sallittu
            or auto is None
            or auto.max_paikat <= auto.mukavuuspaikat
            or pk.kuski.koti_lat is None
            or pk.kuski.koti_lon is None
        ):
            continue
        ehdokkaat.append(
            Ehdokas(
                kuski=_kuski_rivi(
                    pk.id, pk.kuski, auto, tuotanto, paiva,
                    pk.vuoro_aikaisintaan, pk.vuoro_viimeistaan,
                    viikolla_kaytetty.get(pk.kuski_id, 0), auto.max_paikat,
                ),
                ajoneuvo_id=auto.id,
                ajoneuvo_nimi=auto.nimi,
                toimenpide="salli_ahdas",
                paiva_kuski_id=pk.id,
                korvaa=True,
            )
        )

    # 1) Päivän kuskit, jotka eivät ole tarjolla
    for pk in paivan_kuskit:
        if pk.tarjolla or not pk.kuski.aktiivinen:
            continue
        if pk.ajoneuvo is None:
            _hylkaa(pk.kuski, "Kuskille ei ole valittu ajoneuvoa tälle päivälle")
            continue
        if pk.kuski.koti_lat is None or pk.kuski.koti_lon is None:
            _hylkaa(pk.kuski, "Kuskilta puuttuu koti-koordinaatit")
            continue
        ehdokkaat.append(
            Ehdokas(
                kuski=_kuski_rivi(
                    pk.id, pk.kuski, pk.ajoneuvo, tuotanto, paiva,
                    pk.vuoro_aikaisintaan, pk.vuoro_viimeistaan,
                    viikolla_kaytetty.get(pk.kuski_id, 0), ahdas_max_paikat(pk),
                ),
                ajoneuvo_id=pk.ajoneuvo.id,
                ajoneuvo_nimi=pk.ajoneuvo.nimi,
                toimenpide="tarjolle",
                paiva_kuski_id=pk.id,
            )
        )

    # 2) Rekisterin aktiiviset kuskit, jotka eivät ole päivällä
    rekisterin_kuskit = (
        (
            await db.execute(
                select(Kuski).where(
                    Kuski.tuotanto_id == tuotanto.id,
                    Kuski.aktiivinen.is_(True),
                )
            )
        )
        .scalars()
        .all()
    )
    rekisterin_kuskit = sorted(
        (k for k in rekisterin_kuskit if k.id not in paivan_kuski_idt),
        key=lambda k: (_SOPIMUS_JARJESTYS.get(k.sopimus, 9), k.id),
    )
    if rekisterin_kuskit:
        vapaat_autot = [
            a
            for a in (
                await db.execute(
                    select(Ajoneuvo).where(
                        Ajoneuvo.tuotanto_id == tuotanto.id,
                        or_(Ajoneuvo.osasto.is_(None), Ajoneuvo.osasto == ""),
                    )
                )
            )
            .scalars()
            .all()
            if a.id not in varatut_autot and _ajoneuvo_kaytossa(a, paiva.pvm)
        ]
        # Eniten paikkoja ensin: suurin auto sijoittaa todennäköisimmin.
        vapaat_autot.sort(key=lambda a: (-a.mukavuuspaikat, a.id))
        auto = vapaat_autot[0] if vapaat_autot else None
        for kuski in rekisterin_kuskit:
            if auto is None:
                _hylkaa(kuski, "Ei vapaata ajoneuvoa tälle päivälle (autolista)")
                continue
            if kuski.koti_lat is None or kuski.koti_lon is None:
                _hylkaa(kuski, "Kuskilta puuttuu koti-koordinaatit")
                continue
            ehdokkaat.append(
                Ehdokas(
                    # Keksitty negatiivinen tunniste: ei törmää oikeisiin
                    # paiva_kuski-riveihin, eikä sitä tallenneta.
                    kuski=_kuski_rivi(
                        -kuski.id, kuski, auto, tuotanto, paiva,
                        viikolla_kaytetty_min=viikolla_kaytetty.get(kuski.id, 0),
                    ),
                    ajoneuvo_id=auto.id,
                    ajoneuvo_nimi=auto.nimi,
                    toimenpide="lisaa_paivaan",
                )
            )

    for ylimaarainen in ehdokkaat[MAX_KOKEILTAVIA:]:
        hylatyt.append(
            HylattyEhdokas(
                kuski_id=ylimaarainen.kuski.kuski_id,
                nimi=ylimaarainen.kuski.nimi,
                syy=f"Ei kokeiltu: kerralla kokeillaan enintään {MAX_KOKEILTAVIA} ehdokasta",
            )
        )
    return ehdokkaat[:MAX_KOKEILTAVIA], hylatyt


@router.post("/versiot/{versio_id}/korjausehdotukset", response_model=KorjausehdotuksetVastaus)
# Samat rajat kuin optimoinnilla (ROADMAP L2): kutsu varaa työprosessin.
@limiter.limit(raja_optimointi, key_func=kayttajan_avain)
async def korjausehdotukset(
    request: Request,  # slowapi tarvitsee pyynnön
    versio_id: int,
    db: AsyncSession = Depends(get_db),
    router_client: RouterClient = Depends(get_router_client),
    kayttaja: Kayttaja = Depends(kirjautunut_kayttaja),
):
    versio = await hae_versio(db, versio_id, kayttaja)
    # Sama päiväkohtainen lukko kuin optimoinnilla: kumpikin varaa
    # työprosessin, eikä ehdotuksia lasketa kesken optimoinnin.
    lukko = paivan_lukko(versio.paiva_id)
    if lukko.locked():
        raise HTTPException(
            status_code=409,
            detail="Optimointi on jo käynnissä tälle päivälle. Odota hetki ja yritä uudelleen.",
        )
    async with lukko:
        return await _korjausehdotukset(versio.id, versio.paiva_id, versio.kokonaiskustannus_eur, db, router_client)


async def _korjausehdotukset(
    versio_id: int,
    paiva_id: int,
    kustannus_nyt: float | None,
    db: AsyncSession,
    router_client: RouterClient,
) -> KorjausehdotuksetVastaus:
    paiva = await db.get(Kuvauspaiva, paiva_id)
    tuotanto = await db.get(Tuotanto, paiva.tuotanto_id)
    vaihto = paiva.vuorokausi_vaihtuu
    kustannus_nyt = kustannus_nyt or 0.0

    kuski_rivit = await hae_tarjolla_olevat_kuskit(db, paiva_id)
    # T2: taksilla merkityt eivät ole sijoittamattomia eivätkä optimoinnissa,
    # ja version kustannuksesta vähennetään taksit, jotta lisäkustannus
    # verrataan pelkkiin kuskeihin kuten optimoijan ratkaisussa.
    kaikki_tehtavat = [t for t in await hae_aktiiviset_tehtavat(db, paiva_id) if not t.taksilla]
    taksit_eur = await taksien_summa(db, versio_id)
    kuskit_nyt_eur = round(kustannus_nyt - taksit_eur, 2)
    tehtava_by_id = {t.id: t for t in kaikki_tehtavat}

    # "Nyt sijoittamatta" = päivän aktiiviset tehtävät, joilla ei ole
    # keikkaa tässä versiossa (myös version jälkeen lisätyt tehtävät).
    versiossa = set(
        (await db.execute(select(Keikka.tehtava_id).where(Keikka.versio_id == versio_id))).scalars()
    )
    # W2 (päätös #84, 2A): sijoittamattomalle shuttlelle ei ehdoteta
    # korjausta (se on aina lukittu omalle kuskilleen). Shuttle on silti
    # mukana ratkaisussa, koska se varaa kuskin ikkunansa ajaksi.
    sijoittamatta_nyt = [
        t.id
        for t in kaikki_tehtavat
        if t.id not in versiossa and t.tyyppi != TehtavaTyyppi.SHUTTLE
    ]

    if not sijoittamatta_nyt:
        return KorjausehdotuksetVastaus(
            versio_id=versio_id, sijoittamatta=0, kokonaiskustannus_eur=kustannus_nyt,
            ehdotukset=[], hylatyt=[],
        )

    viikolla_kaytetty = await viikon_kaytetyt_minuutit(db, paiva)
    ehdokkaat, hylatyt = await _kokoa_ehdokkaat(db, paiva, tuotanto, viikolla_kaytetty)
    if not ehdokkaat:
        return KorjausehdotuksetVastaus(
            versio_id=versio_id, sijoittamatta=len(sijoittamatta_nyt),
            kokonaiskustannus_eur=kustannus_nyt, ehdotukset=[], hylatyt=hylatyt,
        )

    bufferit = await hae_henkiloiden_bufferit(db, kaikki_tehtavat)
    tehtavat = [
        rakenna_tehtava_rivi(t, vaihto, henkilo_bufferi_min=bufferit.get(t.henkilo_id, 0))
        for t in kaikki_tehtavat
    ]
    kuskit = [
        _kuski_rivi(
            pk.id, pk.kuski, pk.ajoneuvo, tuotanto, paiva, pk.vuoro_aikaisintaan,
            pk.vuoro_viimeistaan, viikolla_kaytetty.get(pk.kuski_id, 0), ahdas_max_paikat(pk),
        )
        for pk in kuski_rivit
    ]

    pisteet = [k.aloitus for k in kuskit] + [e.kuski.aloitus for e in ehdokkaat]
    for teht in tehtavat:
        pisteet.append(teht.mista)
        pisteet.append(teht.mihin)
    ajoaika = await hae_ajoajat(db, pisteet, router_client)

    parametrit = OptimointiParametrit()
    if vaihto is not None:
        parametrit.oletus_nouto_viimeistaan_min = YOPAIVAN_NOUTO_VIIMEISTAAN_MIN

    ehdotukset = await aja_prosessissa(
        arvioi_ehdokkaat,
        tehtavat,
        kuskit,
        ehdokkaat,
        ajoaika,
        parametrit,
        sijoittamatta_nyt,
        kuskit_nyt_eur,
        KORJAUS_AIKARAJA_S,
    )

    return KorjausehdotuksetVastaus(
        versio_id=versio_id,
        sijoittamatta=len(sijoittamatta_nyt),
        kokonaiskustannus_eur=kustannus_nyt,
        ehdotukset=[
            Korjausehdotus(
                kuski_id=e.ehdokas.kuski.kuski_id,
                nimi=e.ehdokas.kuski.nimi,
                toimenpide=e.ehdokas.toimenpide,
                paiva_kuski_id=e.ehdokas.paiva_kuski_id,
                ajoneuvo_id=e.ehdokas.ajoneuvo_id,
                ajoneuvo_nimi=e.ehdokas.ajoneuvo_nimi,
                max_paikat=e.ehdokas.kuski.max_paikat if e.ehdokas.korvaa else None,
                sijoitettuja=e.sijoitettuja,
                sijoittamatta_jaa=e.sijoittamatta_jaa,
                sijoitetut=[
                    SijoitettuTehtava(tehtava_id=tid, nimi=tehtava_by_id[tid].nimi)
                    for tid in e.sijoitetut_tehtava_idt
                ],
                lisakustannus_eur=e.lisakustannus_eur,
                kokonaiskustannus_eur=round(e.kokonaiskustannus_eur + taksit_eur, 2),
            )
            for e in ehdotukset
        ],
        hylatyt=hylatyt,
    )
