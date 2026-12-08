"""Yövuorot: kuvauspäivän vuorokauden vaihto (issue #53, Tanjan päätös 8.12.).

Kuvauspäivä, jonka call on 18:00 ja wrap 02:00, ei mahdu välille 00-24.
Asetuksella `vuorokausi_vaihtuu` (esim. 05:00) sitä aiemmat kellonajat
kuuluvat seuraavaan vuorokauteen. Testit kattavat muunnoksen, päivän
asetuksen validoinnin, optimoinnin, reoptimoinnin ja työvuororaportin.
"""

from datetime import date, time

from app.main import app
from app.models import (
    Ajoneuvo,
    AjolistaVersio,
    Keikka,
    Kuski,
    Kuvauspaiva,
    PaivaKuski,
    SopimusTyyppi,
    Tehtava,
    TehtavaTyyppi,
)
from app.services.router_client import get_router_client
from app.services.vuorokausi import ikkuna_min, paivan_minuutit
from tests.apu_tuotanto import hae_testituotanto
from tests.test_optimointi_router import FakeRouterClient

PVM = date(2026, 8, 3)


# ---------------------------------------------------------------------------
# Muunnos
# ---------------------------------------------------------------------------

def test_paivan_minuutit_ilman_vaihtoa():
    assert paivan_minuutit(time(2, 0), None) == 120
    assert paivan_minuutit(time(18, 0), None) == 18 * 60
    assert paivan_minuutit(None, time(5, 0)) is None


def test_paivan_minuutit_vaihdon_kanssa():
    vaihto = time(5, 0)
    assert paivan_minuutit(time(2, 0), vaihto) == 26 * 60
    assert paivan_minuutit(time(4, 59), vaihto) == 28 * 60 + 59
    assert paivan_minuutit(time(5, 0), vaihto) == 5 * 60  # vaihto itse kuuluu uuteen päivään
    assert paivan_minuutit(time(18, 0), vaihto) == 18 * 60


def test_ikkuna_yli_puolenyon():
    # Wrap 23:50, paluun noutoikkuna 25 min -> 00:15. Ei käänny väärin päin,
    # vaikka vaihtoa ei ole asetettu.
    assert ikkuna_min(time(23, 50), time(0, 15), None, "aikaisintaan") == (1430, 1455)
    assert ikkuna_min(time(23, 50), time(0, 15), time(5, 0), "aikaisintaan") == (1430, 1455)


def test_ikkuna_vaihdon_kohdalla_ankkuroituu():
    vaihto = time(5, 0)
    # Perillä 04:40-05:10: call 05:10 ratkaisee, ikkuna on saman aamun puolella.
    assert ikkuna_min(time(4, 40), time(5, 10), vaihto, "viimeistaan") == (280, 310)
    # Nouto 04:50-05:15 (wrap 04:50): wrap ratkaisee, ikkuna on yön puolella.
    assert ikkuna_min(time(4, 50), time(5, 15), vaihto, "aikaisintaan") == (28 * 60 + 50, 29 * 60 + 15)


def test_ikkuna_tavallinen_ja_puolikas():
    assert ikkuna_min(time(7, 30), time(8, 0), time(5, 0), "viimeistaan") == (450, 480)
    assert ikkuna_min(None, time(2, 0), time(5, 0), "viimeistaan") == (None, 26 * 60)


# ---------------------------------------------------------------------------
# Kuvauspäivän asetus
# ---------------------------------------------------------------------------

async def _luo_paiva(client, **kentat):
    tuotanto_id = (await client.get("/auth/mina")).json()["tuotanto_id"]
    return await client.post(
        "/kuvauspaivat",
        json={"tuotanto_id": tuotanto_id, "pvm": "2026-08-03", "call_time": "18:00:00", **kentat},
    )


async def test_paivan_vaihto_tallentuu(client):
    vastaus = await _luo_paiva(client, vuorokausi_vaihtuu="05:00:00")
    assert vastaus.status_code == 201, vastaus.text
    assert vastaus.json()["vuorokausi_vaihtuu"] == "05:00:00"


async def test_paivan_vaihto_oletuksena_tyhja(client):
    vastaus = await _luo_paiva(client)
    assert vastaus.status_code == 201, vastaus.text
    assert vastaus.json()["vuorokausi_vaihtuu"] is None


async def test_paivan_vaihto_enintaan_06(client):
    assert (await _luo_paiva(client, vuorokausi_vaihtuu="06:00:00")).status_code == 201


async def test_paivan_vaihto_yli_06_on_422(client):
    vastaus = await _luo_paiva(client, vuorokausi_vaihtuu="07:00:00")
    assert vastaus.status_code == 422
    assert "06:00" in vastaus.text


async def test_paivan_vaihto_0000_tarkoittaa_ei_vaihtoa(client):
    vastaus = await _luo_paiva(client, vuorokausi_vaihtuu="00:00:00")
    assert vastaus.status_code == 201
    assert vastaus.json()["vuorokausi_vaihtuu"] is None


# ---------------------------------------------------------------------------
# Optimointi
# ---------------------------------------------------------------------------

