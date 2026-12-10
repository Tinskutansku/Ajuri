"""ROADMAP R1: POST /versiot/{id}/korjausehdotukset.

Synteettinen päivä: kaksi kolmen hengen noutoa eri hotelleista samaan
lokaatioon, molempien perillä 7:55-8:00. Yhteen neljän paikan autoon
mahtuu vain yksi kerrallaan, eikä yksi kuski ehdi molempiin (FakeRouterClient:
jokainen väli 5 min). Päivän ainoalla tarjolla olevalla kuskilla toinen
nouto jää siis sijoittamatta, ja toinen kuski korjaa sen.

Versio luodaan suoraan kantaan (yksi keikka Nouto 1:lle), jotta testi ei
riipu pääoptimoinnin satunnaisuudesta.
"""

from datetime import date, time

import pytest
from sqlalchemy import func, select

from app.config import settings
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
)
from app.routers import korjausehdotukset as korjaus_router
from app.services.korjausehdotukset import Ehdokas, arvioi_ehdokkaat
from app.services.laskenta import paivan_lukko
from app.services.optimoija import KuskiRow, OptimointiParametrit, TehtavaRow
from app.services.router_client import get_router_client
from tests.apu_tuotanto import hae_testituotanto
from tests.test_optimointi_router import FakeRouterClient

PVM = date(2026, 9, 15)


@pytest.fixture(autouse=True)
def _nopea_ja_feikkireititin(monkeypatch):
    # Yksi sekunti per ehdokas riittää näin pienelle päivälle.
    monkeypatch.setattr(korjaus_router, "KORJAUS_AIKARAJA_S", 1)
    app.dependency_overrides[get_router_client] = lambda: FakeRouterClient()
    yield
    app.dependency_overrides.pop(get_router_client, None)


async def _paiva(db_session, *, molemmat_sijoitettu: bool = False) -> dict:
    tuotanto = await hae_testituotanto(db_session, tuntihinta_eur=20.0)
    paiva = Kuvauspaiva(tuotanto_id=tuotanto.id, pvm=PVM, call_time=time(8, 0))
    kuski_a = Kuski(
        tuotanto_id=tuotanto.id, nimi="Kuski A", sopimus=SopimusTyyppi.KUUKAUSI,
        koti_lat=60.0, koti_lon=24.0,
    )
    auto_a = Ajoneuvo(tuotanto_id=tuotanto.id, nimi="Auto A", mukavuuspaikat=4)
    db_session.add_all([paiva, kuski_a, auto_a])
    await db_session.flush()
    pk_a = PaivaKuski(paiva_id=paiva.id, kuski_id=kuski_a.id, ajoneuvo_id=auto_a.id, tarjolla=True)
    db_session.add(pk_a)

    tehtavat = []
    for nro, lat in ((1, 60.01), (2, 60.03)):
        tehtavat.append(
            Tehtava(
                paiva_id=paiva.id, tyyppi=TehtavaTyyppi.HENKILO, nimi=f"Nouto {nro}",
                henkiloita=3, mista_osoite=f"Hotelli {nro}", mista_lat=lat, mista_lon=24.0,
                mihin_osoite="LOC1", mihin_lat=60.02, mihin_lon=24.0,
                perilla_aikaisintaan=time(7, 55), perilla_viimeistaan=time(8, 0),
            )
        )
    db_session.add_all(tehtavat)
    versio = AjolistaVersio(paiva_id=paiva.id, versio_nro=1, kokonaiskustannus_eur=0.0)
    db_session.add(versio)
    await db_session.flush()

    sijoitetut = tehtavat if molemmat_sijoitettu else tehtavat[:1]
    for jarjestys, teht in enumerate(sijoitetut, start=1):
        db_session.add(
            Keikka(
                versio_id=versio.id, tehtava_id=teht.id, paiva_kuski_id=pk_a.id,
                nouto_klo=time(7, 50), jatto_klo=time(7, 55), jarjestys=jarjestys,
            )
        )
    await db_session.commit()
    return {
        "tuotanto": tuotanto.id, "paiva": paiva.id, "versio": versio.id,
        "auto_a": auto_a.id, "pk_a": pk_a.id,
    }


