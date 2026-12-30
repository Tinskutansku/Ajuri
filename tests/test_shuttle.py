"""ROADMAP W2: shuttle-valmiusikkunat.

Tanjan päätös issuessa #84 (vaihtoehto A, kohdat 1–5): shuttle on tehtävä
tyypillä `shuttle`. Optimoija käsittelee sen kiinteänä, kuskille
lukittuna keikkana, joka varaa auton koko ikkunaksi (yksin, 0 henkilöä).
Shuttle lasketaan kuskin vuoroon, ja sen pudottaminen maksaa haussa
enemmän kuin tavallisen tehtävän. Korjausehdotukset ja taksi ohittavat
shuttlen.
"""

from datetime import date, time

import pytest

from app.main import app
from app.models import (
    Ajoneuvo,
    KayttajaRooli,
    Kuski,
    Kuvauspaiva,
    PaivaKuski,
    SopimusTyyppi,
    Tehtava,
    TehtavaTyyppi,
)
from app.services.optimoija import (
    KuskiRow,
    OptimointiParametrit,
    TehtavaRow,
    analysoi_sijoittamattomat,
    koosta_kuskien_yhteenveto,
    ratkaise,
)
from app.services.router_client import get_router_client
from tests.apu_tuotanto import hae_testituotanto
from tests.test_optimoija import AJOAIKA, JATTOPISTE, KOTI, NOUTOPISTE
from tests.test_optimointi_router import FakeRouterClient

PARAMS = OptimointiParametrit(aikaraja_s=2)
BASECAMP = NOUTOPISTE
LOC1 = JATTOPISTE


def _kuski(n: int) -> KuskiRow:
    return KuskiRow(
        paiva_kuski_id=n, kuski_id=n, nimi=f"Kuski {n}", sopimus=SopimusTyyppi.KUUKAUSI,
        tuntihinta=20.0, paikkoja=4, aloitus=KOTI,
    )


def _shuttle(alku: int, loppu: int, kuski_id: int = 1, tid: int = 100) -> TehtavaRow:
    """Kuten app/routers/optimointi.py rakentaa shuttlen rivin."""
    return TehtavaRow(
        id=tid, nimi="SHUTTLE Basecamp ↔ LOC 1", mista=BASECAMP, mihin=LOC1, henkiloita=0,
        nouto_aikaisintaan=alku, nouto_viimeistaan=alku,
        perilla_aikaisintaan=loppu, perilla_viimeistaan=loppu,
        lukittu_kuski_id=kuski_id, yksin=True, shuttle=True,
    )


def _keikka(tid: int, nouto: int, mista=BASECAMP, mihin=KOTI) -> TehtavaRow:
    return TehtavaRow(
        id=tid, nimi=f"Keikka {tid}", mista=mista, mihin=mihin, henkiloita=1,
        nouto_aikaisintaan=nouto, nouto_viimeistaan=nouto,
    )


def _kuski_by_tehtava(tulos) -> dict[int, int]:
    return {k.tehtava_id: k.paiva_kuski_id for k in tulos.keikat}


# ---------------------------------------------------------------------------
# Optimoija
# ---------------------------------------------------------------------------


def test_ikkunan_sisaan_osuva_keikka_siirtyy_toiselle_kuskille():
    """Issuen #84 kokeilu: Kuski 1 shuttlessa 06–10, keikka klo 7."""
    tulos = ratkaise(
        [_shuttle(6 * 60, 10 * 60), _keikka(1, 7 * 60)], [_kuski(1), _kuski(2)], AJOAIKA, PARAMS
    )
    assert tulos.sijoittamatta == []
    assert _kuski_by_tehtava(tulos) == {100: 1, 1: 2}
    shuttle = next(k for k in tulos.keikat if k.tehtava_id == 100)
    assert (shuttle.nouto_min, shuttle.jatto_min) == (6 * 60, 10 * 60)


def test_shuttle_ei_vaistya_ikkunan_sisaisen_keikan_tielta():
    """Ainoalla kuskilla on shuttle: klo 7 keikka jää sijoittamatta eikä
    shuttle (suurempi pudotussakko)."""
    tulos = ratkaise([_shuttle(6 * 60, 10 * 60), _keikka(1, 7 * 60)], [_kuski(1)], AJOAIKA, PARAMS)
    assert tulos.sijoittamatta == [1]
    assert _kuski_by_tehtava(tulos) == {100: 1}


