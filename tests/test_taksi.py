"""ROADMAP T2: taksi-fallback (Tanjan päätös issuessa #59, vaihtoehto A).

Taksilla merkitty tehtävä jää pois optimoinnista, ja optimointi luo
versioon TAKSI-rivin matkan, keston ja hinta-arvion kanssa. Testit:
merkintä, hinta-arvio, reoptimointi, kustannukset, roolinäkyvyys,
vanhentuminen (S2) ja korjausehdotukset (R1).

FakeRouterClient: jokainen erillinen pistepari 5 min / 1 km."""

from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.main import app
from app.models import AjolistaVersio, Taksikeikka, Tehtava
from app.services.router_client import get_router_client
from app.services.taksi import arvioi_hinta
from tests.apu_tuotanto import hae_testituotanto
from tests.test_optimointi_router import FakeRouterClient, _seed

TAKSIHINNAT = {"taksi_aloitus_eur": 7.0, "taksi_eur_km": 1.5, "taksi_eur_min": 0.9}
# 7,00 + 1,5 x 1 km + 0,9 x 5 min
ODOTETTU_ARVIO = 13.0


@pytest.fixture
def feikki_reititin():
    app.dependency_overrides[get_router_client] = lambda: FakeRouterClient()
    yield
    del app.dependency_overrides[get_router_client]


