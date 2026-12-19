"""Viikkosaldo optimoinnin rajoitteena (ROADMAP U2, Tanjan päätös #67 "A").

- Pehmeä raja vain kuukausikuskeille: päivän 0–8 h osuus, joka ylittää
  viikosta jäljellä olevat tunnit, maksaa viikkoylityönä ×1,5.
- Käytetyt tunnit saman ISO-viikon aiemmista päivistä (toteutunut, muuten
  julkaistu), sama laskenta kuin työvuororaportissa.
- Viikkosaldo piilotetaan KUSKI-roolilta.
- Aiemman päivän tuntikirjaus ei vanhenna julkaistua ajolistaa.
"""

import json
from datetime import date, time, timedelta

import pytest
from sqlalchemy import select

from app.main import app
from app.models import (
    Ajoneuvo,
    AjolistaVersio,
    KayttajaRooli,
    Keikka,
    Kuski,
    Kuvauspaiva,
    PaivaKuski,
    SopimusTyyppi,
    Tehtava,
    TehtavaTyyppi,
    Tuotanto,
)
from app.response_filter import OPTIMOINTIVASTAUS_KUSKILTA_PIILOTETTAVAT, json_vastaus
from app.routers.korjausehdotukset import _kuski_rivi
from app.schemas import KuskinAjolista, OptimointiVastaus
from app.services.kustannus import lisakustannus_eur, viikkoylityo_h
from app.services.optimoija import (
    KeikkaTulos,
    KuskiRow,
    OptimointiParametrit,
    TehtavaRow,
    _pehmea_raja,
    koosta_kuskien_yhteenveto,
    ratkaise,
)
from app.services.router_client import get_router_client
from app.services.viikkosaldo import viikkoa_jaljella_min, viikon_kaytetyt_minuutit
from tests.apu_tuotanto import hae_testituotanto
from tests.test_optimointi_router import FakeRouterClient

TUNTIHINTA = 20.0
H = 60

# Ma 3.8.2026 = ISO-viikko 32, pe 7.8. sama viikko, su 2.8. edellinen viikko.
MA = date(2026, 8, 3)
PE = MA + timedelta(days=4)


# ---------------------------------------------------------------------------
# Kustannus (tarkka €)
# ---------------------------------------------------------------------------

def test_kuukausi_rajan_alle_ei_lisakustannusta():
    # 6 h päivä, viikkoa jäljellä 10 h -> ei viikkoylityötä
    assert lisakustannus_eur(SopimusTyyppi.KUUKAUSI, 6 * H, TUNTIHINTA, 10 * H) == 0.0
    assert viikkoylityo_h(SopimusTyyppi.KUUKAUSI, 6 * H, 10 * H) == 0.0


def test_kuukausi_rajan_yli_viikkoylityo_kertoimella_15():
    # 6 h päivä, viikkoa jäljellä 4 h -> 2 h viikkoylityötä ×1,5
    assert viikkoylityo_h(SopimusTyyppi.KUUKAUSI, 6 * H, 4 * H) == pytest.approx(2.0)
    assert lisakustannus_eur(SopimusTyyppi.KUUKAUSI, 6 * H, TUNTIHINTA, 4 * H) == pytest.approx(
        2 * TUNTIHINTA * 1.5
    )


def test_kuukausi_viikko_ja_paivaylityo_ei_lasketa_kahdesti():
    # 11 h päivä, viikkoa jäljellä 4 h: viikkoylityö vain 0–8 h osuudesta (4 h),
    # päivän portaat ennallaan (8–10 h 2 h ×1,5, yli 10 h 1 h ×2).
    odotettu = 4 * TUNTIHINTA * 1.5 + 2 * TUNTIHINTA * 1.5 + 1 * TUNTIHINTA * 2.0
    assert lisakustannus_eur(SopimusTyyppi.KUUKAUSI, 11 * H, TUNTIHINTA, 4 * H) == pytest.approx(odotettu)


def test_kuukausi_viikko_taynna_koko_paiva_ylityota():
    assert lisakustannus_eur(SopimusTyyppi.KUUKAUSI, 7 * H, TUNTIHINTA, 0) == pytest.approx(
        7 * TUNTIHINTA * 1.5
    )


