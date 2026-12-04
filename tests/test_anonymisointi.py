"""Testit henkilötietojen anonymisoinnille (ROADMAP P2a, docs/tietosuoja.md kohta 4).

Data luodaan suoraan kantaan kirjautuneen testikäyttäjän tuotantoon, ja
anonymisointi ajetaan `app.anonymisoi.aja`-funktiolla kuten komento sen
ajaa. Reittitestit tarkistavat, ettei henkilötieto näy missään
anonymisoinnin jälkeen ja että vanhat ajolistat avautuvat yhä.
"""

import json
import logging
from dataclasses import dataclass
from datetime import date, time, timedelta

import pytest
from sqlalchemy import select

from app.anonymisoi import aja, main
from app.models import (
    AjolistaVersio,
    Geokoodi,
    Henkilo,
    HenkiloTyyppi,
    Kayttaja,
    KayttajaRooli,
    Keikka,
    Kuski,
    Kuvauspaiva,
    Lokaatio,
    Matka,
    PaivaHenkilo,
    PaivaKuski,
    SopimusTyyppi,
    Tehtava,
    TehtavaTyyppi,
    Tuotanto,
)
from app.services.anonymisointi import AnonymisointiVirhe, kanneaika_paattyy
from app.services.geokoodaus_cache import geokoodaa_valimuistilla
from tests.apu_tuotanto import hae_testituotanto
from tests.conftest import FakeGeocoder

TANAAN = date(2026, 12, 4)

# Henkilötiedot, joiden ei saa näkyä missään anonymisoinnin jälkeen.
MATTI = "Matti Meikäläinen"
MATIN_PUHELIN = "040 1112223"
MATIN_OSOITE = "Salakatu 5, Helsinki"
MATIN_PISTE = (60.1234, 24.5678)
TIINAN_PUHELIN = "050 9998887"
TIINAN_OSOITE = "Kuskintie 3, Espoo"
TIINAN_PISTE = (60.4444, 24.4444)

STUDIO_OSOITE = "Studiokatu 1"
STUDIO_PISTE = (60.2, 24.9)
HALLI_PISTE = (60.25, 24.95)
LIISAN_PISTE = (60.3, 24.3)


@dataclass
class Data:
    tuotanto_id: int
    matti_id: int
    liisa_id: int
    tiina_id: int
    studio_id: int
    paiva_id: int
    v1_id: int
    v2_id: int
    nouto_id: int
    paluu_id: int
    kasin_id: int
    liisan_nouto_id: int
    kuskin_tunnus_id: int


