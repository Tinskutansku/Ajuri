"""ROADMAP V2a: ahdas kyyti (max-paikat) koordinaattorin luvalla.

Tanjan päätös issuessa #72 (vaihtoehto A): perusoptimointi käyttää vain
mukavuuspaikkoja. Kun koordinaattori sallii päivän kuskin autolle ahtaan
kyydin (`paiva_kuski.ahdas_sallittu`), optimoija saa käyttää auton
max-paikkoja, mutta mukavuuspaikkojen ylitys maksaa haussa pienen sakon,
jotta autoa ahdetaan vain sitä keikkaa varten, joka ei muuten mahdu.
"""

from datetime import date, time

import pytest
from sqlalchemy import select

from app.main import app
from app.models import (
    Ajoneuvo,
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
    ratkaise,
)
from app.services.router_client import get_router_client
from tests.apu_tuotanto import hae_testituotanto, oma_tuotanto_id
from tests.test_optimoija import AJOAIKA, JATTOPISTE, KOTI, NOUTOPISTE
from tests.test_optimointi_router import FakeRouterClient

PARAMS = OptimointiParametrit(aikaraja_s=2)


def _kuski(paiva_kuski_id: int, paikkoja: int = 3, max_paikat: int | None = None) -> KuskiRow:
    return KuskiRow(
        paiva_kuski_id=paiva_kuski_id,
        kuski_id=paiva_kuski_id,
        nimi=f"Kuski {paiva_kuski_id}",
        sopimus=SopimusTyyppi.KUUKAUSI,
        tuntihinta=20.0,
        paikkoja=paikkoja,
        aloitus=KOTI,
        max_paikat=max_paikat,
    )


def _samaan_aikaan(tid: int, henkiloita: int) -> TehtavaRow:
    """Kiinteä noutoaika: saman ajan tehtävät ovat autossa yhtä aikaa."""
    return TehtavaRow(
        id=tid, nimi=f"Tehtävä {tid}", mista=NOUTOPISTE, mihin=JATTOPISTE,
        henkiloita=henkiloita, nouto_aikaisintaan=7 * 60, nouto_viimeistaan=7 * 60,
    )


# ---------------------------------------------------------------------------
# Optimoija
# ---------------------------------------------------------------------------


def test_ilman_lupaa_nelja_ei_mahdu_kolmepaikkaiseen():
    tulos = ratkaise([_samaan_aikaan(1, 4)], [_kuski(1, 3, None)], AJOAIKA, PARAMS)
    assert tulos.sijoittamatta == [1]


def test_luvalla_nelja_mahtuu_max_paikkoihin():
    tulos = ratkaise([_samaan_aikaan(1, 4)], [_kuski(1, 3, 4)], AJOAIKA, PARAMS)
    assert tulos.sijoittamatta == []
    assert [k.paiva_kuski_id for k in tulos.keikat] == [1]


def test_luvallakaan_ei_yli_max_paikkojen():
    tulos = ratkaise([_samaan_aikaan(1, 5)], [_kuski(1, 3, 4)], AJOAIKA, PARAMS)
    assert tulos.sijoittamatta == [1]


def test_luvallinen_auto_ei_ahda_jos_toinen_auto_vapaana():
    """Sakko ohjaa jakamaan kaksi samanaikaista 2 hengen tehtävää kahteen
    autoon sen sijaan, että luvallinen auto ottaisi molemmat (4/3)."""
    tehtavat = [_samaan_aikaan(1, 2), _samaan_aikaan(2, 2)]
    for kuskit in ([_kuski(1, 3, 4), _kuski(2)], [_kuski(2), _kuski(1, 3, 4)]):
        tulos = ratkaise(tehtavat, kuskit, AJOAIKA, PARAMS)
        assert tulos.sijoittamatta == []
        assert sorted(k.paiva_kuski_id for k in tulos.keikat) == [1, 2]


def test_ainoa_auto_ahdetaan_kun_lupa_on():
    tehtavat = [_samaan_aikaan(1, 2), _samaan_aikaan(2, 2)]
    ilman = ratkaise(tehtavat, [_kuski(1, 3, None)], AJOAIKA, PARAMS)
    assert len(ilman.sijoittamatta) == 1
    luvalla = ratkaise(tehtavat, [_kuski(1, 3, 4)], AJOAIKA, PARAMS)
    assert luvalla.sijoittamatta == []
    assert {k.paiva_kuski_id for k in luvalla.keikat} == {1}


def test_toisen_auton_mukavuuspaikkoja_ei_sakoteta():
    """Isompi auto ilman lupaa (8 paikkaa) saa yhä ottaa 5 henkeä, vaikka
    päivässä on luvallinen pienempi auto (siirtymä on autokohtainen)."""
    tehtavat = [_samaan_aikaan(1, 5), _samaan_aikaan(2, 4)]
    kuskit = [_kuski(1, 3, 4), _kuski(2, 8, None)]
    tulos = ratkaise(tehtavat, kuskit, AJOAIKA, PARAMS)
    assert tulos.sijoittamatta == []
    kuski_by_tehtava = {k.tehtava_id: k.paiva_kuski_id for k in tulos.keikat}
    assert kuski_by_tehtava == {1: 2, 2: 1}


