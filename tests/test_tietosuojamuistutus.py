"""Testit tietosuojamuistutukselle (ROADMAP P2b).

`laske_eraantyneet` lukee, mitä `python -m app.anonymisoi --erääntyneet`
tekisi, kantaa muuttamatta. Testit vertaavat sen lukuja komennon
kuiva-ajoon, jotta muistutus ja komento eivät pääse erkanemaan.
Data: sama kuin P2a:n testeissä (tests/test_anonymisointi.py).
"""

import logging
from datetime import date, time, timedelta

import pytest
from sqlalchemy import select

from app.anonymisoi import aja
from app.main import varoita_eraantyneista
from app.models import Henkilo, HenkiloTyyppi, Kayttaja, KayttajaRooli, Kuvauspaiva, Tuotanto
from app.services.anonymisointi import kanneaika_paattyy, laske_eraantyneet
from tests.apu_tuotanto import hae_testituotanto
from tests.test_anonymisointi import MATIN_PUHELIN, MATTI, TANAAN, _luo_data, _tuore

PAIVA = date(2026, 6, 1)  # _luo_data:n kuvauspäivä


def _kayttajien_maara(yv) -> int:
    return len(yv.kayttajat)


# ---------------------------------------------------------------------------
# Laskenta
# ---------------------------------------------------------------------------

async def test_eraantynyt_tuotanto_lasketaan_kuten_komento(client, db_session):
    d = await _luo_data(db_session, paattyy=TANAAN - timedelta(days=200))

    tila = await laske_eraantyneet(db_session, TANAAN)
    kuiva = await aja(db_session, eraantyneet=True, tanaan=TANAAN)  # perii lopuksi

    assert tila.odottaa
    assert tila.eraantyneet_tuotannot == [d.tuotanto_id] == kuiva.tuotannot
    assert tila.henkilot == len(kuiva.henkilot) == 2
    assert tila.kuskit == len(set(kuiva.kuskien_yhteystiedot) | set(kuiva.kuskien_nimet)) == 1
    # Kuskin tunnus ja kirjautuneen testikäyttäjän tunnus.
    assert tila.kayttajat == _kayttajien_maara(kuiva) == 2
    # Muistutus laskee kaikki tyhjennettävät vapaat tekstit: päivän huomio,
    # v1:n kommentti ja kolme tehtävän huomiota. Komento kirjaa henkilöiden
    # tehtävien huomiot tehtäviin, joten sen luku on pienempi.
    assert tila.vapaat_tekstit == 5
    assert tila.vapaat_tekstit >= kuiva.vapaat_tekstit > 0


async def test_laskenta_ei_muuta_mitaan(client, db_session):
    d = await _luo_data(db_session, paattyy=TANAAN - timedelta(days=200))

    await laske_eraantyneet(db_session, TANAAN)
    await db_session.commit()

    matti = await _tuore(db_session, Henkilo, d.matti_id)
    assert (matti.nimi, matti.puhelin, matti.aktiivinen) == (MATTI, MATIN_PUHELIN, True)


async def test_anonymisoinnin_jalkeen_mitaan_ei_odota(client, db_session):
    await _luo_data(db_session, paattyy=TANAAN - timedelta(days=200))

    await aja(db_session, eraantyneet=True, vahvista=True, tanaan=TANAAN)
    tila = await laske_eraantyneet(db_session, TANAAN)

    assert not tila.odottaa
    assert (tila.henkilot, tila.kuskit, tila.kayttajat, tila.vapaat_tekstit) == (0, 0, 0, 0)
    # Kuskin nimi jää kanneajan loppuun, joten seuraava erääntyminen on silloin.
    assert tila.seuraava_eraantyy == kanneaika_paattyy(PAIVA) + timedelta(days=1)


async def test_pyynnosta_anonymisoitu_henkilo_ei_odota(client, db_session):
    d = await _luo_data(db_session, paattyy=TANAAN - timedelta(days=200))
    await aja(db_session, henkilo_id=d.matti_id, vahvista=True, tanaan=TANAAN)

    tila = await laske_eraantyneet(db_session, TANAAN)

    assert tila.henkilot == 1  # vain Liisa