async def _luo_data(db, *, paattyy: date | None = None, paiva: date = date(2026, 6, 1)) -> Data:
    tuotanto = await hae_testituotanto(db, paattyy=paattyy)
    tid = tuotanto.id

    studio = Lokaatio(tuotanto_id=tid, nimi="Studio", osoite=STUDIO_OSOITE,
                      lat=STUDIO_PISTE[0], lon=STUDIO_PISTE[1], ajo_ohjeet="Portti B")
    halli = Lokaatio(tuotanto_id=tid, nimi="Halli", osoite="Hallitie 2",
                     lat=HALLI_PISTE[0], lon=HALLI_PISTE[1])
    matti = Henkilo(tuotanto_id=tid, tyyppi=HenkiloTyyppi.CAST, nimi=MATTI, roolinimi="Hamlet",
                    puhelin=MATIN_PUHELIN, osoite=MATIN_OSOITE, lat=MATIN_PISTE[0],
                    lon=MATIN_PISTE[1], huomiot="pähkinäallergia")
    liisa = Henkilo(tuotanto_id=tid, tyyppi=HenkiloTyyppi.CREW, nimi="Liisa Toinen", titteli="Valo",
                    puhelin="040 5555555", osoite="Muukatu 9", lat=LIISAN_PISTE[0], lon=LIISAN_PISTE[1])
    tiina = Kuski(tuotanto_id=tid, nimi="Tiina Kuski", puhelin=TIINAN_PUHELIN,
                  sopimus=SopimusTyyppi.TUNTI, tuntihinta_eur=25.0, koti_osoite=TIINAN_OSOITE,
                  koti_lat=TIINAN_PISTE[0], koti_lon=TIINAN_PISTE[1])
    db.add_all([studio, halli, matti, liisa, tiina])
    await db.flush()

    kuskin_tunnus = Kayttaja(tuotanto_id=tid, email="tiina@example.com", nimi="Tiina",
                             rooli=KayttajaRooli.KUSKI, kuski_id=tiina.id, salasana_hash="x")
    pv = Kuvauspaiva(tuotanto_id=tid, pvm=paiva, call_time=time(8, 0), wrap_arvio=time(18, 0),
                     huomiot="Matti sairastui iltapäivällä")
    db.add_all([kuskin_tunnus, pv])
    await db.flush()

    pk = PaivaKuski(paiva_id=pv.id, kuski_id=tiina.id,
                    toteutunut_alku=time(6, 30), toteutunut_loppu=time(19, 0))
    db.add_all([
        pk,
        PaivaHenkilo(paiva_id=pv.id, henkilo_id=matti.id, huomiot="muista matkalaukku"),
        PaivaHenkilo(paiva_id=pv.id, henkilo_id=liisa.id, huomiot="valot mukaan"),
    ])

    def tehtava(nimi, henkilo, mista, mista_piste, mihin, mihin_piste, tyyppi=TehtavaTyyppi.HENKILO,
                huomiot=None):
        return Tehtava(
            paiva_id=pv.id, tyyppi=tyyppi, nimi=nimi, henkilo_id=henkilo.id,
            mista_osoite=mista, mista_lat=mista_piste and mista_piste[0],
            mista_lon=mista_piste and mista_piste[1],
            mihin_osoite=mihin, mihin_lat=mihin_piste and mihin_piste[0],
            mihin_lon=mihin_piste and mihin_piste[1], huomiot=huomiot, generoitu=True,
        )

    nouto = tehtava(f"Nouto: {MATTI}", matti, MATIN_OSOITE, MATIN_PISTE, STUDIO_OSOITE, STUDIO_PISTE,
                    huomiot="soita ovelta")
    paluu = tehtava(f"Paluu: {MATTI}", matti, STUDIO_OSOITE, STUDIO_PISTE, MATIN_OSOITE, MATIN_PISTE,
                    tyyppi=TehtavaTyyppi.PALUU)
    # Käsin lisätty: kutsumanimi, lentokenttä ilman lokaatiota
    kasin = tehtava("Kenttäkyyti Masa", matti, "Lentoasema T2", None, STUDIO_OSOITE, STUDIO_PISTE,
                    huomiot="lento laskeutuu 15:25")
    liisan_nouto = tehtava("Nouto: Liisa Toinen", liisa, "Muukatu 9", LIISAN_PISTE,
                           STUDIO_OSOITE, STUDIO_PISTE, huomiot="tuo kahvit")
    db.add_all([nouto, paluu, kasin, liisan_nouto])
    await db.flush()

    v1 = AjolistaVersio(paiva_id=pv.id, versio_nro=1, julkaistu=True, kokonaiskustannus_eur=300.0,
                        kommentti="Matti sairastui, v1")
    v2 = AjolistaVersio(paiva_id=pv.id, versio_nro=2, kokonaiskustannus_eur=320.0)
    db.add_all([v1, v2])
    await db.flush()
    for versio, siirto in ((v1, 0), (v2, 10)):
        for nro, t in enumerate([nouto, kasin, liisan_nouto, paluu], start=1):
            db.add(Keikka(versio_id=versio.id, tehtava_id=t.id, paiva_kuski_id=pk.id,
                          nouto_klo=time(6 + nro, siirto), jatto_klo=time(6 + nro, 30 + siirto),
                          jarjestys=nro))

    # Välimuistit: osoitteet normalisoituna, pisteet pyöristettyinä.
    db.add_all([
        Geokoodi(osoite="salakatu 5, helsinki", lat=MATIN_PISTE[0], lon=MATIN_PISTE[1], lahde="t"),
        Geokoodi(osoite="lentoasema t2", lat=60.31, lon=24.96, lahde="t"),
        Geokoodi(osoite="kuskintie 3, espoo", lat=TIINAN_PISTE[0], lon=TIINAN_PISTE[1], lahde="t"),
        Geokoodi(osoite="muukatu 9", lat=LIISAN_PISTE[0], lon=LIISAN_PISTE[1], lahde="t"),
        Geokoodi(osoite="studiokatu 1", lat=STUDIO_PISTE[0], lon=STUDIO_PISTE[1], lahde="t"),
    ])

    def matka(a, b):
        return Matka(mista_lat=a[0], mista_lon=a[1], mihin_lat=b[0], mihin_lon=b[1],
                     ajoaika_s=600, matka_m=5000.0, lahde="t")

    db.add_all([
        matka(MATIN_PISTE, STUDIO_PISTE), matka(STUDIO_PISTE, MATIN_PISTE),
        matka(TIINAN_PISTE, STUDIO_PISTE),
        matka(LIISAN_PISTE, STUDIO_PISTE),
        matka(STUDIO_PISTE, HALLI_PISTE),
    ])
    await db.commit()
    return Data(
        tuotanto_id=tid, matti_id=matti.id, liisa_id=liisa.id, tiina_id=tiina.id,
        studio_id=studio.id, paiva_id=pv.id, v1_id=v1.id, v2_id=v2.id, nouto_id=nouto.id,
        paluu_id=paluu.id, kasin_id=kasin.id, liisan_nouto_id=liisan_nouto.id,
        kuskin_tunnus_id=kuskin_tunnus.id,
    )