def test_kapasiteetti_ristiriitainen_auto_kayttaa_mukavuuspaikkoja():
    assert _kuski(1, 3, 4).kapasiteetti == 4
    assert _kuski(1, 3, None).kapasiteetti == 3
    # Vanha ristiriitainen auto (max < mukavuus, päätös #72 kohta 5A)
    assert _kuski(1, 7, 4).kapasiteetti == 7


def test_sijoittamattoman_syy_kertoo_kapasiteetin_luvan_kanssa():
    teht = _samaan_aikaan(1, 5)
    kuskit = [_kuski(1, 3, 4)]
    syyt = analysoi_sijoittamattomat([1], [teht], kuskit, AJOAIKA, PARAMS)
    assert syyt[0]["syy"] == "kapasiteetti"
    assert "suurin kapasiteetti tarjolla: 4" in syyt[0]["selite"]


# ---------------------------------------------------------------------------
# API: ajoneuvon paikkamäärät (päätös #72 kohta 5A)
# ---------------------------------------------------------------------------


async def test_ajoneuvo_max_pienempi_kuin_mukavuus_on_422(client):
    tuotanto_id = await oma_tuotanto_id(client)
    runko = {"tuotanto_id": tuotanto_id, "nimi": "Farmari", "mukavuuspaikat": 4, "max_paikat": 3}
    vastaus = await client.post("/ajoneuvot", json=runko)
    assert vastaus.status_code == 422
    assert "max_paikat" in vastaus.text

    ok = await client.post("/ajoneuvot", json={**runko, "max_paikat": 4})
    assert ok.status_code == 201, ok.text
    auto_id = ok.json()["id"]

    put = await client.put(f"/ajoneuvot/{auto_id}", json={**runko, "mukavuuspaikat": 5, "max_paikat": 4})
    assert put.status_code == 422


async def test_vanha_ristiriitainen_ajoneuvo_luetaan_yha(client, db_session):
    tuotanto = await hae_testituotanto(db_session)
    auto = Ajoneuvo(tuotanto_id=tuotanto.id, nimi="Vanha", mukavuuspaikat=7, max_paikat=4)
    db_session.add(auto)
    await db_session.commit()
    vastaus = await client.get(f"/ajoneuvot/{auto.id}")
    assert vastaus.status_code == 200, vastaus.text
    assert vastaus.json()["max_paikat"] == 4


# ---------------------------------------------------------------------------
# API: lupa päivän kuskille
# ---------------------------------------------------------------------------


@pytest.fixture
def feikki_reititin():
    app.dependency_overrides[get_router_client] = lambda: FakeRouterClient()
    yield
    del app.dependency_overrides[get_router_client]


async def _seed_bandi(db_session) -> tuple[int, int]:
    """Päivä, jolla on yksi kuski farmarilla (mukavuus 3, max 4) ja
    neljän hengen tehtävä. Palauttaa (paiva_id, paiva_kuski_id)."""
    tuotanto = await hae_testituotanto(db_session, tuntihinta_eur=20.0)
    paiva = Kuvauspaiva(tuotanto_id=tuotanto.id, pvm=date(2026, 7, 10), call_time=time(8, 0))
    kuski = Kuski(
        tuotanto_id=tuotanto.id, nimi="Kuski A", sopimus=SopimusTyyppi.KUUKAUSI,
        koti_lat=60.0, koti_lon=24.0,
    )
    auto = Ajoneuvo(tuotanto_id=tuotanto.id, nimi="Farmari", mukavuuspaikat=3, max_paikat=4)
    db_session.add_all([paiva, kuski, auto])
    await db_session.flush()
    pk = PaivaKuski(paiva_id=paiva.id, kuski_id=kuski.id, ajoneuvo_id=auto.id, tarjolla=True)
    db_session.add_all(
        [
            pk,
            Tehtava(
                paiva_id=paiva.id, tyyppi=TehtavaTyyppi.HENKILO, nimi="Bändi",
                henkiloita=4, mista_osoite="Hotelli", mista_lat=60.01, mista_lon=24.0,
                mihin_osoite="LOC1", mihin_lat=60.02, mihin_lon=24.0,
                perilla_viimeistaan=time(8, 0),
            ),
        ]
    )
    await db_session.commit()
    return paiva.id, pk.id


async def _pk_runko(client, pk_id: int) -> dict:
    vastaus = await client.get(f"/paiva-kuskit/{pk_id}")
    assert vastaus.status_code == 200, vastaus.text
    data = vastaus.json()
    data.pop("id")
    return data