def test_ilman_viikkosaldoa_kuten_ennen():
    assert lisakustannus_eur(SopimusTyyppi.KUUKAUSI, 9 * H, TUNTIHINTA) == pytest.approx(
        1 * TUNTIHINTA * 1.5
    )


@pytest.mark.parametrize("sopimus", [SopimusTyyppi.PAIVA, SopimusTyyppi.TUNTI])
def test_paiva_ja_tunti_eivat_huomioi_viikkosaldoa(sopimus):
    for minuutit in (3 * H, 9 * H, 11 * H):
        assert lisakustannus_eur(sopimus, minuutit, TUNTIHINTA, 0) == lisakustannus_eur(
            sopimus, minuutit, TUNTIHINTA
        )
        assert viikkoylityo_h(sopimus, minuutit, 0) == 0.0


def test_viikkoa_jaljella_vain_kuukausikuskille():
    assert viikkoa_jaljella_min(SopimusTyyppi.KUUKAUSI, 30 * H) == 7 * H + 30
    assert viikkoa_jaljella_min(SopimusTyyppi.KUUKAUSI, 40 * H) == 0
    assert viikkoa_jaljella_min(SopimusTyyppi.PAIVA, 30 * H) is None
    assert viikkoa_jaljella_min(SopimusTyyppi.TUNTI, 0) is None


# ---------------------------------------------------------------------------
# Optimoija (hakua ohjaava malli)
# ---------------------------------------------------------------------------

KOTI_LAHELLA = (0.0, 0.0)
KOTI_KAUKANA = (0.5, 0.0)
NOUTO = (0.1, 0.0)
JATTO = (0.2, 0.0)

_MIN = {
    (KOTI_LAHELLA, NOUTO): 5, (KOTI_LAHELLA, JATTO): 10,
    (KOTI_KAUKANA, NOUTO): 20, (KOTI_KAUKANA, JATTO): 25,
    (KOTI_LAHELLA, KOTI_KAUKANA): 30, (NOUTO, JATTO): 5,
}
AJOAIKA = {}
for (a, b), m in _MIN.items():
    AJOAIKA[(a, b)] = (m * 60, 1000.0)
    AJOAIKA[(b, a)] = (m * 60, 1000.0)


def _kk_kuski(pk_id: int, aloitus, sopimus=SopimusTyyppi.KUUKAUSI, **kw) -> KuskiRow:
    return KuskiRow(
        paiva_kuski_id=pk_id, kuski_id=pk_id, nimi=f"Kuski {pk_id}", sopimus=sopimus,
        tuntihinta=TUNTIHINTA, paikkoja=4, aloitus=aloitus, **kw,
    )


def _tehtava() -> TehtavaRow:
    return TehtavaRow(
        id=1, nimi="Nouto", mista=NOUTO, mihin=JATTO, henkiloita=1,
        perilla_viimeistaan=8 * H,
    )


def _kenelle(kuskit: list[KuskiRow]) -> int:
    tulos = ratkaise([_tehtava()], kuskit, AJOAIKA, OptimointiParametrit(aikaraja_s=2))
    assert tulos.ratkeaa and tulos.sijoittamatta == []
    [keikka] = tulos.keikat
    return keikka.paiva_kuski_id


def test_optimoija_ilman_viikkosaldoa_lahin_kuski():
    assert _kenelle([_kk_kuski(1, KOTI_LAHELLA), _kk_kuski(2, KOTI_KAUKANA)]) == 1


def test_optimoija_rajan_alle_jaava_kuski_saa_keikan():
    kuskit = [
        _kk_kuski(1, KOTI_LAHELLA, viikkoa_jaljella_min=60),
        _kk_kuski(2, KOTI_KAUKANA, viikkoa_jaljella_min=10 * H),
    ]
    assert _kenelle(kuskit) == 1


def test_optimoija_rajan_yli_menisi_keikka_siirtyy_toiselle():
    kuskit = [
        _kk_kuski(1, KOTI_LAHELLA, viikkoa_jaljella_min=0),
        _kk_kuski(2, KOTI_KAUKANA, viikkoa_jaljella_min=10 * H),
    ]
    assert _kenelle(kuskit) == 2