async def _yopaiva(db, vaihto: time | None, *, siirtyma_klo: time | None = None) -> int:
    """Call 18:00, wrap 02:00. Yksi kuski, yksi näyttelijä: nouto
    perille 18:00 ja paluu 02:00-02:25. Valinnaisesti siirtymä, jolla on vain
    perillä-aika (optimoijan oletusnoutoikkuna)."""
    tuotanto = await hae_testituotanto(db, tuntihinta_eur=20.0)
    paiva = Kuvauspaiva(
        tuotanto_id=tuotanto.id, pvm=PVM, call_time=time(18, 0),
        wrap_arvio=time(2, 0), vuorokausi_vaihtuu=vaihto,
    )
    db.add(paiva)
    kuski = Kuski(tuotanto_id=tuotanto.id, nimi="Yökuski", sopimus=SopimusTyyppi.KUUKAUSI,
                  koti_lat=60.0, koti_lon=24.0)
    auto = Ajoneuvo(tuotanto_id=tuotanto.id, nimi="Auto", mukavuuspaikat=4)
    db.add_all([kuski, auto])
    await db.flush()
    db.add(PaivaKuski(paiva_id=paiva.id, kuski_id=kuski.id, ajoneuvo_id=auto.id, tarjolla=True))
    hotelli, loc1, loc2 = (60.01, 24.0), (60.02, 24.0), (60.03, 24.0)
    db.add_all([
        Tehtava(paiva_id=paiva.id, tyyppi=TehtavaTyyppi.HENKILO, nimi="Nouto",
                henkiloita=1, mista_osoite="Hotelli", mista_lat=hotelli[0], mista_lon=hotelli[1],
                mihin_osoite="LOC1", mihin_lat=loc1[0], mihin_lon=loc1[1],
                perilla_viimeistaan=time(18, 0)),
        Tehtava(paiva_id=paiva.id, tyyppi=TehtavaTyyppi.PALUU, nimi="Paluu",
                henkiloita=1, mista_osoite="LOC1", mista_lat=loc1[0], mista_lon=loc1[1],
                mihin_osoite="Hotelli", mihin_lat=hotelli[0], mihin_lon=hotelli[1],
                nouto_aikaisintaan=time(2, 0), nouto_viimeistaan=time(2, 25)),
    ])
    if siirtyma_klo is not None:
        db.add(Tehtava(paiva_id=paiva.id, tyyppi=TehtavaTyyppi.SIIRTYMA, nimi="Siirtymä",
                       henkiloita=1, mista_osoite="LOC1", mista_lat=loc1[0], mista_lon=loc1[1],
                       mihin_osoite="LOC2", mihin_lat=loc2[0], mihin_lon=loc2[1],
                       perilla_viimeistaan=siirtyma_klo))
    await db.commit()
    return paiva.id


async def _optimoi(client, paiva_id: int, **kentat) -> dict:
    app.dependency_overrides[get_router_client] = lambda: FakeRouterClient()
    try:
        vastaus = await client.post(
            f"/paivat/{paiva_id}/optimoi", json={"aikaraja_s": 2, "skenaariot": False, **kentat}
        )
    finally:
        del app.dependency_overrides[get_router_client]
    assert vastaus.status_code == 200, vastaus.text
    return vastaus.json()


async def test_ilman_vaihtoa_yopaiva_ei_ratkea_jarkevasti(client, db_session):
    """Lähtötilanne, jonka asetus korjaa: 02:00 paluu tulkitaan aamuksi ennen
    18:00 noutoa, ja yhden kuskin 13 h:n vuoroon mahtuu vain toinen."""
    paiva_id = await _yopaiva(db_session, vaihto=None)
    data = await _optimoi(client, paiva_id)
    assert len(data["sijoittamatta"]) == 1


async def test_vaihdon_kanssa_yopaiva_ratkeaa(client, db_session):
    paiva_id = await _yopaiva(db_session, vaihto=time(5, 0))
    data = await _optimoi(client, paiva_id)

    assert data["sijoittamatta"] == []
    [kuski] = data["kuskit"]
    assert [k["nimi"] for k in kuski["keikat"]] == ["Nouto", "Paluu"]
    assert kuski["vuoro_alku"] == "17:55"
    assert kuski["vuoro_loppu"] == "02:05"
    assert kuski["kesto_min"] == 8 * 60 + 10
    paluu = kuski["keikat"][1]
    assert paluu["nouto_klo"] == "02:00"

    # Tallennettu ajolista: kellonajat, järjestys noudosta paluuseen.
    keikat = (await client.get("/keikat", params={"versio_id": data["versio_id"]})).json()
    jarj = sorted(keikat, key=lambda k: k["jarjestys"])
    assert [(k["nouto_klo"], k["jatto_klo"]) for k in jarj] == [
        ("17:55:00", "18:00:00"), ("02:00:00", "02:05:00"),
    ]