async def _tuore(db, malli, id_):
    db.expire_all()
    return await db.get(malli, id_)


async def _geokoodit(db) -> set[str]:
    return set((await db.execute(select(Geokoodi.osoite))).scalars())


async def _matkat(db) -> set[tuple]:
    return {
        ((m.mista_lat, m.mista_lon), (m.mihin_lat, m.mihin_lon))
        for m in (await db.execute(select(Matka))).scalars()
    }


# ---------------------------------------------------------------------------
# Henkilö pyynnöstä
# ---------------------------------------------------------------------------

async def test_henkilo_pyynnosta_ylikirjoittaa_kaiken(client, db_session):
    d = await _luo_data(db_session)

    yv = await aja(db_session, henkilo_id=d.matti_id, vahvista=True, tanaan=TANAAN)

    assert yv.henkilot == [d.matti_id]
    matti = await _tuore(db_session, Henkilo, d.matti_id)
    assert matti.nimi == f"Poistettu henkilö #{d.matti_id}"
    for kentta in ("roolinimi", "titteli", "puhelin", "osoite", "lat", "lon", "huomiot"):
        assert getattr(matti, kentta) is None, kentta
    assert matti.aktiivinen is False

    # Tehtävät: nimi korvataan, henkilön pää tyhjennetään, lokaatio jää.
    nouto = await db_session.get(Tehtava, d.nouto_id)
    assert nouto.nimi == f"Nouto: Poistettu henkilö #{d.matti_id}"
    assert (nouto.mista_osoite, nouto.mista_lat, nouto.mista_lon) == ("", None, None)
    assert (nouto.mihin_osoite, nouto.mihin_lat) == (STUDIO_OSOITE, STUDIO_PISTE[0])
    assert nouto.huomiot is None
    paluu = await db_session.get(Tehtava, d.paluu_id)
    assert paluu.mista_osoite == STUDIO_OSOITE
    assert (paluu.mihin_osoite, paluu.mihin_lat) == ("", None)
    kasin = await db_session.get(Tehtava, d.kasin_id)
    assert kasin.nimi == f"Tehtävä #{d.kasin_id} (poistettu henkilö)"
    assert kasin.mista_osoite == ""
    assert kasin.mihin_osoite == STUDIO_OSOITE
    assert kasin.huomiot is None

    ph = (await db_session.execute(
        select(PaivaHenkilo).where(PaivaHenkilo.henkilo_id == d.matti_id))).scalar_one()
    assert ph.huomiot is None

    # Muut eivät muutu: toinen henkilö, lokaatio, ja pyynnöstä tehtäessä
    # päivän ja version vapaat tekstit jäävät (ne tyhjenevät vasta 90 pv kohdalla).
    liisa = await db_session.get(Henkilo, d.liisa_id)
    assert (liisa.nimi, liisa.osoite) == ("Liisa Toinen", "Muukatu 9")
    assert (await db_session.get(Tehtava, d.liisan_nouto_id)).huomiot == "tuo kahvit"
    assert (await db_session.get(Lokaatio, d.studio_id)).osoite == STUDIO_OSOITE
    assert (await db_session.get(Kuvauspaiva, d.paiva_id)).huomiot is not None

    # Välimuistit: Matin osoitteet ja pisteet pois, muut jäävät.
    assert await _geokoodit(db_session) == {"kuskintie 3, espoo", "muukatu 9", "studiokatu 1"}
    assert MATIN_PISTE not in {p for pari in await _matkat(db_session) for p in pari}
    assert len(await _matkat(db_session)) == 3
    assert yv.geokoodit == 2 and yv.matkat == 2