async def test_paiva_kuskin_lupa_oletuksena_pois_ja_pysyy_vanhassa_putissa(client, db_session):
    paiva_id, pk_id = await _seed_bandi(db_session)
    runko = await _pk_runko(client, pk_id)
    assert runko["ahdas_sallittu"] is False

    vastaus = await client.put(f"/paiva-kuskit/{pk_id}", json={**runko, "ahdas_sallittu": True})
    assert vastaus.status_code == 200, vastaus.text
    assert vastaus.json()["ahdas_sallittu"] is True

    # Vanha kutsu ilman kenttää (esim. toteutuneiden tuntien tallennus)
    # ei nollaa lupaa.
    vanha = {k: v for k, v in runko.items() if k != "ahdas_sallittu"}
    vastaus = await client.put(f"/paiva-kuskit/{pk_id}", json={**vanha, "toteutunut_alku": "07:00:00"})
    assert vastaus.status_code == 200, vastaus.text
    assert vastaus.json()["ahdas_sallittu"] is True

    vastaus = await client.put(f"/paiva-kuskit/{pk_id}", json={**runko, "ahdas_sallittu": False})
    assert vastaus.json()["ahdas_sallittu"] is False


async def test_uusi_paiva_kuski_luvalla_ja_ilman(client, db_session):
    paiva_id, _ = await _seed_bandi(db_session)
    tuotanto = await hae_testituotanto(db_session)
    b = Kuski(tuotanto_id=tuotanto.id, nimi="Kuski B", sopimus=SopimusTyyppi.KUUKAUSI)
    c = Kuski(tuotanto_id=tuotanto.id, nimi="Kuski C", sopimus=SopimusTyyppi.KUUKAUSI)
    db_session.add_all([b, c])
    await db_session.commit()
    ilman = await client.post("/paiva-kuskit", json={"paiva_id": paiva_id, "kuski_id": b.id})
    assert ilman.status_code == 201, ilman.text
    assert ilman.json()["ahdas_sallittu"] is False
    luvalla = await client.post(
        "/paiva-kuskit", json={"paiva_id": paiva_id, "kuski_id": c.id, "ahdas_sallittu": True}
    )
    assert luvalla.status_code == 201, luvalla.text
    assert luvalla.json()["ahdas_sallittu"] is True


async def _optimoi(client, paiva_id: int) -> dict:
    vastaus = await client.post(
        f"/paivat/{paiva_id}/optimoi", json={"aikaraja_s": 1, "skenaariot": False}
    )
    assert vastaus.status_code == 200, vastaus.text
    return vastaus.json()


async def test_optimointi_kayttaa_max_paikkoja_vasta_luvalla(client, db_session, feikki_reititin):
    paiva_id, pk_id = await _seed_bandi(db_session)

    ilman = await _optimoi(client, paiva_id)
    assert [s["nimi"] for s in ilman["sijoittamatta"]] == ["Bändi"]
    assert ilman["sijoittamatta"][0]["syy"] == "kapasiteetti"

    runko = await _pk_runko(client, pk_id)
    await client.put(f"/paiva-kuskit/{pk_id}", json={**runko, "ahdas_sallittu": True})

    luvalla = await _optimoi(client, paiva_id)
    assert luvalla["sijoittamatta"] == []
    keikat = [kk["nimi"] for kuski in luvalla["kuskit"] for kk in kuski["keikat"]]
    assert keikat == ["Bändi"]


async def test_lupa_ei_vaikuta_jos_auto_ei_salli_enempaa(client, db_session, feikki_reititin):
    paiva_id, pk_id = await _seed_bandi(db_session)
    auto = (await db_session.execute(select(Ajoneuvo).where(Ajoneuvo.nimi == "Farmari"))).scalar_one()
    auto.max_paikat = 3
    await db_session.commit()
    runko = await _pk_runko(client, pk_id)
    await client.put(f"/paiva-kuskit/{pk_id}", json={**runko, "ahdas_sallittu": True})

    tulos = await _optimoi(client, paiva_id)
    assert [s["nimi"] for s in tulos["sijoittamatta"]] == ["Bändi"]


async def test_luvan_muutos_vanhentaa_julkaistun_ajolistan(client, db_session, feikki_reititin):
    paiva_id, pk_id = await _seed_bandi(db_session)
    versio = await _optimoi(client, paiva_id)
    vastaus = await client.post(f"/versiot/{versio['versio_id']}/julkaise")
    assert vastaus.status_code == 200, vastaus.text

    async def _syyt():
        tila = await client.get(f"/paivat/{paiva_id}/optimointi")
        assert tila.status_code == 200, tila.text
        return tila.json()["vanhentunut_syyt"]

    assert await _syyt() == []
    runko = await _pk_runko(client, pk_id)
    await client.put(f"/paiva-kuskit/{pk_id}", json={**runko, "ahdas_sallittu": True})
    assert await _syyt() == ["kuskin Kuski A vuoro, auto tai tiedot muuttuneet"]

    # Luvan peruminen palauttaa saman syötteen kuin julkaisussa.
    await client.put(f"/paiva-kuskit/{pk_id}", json={**runko, "ahdas_sallittu": False})
    assert await _syyt() == []
