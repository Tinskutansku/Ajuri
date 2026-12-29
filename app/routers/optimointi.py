"""POST /paivat/{paiva_id}/optimoi (docs/optimoija-spec.md §1).

Lukee päivän datan tietokannasta, ratkaisee reitit OR-Toolsilla
(app.services.optimoija) ja tallentaa tuloksen uutena ajolista_versio-versiona.
"""

import asyncio
import logging
from dataclasses import replace
from datetime import time

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.models import (
    AjolistaVersio,
    Henkilo,
    Kayttaja,
    KayttajaRooli,
    Keikka,
    KeikkaTila,
    Kuski,
    Kuvauspaiva,
    PaivaKuski,
    Tehtava,
    TehtavaTyyppi,
    Tuotanto,
)
from app.omistus import hae_paiva, rajaa_kuskin_versiot
from app.rajoitukset import kayttajan_avain, limiter, raja_optimointi
from app.response_filter import (
    OPTIMOINNINTILA_KUSKILTA_PIILOTETTAVAT,
    OPTIMOINTIVASTAUS_KUSKILTA_PIILOTETTAVAT,
    json_vastaus,
)
from app.rooli import kirjautunut_kayttaja, nykyinen_rooli
from app.schemas import (
    KeikkaVastaus,
    KuskinAjolista,
    OptimointiPyynto,
    OptimoinninTila,
    OptimointiVastaus,
    Sijoittamaton,
    Skenaario,
    TaksikeikkaRead,
)
from app.services.ahdas import KeikanKuorma, laske_ahtaat
from app.services.laskenta import aja_prosessissa, paivan_lukko
from app.services.matka_cache import hae_ajoajat, pyorista_piste
from app.services.optimoija import (
    KeikkaTulos,
    KuskiRow,
    OptimointiParametrit,
    TehtavaRow,
    analysoi_sijoittamattomat,
    koosta_kuskien_yhteenveto,
    ratkaise,
    vertaile_skenaarioita,
)
from app.services.router_client import RouterClient, get_router_client
from app.services.syote_tiivisteet import laske_tiivisteet, versioiden_vanhentuneisuus
from app.services.taksi import arvioi_taksikeikat
from app.services.viikkosaldo import viikkoa_jaljella_min, viikon_kaytetyt_minuutit
from app.services.vuorokausi import (
    YOPAIVAN_NOUTO_VIIMEISTAAN_MIN,
    ikkuna_min,
    paivan_minuutit,
)

# Sijoittamattomien syyanalyysin aikaraja per yhden tehtävän ratkaisu, ks.
# _optimoi_paiva.
ANALYYSIN_AIKARAJA_S = 1

logger = logging.getLogger(__name__)

router = APIRouter(tags=["optimointi"])