async def test_erääntymätön_tuotanto_kertoo_seuraavan_paivan(client, db_session):
    paattyy = TANAAN - timedelta(days=30)
    await _luo_data(db_session, paattyy=paattyy)

    tila = await laske_eraantyneet(db_session, TANAAN)

    assert not tila.odottaa
    assert tila.eraantyneet_tuotannot == []
    assert tila.seuraava_eraantyy == paattyy + timedelta(days=91)
    assert tila.ilman_paattymispaivaa == []


async def test_90_paivan_raja(client, db_session):
    """Päivänä paattyy + 90 tiedot saa vielä säilyttää, seuraavana ei."""
    await _luo_data(db_session, paattyy=TANAAN - timedelta(days=90))
    assert not (await laske_eraantyneet(db_session, TANAAN)).odottaa
    assert (await laske_eraantyneet(db_session, TANAAN + timedelta(days=1))).odottaa


async def test_ilman_paattymispaivaa_ei_erääny_ja_muistutus_kertoo(client, db_session):
    d = await _luo_data(db_session, paattyy=None)

    tila = await laske_eraantyneet(db_session, TANAAN)

    assert not tila.odottaa
    assert tila.ilman_paattymispaivaa == [(d.tuotanto_id, "Testituotanto")]
    # Kuskin nimen kanneaika lasketaan silti työpäivistä.
    assert tila.seuraava_eraantyy == kanneaika_paattyy(PAIVA) + timedelta(days=1)


async def test_kuskin_kanneaika_ilman_paattymispaivaa(client, db_session):
    d = await _luo_data(db_session, paattyy=None)
    myohaan = kanneaika_paattyy(PAIVA) + timedelta(days=1)

    tila = await laske_eraantyneet(db_session, myohaan)
    kuiva = await aja(db_session, eraantyneet=True, tanaan=myohaan)

    assert tila.henkilot == 0  # tuotanto ei erääny
    assert tila.kuskit == 1 and kuiva.kuskien_nimet == [d.tiina_id]
    assert tila.kayttajat == _kayttajien_maara(kuiva) == 1  # kuskin tunnus


async def test_tuore_tuotanto_ilman_paattymispaivaa_ei_muistuta(client, db_session):
    """Käynnissä oleva tuotanto ilman päättymispäivää on normaali tila."""
    await _luo_data(db_session, paattyy=None, paiva=TANAAN - timedelta(days=90))

    tila = await laske_eraantyneet(db_session, TANAAN)

    assert tila.ilman_paattymispaivaa == []


async def test_rajaus_tuotantoon(client, db_session):
    await _luo_data(db_session, paattyy=TANAAN - timedelta(days=200))
    toinen = Tuotanto(nimi="Toinen", paattyy=None)
    db_session.add(toinen)
    await db_session.flush()
    db_session.add(Kuvauspaiva(tuotanto_id=toinen.id, pvm=PAIVA, call_time=time(8, 0)))
    await db_session.commit()

    oma = await laske_eraantyneet(db_session, TANAAN, tuotanto_id=toinen.id)

    assert not oma.odottaa
    assert oma.ilman_paattymispaivaa == [(toinen.id, "Toinen")]


# ---------------------------------------------------------------------------
# Reitti GET /tietosuoja/eraantyneet
# ---------------------------------------------------------------------------

async def test_reitti_kertoo_eraantyneet(client, db_session):
    tanaan = date.today()
    d = await _luo_data(db_session, paattyy=tanaan - timedelta(days=200), paiva=tanaan - timedelta(days=210))

    vastaus = await client.get("/tietosuoja/eraantyneet")

    assert vastaus.status_code == 200, vastaus.text
    data = vastaus.json()
    assert data["odottaa"] is True
    assert data["henkiloita"] == 2
    assert data["kuskeja"] == 1
    assert data["kayttajia"] == 2
    assert data["vapaita_teksteja"] > 0
    assert data["eraantyneet_tuotannot"] == [d.tuotanto_id]
    assert data["ilman_paattymispaivaa"] == []
    # Vastauksessa ei ole nimiä eikä osoitteita.
    assert MATTI not in vastaus.text and MATIN_PUHELIN not in vastaus.text