async def _tehtava(db, paiva_id: int, nimi: str) -> Tehtava:
    return (
        await db.execute(
            select(Tehtava)
            .where(Tehtava.paiva_id == paiva_id, Tehtava.nimi == nimi)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()


async def _merkitse(client, db, paiva_id: int, nimi: str, taksilla: bool = True) -> int:
    """Merkintä rajapinnan kautta (PUT /tehtavat/{id}) kuten frontista."""
    t = await _tehtava(db, paiva_id, nimi)
    vastaus = await client.get(f"/tehtavat/{t.id}")
    runko = vastaus.json() | {"taksilla": taksilla}
    vastaus = await client.put(f"/tehtavat/{t.id}", json=runko)
    assert vastaus.status_code == 200, vastaus.text
    assert vastaus.json()["taksilla"] is taksilla
    return t.id


async def _optimoi(client, paiva_id: int) -> dict:
    vastaus = await client.post(f"/paivat/{paiva_id}/optimoi", json={"aikaraja_s": 1, "skenaariot": False})
    assert vastaus.status_code == 200, vastaus.text
    return vastaus.json()


def _keikkojen_nimet(data: dict) -> set[str]:
    return {k["nimi"] for kuski in data["kuskit"] for k in kuski["keikat"]}


# ---------------------------------------------------------------------------
# Hinta-arvio
# ---------------------------------------------------------------------------

def test_hinta_arvio_kaikilla_parametreilla():
    assert arvioi_hinta(SimpleNamespace(**TAKSIHINNAT), 1.0, 5) == ODOTETTU_ARVIO


def test_hinta_arvio_ilman_parametreja_on_none():
    tuotanto = SimpleNamespace(taksi_aloitus_eur=None, taksi_eur_km=None, taksi_eur_min=None)
    assert arvioi_hinta(tuotanto, 12.3, 20) is None


def test_hinta_arvio_puuttuva_parametri_lasketaan_nollana():
    tuotanto = SimpleNamespace(taksi_aloitus_eur=None, taksi_eur_km=2.0, taksi_eur_min=None)
    assert arvioi_hinta(tuotanto, 10.0, 20) == 20.0


# ---------------------------------------------------------------------------
# Merkintä ja tuotannon asetukset
# ---------------------------------------------------------------------------

async def test_tehtava_ei_oletuksena_taksilla(client, db_session):
    _, paiva_id = await _seed(db_session)
    t = await _tehtava(db_session, paiva_id, "Nouto 1")
    assert (await client.get(f"/tehtavat/{t.id}")).json()["taksilla"] is False


async def test_merkinta_ja_peruminen(client, db_session):
    _, paiva_id = await _seed(db_session)
    tehtava_id = await _merkitse(client, db_session, paiva_id, "Nouto 1")
    assert (await client.get(f"/tehtavat/{tehtava_id}")).json()["taksilla"] is True
    await _merkitse(client, db_session, paiva_id, "Nouto 1", taksilla=False)
    assert (await client.get(f"/tehtavat/{tehtava_id}")).json()["taksilla"] is False


async def test_kuski_ei_saa_merkita(client, db_session, kuski_otsakkeet):
    _, paiva_id = await _seed(db_session)
    t = await _tehtava(db_session, paiva_id, "Nouto 1")
    runko = (await client.get(f"/tehtavat/{t.id}")).json() | {"taksilla": True}
    vastaus = await client.put(f"/tehtavat/{t.id}", json=runko, headers=kuski_otsakkeet)
    assert vastaus.status_code == 403


async def test_tuotannon_taksihinnat(client, db_session):
    tuotanto_id, _ = await _seed(db_session)
    tuotanto = (await client.get(f"/tuotannot/{tuotanto_id}")).json()
    assert tuotanto["taksi_aloitus_eur"] is None

    vastaus = await client.put(f"/tuotannot/{tuotanto_id}", json={"nimi": tuotanto["nimi"], **TAKSIHINNAT})
    assert vastaus.status_code == 200, vastaus.text
    assert {k: vastaus.json()[k] for k in TAKSIHINNAT} == TAKSIHINNAT


@pytest.mark.parametrize("kentta", list(TAKSIHINNAT))
async def test_negatiivinen_taksihinta_422(client, db_session, kentta):
    tuotanto_id, _ = await _seed(db_session)
    vastaus = await client.put(f"/tuotannot/{tuotanto_id}", json={"nimi": "X", kentta: -1})
    assert vastaus.status_code == 422


# ---------------------------------------------------------------------------
# Optimointi
# ---------------------------------------------------------------------------

async def test_taksilla_merkitty_jaa_pois_optimoinnista(client, db_session, feikki_reititin):
    _, paiva_id = await _seed(db_session)
    await hae_testituotanto(db_session, **TAKSIHINNAT)
    await db_session.commit()
    tehtava_id = await _merkitse(client, db_session, paiva_id, "Nouto 1")

    data = await _optimoi(client, paiva_id)

    assert _keikkojen_nimet(data) == {"Nouto 2"}
    assert data["sijoittamatta"] == []
    assert len(data["taksit"]) == 1
    taksi = data["taksit"][0]
    assert taksi["tehtava_id"] == tehtava_id
    assert taksi["nimi"] == "Nouto 1"
    assert taksi["matka_km"] == 1.0
    assert taksi["kesto_min"] == 5
    assert taksi["arvio_eur"] == ODOTETTU_ARVIO
    assert data["taksit_eur"] == ODOTETTU_ARVIO

    # Kokonaiskustannus = kuskit + taksit
    kuskit = sum(k["lisakustannus_eur"] for k in data["kuskit"])
    assert data["kokonaiskustannus_eur"] == pytest.approx(kuskit + ODOTETTU_ARVIO)
    versio = (await client.get(f"/versiot/{data['versio_id']}")).json()
    assert versio["kokonaiskustannus_eur"] == data["kokonaiskustannus_eur"]

    # Rivi tallentuu versioon
    rivit = (
        await db_session.execute(select(Taksikeikka).where(Taksikeikka.versio_id == data["versio_id"]))
    ).scalars().all()
    assert [(r.tehtava_id, r.arvio_eur) for r in rivit] == [(tehtava_id, ODOTETTU_ARVIO)]


async def test_ilman_taksihintoja_rivi_ilman_arviota(client, db_session, feikki_reititin):
    _, paiva_id = await _seed(db_session)
    await _merkitse(client, db_session, paiva_id, "Nouto 1")

    data = await _optimoi(client, paiva_id)

    assert data["taksit"][0]["arvio_eur"] is None
    assert data["taksit"][0]["matka_km"] == 1.0
    assert data["taksit_eur"] == 0.0
    kuskit = sum(k["lisakustannus_eur"] for k in data["kuskit"])
    assert data["kokonaiskustannus_eur"] == pytest.approx(kuskit)


async def test_ilman_taksimerkintoja_ei_taksirivejä(client, db_session, feikki_reititin):
    _, paiva_id = await _seed(db_session)
    data = await _optimoi(client, paiva_id)
    assert data["taksit"] == []
    assert data["taksit_eur"] == 0.0
    assert _keikkojen_nimet(data) == {"Nouto 1", "Nouto 2"}


async def test_reoptimointi_merkinnan_perumisen_jalkeen(client, db_session, feikki_reititin):
    """Merkintä säilyy reoptimoinnin yli, ja peruminen palauttaa tehtävän
    optimointiin. Vanha versio säilyttää TAKSI-rivinsä."""
    _, paiva_id = await _seed(db_session)
    await _merkitse(client, db_session, paiva_id, "Nouto 1")

    v1 = await _optimoi(client, paiva_id)
    v2 = await _optimoi(client, paiva_id)
    assert _keikkojen_nimet(v2) == {"Nouto 2"}
    assert [t["nimi"] for t in v2["taksit"]] == ["Nouto 1"]

    await _merkitse(client, db_session, paiva_id, "Nouto 1", taksilla=False)
    v3 = await _optimoi(client, paiva_id)
    assert _keikkojen_nimet(v3) == {"Nouto 1", "Nouto 2"}
    assert v3["taksit"] == []

    vanhat = (await client.get(f"/versiot/{v1['versio_id']}/taksikeikat")).json()
    assert [t["nimi"] for t in vanhat] == ["Nouto 1"]
    assert (await client.get(f"/versiot/{v3['versio_id']}/taksikeikat")).json() == []


async def test_passiivinen_taksitehtava_ei_saa_rivia(client, db_session, feikki_reititin):
    _, paiva_id = await _seed(db_session)
    await _merkitse(client, db_session, paiva_id, "Nouto 1")
    t = await _tehtava(db_session, paiva_id, "Nouto 1")
    assert (await client.delete(f"/tehtavat/{t.id}")).status_code == 204

    data = await _optimoi(client, paiva_id)
    assert data["taksit"] == []


# ---------------------------------------------------------------------------
# Roolinäkyvyys: TAKSI-rivit näkyvät kuskille ilman hinta-arviota
# ---------------------------------------------------------------------------

async def test_taksikeikat_koordille_hinnan_kanssa(client, db_session, feikki_reititin, koordi_otsakkeet):
    _, paiva_id = await _seed(db_session)
    await hae_testituotanto(db_session, **TAKSIHINNAT)
    await db_session.commit()
    await _merkitse(client, db_session, paiva_id, "Nouto 1")
    data = await _optimoi(client, paiva_id)

    vastaus = await client.get(f"/versiot/{data['versio_id']}/taksikeikat", headers=koordi_otsakkeet)
    assert vastaus.status_code == 200
    assert vastaus.json()[0]["arvio_eur"] == ODOTETTU_ARVIO


async def test_kuski_nakee_taksirivit_ilman_hintaa(client, db_session, feikki_reititin, kuski_otsakkeet):
    _, paiva_id = await _seed(db_session)
    await hae_testituotanto(db_session, **TAKSIHINNAT)
    await db_session.commit()
    await _merkitse(client, db_session, paiva_id, "Nouto 1")
    data = await _optimoi(client, paiva_id)
    polku = f"/versiot/{data['versio_id']}/taksikeikat"

    # Julkaisematon versio ei näy kuskille (N1)
    assert (await client.get(polku, headers=kuski_otsakkeet)).status_code == 404

    assert (await client.post(f"/versiot/{data['versio_id']}/julkaise")).status_code == 200
    vastaus = await client.get(polku, headers=kuski_otsakkeet)
    assert vastaus.status_code == 200
    (rivi,) = vastaus.json()
    assert rivi["nimi"] == "Nouto 1"
    assert rivi["matka_km"] == 1.0
    assert "arvio_eur" not in rivi
    assert "Hotelli" not in str(rivi)  # ei osoitteita


async def test_optimointivastaus_piilottaa_taksihinnat_kuskilta():
    """Kuski ei voi optimoida (403), mutta suodatin on silti oikein."""
    from app.models import KayttajaRooli
    from app.response_filter import OPTIMOINTIVASTAUS_KUSKILTA_PIILOTETTAVAT, json_vastaus
    from app.schemas import OptimointiVastaus, TaksikeikkaRead

    vastaus = OptimointiVastaus(
        versio_id=1, versio_nro=1, kokonaiskustannus_eur=20.0, kuskit=[], sijoittamatta=[],
        taksit=[TaksikeikkaRead(id=1, versio_id=1, tehtava_id=1, nimi="N", matka_km=1.0, kesto_min=5, arvio_eur=13.0)],
        taksit_eur=13.0,
    )
    import json

    data = json.loads(json_vastaus(vastaus, KayttajaRooli.KUSKI, OPTIMOINTIVASTAUS_KUSKILTA_PIILOTETTAVAT).body)
    assert "taksit_eur" not in data
    assert "kokonaiskustannus_eur" not in data
    assert data["taksit"] == [{"id": 1, "versio_id": 1, "tehtava_id": 1, "nimi": "N", "matka_km": 1.0, "kesto_min": 5}]


async def test_toisen_tuotannon_taksikeikat_404(client, db_session, feikki_reititin, kirjaudu):
    from app.models import Tuotanto

    _, paiva_id = await _seed(db_session)
    await _merkitse(client, db_session, paiva_id, "Nouto 1")
    data = await _optimoi(client, paiva_id)

    toinen = Tuotanto(nimi="Toinen")
    db_session.add(toinen)
    await db_session.commit()
    otsakkeet = await kirjaudu(tuotanto_id=toinen.id)
    vastaus = await client.get(f"/versiot/{data['versio_id']}/taksikeikat", headers=otsakkeet)
    assert vastaus.status_code == 404


# ---------------------------------------------------------------------------
# S2: taksimerkinnän muutos vanhentaa julkaistun ajolistan
# ---------------------------------------------------------------------------

async def _julkaise(client, paiva_id: int) -> int:
    data = await _optimoi(client, paiva_id)
    assert (await client.post(f"/versiot/{data['versio_id']}/julkaise")).status_code == 200
    return data["versio_id"]


async def _vanhentunut(client, paiva_id: int) -> dict:
    return (await client.get(f"/paivat/{paiva_id}/optimointi")).json()


async def test_taksimerkinta_vanhentaa_julkaistun(client, db_session, feikki_reititin):
    _, paiva_id = await _seed(db_session)
    await _julkaise(client, paiva_id)
    assert (await _vanhentunut(client, paiva_id))["vanhentunut"] is False

    await _merkitse(client, db_session, paiva_id, "Nouto 1")
    tila = await _vanhentunut(client, paiva_id)
    assert tila["vanhentunut"] is True
    assert tila["vanhentunut_syyt"] == ["tehtävää Nouto 1 muutettu"]

    # Peruminen palauttaa julkaisuhetken tilan: ei enää vanhentunut.
    await _merkitse(client, db_session, paiva_id, "Nouto 1", taksilla=False)
    assert (await _vanhentunut(client, paiva_id))["vanhentunut"] is False


async def test_merkinnan_peruminen_vanhentaa_julkaistun(client, db_session, feikki_reititin):
    _, paiva_id = await _seed(db_session)
    await _merkitse(client, db_session, paiva_id, "Nouto 1")
    await _julkaise(client, paiva_id)
    assert (await _vanhentunut(client, paiva_id))["vanhentunut"] is False

    await _merkitse(client, db_session, paiva_id, "Nouto 1", taksilla=False)
    assert (await _vanhentunut(client, paiva_id))["vanhentunut"] is True


# ---------------------------------------------------------------------------
# R1: taksilla merkitty ei ole sijoittamaton korjausehdotuksissa
# ---------------------------------------------------------------------------

async def test_korjausehdotukset_ohittavat_taksitehtavat(client, db_session, feikki_reititin):
    _, paiva_id = await _seed(db_session)
    await hae_testituotanto(db_session, **TAKSIHINNAT)
    await db_session.commit()
    await _merkitse(client, db_session, paiva_id, "Nouto 1")
    data = await _optimoi(client, paiva_id)

    vastaus = await client.post(f"/versiot/{data['versio_id']}/korjausehdotukset")
    assert vastaus.status_code == 200, vastaus.text
    tulos = vastaus.json()
    assert tulos["sijoittamatta"] == 0
    assert tulos["ehdotukset"] == []
    versio = await db_session.get(AjolistaVersio, data["versio_id"])
    assert tulos["kokonaiskustannus_eur"] == versio.kokonaiskustannus_eur