def _min_to_time(minuutit: int) -> time:
    """Minuutit päivän alusta -> kellonaika tallennusta varten. Yön yli
    menevän päivän ajat (yli 24:00) kiertävät takaisin kellonajaksi; ne
    tulkitaan uudelleen kuvauspäivän vuorokauden vaihdon mukaan
    (app/services/vuorokausi.py)."""
    minuutit %= 24 * 60
    return time(hour=minuutit // 60, minute=minuutit % 60)


def _hhmm(minuutit: int) -> str:
    aika = _min_to_time(minuutit)
    return f"{aika.hour:02d}:{aika.minute:02d}"


def _parse_hhmm(teksti: str) -> int:
    h, m = teksti.split(":")
    return int(h) * 60 + int(m)


# --- Optimoinnin syötteen luku tietokannasta ---
# Käytössä myös korjausehdotuksissa (app/routers/korjausehdotukset.py),
# jotta molemmat näkevät päivän samalla tavalla.


def kuskin_tuntihinta(kuski: Kuski, tuotanto: Tuotanto) -> float:
    """Kuskin oma tuntihinta, tai tuotannon oletus jos sitä ei ole."""
    return kuski.tuntihinta_eur if kuski.tuntihinta_eur is not None else tuotanto.tuntihinta_eur


def ahdas_max_paikat(pk: PaivaKuski) -> int | None:
    """Auton max-paikat optimoijalle, jos koordinaattori on sallinut ahtaan
    kyydin tälle päivälle (ROADMAP V2, päätös #72). None = vain
    mukavuuspaikat, myös silloin kun max_paikat ei ole mukavuuspaikkoja
    suurempi (vanhat ristiriitaiset autot, kohta 5A)."""
    auto = pk.ajoneuvo
    if not pk.ahdas_sallittu or auto is None or auto.max_paikat <= auto.mukavuuspaikat:
        return None
    return auto.max_paikat


async def hae_tarjolla_olevat_kuskit(db: AsyncSession, paiva_id: int) -> list[PaivaKuski]:
    """Päivän tarjolla olevat aktiiviset kuskit. 422, jos joltain puuttuu
    ajoneuvo tai koti-koordinaatit (optimointia ei voi ajaa)."""
    kuski_rivit = (
        (
            await db.execute(
                select(PaivaKuski)
                .join(Kuski, PaivaKuski.kuski_id == Kuski.id)
                .where(
                    PaivaKuski.paiva_id == paiva_id,
                    PaivaKuski.tarjolla.is_(True),
                    Kuski.aktiivinen.is_(True),
                )
                .options(selectinload(PaivaKuski.kuski), selectinload(PaivaKuski.ajoneuvo))
            )
        )
        .scalars()
        .all()
    )
    for pk in kuski_rivit:
        if pk.ajoneuvo is None:
            raise HTTPException(
                status_code=422,
                detail=f"Kuskille {pk.kuski.nimi} ei ole valittu ajoneuvoa tälle päivälle",
            )
        if pk.kuski.koti_lat is None or pk.kuski.koti_lon is None:
            raise HTTPException(
                status_code=422, detail=f"Kuskilta {pk.kuski.nimi} puuttuu koti-koordinaatit"
            )
    return list(kuski_rivit)


async def hae_aktiiviset_tehtavat(db: AsyncSession, paiva_id: int) -> list[Tehtava]:
    """Päivän aktiiviset tehtävät. 422, jos jolta tahansa puuttuu koordinaatit."""
    kaikki_tehtavat = (
        (
            await db.execute(
                select(Tehtava).where(
                    Tehtava.paiva_id == paiva_id, Tehtava.aktiivinen.is_(True)
                )
            )
        )
        .scalars()
        .all()
    )
    for teht in kaikki_tehtavat:
        if None in (teht.mista_lat, teht.mista_lon, teht.mihin_lat, teht.mihin_lon):
            raise HTTPException(
                status_code=422, detail=f"Tehtävältä '{teht.nimi}' puuttuu koordinaatit"
            )
    return list(kaikki_tehtavat)


async def hae_henkiloiden_bufferit(db: AsyncSession, tehtavat: list[Tehtava]) -> dict[int, int]:
    """henkilo_id -> henkilökohtainen noutobufferi (spec §8)."""
    henkilo_ids = {t.henkilo_id for t in tehtavat if t.henkilo_id is not None}
    if not henkilo_ids:
        return {}
    return dict(
        (
            await db.execute(
                select(Henkilo.id, Henkilo.nouto_bufferi_min).where(Henkilo.id.in_(henkilo_ids))
            )
        ).all()
    )


def rakenna_tehtava_rivi(
    teht: Tehtava,
    vaihto: time | None,
    henkilo_bufferi_min: int = 0,
    edellinen_paiva_kuski_id: int | None = None,
) -> TehtavaRow:
    """Tehtävä optimoijan riviksi. Kellonajat minuuteiksi kuvauspäivän
    vuorokauden vaihdon mukaan (app/services/vuorokausi.py)."""
    nouto_a, nouto_v = ikkuna_min(
        teht.nouto_aikaisintaan, teht.nouto_viimeistaan, vaihto, ankkuri="aikaisintaan"
    )
    perilla_a, perilla_v = ikkuna_min(
        teht.perilla_aikaisintaan, teht.perilla_viimeistaan, vaihto, ankkuri="viimeistaan"
    )
    return TehtavaRow(
        id=teht.id,
        nimi=teht.nimi,
        mista=pyorista_piste((teht.mista_lat, teht.mista_lon)),
        mihin=pyorista_piste((teht.mihin_lat, teht.mihin_lon)),
        henkiloita=teht.henkiloita,
        nouto_aikaisintaan=nouto_a,
        nouto_viimeistaan=nouto_v,
        perilla_aikaisintaan=perilla_a,
        perilla_viimeistaan=perilla_v,
        lukittu_kuski_id=teht.lukittu_kuski_id,
        # W2: shuttle on aina yksin (skeema asettaa sen tallennettaessa,
        # tässä varmuuden vuoksi myös optimoijan riville).
        yksin=teht.yksin or teht.tyyppi == TehtavaTyyppi.SHUTTLE,
        edellinen_paiva_kuski_id=edellinen_paiva_kuski_id,
        henkilo_bufferi_min=henkilo_bufferi_min,
        shuttle=teht.tyyppi == TehtavaTyyppi.SHUTTLE,
    )


@router.get("/paivat/{paiva_id}/optimointi", response_model=OptimoinninTila)
async def optimoinnin_tila(
    paiva_id: int,
    db: AsyncSession = Depends(get_db),
    kayttaja: Kayttaja = Depends(kirjautunut_kayttaja),
):
    """Kevyt tilakysely Optimointi-välilehdelle: sivun päivitys kesken
    laskennan ei hukkaa tulosta, vaan frontend kyselee tätä, kunnes
    laskenta on valmis, ja hakee sitten viimeisimmän version."""
    await hae_paiva(db, paiva_id, kayttaja)
    # KUSKIlle viimeisin julkaistu versio (N1): luonnoksen id:llä kuski
    # saisi kuitenkin vain 404:n.
    stmt = rajaa_kuskin_versiot(
        select(AjolistaVersio.id)
        .where(AjolistaVersio.paiva_id == paiva_id)
        .order_by(AjolistaVersio.versio_nro.desc())
        .limit(1),
        kayttaja,
    )
    viimeisin_versio_id = (await db.execute(stmt)).scalar_one_or_none()

    # S2: onko päivän uusin julkaistu versio vanhentunut. KUSKI ei näe
    # tietoa (Tanjan päätös #58), joten sille sitä ei edes lasketa.
    vanhentuneisuus = None
    if kayttaja.rooli != KayttajaRooli.KUSKI:
        julkaistu = (
            await db.execute(
                select(AjolistaVersio)
                .where(AjolistaVersio.paiva_id == paiva_id, AjolistaVersio.julkaistu.is_(True))
                .order_by(AjolistaVersio.versio_nro.desc())
                .limit(1)
            )
        ).scalars().first()
        if julkaistu is not None:
            vanhentuneisuus = (await versioiden_vanhentuneisuus(db, [julkaistu]))[julkaistu.id]

    tila = OptimoinninTila(
        paiva_id=paiva_id,
        kaynnissa=paivan_lukko(paiva_id).locked(),
        viimeisin_versio_id=viimeisin_versio_id,
        vanhentunut=vanhentuneisuus.vanhentunut if vanhentuneisuus else False,
        vanhentunut_syyt=vanhentuneisuus.syyt if vanhentuneisuus else [],
    )
    return json_vastaus(tila, kayttaja.rooli, OPTIMOINNINTILA_KUSKILTA_PIILOTETTAVAT)


@router.post("/paivat/{paiva_id}/optimoi", response_model=OptimointiVastaus)
# Käyttäjää kohden (ROADMAP L2): yksi kutsu varaa työprosessin noin
# minuutiksi, joten toistuvat kutsut eri päiville tukkisivat laskennan.
@limiter.limit(raja_optimointi, key_func=kayttajan_avain)
async def optimoi_paiva(
    request: Request,  # slowapi tarvitsee pyynnön
    paiva_id: int,
    pyynto: OptimointiPyynto,
    db: AsyncSession = Depends(get_db),
    router_client: RouterClient = Depends(get_router_client),
    kayttaja: Kayttaja = Depends(kirjautunut_kayttaja),
    rooli: KayttajaRooli = Depends(nykyinen_rooli),
):
    # Omistus ennen lukkoa: toisen tuotannon päivästä tulee 404, ei 409.
    await hae_paiva(db, paiva_id, kayttaja)
    # Saman päivän päällekkäinen optimointi (esim. sivun päivitys + uusi
    # Optimoi-painallus kesken laskennan) loisi kaksi ajolistaversiota
    # kilpasilla. Toinen pyyntö saa heti 409:n eikä jää jonoon.
    lukko = paivan_lukko(paiva_id)
    if lukko.locked():
        raise HTTPException(
            status_code=409,
            detail="Optimointi on jo käynnissä tälle päivälle. Odota hetki, niin tulos valmistuu.",
        )
    async with lukko:
        return await _optimoi_paiva(paiva_id, pyynto, db, router_client, rooli)


async def _optimoi_paiva(
    paiva_id: int,
    pyynto: OptimointiPyynto,
    db: AsyncSession,
    router_client: RouterClient,
    rooli: KayttajaRooli,
):
    paiva = await db.get(Kuvauspaiva, paiva_id)
    if paiva is None:
        raise HTTPException(status_code=404, detail="Kuvauspäivää ei löytynyt")
    tuotanto = await db.get(Tuotanto, paiva.tuotanto_id)

    # Yövuorot: kellonajat minuuteiksi kuvauspäivän vuorokauden vaihdon
    # mukaan (esim. vaihto 05:00 -> 02:00 = 26:00). Ilman vaihtoa 00-24.
    vaihto = paiva.vuorokausi_vaihtuu

    def _time_to_min(klo: time | None) -> int | None:
        return paivan_minuutit(klo, vaihto)

    # S2: syötteiden tiivisteet ennen laskentaa, jotta laskennan aikana
    # tehty muutos näkyy heti vanhentuneena eikä huku uuteen versioon.
    syote_tiivisteet = await laske_tiivisteet(db, paiva)

    kuski_rivit = await hae_tarjolla_olevat_kuskit(db, paiva_id)
    kaikki_tehtavat = await hae_aktiiviset_tehtavat(db, paiva_id)
    tehtava_by_id = {t.id: t for t in kaikki_tehtavat}

    henkilo_bufferi_by_id = await hae_henkiloiden_bufferit(db, kaikki_tehtavat)

    # --- Reoptimointi: pohjaversio + lukitut keikat ---
    nyt_min = _time_to_min(_min_to_time(_parse_hhmm(pyynto.nyt))) if pyynto.nyt else None
    pohjaversio: AjolistaVersio | None = None
    pohja_keikat: list[Keikka] = []

    if nyt_min is not None:
        if pyynto.pohjaversio_id is not None:
            pohjaversio = await db.get(AjolistaVersio, pyynto.pohjaversio_id)
            if pohjaversio is None or pohjaversio.paiva_id != paiva_id:
                raise HTTPException(status_code=404, detail="Pohjaversiota ei löytynyt")
        else:
            pohjaversio = (
                (
                    await db.execute(
                        select(AjolistaVersio)
                        .where(
                            AjolistaVersio.paiva_id == paiva_id,
                            AjolistaVersio.julkaistu.is_(True),
                        )
                        .order_by(AjolistaVersio.versio_nro.desc())
                        .limit(1)
                    )
                )
                .scalars()
                .first()
            )
            if pohjaversio is None:
                raise HTTPException(
                    status_code=400,
                    detail="Ei julkaistua pohjaversiota reoptimointiin — anna pohjaversio_id",
                )
        pohja_keikat = (
            (await db.execute(select(Keikka).where(Keikka.versio_id == pohjaversio.id)))
            .scalars()
            .all()
        )

    lukitut_map: dict[int, Keikka] = {}
    edellinen_kuski_map: dict[int, int] = {}
    for kk in pohja_keikat:
        # N3: kuskin kuittaama keikka (kyydissä tai perillä) on jo käynnissä
        # tai ajettu, joten se lukitaan kuten kuitattu tai mennyt keikka.
        if kk.kuitattu or kk.tila != KeikkaTila.ODOTTAA or _time_to_min(kk.nouto_klo) < nyt_min:
            lukitut_map[kk.tehtava_id] = kk
        else:
            edellinen_kuski_map[kk.tehtava_id] = kk.paiva_kuski_id

    # Lukitun keikan tehtävä on saatettu passivoida (soft delete) sen jälkeen
    # kun keikka luotiin - se ei silloin ole kaikki_tehtavat-listalla, vaikka
    # sitä yhä tarvitaan lukitun keikan näyttämiseen. Täydennä puuttuvat.
    puuttuvat_tehtava_id = set(lukitut_map) - set(tehtava_by_id)
    if puuttuvat_tehtava_id:
        lisatehtavat = (
            (await db.execute(select(Tehtava).where(Tehtava.id.in_(puuttuvat_tehtava_id))))
            .scalars()
            .all()
        )
        tehtava_by_id.update({t.id: t for t in lisatehtavat})

    # Sama ongelma toistuu kuskeille: lukitun keikan kuski on saatettu
    # passivoida (soft delete) sen jälkeen kun keikka kuitattiin - se ei
    # silloin ole enää kuski_rivit-listalla (Kuski.aktiivinen suodattaa sen
    # pois), vaikka sitä yhä tarvitaan lukitun keikan näyttämiseen.
    # Täydennä puuttuvat paiva_kuski-rivit vain näyttöä varten - niitä ei
    # koskaan anneta ratkaisijalle, joten ne eivät voi saada uusia tehtäviä.
    paiva_kuski_id_by_rivi = {pk.id for pk in kuski_rivit}
    puuttuvat_paiva_kuski_id = {
        kk.paiva_kuski_id for kk in lukitut_map.values()
    } - paiva_kuski_id_by_rivi
    kuski_rivit_taydennykset: list[PaivaKuski] = []
    if puuttuvat_paiva_kuski_id:
        kuski_rivit_taydennykset = (
            (
                await db.execute(
                    select(PaivaKuski)
                    .where(PaivaKuski.id.in_(puuttuvat_paiva_kuski_id))
                    .options(selectinload(PaivaKuski.kuski), selectinload(PaivaKuski.ajoneuvo))
                )
            )
            .scalars()
            .all()
        )

    # kuskin lähtötila: viimeisen lukitun keikan jättöpaikka/-aika, jos on
    kuskin_alkutila: dict[int, tuple[tuple[float, float], int]] = {}
    for kk in lukitut_map.values():
        jatto_min = _time_to_min(kk.jatto_klo)
        edellinen = kuskin_alkutila.get(kk.paiva_kuski_id)
        if edellinen is None or jatto_min > edellinen[1]:
            teht = tehtava_by_id[kk.tehtava_id]
            kuskin_alkutila[kk.paiva_kuski_id] = (
                pyorista_piste((teht.mihin_lat, teht.mihin_lon)),
                jatto_min,
            )

    # T2: taksilla merkitty tehtävä jää pois optimoinnista ja saa TAKSI-
    # rivin. Lukittu keikka (kuitattu, käynnissä tai mennyt) pysyy keikkana.
    taksi_tehtavat = [t for t in kaikki_tehtavat if t.taksilla and t.id not in lukitut_map]
    ratkaistavat_tehtavat = [
        t for t in kaikki_tehtavat if t.id not in lukitut_map and not t.taksilla
    ]

    def _aikaisin_lahto(pk: PaivaKuski) -> tuple[int | None, int | None]:
        """(aloitus_aika_min, vuoro_aikaisintaan) optimoijalle.

        Reoptimoinnissa mitään ei voi sijoittaa menneisyyteen (Tanjan päätös
        PR #16): kenenkään kuskin reitti ei ala ennen nyt-hetkeä. Kuskilla,
        jolla on lukittuja keikkoja, lähtö on viimeisen lukitun jättö tai nyt,
        kumpi on myöhempi. Muilla vuoron alku nostetaan vähintään nyt-hetkeen.
        Optimoijan malli ei muutu, vain sille annetut lähtöajat."""
        aloitus = kuskin_alkutila.get(pk.id, (None, None))[1]
        vuoro_alku = _time_to_min(pk.vuoro_aikaisintaan)
        if nyt_min is not None:
            if aloitus is not None:
                aloitus = max(aloitus, nyt_min)
            vuoro_alku = nyt_min if vuoro_alku is None else max(vuoro_alku, nyt_min)
        return aloitus, vuoro_alku

    # U2: kuukausikuskin viikosta jäljellä oleva aika (päätös #67).
    viikolla_kaytetty = await viikon_kaytetyt_minuutit(db, paiva)

    def _viikkoa_jaljella(pk: PaivaKuski) -> int | None:
        return viikkoa_jaljella_min(pk.kuski.sopimus, viikolla_kaytetty.get(pk.kuski_id, 0))

    # --- Rakenna kuskit ---
    kuskit = [
        KuskiRow(
            paiva_kuski_id=pk.id,
            kuski_id=pk.kuski_id,
            nimi=pk.kuski.nimi,
            sopimus=pk.kuski.sopimus,
            tuntihinta=kuskin_tuntihinta(pk.kuski, tuotanto),
            paikkoja=pk.ajoneuvo.mukavuuspaikat,
            aloitus=kuskin_alkutila.get(pk.id, (None, None))[0]
            or pyorista_piste((pk.kuski.koti_lat, pk.kuski.koti_lon)),
            vuoro_aikaisintaan=_aikaisin_lahto(pk)[1],
            vuoro_viimeistaan=_time_to_min(pk.vuoro_viimeistaan),
            aloitus_aika_min=_aikaisin_lahto(pk)[0],
            pickup_bufferi_min=pk.kuski.pickup_bufferi_min,
            viikkoa_jaljella_min=_viikkoa_jaljella(pk),
            max_paikat=ahdas_max_paikat(pk),
        )
        for pk in kuski_rivit
    ]

    # Täydennykset (passivoidun kuskin lukittu keikka) näyttöä varten -
    # placeholder-arvot paikkoja/aloitus-kentissä, koska näitä ei koskaan
    # anneta ratkaise()/vertaile_skenaarioita()-funktioille.
    kuskit_taydennykset = [
        KuskiRow(
            paiva_kuski_id=pk.id,
            kuski_id=pk.kuski_id,
            nimi=pk.kuski.nimi,
            sopimus=pk.kuski.sopimus,
            tuntihinta=kuskin_tuntihinta(pk.kuski, tuotanto),
            paikkoja=pk.ajoneuvo.mukavuuspaikat if pk.ajoneuvo is not None else 0,
            aloitus=(0.0, 0.0),
            pickup_bufferi_min=pk.kuski.pickup_bufferi_min,
            viikkoa_jaljella_min=_viikkoa_jaljella(pk),
        )
        for pk in kuski_rivit_taydennykset
    ]
    kuskit_kaikki = kuskit + kuskit_taydennykset

    # --- Rakenna tehtävät (lukitsemattomat) ---
    def _tehtava_row(teht: Tehtava) -> TehtavaRow:
        return rakenna_tehtava_rivi(
            teht,
            vaihto,
            henkilo_bufferi_min=henkilo_bufferi_by_id.get(teht.henkilo_id, 0),
            edellinen_paiva_kuski_id=edellinen_kuski_map.get(teht.id),
        )

    tehtavat = [_tehtava_row(teht) for teht in ratkaistavat_tehtavat]

    # --- Ajoaikamatriisi (matka_cache + reititys-API) ---
    pisteet = [k.aloitus for k in kuskit]
    for teht in tehtavat:
        pisteet.append(teht.mista)
        pisteet.append(teht.mihin)
    ajoaika = await hae_ajoajat(db, pisteet, router_client)
    taksi_rivit = await arvioi_taksikeikat(db, taksi_tehtavat, tuotanto, router_client)
    taksit_eur = round(sum(r.arvio_eur or 0.0 for r in taksi_rivit), 2)

    parametrit = OptimointiParametrit(
        aikaraja_s=pyynto.aikaraja_s,
        max_etuajassa_min=pyynto.max_etuajassa_min,
        max_kyytiaika_lisa_min=pyynto.max_kyytiaika_lisa_min,
    )
    if vaihto is not None:
        parametrit.oletus_nouto_viimeistaan_min = YOPAIVAN_NOUTO_VIIMEISTAAN_MIN

    # OR-Tools ajetaan erillisessä prosessissa (app/services/laskenta.py):
    # sen C++-ratkaisija pitää GIL:ää koko ratkaisun ajan, joten samassa
    # prosessissa backendin muut pyynnöt jumittuivat optimoinnin ajaksi.
    #
    # Kolme vaihetta: pääratkaisu, sen jälkeen sijoittamatta jääneiden
    # syyanalyysi (tarvitsee pääratkaisun tuloksen), ja rinnakkain näiden
    # kanssa skenaariovertailu.
    #
    # Syyanalyysi ratkaisee jokaiselle sijoittamattomalle tehtävälle
    # yhden tehtävän + yhden kuskin ongelman per kuski ("ehtisikö tämä
    # kuski edes yksinään?"). OR-Tools käyttää aikarajan aina loppuun, joten
    # täydellä aikarajalla (8 s) 10 sijoittamatonta x 5 kuskia veisi
    # minuutteja. Yhden tehtävän käypyyteen 1 s riittää reilusti.
    analyysin_parametrit = replace(parametrit, aikaraja_s=ANALYYSIN_AIKARAJA_S)

    async def ratkaise_ja_analysoi():
        tulos = await aja_prosessissa(ratkaise, tehtavat, kuskit, ajoaika, parametrit)
        if not tulos.ratkeaa:
            # Malli ei ratkennut lainkaan, joten kaikki tehtävät ovat
            # sijoittamatta. Ei pitäisi tapahtua (issue #66), siksi lokiin.
            logger.warning(
                "Optimointi ei ratkennut (päivä %s, %d tehtävää, %d kuskia): "
                "kaikki tehtävät jäivät sijoittamatta",
                paiva_id, len(tehtavat), len(kuskit),
            )
        sijoittamatta = await aja_prosessissa(
            analysoi_sijoittamattomat, tulos.sijoittamatta, tehtavat, kuskit, ajoaika, analyysin_parametrit
        )
        return tulos, sijoittamatta

    if pyynto.skenaariot:
        (tulos, sijoittamatta_analyysi), skenaariot_data = await asyncio.gather(
            ratkaise_ja_analysoi(),
            aja_prosessissa(vertaile_skenaarioita, tehtavat, kuskit, ajoaika, parametrit),
        )
    else:
        tulos, sijoittamatta_analyysi = await ratkaise_ja_analysoi()
        skenaariot_data = None

    # --- Yhdistä lukitut + uudet keikat ---
    # tehtava_id -> lukitun keikan kentät, jotka kopioidaan uuteen versioon
    persistoinnin_lisatiedot: dict[int, dict] = {}
    yhdistetyt: list[KeikkaTulos] = list(tulos.keikat)
    for kk in lukitut_map.values():
        yhdistetyt.append(
            KeikkaTulos(
                tehtava_id=kk.tehtava_id,
                paiva_kuski_id=kk.paiva_kuski_id,
                nouto_min=_time_to_min(kk.nouto_klo),
                jatto_min=_time_to_min(kk.jatto_klo),
                lukittu=True,
            )
        )
        persistoinnin_lisatiedot[kk.tehtava_id] = {
            "kasin_siirretty": kk.kasin_siirretty,
            "kuitattu": kk.kuitattu,
            "tila": kk.tila,
            "kyydissa_klo": kk.kyydissa_klo,
            "perilla_klo": kk.perilla_klo,
        }

    yhteenveto = koosta_kuskien_yhteenveto(yhdistetyt, kuskit_kaikki)
    kuski_by_id = {k.paiva_kuski_id: k for k in kuskit_kaikki}

    # --- Tallenna uusi versio ---
    edellinen_versio_nro = (
        await db.execute(
            select(AjolistaVersio.versio_nro)
            .where(AjolistaVersio.paiva_id == paiva_id)
            .order_by(AjolistaVersio.versio_nro.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    versio_nro = (edellinen_versio_nro or 0) + 1

    uusi_versio = AjolistaVersio(
        paiva_id=paiva_id,
        versio_nro=versio_nro,
        # Kuskit + taksit (T2: taksit omana rivinään vastauksen taksit_eur).
        kokonaiskustannus_eur=round(sum(y.lisakustannus_eur for y in yhteenveto) + taksit_eur, 2),
        julkaistu=False,
        syote_tiivisteet=syote_tiivisteet,
    )
    db.add(uusi_versio)
    await db.flush()

    keikka_rivit: list[Keikka] = []
    for y in yhteenveto:
        for jarjestys, kk in enumerate(y.keikat, start=1):
            keikka_rivit.append(
                Keikka(
                    versio_id=uusi_versio.id,
                    tehtava_id=kk.tehtava_id,
                    paiva_kuski_id=kk.paiva_kuski_id,
                    nouto_klo=_min_to_time(kk.nouto_min),
                    jatto_klo=_min_to_time(kk.jatto_min),
                    jarjestys=jarjestys,
                    **persistoinnin_lisatiedot.get(kk.tehtava_id, {}),
                )
            )
    db.add_all(keikka_rivit)
    for rivi in taksi_rivit:
        rivi.versio_id = uusi_versio.id
    db.add_all(taksi_rivit)
    await db.commit()
    for rivi in keikka_rivit + taksi_rivit:
        await db.refresh(rivi)
    keikka_id_by_tehtava = {rivi.tehtava_id: rivi.id for rivi in keikka_rivit}

    lukittu_tehtava_ids = set(lukitut_map.keys())

    # V2c: ahdas-merkintä (tehtava_id -> AhdasMerkinta). Kuski ilman autoa
    # (paikkoja 0, vain näytettävä täydennys) ei saa merkintää.
    ahtaat = laske_ahtaat(
        [
            KeikanKuorma(
                avain=kk.tehtava_id,
                auto=kk.paiva_kuski_id,
                nouto_min=kk.nouto_min,
                jatto_min=kk.jatto_min,
                henkiloita=tehtava_by_id[kk.tehtava_id].henkiloita,
            )
            for y in yhteenveto
            for kk in y.keikat
        ],
        {k.paiva_kuski_id: (k.paikkoja if k.paikkoja > 0 else None) for k in kuskit_kaikki},
    )

    kuskien_ajolistat = [
        KuskinAjolista(
            paiva_kuski_id=y.paiva_kuski_id,
            nimi=kuski_by_id[y.paiva_kuski_id].nimi,
            sopimus=kuski_by_id[y.paiva_kuski_id].sopimus,
            vuoro_alku=_hhmm(y.alku_min),
            vuoro_loppu=_hhmm(y.loppu_min),
            kesto_min=y.kesto_min,
            lisakustannus_eur=y.lisakustannus_eur,
            viikkoa_jaljella_h=(
                round(y.viikkoa_jaljella_min / 60, 2) if y.viikkoa_jaljella_min is not None else None
            ),
            viikkoylityo_h=y.viikkoylityo_h if y.viikkoa_jaljella_min is not None else None,
            keikat=[
                KeikkaVastaus(
                    keikka_id=keikka_id_by_tehtava[kk.tehtava_id],
                    tehtava_id=kk.tehtava_id,
                    nimi=tehtava_by_id[kk.tehtava_id].nimi,
                    nouto_klo=_hhmm(kk.nouto_min),
                    jatto_klo=_hhmm(kk.jatto_min),
                    mista=tehtava_by_id[kk.tehtava_id].mista_osoite,
                    mihin=tehtava_by_id[kk.tehtava_id].mihin_osoite,
                    kuitattu=persistoinnin_lisatiedot.get(kk.tehtava_id, {}).get("kuitattu", False),
                    tila=persistoinnin_lisatiedot.get(kk.tehtava_id, {}).get("tila", KeikkaTila.ODOTTAA),
                    lukittu=kk.tehtava_id in lukittu_tehtava_ids,
                    ahdas=ahtaat.get(kk.tehtava_id),
                )
                for kk in y.keikat
            ],
        )
        for y in yhteenveto
    ]

    sijoittamatta_vastaus = [Sijoittamaton(**s) for s in sijoittamatta_analyysi]

    skenaariot_vastaus = (
        [Skenaario(**s) for s in skenaariot_data] if skenaariot_data is not None else None
    )

    vastaus = OptimointiVastaus(
        versio_id=uusi_versio.id,
        versio_nro=uusi_versio.versio_nro,
        kokonaiskustannus_eur=uusi_versio.kokonaiskustannus_eur,
        kuskit=kuskien_ajolistat,
        sijoittamatta=sijoittamatta_vastaus,
        skenaariot=skenaariot_vastaus,
        taksit=[
            TaksikeikkaRead(
                id=r.id,
                versio_id=r.versio_id,
                tehtava_id=r.tehtava_id,
                nimi=tehtava_by_id[r.tehtava_id].nimi,
                matka_km=r.matka_km,
                kesto_min=r.kesto_min,
                arvio_eur=r.arvio_eur,
            )
            for r in taksi_rivit
        ],
        taksit_eur=taksit_eur,
    )
    return json_vastaus(vastaus, rooli, OPTIMOINTIVASTAUS_KUSKILTA_PIILOTETTAVAT)