async def test_vaihdon_kanssa_siirtyma_yon_puolella_ratkeaa(client, db_session):
    """Tehtävä, jolla on vain perillä-aika 03:00, tarvitsee optimoijan
    oletusnoutoikkunan yli 26:00:n."""
    paiva_id = await _yopaiva(db_session, vaihto=time(5, 0), siirtyma_klo=time(3, 30))
    data = await _optimoi(client, paiva_id)
    assert data["sijoittamatta"] == []
    [kuski] = data["kuskit"]
    assert [k["nimi"] for k in kuski["keikat"]][-1] == "Siirtymä"


async def test_reoptimointi_yolla_lukitsee_illan_keikat(client, db_session):
    paiva_id = await _yopaiva(db_session, vaihto=time(5, 0))
    eka = await _optimoi(client, paiva_id)
    assert (await client.post(f"/versiot/{eka['versio_id']}/julkaise")).status_code == 200

    # Klo 01:00 yöllä: illan nouto on mennyt (lukittu), paluu on vielä edessä.
    toka = await _optimoi(client, paiva_id, nyt="01:00")
    assert toka["sijoittamatta"] == []
    keikat = {k["nimi"]: k for k in toka["kuskit"][0]["keikat"]}
    assert keikat["Nouto"]["lukittu"] is True
    assert keikat["Paluu"]["lukittu"] is False
    assert keikat["Paluu"]["nouto_klo"] == "02:00"


async def test_wrap_ennen_puoltayota_paluuikkuna_yli_puolenyon(client, db_session):
    """Bugikorjaus: wrap 23:50 + 25 min = 00:15. Ikkuna ei enää käänny
    väärin päin, joten paluu sijoittuu ilman vaihtoakin."""
    paiva_id = await _yopaiva(db_session, vaihto=None)
    tehtavat = (await client.get("/tehtavat", params={"paiva_id": paiva_id})).json()
    paluu_id = next(t["id"] for t in tehtavat if t["nimi"] == "Paluu")
    teht = await db_session.get(Tehtava, paluu_id)
    teht.nouto_aikaisintaan, teht.nouto_viimeistaan = time(23, 50), time(0, 15)
    await db_session.commit()

    data = await _optimoi(client, paiva_id)
    assert data["sijoittamatta"] == []


# ---------------------------------------------------------------------------
# Työvuororaportti
# ---------------------------------------------------------------------------

async def _raporttipaiva(db, vaihto: time | None) -> None:
    tuotanto = await hae_testituotanto(db)
    kuski = Kuski(tuotanto_id=tuotanto.id, nimi="Yökuski", sopimus=SopimusTyyppi.KUUKAUSI)
    paiva = Kuvauspaiva(tuotanto_id=tuotanto.id, pvm=PVM, call_time=time(18, 0),
                        vuorokausi_vaihtuu=vaihto)
    db.add_all([kuski, paiva])
    await db.flush()
    pk = PaivaKuski(paiva_id=paiva.id, kuski_id=kuski.id, tarjolla=True)
    versio = AjolistaVersio(paiva_id=paiva.id, versio_nro=1, julkaistu=True)
    db.add_all([pk, versio])
    await db.flush()
    for nro, (nouto, jatto) in enumerate(
        [(time(17, 30), time(18, 0)), (time(23, 45), time(0, 30)), (time(1, 30), time(2, 0))], 1
    ):
        t = Tehtava(paiva_id=paiva.id, tyyppi=TehtavaTyyppi.HENKILO, nimi=f"T{nro}",
                    mista_osoite="A", mihin_osoite="B")
        db.add(t)
        await db.flush()
        db.add(Keikka(versio_id=versio.id, tehtava_id=t.id, paiva_kuski_id=pk.id,
                      nouto_klo=nouto, jatto_klo=jatto, jarjestys=nro))
    await db.commit()


async def _raportin_paiva(client) -> dict:
    tuotanto_id = (await client.get("/auth/mina")).json()["tuotanto_id"]
    vastaus = await client.get(
        f"/tuotannot/{tuotanto_id}/tyovuororaportti",
        params={"alku": PVM.isoformat(), "loppu": PVM.isoformat()},
    )
    assert vastaus.status_code == 200, vastaus.text
    return vastaus.json()["kuskit"][0]["paivat"][0]


async def test_raportti_laskee_yovuoron_vaihdon_mukaan(client, db_session):
    await _raporttipaiva(db_session, vaihto=time(5, 0))
    paiva = await _raportin_paiva(client)
    assert paiva["suunniteltu_alku"] == "17:30:00"
    assert paiva["suunniteltu_loppu"] == "02:00:00"
    assert (paiva["tunnit"], paiva["yli_8_h"], paiva["yli_10_h"]) == (8.5, 0.5, 0.0)


async def test_raportti_ilman_vaihtoa_kuten_ennen(client, db_session):
    """Ilman asetusta päivä on 00-24: aikaisin nouto 01:30, myöhäisin jättö 18:00."""
    await _raporttipaiva(db_session, vaihto=None)
    paiva = await _raportin_paiva(client)
    assert paiva["suunniteltu_alku"] == "01:30:00"
    assert paiva["suunniteltu_loppu"] == "18:00:00"
