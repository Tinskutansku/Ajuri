"""ROADMAP S2: julkaistu ajolista vanhentuu, kun päivän optimointisyötteitä
muutetaan julkaisun jälkeen (Tanjan päätös #58, vaihtoehto C).

Jokaiselle laskettavalle muutostyypille oma testi, sekä muutokset, joiden
ei pidä vanhentaa versiota (huomiot, toteutuneet ajat, nimi)."""

from datetime import date, time

import pytest
from sqlalchemy import select

from app.main import app
from app.models import (
    Ajoneuvo,
    AjolistaVersio,
    Henkilo,
    HenkiloTyyppi,
    KayttajaRooli,
    Kuski,
    Kuvauspaiva,
    PaivaKuski,
    SopimusTyyppi,
    Tehtava,
    Tuotanto,
)
from app.services.anonymisointi import anonymisoi_eraantyneet
from app.services.router_client import get_router_client
from tests.test_optimointi_router import FakeRouterClient, _seed


@pytest.fixture
def feikki_reititin():
    app.dependency_overrides[get_router_client] = lambda: FakeRouterClient()
    yield
    del app.dependency_overrides[get_router_client]


async def _optimoi(client, paiva_id: int) -> int:
    vastaus = await client.post(f"/paivat/{paiva_id}/optimoi", json={"aikaraja_s": 1, "skenaariot": False})
    assert vastaus.status_code == 200, vastaus.text
    return vastaus.json()["versio_id"]


async def _optimoi_ja_julkaise(client, paiva_id: int) -> int:
    versio_id = await _optimoi(client, paiva_id)
    vastaus = await client.post(f"/versiot/{versio_id}/julkaise")
    assert vastaus.status_code == 200, vastaus.text
    return versio_id


async def _tila(client, paiva_id: int, **kw) -> dict:
    vastaus = await client.get(f"/paivat/{paiva_id}/optimointi", **kw)
    assert vastaus.status_code == 200, vastaus.text
    return vastaus.json()