async def test_anonymisointi_on_idempotentti(client, db_session):
    d = await _luo_data(db_session)
    await aja(db_session, henkilo_id=d.matti_id, vahvista=True, tanaan=TANAAN)

    toinen = await aja(db_session, henkilo_id=d.matti_id, vahvista=True, tanaan=TANAAN)

    assert toinen.on_tyhja()
    kasin = await _tuore(db_session, Tehtava, d.kasin_id)
    assert kasin.nimi == f"Tehtävä #{d.kasin_id} (poistettu henkilö)"


async def test_kuiva_ajo_ei_muuta_mitaan(client, db_session):
    d = await _luo_data(db_session, paattyy=TANAAN - timedelta(days=200))
    geokoodit_ennen = await _geokoodit(db_session)
    matkat_ennen = await _matkat(db_session)

    yv = await aja(db_session, eraantyneet=True, tanaan=TANAAN)  # ei vahvista

    assert d.matti_id in yv.henkilot  # kertoo silti, mitä tehtäisiin
    assert yv.geokoodit > 0
    matti = await _tuore(db_session, Henkilo, d.matti_id)
    assert (matti.nimi, matti.puhelin, matti.aktiivinen) == (MATTI, MATIN_PUHELIN, True)
    tiina = await db_session.get(Kuski, d.tiina_id)
    assert tiina.koti_osoite == TIINAN_OSOITE
    assert (await db_session.get(Tehtava, d.nouto_id)).mista_osoite == MATIN_OSOITE
    assert (await db_session.get(Kuvauspaiva, d.paiva_id)).huomiot is not None
    assert (await db_session.get(Kayttaja, d.kuskin_tunnus_id)).email == "tiina@example.com"
    assert await _geokoodit(db_session) == geokoodit_ennen
    assert await _matkat(db_session) == matkat_ennen


# ---------------------------------------------------------------------------
# Kuski pyynnöstä
# ---------------------------------------------------------------------------

async def test_kuski_pyynnosta_nimi_ja_tunnit_jaavat(client, db_session):
    d = await _luo_data(db_session)

    yv = await aja(db_session, kuski_id=d.tiina_id, vahvista=True, tanaan=TANAAN)

    tiina = await _tuore(db_session, Kuski, d.tiina_id)
    assert (tiina.puhelin, tiina.koti_osoite, tiina.koti_lat, tiina.koti_lon) == (None,) * 4
    assert tiina.aktiivinen is False
    # Työaikakirjanpito säilyy kanneajan loppuun.
    assert tiina.nimi == "Tiina Kuski"
    assert (tiina.sopimus, tiina.tuntihinta_eur) == (SopimusTyyppi.TUNTI, 25.0)
    pk = (await db_session.execute(select(PaivaKuski).where(PaivaKuski.kuski_id == d.tiina_id))).scalar_one()
    assert (pk.toteutunut_alku, pk.toteutunut_loppu) == (time(6, 30), time(19, 0))
    keikkoja = (await db_session.execute(select(Keikka).where(Keikka.paiva_kuski_id == pk.id))).scalars().all()
    assert len(keikkoja) == 8

    # KUSKI-tunnus anonymisoidaan samalla.
    tunnus = await db_session.get(Kayttaja, d.kuskin_tunnus_id)
    assert tunnus.email == f"poistettu-{d.kuskin_tunnus_id}@poistettu.invalid"
    assert tunnus.nimi == f"Poistettu käyttäjä #{d.kuskin_tunnus_id}"
    assert (tunnus.salasana_hash, tunnus.aktiivinen) == (None, False)
    assert yv.kayttajat == [d.kuskin_tunnus_id]

    assert "kuskintie 3, espoo" not in await _geokoodit(db_session)
    assert TIINAN_PISTE not in {p for pari in await _matkat(db_session) for p in pari}
    assert yv.varoitukset == []  # päivä 1.6.2026 on mennyt


async def test_kuski_pyynnosta_varoittaa_tulevasta_paivasta(client, db_session):
    d = await _luo_data(db_session, paiva=TANAAN + timedelta(days=3))

    yv = await aja(db_session, kuski_id=d.tiina_id, tanaan=TANAAN)

    assert len(yv.varoitukset) == 1
    assert (TANAAN + timedelta(days=3)).isoformat() in yv.varoitukset[0]