def test_ikkunan_jalkeinen_keikka_alkaa_shuttlen_paatepisteesta():
    """Klo 10:05 keikka LOC 1:ltä: kuski on shuttlen jälkeen jo LOC 1:llä,
    joten ehtii, vaikka ajo kotoa kestäisi 10 min."""
    tulos = ratkaise(
        [_shuttle(6 * 60, 10 * 60), _keikka(1, 10 * 60 + 5, mista=LOC1)],
        [_kuski(1)], AJOAIKA, PARAMS,
    )
    assert tulos.sijoittamatta == []
    assert _kuski_by_tehtava(tulos) == {100: 1, 1: 1}


def test_ikkunaa_edeltava_keikka_mahtuu_jos_kuski_ehtii_alkuun():
    # Nouto 05:00 basecampilta kotiin (5 min), kotoa basecampille (5 min) 06:00.
    tulos = ratkaise([_shuttle(6 * 60, 10 * 60), _keikka(1, 5 * 60)], [_kuski(1)], AJOAIKA, PARAMS)
    assert tulos.sijoittamatta == []
    # Klo 05:55 keikka ei ehdi: perillä 06:00, mutta shuttle alkaa basecampilta 06:00.
    tulos = ratkaise(
        [_shuttle(6 * 60, 10 * 60), _keikka(1, 5 * 60 + 55)], [_kuski(1)], AJOAIKA, PARAMS
    )
    assert tulos.sijoittamatta == [1]


def test_shuttle_lasketaan_kuskin_vuoroon():
    kuskit = [_kuski(1)]
    tulos = ratkaise([_shuttle(6 * 60, 10 * 60)], kuskit, AJOAIKA, PARAMS)
    yhteenveto = koosta_kuskien_yhteenveto(tulos.keikat, kuskit)
    assert len(yhteenveto) == 1
    assert (yhteenveto[0].alku_min, yhteenveto[0].loppu_min) == (6 * 60, 10 * 60)
    assert yhteenveto[0].kesto_min == 4 * 60


def test_yon_yli_menevä_shuttle_varaa_kuskin_puolenyon_yli():
    """Y1: 23:00–03:00 on minuutteina 1380–1620. Klo 01:00 keikka ei mahdu,
    03:05 mahtuu."""
    shuttle = _shuttle(23 * 60, 27 * 60)
    params = OptimointiParametrit(aikaraja_s=2, oletus_nouto_viimeistaan_min=30 * 60)
    tulos = ratkaise([shuttle, _keikka(1, 25 * 60)], [_kuski(1)], AJOAIKA, params)
    assert tulos.sijoittamatta == [1]
    tulos = ratkaise([shuttle, _keikka(1, 27 * 60 + 5, mista=LOC1)], [_kuski(1)], AJOAIKA, params)
    assert tulos.sijoittamatta == []
    yhteenveto = koosta_kuskien_yhteenveto(tulos.keikat, [_kuski(1)])
    assert yhteenveto[0].alku_min == 23 * 60
    assert yhteenveto[0].kesto_min >= 4 * 60


def test_syy_kun_shuttlen_kuski_ei_ole_tarjolla():
    shuttle = _shuttle(6 * 60, 10 * 60, kuski_id=9)
    tulos = ratkaise([shuttle], [_kuski(1)], AJOAIKA, PARAMS)
    assert tulos.sijoittamatta == [100]
    syyt = analysoi_sijoittamattomat([100], [shuttle], [_kuski(1)], AJOAIKA, PARAMS)
    assert syyt[0]["syy"] == "shuttle_ei_mahdu"
    assert "ei ole tarjolla" in syyt[0]["selite"]


def test_syy_kun_shuttle_ei_mahdu_kuskin_vuoroon():
    shuttle = _shuttle(6 * 60, 10 * 60)
    kuski = _kuski(1)
    kuski.vuoro_viimeistaan = 9 * 60
    tulos = ratkaise([shuttle], [kuski], AJOAIKA, PARAMS)
    assert tulos.sijoittamatta == [100]
    syyt = analysoi_sijoittamattomat([100], [shuttle], [kuski], AJOAIKA, PARAMS)
    assert syyt[0]["syy"] == "shuttle_ei_mahdu"
    assert "vuoro" in syyt[0]["selite"]