def test_optimoija_pehmea_raja_ei_jata_sijoittamatta():
    # Ainoa kuski on jo yli viikkorajan: keikka sijoittuu silti (pehmeä raja).
    assert _kenelle([_kk_kuski(1, KOTI_KAUKANA, viikkoa_jaljella_min=0)]) == 1


def test_pehmea_raja_kuukausikuski():
    c_min = TUNTIHINTA / 60 * 100
    hinta = round(1.5 * c_min) - 1  # span-kerroin 1 snt/min + tämä = ×1,5
    assert _pehmea_raja(_kk_kuski(1, KOTI_LAHELLA), 1) == (8 * H, hinta)
    assert _pehmea_raja(_kk_kuski(1, KOTI_LAHELLA, viikkoa_jaljella_min=2 * H), 1) == (2 * H, hinta)
    assert _pehmea_raja(_kk_kuski(1, KOTI_LAHELLA, viikkoa_jaljella_min=20 * H), 1) == (8 * H, hinta)


@pytest.mark.parametrize("sopimus", [SopimusTyyppi.PAIVA, SopimusTyyppi.TUNTI])
def test_pehmea_raja_paiva_ja_tunti_ennallaan(sopimus):
    kuski = _kk_kuski(1, KOTI_LAHELLA, sopimus=sopimus, viikkoa_jaljella_min=0)
    assert _pehmea_raja(kuski, 33) == (8 * H, 16)


def test_yhteenveto_kertoo_viikkosaldon():
    kuskit = [
        _kk_kuski(1, KOTI_LAHELLA, viikkoa_jaljella_min=4 * H),
        _kk_kuski(2, KOTI_LAHELLA, sopimus=SopimusTyyppi.PAIVA, viikkoa_jaljella_min=0),
    ]
    keikat = [
        KeikkaTulos(tehtava_id=1, paiva_kuski_id=1, nouto_min=6 * H, jatto_min=12 * H),
        KeikkaTulos(tehtava_id=2, paiva_kuski_id=2, nouto_min=6 * H, jatto_min=12 * H),
    ]
    y = {y.paiva_kuski_id: y for y in koosta_kuskien_yhteenveto(keikat, kuskit)}
    assert y[1].viikkoa_jaljella_min == 4 * H
    assert y[1].viikkoylityo_h == pytest.approx(2.0)
    assert y[1].lisakustannus_eur == pytest.approx(2 * TUNTIHINTA * 1.5)
    assert y[2].viikkoa_jaljella_min is None
    assert y[2].viikkoylityo_h == 0.0
    assert y[2].lisakustannus_eur == pytest.approx(8 * TUNTIHINTA)


# ---------------------------------------------------------------------------
# Viikon käytetyt tunnit tietokannasta
# ---------------------------------------------------------------------------

async def _kuski(db, nimi="Kalle", sopimus=SopimusTyyppi.KUUKAUSI) -> Kuski:
    tuotanto = await hae_testituotanto(db, tuntihinta_eur=TUNTIHINTA)
    kuski = Kuski(tuotanto_id=tuotanto.id, nimi=nimi, sopimus=sopimus, koti_lat=60.0, koti_lon=24.0)
    db.add(kuski)
    await db.flush()
    return kuski


async def _paiva(db, pvm: date, vaihto: time | None = None) -> Kuvauspaiva:
    tuotanto = await hae_testituotanto(db)
    olemassa = (
        await db.execute(select(Kuvauspaiva).where(Kuvauspaiva.tuotanto_id == tuotanto.id, Kuvauspaiva.pvm == pvm))
    ).scalar_one_or_none()
    if olemassa is not None:
        return olemassa
    paiva = Kuvauspaiva(tuotanto_id=tuotanto.id, pvm=pvm, call_time=time(8, 0), vuorokausi_vaihtuu=vaihto)
    db.add(paiva)
    await db.flush()
    return paiva


async def _toteutunut(db, kuski: Kuski, pvm: date, alku: time, loppu: time) -> PaivaKuski:
    paiva = await _paiva(db, pvm)
    pk = PaivaKuski(paiva_id=paiva.id, kuski_id=kuski.id, toteutunut_alku=alku, toteutunut_loppu=loppu)
    db.add(pk)
    await db.flush()
    return pk