async def test_reitti_ilman_paattymispaivaa(client, db_session):
    tuotanto = await hae_testituotanto(db_session)
    db_session.add(Kuvauspaiva(tuotanto_id=tuotanto.id, pvm=date.today() - timedelta(days=120), call_time=time(8, 0)))
    await db_session.commit()

    data = (await client.get("/tietosuoja/eraantyneet")).json()

    assert data["odottaa"] is False
    assert data["henkiloita"] == 0
    assert data["seuraava_eraantyy"] is None
    assert data["ilman_paattymispaivaa"] == [{"id": tuotanto.id, "nimi": "Testituotanto"}]


async def test_reitti_seuraava_eraantyy(client, db_session):
    paattyy = date.today() - timedelta(days=10)
    await hae_testituotanto(db_session, paattyy=paattyy)
    await db_session.commit()

    data = (await client.get("/tietosuoja/eraantyneet")).json()

    assert data["odottaa"] is False
    assert data["seuraava_eraantyy"] == (paattyy + timedelta(days=91)).isoformat()


async def test_koordi_nakee_kuski_ei(anon_client, koordi_otsakkeet, kuski_otsakkeet):
    koordi = await anon_client.get("/tietosuoja/eraantyneet", headers=koordi_otsakkeet)
    kuski = await anon_client.get("/tietosuoja/eraantyneet", headers=kuski_otsakkeet)
    ilman = await anon_client.get("/tietosuoja/eraantyneet")

    assert koordi.status_code == 200
    assert kuski.status_code == 403
    assert ilman.status_code == 401


async def test_reitti_nayttaa_vain_oman_tuotannon(client, db_session):
    """Toisen tuotannon erääntyneet eivät näy."""
    vieras = Tuotanto(nimi="Vieras", paattyy=date.today() - timedelta(days=200))
    db_session.add(vieras)
    await db_session.flush()
    db_session.add(Henkilo(tuotanto_id=vieras.id, tyyppi=HenkiloTyyppi.CAST, nimi="Vieras Henkilö"))
    await db_session.commit()

    data = (await client.get("/tietosuoja/eraantyneet")).json()

    assert data["odottaa"] is False
    assert vieras.id not in data["eraantyneet_tuotannot"]


# ---------------------------------------------------------------------------
# Käynnistysvaroitus
# ---------------------------------------------------------------------------

@pytest.fixture
def session_tehdas(engine):
    from sqlalchemy.ext.asyncio import async_sessionmaker
    return async_sessionmaker(engine, expire_on_commit=False)


async def test_kaynnistys_varoittaa_lokiin(client, db_session, session_tehdas, caplog):
    tanaan = date.today()
    await _luo_data(db_session, paattyy=tanaan - timedelta(days=200), paiva=tanaan - timedelta(days=210))

    with caplog.at_level(logging.WARNING, logger="app.main"):
        viesti = await varoita_eraantyneista(session_tehdas)

    assert viesti and "2 henkilöä" in viesti and "--erääntyneet" in viesti
    assert viesti in caplog.text
    assert MATTI not in caplog.text


async def test_kaynnistys_ei_varoita_turhaan(client, db_session, session_tehdas, caplog):
    await hae_testituotanto(db_session, paattyy=date.today())
    await db_session.commit()

    with caplog.at_level(logging.WARNING, logger="app.main"):
        assert await varoita_eraantyneista(session_tehdas) is None
    assert "anonymisointia" not in caplog.text


async def test_kaynnistys_ei_kaadu_tietokantavirheeseen(caplog):
    class Rikki:
        def __call__(self):
            raise OSError("ei yhteyttä")

    assert await varoita_eraantyneista(Rikki()) is None


async def test_kuskin_kayttaja_ja_kuski_lasketaan_vain_kerran(client, db_session):
    """Kuskin KUSKI-tunnus on sekä erääntyneen tuotannon tunnus että
    kuskin tunnus, mutta lasketaan yhtenä."""
    await _luo_data(db_session, paattyy=TANAAN - timedelta(days=200))
    tunnukset = (await db_session.execute(
        select(Kayttaja).where(Kayttaja.rooli == KayttajaRooli.KUSKI))).scalars().all()
    assert len(tunnukset) == 1
    tila = await laske_eraantyneet(db_session, TANAAN)
    assert tila.kayttajat == 2