async def test_kayttaja_pyynnosta(client, db_session):
    d = await _luo_data(db_session)

    yv = await aja(db_session, kayttaja_id=d.kuskin_tunnus_id, vahvista=True, tanaan=TANAAN)

    tunnus = await _tuore(db_session, Kayttaja, d.kuskin_tunnus_id)
    assert tunnus.email.endswith("@poistettu.invalid")
    assert tunnus.aktiivinen is False
    # Pelkkä tunnus: kuskin yhteystiedot jäävät, ja siitä varoitetaan.
    assert (await db_session.get(Kuski, d.tiina_id)).puhelin == TIINAN_PUHELIN
    assert "--kuski-id" in yv.varoitukset[0]


async def test_anonymisoitu_kayttaja_ei_paase_sisaan(anon_client, client, db_session):
    from app.auth import hashaa_salasana

    d = await _luo_data(db_session)
    tunnus = await db_session.get(Kayttaja, d.kuskin_tunnus_id)
    tunnus.salasana_hash = hashaa_salasana("salasana-123456")
    await db_session.commit()
    ok = await anon_client.post("/auth/kirjaudu", json={"email": "tiina@example.com",
                                                        "salasana": "salasana-123456"})
    assert ok.status_code == 200, ok.text

    await aja(db_session, kayttaja_id=d.kuskin_tunnus_id, vahvista=True, tanaan=TANAAN)

    vastaus = await anon_client.post("/auth/kirjaudu", json={"email": "tiina@example.com",
                                                             "salasana": "salasana-123456"})
    assert vastaus.status_code == 401


# ---------------------------------------------------------------------------
# Erääntyneet: 90 päivää ja kanneaika
# ---------------------------------------------------------------------------

async def test_eraantynyt_tuotanto_anonymisoidaan_kokonaan(client, db_session):
    d = await _luo_data(db_session, paattyy=TANAAN - timedelta(days=91))

    yv = await aja(db_session, eraantyneet=True, vahvista=True, tanaan=TANAAN)

    assert yv.tuotannot == [d.tuotanto_id]
    assert sorted(yv.henkilot) == sorted([d.matti_id, d.liisa_id])
    assert yv.kuskien_yhteystiedot == [d.tiina_id]
    assert yv.kuskien_nimet == []  # kanneaika ei ole täynnä

    for hid in (d.matti_id, d.liisa_id):
        h = await _tuore(db_session, Henkilo, hid)
        assert h.nimi == f"Poistettu henkilö #{hid}" and h.osoite is None and h.puhelin is None
    tiina = await db_session.get(Kuski, d.tiina_id)
    assert tiina.nimi == "Tiina Kuski" and tiina.koti_osoite is None and tiina.puhelin is None

    # Kaikki tuotannon käyttäjätunnukset (myös testin oma TUOTANTO-tunnus).
    tunnukset = (await db_session.execute(
        select(Kayttaja).where(Kayttaja.tuotanto_id == d.tuotanto_id))).scalars().all()
    assert tunnukset and all(not k.aktiivinen and k.email.endswith(".invalid") for k in tunnukset)

    # Vapaat tekstit (päätös 2A)
    assert (await db_session.get(Kuvauspaiva, d.paiva_id)).huomiot is None
    assert (await db_session.get(AjolistaVersio, d.v1_id)).kommentti is None
    assert (await db_session.get(Tehtava, d.liisan_nouto_id)).huomiot is None

    # Lokaatiot ja niiden pisteet jäävät, samoin lokaatioiden välinen matka.
    studio = await db_session.get(Lokaatio, d.studio_id)
    assert (studio.osoite, studio.lat, studio.lon, studio.ajo_ohjeet) == (
        STUDIO_OSOITE, STUDIO_PISTE[0], STUDIO_PISTE[1], "Portti B")
    assert await _matkat(db_session) == {(STUDIO_PISTE, HALLI_PISTE)}
    assert await _geokoodit(db_session) == {"studiokatu 1"}