async def _julkaistu(db, kuski: Kuski, pvm: date, alku: time, loppu: time, vaihto=None) -> None:
    paiva = await _paiva(db, pvm, vaihto)
    pk = PaivaKuski(paiva_id=paiva.id, kuski_id=kuski.id)
    versio = AjolistaVersio(paiva_id=paiva.id, versio_nro=1, julkaistu=True)
    db.add_all([pk, versio])
    await db.flush()
    t = Tehtava(paiva_id=paiva.id, tyyppi=TehtavaTyyppi.HENKILO, nimi="T", mista_osoite="A", mihin_osoite="B")
    db.add(t)
    await db.flush()
    db.add(Keikka(versio_id=versio.id, tehtava_id=t.id, paiva_kuski_id=pk.id,
                  nouto_klo=alku, jatto_klo=loppu, jarjestys=1))
    await db.flush()


async def test_kaytetyt_tunnit_saman_viikon_aiemmista_paivista(client, db_session):
    kalle = await _kuski(db_session)
    pekka = await _kuski(db_session, "Pekka", SopimusTyyppi.PAIVA)
    await _toteutunut(db_session, kalle, MA - timedelta(days=1), time(6, 0), time(18, 0))  # edellinen viikko
    await _toteutunut(db_session, kalle, MA, time(6, 0), time(16, 0))  # 10 h toteutunut
    await _julkaistu(db_session, kalle, MA + timedelta(days=1), time(7, 0), time(16, 0))  # 9 h suunniteltu
    await _julkaistu(db_session, kalle, PE + timedelta(days=1), time(7, 0), time(17, 0))  # myöhemmin, ei mukaan
    await _toteutunut(db_session, pekka, MA, time(6, 0), time(14, 0))
    kohde = await _paiva(db_session, PE)
    await db_session.commit()

    kaytetty = await viikon_kaytetyt_minuutit(db_session, kohde)
    assert kaytetty[kalle.id] == 19 * H
    assert viikkoa_jaljella_min(SopimusTyyppi.KUUKAUSI, kaytetty[kalle.id]) == 18 * H + 30
    assert viikkoa_jaljella_min(pekka.sopimus, kaytetty[pekka.id]) is None


async def test_toteutunut_ohittaa_julkaistun(client, db_session):
    kalle = await _kuski(db_session)
    await _julkaistu(db_session, kalle, MA, time(7, 0), time(16, 0))
    pk = (await db_session.execute(select(PaivaKuski).where(PaivaKuski.kuski_id == kalle.id))).scalar_one()
    pk.toteutunut_alku, pk.toteutunut_loppu = time(6, 0), time(18, 0)
    kohde = await _paiva(db_session, PE)
    await db_session.commit()
    assert (await viikon_kaytetyt_minuutit(db_session, kohde))[kalle.id] == 12 * H


async def test_maanantaina_ei_kaytettyja_tunteja(client, db_session):
    kalle = await _kuski(db_session)
    await _toteutunut(db_session, kalle, MA - timedelta(days=1), time(6, 0), time(18, 0))
    kohde = await _paiva(db_session, MA)
    await db_session.commit()
    assert await viikon_kaytetyt_minuutit(db_session, kohde) == {}


async def test_yon_yli_mennyt_aiempi_paiva_lasketaan_oikein(client, db_session):
    """Y1: aiemman päivän vuoro 18:00–02:00 (vaihto 05:00) on 8 h."""
    kalle = await _kuski(db_session)
    await _julkaistu(db_session, kalle, MA, time(18, 0), time(2, 0), vaihto=time(5, 0))
    await _toteutunut(db_session, kalle, MA + timedelta(days=1), time(19, 0), time(3, 0))  # yli puolenyön
    kohde = await _paiva(db_session, PE)
    await db_session.commit()
    assert (await viikon_kaytetyt_minuutit(db_session, kohde))[kalle.id] == 16 * H


# ---------------------------------------------------------------------------
# Optimointireitti
# ---------------------------------------------------------------------------