# ---------------------------------------------------------------------------
# API: tallennus ja validointi
# ---------------------------------------------------------------------------


async def _seed(db_session) -> dict:
    """Päivä, kaksi kuukausikuskia tarjolla (Shuttle-Sami, Kaisa) ja yksi
    tavallinen tehtävä klo 7 basecampilta."""
    tuotanto = await hae_testituotanto(db_session, tuntihinta_eur=20.0)
    paiva = Kuvauspaiva(
        tuotanto_id=tuotanto.id, pvm=date(2026, 7, 10), call_time=time(8, 0)
    )
    sami = Kuski(
        tuotanto_id=tuotanto.id, nimi="Shuttle-Sami", sopimus=SopimusTyyppi.KUUKAUSI,
        koti_lat=60.0, koti_lon=24.0,
    )
    kaisa = Kuski(
        tuotanto_id=tuotanto.id, nimi="Kaisa", sopimus=SopimusTyyppi.KUUKAUSI,
        koti_lat=60.0, koti_lon=24.1,
    )
    auto_1 = Ajoneuvo(tuotanto_id=tuotanto.id, nimi="Van 1", mukavuuspaikat=7, max_paikat=8)
    auto_2 = Ajoneuvo(tuotanto_id=tuotanto.id, nimi="Van 2", mukavuuspaikat=7, max_paikat=8)
    db_session.add_all([paiva, sami, kaisa, auto_1, auto_2])
    await db_session.flush()
    pk_sami = PaivaKuski(paiva_id=paiva.id, kuski_id=sami.id, ajoneuvo_id=auto_1.id, tarjolla=True)
    pk_kaisa = PaivaKuski(
        paiva_id=paiva.id, kuski_id=kaisa.id, ajoneuvo_id=auto_2.id, tarjolla=True
    )
    keikka = Tehtava(
        paiva_id=paiva.id, tyyppi=TehtavaTyyppi.HENKILO, nimi="Näyttelijä klo 7",
        henkiloita=1, mista_osoite="Basecamp", mista_lat=60.01, mista_lon=24.0,
        mihin_osoite="LOC 2", mihin_lat=60.03, mihin_lon=24.0,
        nouto_aikaisintaan=time(7, 0), nouto_viimeistaan=time(7, 0),
    )
    db_session.add_all([pk_sami, pk_kaisa, keikka])
    await db_session.commit()
    return {
        "paiva": paiva.id, "sami": sami.id, "kaisa": kaisa.id,
        "pk_sami": pk_sami.id, "pk_kaisa": pk_kaisa.id, "keikka": keikka.id,
    }


def _shuttle_runko(ids: dict, **muutokset) -> dict:
    runko = {
        "paiva_id": ids["paiva"],
        "tyyppi": "shuttle",
        "nimi": "SHUTTLE Basecamp ↔ LOC 1",
        "henkiloita": 0,
        "mista_osoite": "Basecamp", "mista_lat": 60.01, "mista_lon": 24.0,
        "mihin_osoite": "LOC 1", "mihin_lat": 60.02, "mihin_lon": 24.0,
        "nouto_aikaisintaan": "06:00:00",
        "perilla_viimeistaan": "10:00:00",
        "lukittu_kuski_id": ids["sami"],
        "huomiot": "15 min välein",
    }
    runko.update(muutokset)
    return runko


async def test_shuttle_tallentuu_kiinteana_ja_yksin(client, db_session):
    ids = await _seed(db_session)
    vastaus = await client.post("/tehtavat", json=_shuttle_runko(ids))
    assert vastaus.status_code == 201, vastaus.text
    data = vastaus.json()
    assert data["tyyppi"] == "shuttle"
    assert data["nouto_aikaisintaan"] == data["nouto_viimeistaan"] == "06:00:00"
    assert data["perilla_aikaisintaan"] == data["perilla_viimeistaan"] == "10:00:00"
    assert data["yksin"] is True
    assert data["henkiloita"] == 0

    haettu = await client.get(f"/tehtavat/{data['id']}")
    assert haettu.status_code == 200
    assert haettu.json()["tyyppi"] == "shuttle"