async def _lisaa_paivan_kuski_pois_tarjolta(db_session, d: dict) -> tuple[int, int]:
    """Kuski B on päivällä omalla autollaan, mutta tarjolla=false."""
    kuski_b = Kuski(
        tuotanto_id=d["tuotanto"], nimi="Kuski B", sopimus=SopimusTyyppi.KUUKAUSI,
        koti_lat=60.0, koti_lon=24.1,
    )
    auto_b = Ajoneuvo(tuotanto_id=d["tuotanto"], nimi="Auto B", mukavuuspaikat=4)
    db_session.add_all([kuski_b, auto_b])
    await db_session.flush()
    pk_b = PaivaKuski(paiva_id=d["paiva"], kuski_id=kuski_b.id, ajoneuvo_id=auto_b.id, tarjolla=False)
    db_session.add(pk_b)
    await db_session.commit()
    return kuski_b.id, pk_b.id


async def _lisaa_rekisterin_kuski(db_session, d: dict, *, sopimus=SopimusTyyppi.TUNTI) -> int:
    kalle = Kuski(
        tuotanto_id=d["tuotanto"], nimi="Kalle", sopimus=sopimus, tuntihinta_eur=25.0,
        koti_lat=60.0, koti_lon=24.2,
    )
    db_session.add(kalle)
    await db_session.commit()
    return kalle.id


async def _pyyda(client, versio_id: int):
    return await client.post(f"/versiot/{versio_id}/korjausehdotukset")


async def test_ehdotukset_loytyvat_eniten_sijoitettuja_ja_halvin_ensin(client, db_session):
    d = await _paiva(db_session)
    kuski_b, pk_b = await _lisaa_paivan_kuski_pois_tarjolta(db_session, d)
    kalle = await _lisaa_rekisterin_kuski(db_session, d)
    # Vapaita autoja kaksi: valitaan se, jossa on eniten paikkoja.
    pikku = Ajoneuvo(tuotanto_id=d["tuotanto"], nimi="Pikkuauto", mukavuuspaikat=3)
    pakettiauto = Ajoneuvo(tuotanto_id=d["tuotanto"], nimi="Pakettiauto", mukavuuspaikat=7)
    db_session.add_all([pikku, pakettiauto])
    await db_session.commit()

    vastaus = await _pyyda(client, d["versio"])

    assert vastaus.status_code == 200, vastaus.text
    data = vastaus.json()
    assert data["sijoittamatta"] == 1
    assert data["kokonaiskustannus_eur"] == 0.0
    assert data["hylatyt"] == []
    ehdotukset = data["ehdotukset"]
    assert [e["kuski_id"] for e in ehdotukset] == [kuski_b, kalle]

    b, k = ehdotukset
    # Kuukausipalkkainen B: lyhyt päivä ei maksa lisää.
    assert b["toimenpide"] == "tarjolle"
    assert b["paiva_kuski_id"] == pk_b
    assert b["sijoitettuja"] == 1
    assert b["sijoittamatta_jaa"] == 0
    assert [s["nimi"] for s in b["sijoitetut"]] == ["Nouto 2"]
    assert b["lisakustannus_eur"] == 0.0
    # Tuntipalkkainen Kalle: 4 h minimi x 25 €.
    assert k["toimenpide"] == "lisaa_paivaan"
    assert k["paiva_kuski_id"] is None
    assert k["ajoneuvo_id"] == pakettiauto.id
    assert k["ajoneuvo_nimi"] == "Pakettiauto"
    assert k["sijoitettuja"] == 1
    assert k["lisakustannus_eur"] == 100.0
    assert k["kokonaiskustannus_eur"] == 100.0

    # Ei tallenna mitään.
    db_session.expire_all()
    assert (await db_session.get(PaivaKuski, pk_b)).tarjolla is False
    versioita = await db_session.scalar(
        select(func.count()).select_from(AjolistaVersio).where(AjolistaVersio.paiva_id == d["paiva"])
    )
    assert versioita == 1
    paivan_kuskeja = await db_session.scalar(
        select(func.count()).select_from(PaivaKuski).where(PaivaKuski.paiva_id == d["paiva"])
    )
    assert paivan_kuskeja == 2