async def _kohdepaiva(db, kuski: Kuski, pvm: date = PE, vaihto: time | None = None) -> int:
    """Kohdepäivä: kuski tarjolla ja yksi nouto. Yövuorolla nouto 23:30 ja
    perillä viimeistään 00:30 (vaihto 05:00)."""
    paiva = await _paiva(db, pvm, vaihto)
    auto = Ajoneuvo(tuotanto_id=paiva.tuotanto_id, nimi="Auto", mukavuuspaikat=4)
    db.add(auto)
    await db.flush()
    db.add(PaivaKuski(paiva_id=paiva.id, kuski_id=kuski.id, ajoneuvo_id=auto.id, tarjolla=True))
    db.add(Tehtava(
        paiva_id=paiva.id, tyyppi=TehtavaTyyppi.HENKILO, nimi="Nouto", henkiloita=1,
        mista_osoite="Hotelli", mista_lat=60.01, mista_lon=24.0,
        mihin_osoite="LOC1", mihin_lat=60.02, mihin_lon=24.0,
        nouto_aikaisintaan=time(23, 30) if vaihto else None,
        perilla_viimeistaan=time(0, 30) if vaihto else time(8, 0),
    ))
    await db.commit()
    return paiva.id


async def _optimoi(client, paiva_id: int) -> dict:
    app.dependency_overrides[get_router_client] = lambda: FakeRouterClient()
    try:
        vastaus = await client.post(
            f"/paivat/{paiva_id}/optimoi", json={"aikaraja_s": 1, "skenaariot": False}
        )
    finally:
        del app.dependency_overrides[get_router_client]
    assert vastaus.status_code == 200, vastaus.text
    return vastaus.json()


async def test_optimointi_viikko_taynna_hinta_ja_saldo_vastauksessa(client, db_session):
    kalle = await _kuski(db_session)
    for paiva in range(4):  # ma–to 10 h = 40 h
        await _toteutunut(db_session, kalle, MA + timedelta(days=paiva), time(6, 0), time(16, 0))
    paiva_id = await _kohdepaiva(db_session, kalle)

    data = await _optimoi(client, paiva_id)
    [kuski] = data["kuskit"]
    assert kuski["viikkoa_jaljella_h"] == 0.0
    assert kuski["viikkoylityo_h"] == pytest.approx(kuski["kesto_min"] / 60, abs=0.01)
    assert kuski["lisakustannus_eur"] == pytest.approx(kuski["kesto_min"] / 60 * TUNTIHINTA * 1.5, abs=0.01)
    assert kuski["lisakustannus_eur"] > 0
    assert data["kokonaiskustannus_eur"] == kuski["lisakustannus_eur"]


async def test_optimointi_viikkoa_jaljella_ei_lisakustannusta(client, db_session):
    kalle = await _kuski(db_session)
    await _toteutunut(db_session, kalle, MA, time(6, 0), time(16, 0))
    paiva_id = await _kohdepaiva(db_session, kalle)

    [kuski] = (await _optimoi(client, paiva_id))["kuskit"]
    assert kuski["viikkoa_jaljella_h"] == 27.5
    assert kuski["viikkoylityo_h"] == 0.0
    assert kuski["lisakustannus_eur"] == 0.0


async def test_optimointi_paivapalkkaiselle_ei_viikkosaldoa(client, db_session):
    pekka = await _kuski(db_session, "Pekka", SopimusTyyppi.PAIVA)
    for paiva in range(4):
        await _toteutunut(db_session, pekka, MA + timedelta(days=paiva), time(6, 0), time(16, 0))
    paiva_id = await _kohdepaiva(db_session, pekka)

    [kuski] = (await _optimoi(client, paiva_id))["kuskit"]
    assert kuski["viikkoa_jaljella_h"] is None
    assert kuski["viikkoylityo_h"] is None
    assert kuski["lisakustannus_eur"] == pytest.approx(8 * TUNTIHINTA)