@pytest.mark.parametrize(
    "muutokset, virhe",
    [
        ({"lukittu_kuski_id": None}, "lukittu_kuski_id"),
        ({"nouto_aikaisintaan": None}, "nouto_aikaisintaan"),
        ({"perilla_viimeistaan": None}, "perilla_viimeistaan"),
        ({"henkiloita": 1}, "henkilömäärä"),
        ({"taksilla": True}, "taksilla"),
        ({"nouto_aikaisintaan": "10:00:00", "perilla_viimeistaan": "06:00:00"}, "alun jälkeen"),
        ({"perilla_viimeistaan": "06:00:00"}, "alun jälkeen"),
    ],
)
async def test_virheellinen_shuttle_on_422(client, db_session, muutokset, virhe):
    ids = await _seed(db_session)
    vastaus = await client.post("/tehtavat", json=_shuttle_runko(ids, **muutokset))
    assert vastaus.status_code == 422
    assert virhe in vastaus.text


async def test_shuttlen_muokkaus_validoidaan_myos_putissa(client, db_session):
    ids = await _seed(db_session)
    luotu = (await client.post("/tehtavat", json=_shuttle_runko(ids))).json()
    vastaus = await client.put(
        f"/tehtavat/{luotu['id']}", json=_shuttle_runko(ids, lukittu_kuski_id=None)
    )
    assert vastaus.status_code == 422
    vastaus = await client.put(
        f"/tehtavat/{luotu['id']}", json=_shuttle_runko(ids, perilla_viimeistaan="11:00:00")
    )
    assert vastaus.status_code == 200, vastaus.text
    assert vastaus.json()["perilla_aikaisintaan"] == "11:00:00"


async def test_yon_yli_shuttle_vaatii_vuorokauden_vaihdon(client, db_session):
    ids = await _seed(db_session)
    yo = {"nouto_aikaisintaan": "23:00:00", "perilla_viimeistaan": "03:00:00"}
    vastaus = await client.post("/tehtavat", json=_shuttle_runko(ids, **yo))
    assert vastaus.status_code == 422
    assert "vuorokauden vaihto" in vastaus.text

    paiva = await db_session.get(Kuvauspaiva, ids["paiva"])
    paiva.vuorokausi_vaihtuu = time(5, 0)
    await db_session.commit()
    vastaus = await client.post("/tehtavat", json=_shuttle_runko(ids, **yo))
    assert vastaus.status_code == 201, vastaus.text


async def test_tavallinen_tehtava_ennallaan(client, db_session):
    """Validointi koskee vain shuttlea: tavallisen tehtävän ikkunaa ei
    muuteta eikä lukittua kuskia vaadita."""
    ids = await _seed(db_session)
    runko = _shuttle_runko(
        ids, tyyppi="henkilo", henkiloita=1, lukittu_kuski_id=None,
        nouto_viimeistaan="06:30:00",
    )
    vastaus = await client.post("/tehtavat", json=runko)
    assert vastaus.status_code == 201, vastaus.text
    data = vastaus.json()
    assert data["nouto_viimeistaan"] == "06:30:00"
    assert data["perilla_aikaisintaan"] is None
    assert data["yksin"] is False


# ---------------------------------------------------------------------------
# API: optimointi, korjausehdotukset, vanhentuminen, KUSKI
# ---------------------------------------------------------------------------


@pytest.fixture
def feikki_reititin():
    app.dependency_overrides[get_router_client] = lambda: FakeRouterClient()
    yield
    del app.dependency_overrides[get_router_client]


async def _optimoi(client, paiva_id: int) -> dict:
    vastaus = await client.post(
        f"/paivat/{paiva_id}/optimoi", json={"aikaraja_s": 1, "skenaariot": False}
    )
    assert vastaus.status_code == 200, vastaus.text
    return vastaus.json()


async def test_optimointi_varaa_shuttlen_kuskin(client, db_session, feikki_reititin):
    ids = await _seed(db_session)
    shuttle = (await client.post("/tehtavat", json=_shuttle_runko(ids))).json()

    tulos = await _optimoi(client, ids["paiva"])
    assert tulos["sijoittamatta"] == []
    kuskit = {k["nimi"]: k for k in tulos["kuskit"]}
    sami = kuskit["Shuttle-Sami"]
    assert [kk["tehtava_id"] for kk in sami["keikat"]] == [shuttle["id"]]
    assert (sami["vuoro_alku"], sami["vuoro_loppu"]) == ("06:00", "10:00")
    assert sami["kesto_min"] == 240
    assert [kk["tehtava_id"] for kk in kuskit["Kaisa"]["keikat"]] == [ids["keikka"]]