async def test_ei_ehdokkaita_tyhja_lista(client, db_session):
    d = await _paiva(db_session)

    vastaus = await _pyyda(client, d["versio"])

    assert vastaus.status_code == 200, vastaus.text
    data = vastaus.json()
    assert data["sijoittamatta"] == 1
    assert data["ehdotukset"] == []
    assert data["hylatyt"] == []


async def test_rekisterin_kuski_ilman_vapaata_autoa_jaa_pois_syyn_kanssa(client, db_session):
    d = await _paiva(db_session)
    kalle = await _lisaa_rekisterin_kuski(db_session, d)
    # Ainoat muut autot: osaston auto ja auto, jonka autolistan jakso on
    # päättynyt ennen päivää. Auto A on päivän kuskin.
    db_session.add_all([
        Ajoneuvo(tuotanto_id=d["tuotanto"], nimi="Puvustuksen auto", osasto="Puvustus", mukavuuspaikat=4),
        Ajoneuvo(
            tuotanto_id=d["tuotanto"], nimi="Palautettu auto", mukavuuspaikat=4,
            kaytossa_alkaen=date(2026, 8, 1), kaytossa_asti=date(2026, 9, 14),
        ),
        Ajoneuvo(
            tuotanto_id=d["tuotanto"], nimi="Tuleva auto", mukavuuspaikat=4,
            kaytossa_alkaen=date(2026, 9, 16),
        ),
    ])
    await db_session.commit()

    vastaus = await _pyyda(client, d["versio"])

    assert vastaus.status_code == 200, vastaus.text
    data = vastaus.json()
    assert data["ehdotukset"] == []
    assert len(data["hylatyt"]) == 1
    hylatty = data["hylatyt"][0]
    assert hylatty["kuski_id"] == kalle
    assert hylatty["nimi"] == "Kalle"
    assert "ajoneuvo" in hylatty["syy"].lower()


async def test_ehdokas_ilman_koti_koordinaatteja_jaa_pois(client, db_session):
    d = await _paiva(db_session)
    db_session.add_all([
        Kuski(tuotanto_id=d["tuotanto"], nimi="Osoitteeton", sopimus=SopimusTyyppi.TUNTI),
        Ajoneuvo(tuotanto_id=d["tuotanto"], nimi="Vapaa auto", mukavuuspaikat=4),
    ])
    await db_session.commit()

    data = (await _pyyda(client, d["versio"])).json()

    assert data["ehdotukset"] == []
    assert [h["nimi"] for h in data["hylatyt"]] == ["Osoitteeton"]
    assert "koordinaat" in data["hylatyt"][0]["syy"]


async def test_kaikki_jo_sijoitettu_tyhja_lista(client, db_session):
    d = await _paiva(db_session, molemmat_sijoitettu=True)
    await _lisaa_rekisterin_kuski(db_session, d)

    vastaus = await _pyyda(client, d["versio"])

    assert vastaus.status_code == 200, vastaus.text
    data = vastaus.json()
    assert data["sijoittamatta"] == 0
    assert data["ehdotukset"] == []


async def test_passiivinen_rekisterin_kuski_ei_ole_ehdokas(client, db_session):
    d = await _paiva(db_session)
    kalle_id = await _lisaa_rekisterin_kuski(db_session, d)
    kalle = await db_session.get(Kuski, kalle_id)
    kalle.aktiivinen = False
    db_session.add(Ajoneuvo(tuotanto_id=d["tuotanto"], nimi="Vapaa auto", mukavuuspaikat=4))
    await db_session.commit()

    data = (await _pyyda(client, d["versio"])).json()

    assert data["ehdotukset"] == []
    assert data["hylatyt"] == []