async def _tehtava(db, paiva_id: int, nimi: str) -> Tehtava:
    return (
        await db.execute(
            select(Tehtava)
            .where(Tehtava.paiva_id == paiva_id, Tehtava.nimi == nimi)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()


async def _paiva_kuski(db, paiva_id: int, nimi: str) -> PaivaKuski:
    return (
        await db.execute(
            select(PaivaKuski)
            .join(Kuski, PaivaKuski.kuski_id == Kuski.id)
            .where(PaivaKuski.paiva_id == paiva_id, Kuski.nimi == nimi)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()


# ---------------------------------------------------------------------------
# Perustapaukset
# ---------------------------------------------------------------------------

async def test_tuore_julkaisu_ei_ole_vanhentunut(client, db_session, feikki_reititin):
    _, paiva_id = await _seed(db_session)
    versio_id = await _optimoi_ja_julkaise(client, paiva_id)

    tila = await _tila(client, paiva_id)
    assert tila["vanhentunut"] is False
    assert tila["vanhentunut_syyt"] == []

    versio = (await client.get(f"/versiot/{versio_id}")).json()
    assert versio["vanhentunut"] is False


async def test_ilman_julkaistua_versiota_ei_vanhentunut(client, db_session, feikki_reititin):
    _, paiva_id = await _seed(db_session)
    await _optimoi(client, paiva_id)  # luonnos, ei julkaistu
    t = await _tehtava(db_session, paiva_id, "Nouto 1")
    t.henkiloita = 3
    await db_session.commit()

    tila = await _tila(client, paiva_id)
    assert tila["vanhentunut"] is False


async def test_optimointi_tallentaa_tiivisteet(client, db_session, feikki_reititin):
    _, paiva_id = await _seed(db_session)
    versio_id = await _optimoi(client, paiva_id)
    versio = await db_session.get(AjolistaVersio, versio_id)
    assert set(versio.syote_tiivisteet) == {"paiva", "tehtavat", "kuskit"}
    assert len(versio.syote_tiivisteet["tehtavat"]) == 2
    assert len(versio.syote_tiivisteet["kuskit"]) == 2
    # Ei osoitteita selväkielisenä
    assert "Hotelli" not in str(versio.syote_tiivisteet)


async def test_versio_ilman_tiivisteita_ei_vanhentunut(client, db_session, feikki_reititin):
    """Ennen S2:ta luoduilla versioilla sarake on NULL: ei varoitusta."""
    _, paiva_id = await _seed(db_session)
    versio_id = await _optimoi_ja_julkaise(client, paiva_id)
    versio = await db_session.get(AjolistaVersio, versio_id)
    versio.syote_tiivisteet = None
    t = await _tehtava(db_session, paiva_id, "Nouto 1")
    t.aktiivinen = False
    await db_session.commit()

    assert (await _tila(client, paiva_id))["vanhentunut"] is False


# ---------------------------------------------------------------------------
# Laskettavat muutokset
# ---------------------------------------------------------------------------

async def test_tehtavan_aikaikkunan_muutos(client, db_session, feikki_reititin):
    _, paiva_id = await _seed(db_session)
    versio_id = await _optimoi_ja_julkaise(client, paiva_id)
    t = await _tehtava(db_session, paiva_id, "Nouto 1")
    vastaus = await client.put(
        f"/tehtavat/{t.id}",
        json={
            "paiva_id": paiva_id, "tyyppi": "henkilo", "nimi": "Nouto 1", "henkiloita": 1,
            "mista_osoite": "Hotelli A", "mista_lat": 60.01, "mista_lon": 24.0,
            "mihin_osoite": "LOC1", "mihin_lat": 60.02, "mihin_lon": 24.0,
            "perilla_viimeistaan": "07:30:00",
        },
    )
    assert vastaus.status_code == 200, vastaus.text

    tila = await _tila(client, paiva_id)
    assert tila["vanhentunut"] is True
    assert tila["vanhentunut_syyt"] == ["tehtävää Nouto 1 muutettu"]
    versio = (await client.get(f"/versiot/{versio_id}")).json()
    assert versio["vanhentunut"] is True
    assert versio["vanhentunut_syyt"] == ["tehtävää Nouto 1 muutettu"]


@pytest.mark.parametrize(
    "kentta, arvo",
    [
        ("mista_lat", 60.2),
        ("henkiloita", 3),
        ("yksin", True),
        ("nouto_aikaisintaan", time(6, 0)),
    ],
)
async def test_tehtavan_optimointikentan_muutos(client, db_session, feikki_reititin, kentta, arvo):
    _, paiva_id = await _seed(db_session)
    await _optimoi_ja_julkaise(client, paiva_id)
    t = await _tehtava(db_session, paiva_id, "Nouto 2")
    setattr(t, kentta, arvo)
    await db_session.commit()

    tila = await _tila(client, paiva_id)
    assert tila["vanhentunut_syyt"] == ["tehtävää Nouto 2 muutettu"]


async def test_lukittu_kuski_tehtavalle(client, db_session, feikki_reititin):
    _, paiva_id = await _seed(db_session)
    await _optimoi_ja_julkaise(client, paiva_id)
    pk = await _paiva_kuski(db_session, paiva_id, "Kuski B")
    t = await _tehtava(db_session, paiva_id, "Nouto 1")
    t.lukittu_kuski_id = pk.kuski_id
    await db_session.commit()

    assert (await _tila(client, paiva_id))["vanhentunut_syyt"] == ["tehtävää Nouto 1 muutettu"]


async def test_uusi_tehtava(client, db_session, feikki_reititin):
    _, paiva_id = await _seed(db_session)
    await _optimoi_ja_julkaise(client, paiva_id)
    vastaus = await client.post(
        "/tehtavat",
        json={
            "paiva_id": paiva_id, "tyyppi": "henkilo", "nimi": "Nouto 3", "henkiloita": 1,
            "mista_osoite": "Hotelli C", "mista_lat": 60.05, "mista_lon": 24.0,
            "mihin_osoite": "LOC1", "mihin_lat": 60.02, "mihin_lon": 24.0,
        },
    )
    assert vastaus.status_code == 201, vastaus.text

    assert (await _tila(client, paiva_id))["vanhentunut_syyt"] == ["uusi tehtävä Nouto 3"]


async def test_poistettu_tehtava(client, db_session, feikki_reititin):
    _, paiva_id = await _seed(db_session)
    await _optimoi_ja_julkaise(client, paiva_id)
    t = await _tehtava(db_session, paiva_id, "Nouto 2")
    assert (await client.delete(f"/tehtavat/{t.id}")).status_code == 204

    assert (await _tila(client, paiva_id))["vanhentunut_syyt"] == ["tehtävä Nouto 2 poistettu"]


async def test_kuski_pois_tarjolta(client, db_session, feikki_reititin):
    _, paiva_id = await _seed(db_session)
    await _optimoi_ja_julkaise(client, paiva_id)
    pk = await _paiva_kuski(db_session, paiva_id, "Kuski B")
    pk.tarjolla = False
    await db_session.commit()

    assert (await _tila(client, paiva_id))["vanhentunut_syyt"] == ["kuski Kuski B pois tarjolta"]


async def test_kuski_poistettu_paivalta(client, db_session, feikki_reititin):
    """Päivän kuskirivi poistetaan kokonaan (DELETE /paiva-kuskit). Kuski C:n
    vuoro on niin lyhyt, ettei hän saa keikkoja, jolloin rivin voi poistaa."""
    tuotanto_id, paiva_id = await _seed(db_session)
    kuski_c = Kuski(tuotanto_id=tuotanto_id, nimi="Kuski C", sopimus=SopimusTyyppi.TUNTI, koti_lat=60.0, koti_lon=24.2)
    auto_c = Ajoneuvo(tuotanto_id=tuotanto_id, nimi="Auto C", mukavuuspaikat=4)
    db_session.add_all([kuski_c, auto_c])
    await db_session.flush()
    rivi_c = PaivaKuski(
        paiva_id=paiva_id, kuski_id=kuski_c.id, ajoneuvo_id=auto_c.id,
        vuoro_aikaisintaan=time(0, 0), vuoro_viimeistaan=time(0, 1),
    )
    db_session.add(rivi_c)
    await db_session.commit()
    await _optimoi_ja_julkaise(client, paiva_id)
    assert (await _tila(client, paiva_id))["vanhentunut"] is False

    assert (await client.delete(f"/paiva-kuskit/{rivi_c.id}")).status_code == 204

    assert (await _tila(client, paiva_id))["vanhentunut_syyt"] == ["kuski (poistettu päivältä) pois tarjolta"]


async def test_kuski_lisatty_paivalle(client, db_session, feikki_reititin):
    tuotanto_id, paiva_id = await _seed(db_session)
    await _optimoi_ja_julkaise(client, paiva_id)
    kuski_c = Kuski(tuotanto_id=tuotanto_id, nimi="Kuski C", sopimus=SopimusTyyppi.TUNTI, koti_lat=60.0, koti_lon=24.2)
    auto_c = Ajoneuvo(tuotanto_id=tuotanto_id, nimi="Auto C", mukavuuspaikat=4)
    db_session.add_all([kuski_c, auto_c])
    await db_session.flush()
    db_session.add(PaivaKuski(paiva_id=paiva_id, kuski_id=kuski_c.id, ajoneuvo_id=auto_c.id))
    await db_session.commit()

    assert (await _tila(client, paiva_id))["vanhentunut_syyt"] == ["kuski Kuski C lisätty"]


async def test_kuski_passivoitu_rekisterista(client, db_session, feikki_reititin):
    _, paiva_id = await _seed(db_session)
    await _optimoi_ja_julkaise(client, paiva_id)
    pk = await _paiva_kuski(db_session, paiva_id, "Kuski A")
    assert (await client.delete(f"/kuskit/{pk.kuski_id}")).status_code == 204

    assert (await _tila(client, paiva_id))["vanhentunut_syyt"] == ["kuski Kuski A pois tarjolta"]


async def test_kuskin_vuoroaika(client, db_session, feikki_reititin):
    _, paiva_id = await _seed(db_session)
    await _optimoi_ja_julkaise(client, paiva_id)
    pk = await _paiva_kuski(db_session, paiva_id, "Kuski A")
    pk.vuoro_viimeistaan = time(12, 0)
    await db_session.commit()

    assert (await _tila(client, paiva_id))["vanhentunut_syyt"] == [
        "kuskin Kuski A vuoro, auto tai tiedot muuttuneet"
    ]


async def test_kuskin_auto_vaihtuu(client, db_session, feikki_reititin):
    tuotanto_id, paiva_id = await _seed(db_session)
    await _optimoi_ja_julkaise(client, paiva_id)
    auto_c = Ajoneuvo(tuotanto_id=tuotanto_id, nimi="Auto C", mukavuuspaikat=4)
    db_session.add(auto_c)
    await db_session.flush()
    pk = await _paiva_kuski(db_session, paiva_id, "Kuski A")
    pk.ajoneuvo_id = auto_c.id
    await db_session.commit()

    assert (await _tila(client, paiva_id))["vanhentunut_syyt"] == [
        "kuskin Kuski A vuoro, auto tai tiedot muuttuneet"
    ]


async def test_auton_paikkamaara(client, db_session, feikki_reititin):
    _, paiva_id = await _seed(db_session)
    await _optimoi_ja_julkaise(client, paiva_id)
    auto = (await db_session.execute(select(Ajoneuvo).where(Ajoneuvo.nimi == "Auto B"))).scalar_one()
    auto.mukavuuspaikat = 2
    await db_session.commit()

    assert (await _tila(client, paiva_id))["vanhentunut_syyt"] == [
        "kuskin Kuski B vuoro, auto tai tiedot muuttuneet"
    ]


@pytest.mark.parametrize(
    "kentta, arvo",
    [("pickup_bufferi_min", 5), ("tuntihinta_eur", 30.0), ("koti_lat", 60.3)],
)
async def test_kuskin_rekisteritieto(client, db_session, feikki_reititin, kentta, arvo):
    _, paiva_id = await _seed(db_session)
    await _optimoi_ja_julkaise(client, paiva_id)
    kuski = (await db_session.execute(select(Kuski).where(Kuski.nimi == "Kuski B"))).scalar_one()
    setattr(kuski, kentta, arvo)
    await db_session.commit()

    assert (await _tila(client, paiva_id))["vanhentunut_syyt"] == [
        "kuskin Kuski B vuoro, auto tai tiedot muuttuneet"
    ]


async def test_tuotannon_oletustuntihinta(client, db_session, feikki_reititin):
    """Kuski A:lla ei ole omaa tuntihintaa, joten tuotannon oletus koskee häntä."""
    tuotanto_id, paiva_id = await _seed(db_session)
    await _optimoi_ja_julkaise(client, paiva_id)
    tuotanto = await db_session.get(Tuotanto, tuotanto_id)
    tuotanto.tuntihinta_eur = 35.0
    await db_session.commit()

    assert (await _tila(client, paiva_id))["vanhentunut_syyt"] == [
        "kuskin Kuski A vuoro, auto tai tiedot muuttuneet"
    ]


async def test_henkilon_noutobufferi(client, db_session, feikki_reititin):
    tuotanto_id, paiva_id = await _seed(db_session)
    henkilo = Henkilo(tuotanto_id=tuotanto_id, tyyppi=HenkiloTyyppi.CAST, nimi="Anna")
    db_session.add(henkilo)
    await db_session.flush()
    t = await _tehtava(db_session, paiva_id, "Nouto 1")
    t.henkilo_id = henkilo.id
    await db_session.commit()
    await _optimoi_ja_julkaise(client, paiva_id)

    henkilo.nouto_bufferi_min = 10
    await db_session.commit()

    assert (await _tila(client, paiva_id))["vanhentunut_syyt"] == ["tehtävää Nouto 1 muutettu"]


async def test_vuorokauden_vaihto(client, db_session, feikki_reititin):
    _, paiva_id = await _seed(db_session)
    await _optimoi_ja_julkaise(client, paiva_id)
    paiva = await db_session.get(Kuvauspaiva, paiva_id)
    paiva.vuorokausi_vaihtuu = time(5, 0)
    await db_session.commit()

    assert "kuvauspäivän vuorokauden vaihto muuttunut" in (await _tila(client, paiva_id))["vanhentunut_syyt"]


# ---------------------------------------------------------------------------
# Muutokset, jotka eivät vanhenna
# ---------------------------------------------------------------------------

async def test_huomiot_nimi_ja_toteutuneet_eivat_vanhenna(client, db_session, feikki_reititin):
    _, paiva_id = await _seed(db_session)
    await _optimoi_ja_julkaise(client, paiva_id)
    t = await _tehtava(db_session, paiva_id, "Nouto 1")
    t.huomiot = "lento myöhässä"
    t.nimi = "Nouto 1 (Anna)"
    t.mista_osoite = "Hotelli A, pääovi"  # sama koordinaatti
    pk = await _paiva_kuski(db_session, paiva_id, "Kuski A")
    pk.toteutunut_alku = time(6, 0)
    pk.toteutunut_loppu = time(15, 0)
    kuski = (await db_session.execute(select(Kuski).where(Kuski.nimi == "Kuski B"))).scalar_one()
    kuski.puhelin = "040 123"
    paiva = await db_session.get(Kuvauspaiva, paiva_id)
    paiva.huomiot = "sadevaraus"
    await db_session.commit()

    assert (await _tila(client, paiva_id))["vanhentunut"] is False


async def test_muutoksen_peruminen_poistaa_varoituksen(client, db_session, feikki_reititin):
    _, paiva_id = await _seed(db_session)
    await _optimoi_ja_julkaise(client, paiva_id)
    t = await _tehtava(db_session, paiva_id, "Nouto 1")
    t.henkiloita = 2
    await db_session.commit()
    assert (await _tila(client, paiva_id))["vanhentunut"] is True

    t.henkiloita = 1
    await db_session.commit()
    assert (await _tila(client, paiva_id))["vanhentunut"] is False


async def test_uusi_julkaisu_poistaa_varoituksen(client, db_session, feikki_reititin):
    _, paiva_id = await _seed(db_session)
    vanha_id = await _optimoi_ja_julkaise(client, paiva_id)
    t = await _tehtava(db_session, paiva_id, "Nouto 1")
    t.henkiloita = 2
    await db_session.commit()
    assert (await _tila(client, paiva_id))["vanhentunut"] is True

    uusi_id = await _optimoi_ja_julkaise(client, paiva_id)
    assert (await _tila(client, paiva_id))["vanhentunut"] is False

    # Listauksessa vanha versio näkyy yhä vanhentuneena, uusi ei.
    versiot = {v["id"]: v for v in (await client.get(f"/versiot?paiva_id={paiva_id}")).json()}
    assert versiot[vanha_id]["vanhentunut"] is True
    assert versiot[uusi_id]["vanhentunut"] is False


# ---------------------------------------------------------------------------
# Roolit ja tietosuoja
# ---------------------------------------------------------------------------

async def test_koordi_nakee_vanhentuneisuuden(client, db_session, feikki_reititin, koordi_otsakkeet):
    _, paiva_id = await _seed(db_session)
    await _optimoi_ja_julkaise(client, paiva_id)
    t = await _tehtava(db_session, paiva_id, "Nouto 1")
    t.henkiloita = 2
    await db_session.commit()

    assert (await _tila(client, paiva_id, headers=koordi_otsakkeet))["vanhentunut"] is True


async def test_kuski_ei_nae_vanhentuneisuutta(client, db_session, feikki_reititin, kirjaudu):
    _, paiva_id = await _seed(db_session)
    versio_id = await _optimoi_ja_julkaise(client, paiva_id)
    pk = await _paiva_kuski(db_session, paiva_id, "Kuski A")
    t = await _tehtava(db_session, paiva_id, "Nouto 1")
    t.henkiloita = 2
    await db_session.commit()
    kuski = await kirjaudu(KayttajaRooli.KUSKI, kuski_id=pk.kuski_id)

    tila = await _tila(client, paiva_id, headers=kuski)
    assert "vanhentunut" not in tila
    assert "vanhentunut_syyt" not in tila
    assert tila["viimeisin_versio_id"] == versio_id

    for vastaus in (
        await client.get(f"/versiot/{versio_id}", headers=kuski),
        await client.get(f"/versiot?paiva_id={paiva_id}", headers=kuski),
    ):
        assert vastaus.status_code == 200, vastaus.text
        assert "vanhentunut" not in str(vastaus.json())


async def test_anonymisointi_tyhjentaa_tiivisteet(client, db_session, feikki_reititin):
    tuotanto_id, paiva_id = await _seed(db_session)
    versio_id = await _optimoi_ja_julkaise(client, paiva_id)
    tuotanto = await db_session.get(Tuotanto, tuotanto_id)
    tuotanto.paattyy = date(2026, 7, 31)
    await db_session.commit()

    await anonymisoi_eraantyneet(db_session, date(2026, 12, 1))
    await db_session.commit()

    versio = (
        await db_session.execute(
            select(AjolistaVersio)
            .where(AjolistaVersio.id == versio_id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    # Anonymisointi passivoi myös testikäyttäjän, joten reittiä ei voi enää
    # kutsua. Tiivisteetön versio ei ole vanhentunut (ks. yllä).
    assert versio.syote_tiivisteet is None