async def test_sijoittamaton_shuttle_ei_saa_korjausehdotusta(client, db_session, feikki_reititin):
    ids = await _seed(db_session)
    await client.post("/tehtavat", json=_shuttle_runko(ids))
    sami = await db_session.get(PaivaKuski, ids["pk_sami"])
    sami.tarjolla = False
    await db_session.commit()

    tulos = await _optimoi(client, ids["paiva"])
    assert [s["syy"] for s in tulos["sijoittamatta"]] == ["shuttle_ei_mahdu"]

    vastaus = await client.post(f"/versiot/{tulos['versio_id']}/korjausehdotukset")
    assert vastaus.status_code == 200, vastaus.text
    assert vastaus.json()["sijoittamatta"] == 0
    assert vastaus.json()["ehdotukset"] == []


async def test_shuttlen_muutos_vanhentaa_julkaistun_ajolistan(client, db_session, feikki_reititin):
    ids = await _seed(db_session)
    shuttle = (await client.post("/tehtavat", json=_shuttle_runko(ids))).json()
    versio = await _optimoi(client, ids["paiva"])
    vastaus = await client.post(f"/versiot/{versio['versio_id']}/julkaise")
    assert vastaus.status_code == 200, vastaus.text

    async def _syyt():
        tila = await client.get(f"/paivat/{ids['paiva']}/optimointi")
        assert tila.status_code == 200, tila.text
        return tila.json()["vanhentunut_syyt"]

    assert await _syyt() == []
    await client.put(
        f"/tehtavat/{shuttle['id']}", json=_shuttle_runko(ids, perilla_viimeistaan="11:00:00")
    )
    assert len(await _syyt()) == 1


async def test_kuski_nakee_oman_shuttlensa(client, db_session, kirjaudu, feikki_reititin):
    ids = await _seed(db_session)
    shuttle = (await client.post("/tehtavat", json=_shuttle_runko(ids))).json()
    versio = await _optimoi(client, ids["paiva"])
    await client.post(f"/versiot/{versio['versio_id']}/julkaise")

    sami = await kirjaudu(KayttajaRooli.KUSKI, kuski_id=ids["sami"])
    vastaus = await client.get("/tehtavat", params={"paiva_id": ids["paiva"]}, headers=sami)
    assert vastaus.status_code == 200, vastaus.text
    assert [t["id"] for t in vastaus.json()] == [shuttle["id"]]
    # W3: kuskin näkymä tunnistaa shuttlen tehtävän tyypistä ja näyttää
    # päätepisteet ja huomiot (vuoroväli).
    oma = vastaus.json()[0]
    assert oma["tyyppi"] == "shuttle"
    assert (oma["nouto_aikaisintaan"], oma["perilla_viimeistaan"]) == (
        shuttle["nouto_aikaisintaan"],
        shuttle["perilla_viimeistaan"],
    )
    assert oma["mista_osoite"] and oma["mihin_osoite"]

    kaisa = await kirjaudu(KayttajaRooli.KUSKI, kuski_id=ids["kaisa"])
    vastaus = await client.get("/tehtavat", params={"paiva_id": ids["paiva"]}, headers=kaisa)
    assert [t["id"] for t in vastaus.json()] == [ids["keikka"]]


async def test_yon_yli_shuttle_optimoituu_ja_vuoro_on_neljä_tuntia(
    client, db_session, feikki_reititin
):
    """Y1: päivän vaihto 05:00, shuttle 23:00–03:00 (1380–1620 min)."""
    ids = await _seed(db_session)
    paiva = await db_session.get(Kuvauspaiva, ids["paiva"])
    paiva.vuorokausi_vaihtuu = time(5, 0)
    await db_session.commit()
    yo = {"nouto_aikaisintaan": "23:00:00", "perilla_viimeistaan": "03:00:00"}
    shuttle = (await client.post("/tehtavat", json=_shuttle_runko(ids, **yo))).json()

    tulos = await _optimoi(client, ids["paiva"])
    assert tulos["sijoittamatta"] == []
    sami = next(k for k in tulos["kuskit"] if k["nimi"] == "Shuttle-Sami")
    assert [kk["tehtava_id"] for kk in sami["keikat"]] == [shuttle["id"]]
    assert (sami["vuoro_alku"], sami["vuoro_loppu"], sami["kesto_min"]) == ("23:00", "03:00", 240)