async def test_optimointi_yon_yli_menevalle_paivalle(client, db_session):
    """Y1: kohdepäivä menee yli puolenyön, viikkosaldo lasketaan silti."""
    kalle = await _kuski(db_session)
    for paiva in range(4):
        await _toteutunut(db_session, kalle, MA + timedelta(days=paiva), time(6, 0), time(15, 0))  # 36 h
    paiva_id = await _kohdepaiva(db_session, kalle, vaihto=time(5, 0))

    data = await _optimoi(client, paiva_id)
    assert data["sijoittamatta"] == []
    [kuski] = data["kuskit"]
    assert kuski["viikkoa_jaljella_h"] == 1.5
    assert kuski["viikkoylityo_h"] == 0.0  # lyhyt keikka mahtuu 1,5 tuntiin


def test_kuski_ei_nae_viikkosaldoa():
    vastaus = OptimointiVastaus(
        versio_id=1, versio_nro=1, kokonaiskustannus_eur=30.0, sijoittamatta=[], skenaariot=None,
        taksit=[], taksit_eur=0.0,
        kuskit=[KuskinAjolista(
            paiva_kuski_id=1, nimi="Kalle", sopimus=SopimusTyyppi.KUUKAUSI, vuoro_alku="07:00",
            vuoro_loppu="08:00", kesto_min=60, lisakustannus_eur=30.0,
            viikkoa_jaljella_h=0.0, viikkoylityo_h=1.0, keikat=[],
        )],
    )
    kuski = json.loads(json_vastaus(vastaus, KayttajaRooli.KUSKI, OPTIMOINTIVASTAUS_KUSKILTA_PIILOTETTAVAT).body)
    assert "viikkoa_jaljella_h" not in kuski["kuskit"][0]
    assert "viikkoylityo_h" not in kuski["kuskit"][0]
    koordi = json.loads(json_vastaus(vastaus, KayttajaRooli.KOORDI, OPTIMOINTIVASTAUS_KUSKILTA_PIILOTETTAVAT).body)
    assert koordi["kuskit"][0]["viikkoa_jaljella_h"] == 0.0
    assert koordi["kuskit"][0]["viikkoylityo_h"] == 1.0


async def test_aiemman_paivan_tuntikirjaus_ei_vanhenna_julkaisua(client, db_session):
    """Päätös #67 (lisäehdotus): illan tuntikirjaus ei nosta varoitusta
    loppuviikon julkaistuille ajolistoille."""
    kalle = await _kuski(db_session)
    aiempi = await _toteutunut(db_session, kalle, MA, time(6, 0), time(14, 0))
    paiva_id = await _kohdepaiva(db_session, kalle)
    data = await _optimoi(client, paiva_id)
    assert (await client.post(f"/versiot/{data['versio_id']}/julkaise")).status_code == 200

    aiempi.toteutunut_loppu = time(18, 0)
    await db_session.commit()
    tila = (await client.get(f"/paivat/{paiva_id}/optimointi")).json()
    assert tila["vanhentunut"] is False


def test_korjausehdotuksen_kuski_saa_viikkosaldon():
    """R: korjausehdotukset käyttävät samaa viikkosaldoa kuin optimointi."""
    tuotanto = Tuotanto(id=1, nimi="T", tuntihinta_eur=TUNTIHINTA)
    paiva = Kuvauspaiva(id=1, tuotanto_id=1, pvm=PE, call_time=time(8, 0))
    auto = Ajoneuvo(id=1, tuotanto_id=1, nimi="Auto", mukavuuspaikat=4)
    kk = Kuski(id=1, tuotanto_id=1, nimi="K", sopimus=SopimusTyyppi.KUUKAUSI, koti_lat=60.0,
               koti_lon=24.0, pickup_bufferi_min=0)
    pv = Kuski(id=2, tuotanto_id=1, nimi="P", sopimus=SopimusTyyppi.PAIVA, koti_lat=60.0,
               koti_lon=24.0, pickup_bufferi_min=0)
    assert _kuski_rivi(1, kk, auto, tuotanto, paiva, viikolla_kaytetty_min=30 * H).viikkoa_jaljella_min == 7 * H + 30
    assert _kuski_rivi(1, kk, auto, tuotanto, paiva).viikkoa_jaljella_min == 37 * H + 30
    assert _kuski_rivi(2, pv, auto, tuotanto, paiva, viikolla_kaytetty_min=30 * H).viikkoa_jaljella_min is None