@pytest.mark.parametrize("paattyy", [None, TANAAN - timedelta(days=90), TANAAN])
async def test_tuotanto_ei_erääny_ennen_aikojaan(client, db_session, paattyy):
    """Ilman päättymispäivää ei erääny (päätös 1B). Raja: 90 pv täynnä vasta seuraavana päivänä."""
    d = await _luo_data(db_session, paattyy=paattyy, paiva=date(2025, 1, 10))

    yv = await aja(db_session, eraantyneet=True, vahvista=True, tanaan=TANAAN)

    assert yv.on_tyhja()
    assert (await _tuore(db_session, Henkilo, d.matti_id)).nimi == MATTI


def test_kanneajan_laskenta():
    # docs/tietosuoja.md: viimeinen työpäivä 15.11.2026 → kanneaika päättyy 31.12.2028
    assert kanneaika_paattyy(date(2026, 11, 15)) == date(2028, 12, 31)
    assert kanneaika_paattyy(date(2026, 1, 1)) == date(2028, 12, 31)


async def test_kuskin_nimi_anonymisoidaan_kanneajan_jalkeen(client, db_session):
    # Viimeinen työpäivä 1.6.2023 → kanneaika päättyi 31.12.2025.
    d = await _luo_data(db_session, paattyy=date(2023, 6, 30), paiva=date(2023, 6, 1))

    yv = await aja(db_session, eraantyneet=True, vahvista=True, tanaan=TANAAN)

    assert yv.kuskien_nimet == [d.tiina_id]
    tiina = await _tuore(db_session, Kuski, d.tiina_id)
    assert tiina.nimi == f"Poistettu kuski #{d.tiina_id}"
    # Tunnit ja kustannukset jäävät riveinä.
    assert tiina.tuntihinta_eur == 25.0
    pk = (await db_session.execute(select(PaivaKuski).where(PaivaKuski.kuski_id == d.tiina_id))).scalar_one()
    assert pk.toteutunut_loppu == time(19, 0)
    assert (await db_session.get(AjolistaVersio, d.v1_id)).kokonaiskustannus_eur == 300.0


async def test_kuskin_nimi_jaa_kanneajan_ajan(client, db_session):
    # Viimeinen työpäivä 1.3.2025 → kanneaika päättyy 31.12.2027.
    d = await _luo_data(db_session, paattyy=date(2025, 3, 31), paiva=date(2025, 3, 1))

    yv = await aja(db_session, eraantyneet=True, vahvista=True, tanaan=TANAAN)

    assert yv.kuskien_yhteystiedot == [d.tiina_id]
    assert yv.kuskien_nimet == []
    tiina = await _tuore(db_session, Kuski, d.tiina_id)
    assert tiina.nimi == "Tiina Kuski"
    assert tiina.koti_osoite is None and tiina.puhelin is None


# ---------------------------------------------------------------------------
# Reitit anonymisoinnin jälkeen
# ---------------------------------------------------------------------------

async def test_vanhat_ajolistat_avautuvat_eika_henkilotieto_nay(client, db_session):
    d = await _luo_data(db_session)
    await aja(db_session, henkilo_id=d.matti_id, vahvista=True, tanaan=TANAAN)
    await aja(db_session, kuski_id=d.tiina_id, vahvista=True, tanaan=TANAAN)

    reitit = [
        "/henkilot?sisalla_passiiviset=true",
        f"/henkilot/{d.matti_id}",
        f"/henkilot/{d.matti_id}/kaytto",
        "/kuskit?sisalla_passiiviset=true",
        f"/kuskit/{d.tiina_id}",
        "/tehtavat?sisalla_passiiviset=true",
        f"/tehtavat/{d.nouto_id}",
        "/paiva-henkilot",
        "/paiva-kuskit",
        "/kuvauspaivat",
        "/lokaatiot",
        "/versiot",
        # Vanha ajolista, tulostusversio (sama data) ja versiodiffi
        f"/versiot/{d.v1_id}",
        f"/keikat?versio_id={d.v1_id}",
        f"/versiot/{d.v1_id}/diff/{d.v2_id}",
        "/keikat",
    ]
    salaiset = [MATTI, "Meikäläinen", MATIN_PUHELIN, "Salakatu", "Hamlet", "pähkinäallergia",
                "Masa", "Lentoasema", "matkalaukku", "soita ovelta", "lento laskeutuu",
                str(MATIN_PISTE[0]), TIINAN_PUHELIN, "Kuskintie", str(TIINAN_PISTE[0])]
    passivoidut = {f"/henkilot/{d.matti_id}", f"/kuskit/{d.tiina_id}"}
    for reitti in reitit:
        vastaus = await client.get(reitti)
        # Passivoitu henkilö ja kuski ovat yksittäishaussa 404 (soft delete).
        sallitut = {200, 404} if reitti in passivoidut else {200}
        assert vastaus.status_code in sallitut, (reitti, vastaus.text)
        teksti = json.dumps(vastaus.json(), ensure_ascii=False)
        for salainen in salaiset:
            assert salainen not in teksti, (reitti, salainen)

    keikat = (await client.get(f"/keikat?versio_id={d.v1_id}")).json()
    assert len(keikat) == 4
    diff = (await client.get(f"/versiot/{d.v1_id}/diff/{d.v2_id}")).json()
    assert diff  # avautuu, rakenne testataan test_versiodiff.py:ssä