async def test_kuski_saa_403(client, db_session, kuski_otsakkeet):
    d = await _paiva(db_session)
    vastaus = await client.post(
        f"/versiot/{d['versio']}/korjausehdotukset", headers=kuski_otsakkeet
    )
    assert vastaus.status_code == 403


async def test_koordi_saa_ehdotukset(client, db_session, koordi_otsakkeet):
    d = await _paiva(db_session)
    vastaus = await client.post(
        f"/versiot/{d['versio']}/korjausehdotukset", headers=koordi_otsakkeet
    )
    assert vastaus.status_code == 200, vastaus.text


async def test_tuntematon_versio_404(client):
    assert (await _pyyda(client, 999999)).status_code == 404


async def test_kesken_olevan_optimoinnin_aikana_409(client, db_session):
    d = await _paiva(db_session)
    async with paivan_lukko(d["paiva"]):
        vastaus = await _pyyda(client, d["versio"])
    assert vastaus.status_code == 409


async def test_pyyntoraja_sama_kuin_optimoinnilla(client, monkeypatch):
    monkeypatch.setattr(settings, "rajoitus_optimointi", "1/minute")
    assert (await _pyyda(client, 999999)).status_code == 404
    assert (await _pyyda(client, 999999)).status_code == 429


# --- Palvelufunktio suoraan: enintään 3 ehdotusta ---------------------------


def _matriisi(pisteet):
    return {(a, b): (300, 1000.0) for a in pisteet for b in pisteet if a != b}


def _kuski(id_: int, sopimus: SopimusTyyppi, lon: float) -> KuskiRow:
    return KuskiRow(
        paiva_kuski_id=id_, kuski_id=id_, nimi=f"K{id_}", sopimus=sopimus,
        tuntihinta=20.0, paikkoja=4, aloitus=(60.0, lon),
    )


def test_enintaan_kolme_ehdotusta_jarjestyksessa():
    tehtavat = [
        TehtavaRow(
            id=nro, nimi=f"Nouto {nro}", mista=(60.0 + nro / 100, 24.0), mihin=(60.5, 24.0),
            henkiloita=3, perilla_aikaisintaan=7 * 60 + 55, perilla_viimeistaan=8 * 60,
        )
        for nro in (1, 2)
    ]
    kuskit = [_kuski(1, SopimusTyyppi.KUUKAUSI, 24.0)]
    ehdokkaat = [
        Ehdokas(kuski=_kuski(id_, sopimus, 24.0 + id_ / 10), ajoneuvo_id=id_,
                ajoneuvo_nimi=f"Auto {id_}", toimenpide="lisaa_paivaan")
        for id_, sopimus in (
            (11, SopimusTyyppi.TUNTI),
            (12, SopimusTyyppi.PAIVA),
            (13, SopimusTyyppi.KUUKAUSI),
            (14, SopimusTyyppi.TUNTI),
        )
    ]
    pisteet = [k.aloitus for k in kuskit] + [e.kuski.aloitus for e in ehdokkaat]
    for t in tehtavat:
        pisteet += [t.mista, t.mihin]

    ehdotukset = arvioi_ehdokkaat(
        tehtavat, kuskit, ehdokkaat, _matriisi(pisteet), OptimointiParametrit(),
        sijoittamatta_nyt=[2], kustannus_nyt=0.0, aikaraja_s=1,
    )

    assert len(ehdotukset) == 3
    # Kuukausi (0 €), tunti (4 h x 20 € = 80 €), päivä (8 h x 20 € = 160 €);
    # kahdesta tuntikuskista pienempi id.
    assert [e.ehdokas.kuski.kuski_id for e in ehdotukset] == [13, 11, 14]
    assert [e.lisakustannus_eur for e in ehdotukset] == [0.0, 80.0, 80.0]
    assert all(e.sijoitettuja == 1 for e in ehdotukset)


def test_ei_sijoittamattomia_ei_ratkaista():
    assert arvioi_ehdokkaat([], [], [], {}, OptimointiParametrit(), [], 0.0, aikaraja_s=1) == []