async def test_geokoodausvalimuisti_ei_paljasta_osoitetta(client, db_session):
    """Poistetun osoitteen geokoodaus ei löydy välimuistista, vaan
    kysytään uudelleen geokooderilta, jos sitä joskus tarvitaan."""
    d = await _luo_data(db_session)
    await aja(db_session, henkilo_id=d.matti_id, vahvista=True, tanaan=TANAAN)

    rivi = (await db_session.execute(
        select(Geokoodi).where(Geokoodi.osoite == "salakatu 5, helsinki"))).scalar_one_or_none()
    assert rivi is None
    geocoder = FakeGeocoder()
    await geokoodaa_valimuistilla(db_session, MATIN_OSOITE, geocoder)
    assert geocoder.kutsut == [MATIN_OSOITE]


async def test_yhteinen_osoite_jaa_valimuistiin(client, db_session):
    """Hotelli, jossa toinenkin henkilö asuu, jää välimuistiin."""
    d = await _luo_data(db_session)
    tuotanto = await db_session.get(Tuotanto, d.tuotanto_id)
    db_session.add(Henkilo(tuotanto_id=tuotanto.id, tyyppi=HenkiloTyyppi.CAST, nimi="Naapuri",
                           osoite="SALAKATU 5,  Helsinki", lat=MATIN_PISTE[0], lon=MATIN_PISTE[1]))
    await db_session.commit()

    yv = await aja(db_session, henkilo_id=d.matti_id, vahvista=True, tanaan=TANAAN)

    assert "salakatu 5, helsinki" in await _geokoodit(db_session)
    assert (MATIN_PISTE, STUDIO_PISTE) in await _matkat(db_session)
    assert yv.geokoodit == 1  # vain lentoasema


# ---------------------------------------------------------------------------
# Komento
# ---------------------------------------------------------------------------

async def test_virheelliset_valinnat(client, db_session):
    with pytest.raises(AnonymisointiVirhe):
        await aja(db_session, tanaan=TANAAN)
    with pytest.raises(AnonymisointiVirhe):
        await aja(db_session, henkilo_id=1, kuski_id=1, tanaan=TANAAN)
    with pytest.raises(AnonymisointiVirhe, match="Henkilöä 9999"):
        await aja(db_session, henkilo_id=9999, tanaan=TANAAN)


def test_komento_vaatii_tilan_ja_estaa_ristiriidan(capsys):
    with pytest.raises(SystemExit):
        main([])
    with pytest.raises(SystemExit):
        main(["--henkilo-id", "1", "--kuski-id", "2"])
    with pytest.raises(SystemExit):
        main(["--erääntyneet", "--vahvista", "--kuiva-ajo"])


async def test_vahvistettu_ajo_kirjataan_lokiin_ilman_nimia(client, db_session, caplog):
    d = await _luo_data(db_session)
    with caplog.at_level(logging.WARNING, logger="app.anonymisoi"):
        await aja(db_session, henkilo_id=d.matti_id, vahvista=True, tanaan=TANAAN)
    assert "Anonymisointi ajettu" in caplog.text
    assert MATTI not in caplog.text and "Salakatu" not in caplog.text


async def test_geokoodausvirhe_ei_kirjaa_osoitetta_lokiin(db_session, caplog):
    class RikkinainenGeocoder(FakeGeocoder):
        async def geokoodaa(self, osoite):
            raise RuntimeError("Nominatim ei vastaa")

    with caplog.at_level(logging.ERROR):
        await geokoodaa_valimuistilla(db_session, MATIN_OSOITE, RikkinainenGeocoder())
    assert "Geokoodaus epäonnistui" in caplog.text
    assert "Salakatu" not in caplog.text
