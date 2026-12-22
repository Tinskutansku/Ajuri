"""Testit tietosuoja-aukkojen korjauksille (ROADMAP P4).

1. Osoite tai koordinaatti ei päädy lokiin, kun ulkoinen palvelu vastaa virheellä.
2. Anonymisointi siivoaa välimuisteista myös osoitteet, jotka vaihdettiin
   ennen anonymisointia.
3. KUSKI ei näe tuotannon hintoja eikä ajolistaversion kommenttia.
"""

import logging
from datetime import date, time

import httpx
import pytest
from sqlalchemy import select

from app.anonymisoi import aja
from app.main import app
from app.models import AjolistaVersio, Geokoodi, Kuvauspaiva, Matka
from app.services import geocoder_client, router_client
from app.services.geocoder_client import NominatimGeocoder, get_geocoder_client
from app.services.osoite_ehdottaja import PhotonEhdottaja, get_osoite_ehdottaja
from app.services.router_client import OSRMRouterClient
from tests.apu_tuotanto import oma_tuotanto_id
from tests.conftest import FakeGeocoder

HINNAT = {"tuntihinta_eur", "taksi_aloitus_eur", "taksi_eur_km", "taksi_eur_min"}
AITO_ASIAKAS = httpx.AsyncClient


def _vastaa_429(moduuli, monkeypatch):
    """Ulkoinen palvelu vastaa 429 ilman verkkoa. httpx:n oma virheviesti
    sisältää silloin koko URL:n, kuten oikeassakin tilanteessa."""
    kuljetus = httpx.MockTransport(lambda _: httpx.Response(429))
    monkeypatch.setattr(moduuli.httpx, "AsyncClient", lambda **_: AITO_ASIAKAS(transport=kuljetus))


# --- 1. Lokit -----------------------------------------------------------

async def test_nominatimin_virhe_ei_kirjaa_osoitetta(client, caplog, monkeypatch):
    tuotanto_id = await oma_tuotanto_id(client)
    _vastaa_429(geocoder_client, monkeypatch)
    app.dependency_overrides[get_geocoder_client] = lambda: NominatimGeocoder()

    vastaus = await client.post("/henkilot", json={
        "tuotanto_id": tuotanto_id, "tyyppi": "cast", "nimi": "Testi", "osoite": "Salakatu 5",
    })

    assert vastaus.status_code == 201
    assert "Geokoodaus epäonnistui: HTTPStatusError 429" in caplog.text
    assert "Salakatu" not in caplog.text


async def test_photonin_virhe_ei_kirjaa_osoitetta(client, caplog):
    kuljetus = httpx.MockTransport(lambda _: httpx.Response(429))
    app.dependency_overrides[get_osoite_ehdottaja] = lambda: PhotonEhdottaja(transport=kuljetus)

    with caplog.at_level(logging.WARNING):
        vastaus = await client.get("/osoitteet/ehdota", params={"q": "Salakatu 5"})

    assert vastaus.status_code == 503
    assert "Osoite-ehdotukset epäonnistuivat: HTTPStatusError 429" in caplog.text
    assert "Salakatu" not in caplog.text


async def test_osrm_virhe_ei_kirjaa_koordinaatteja(caplog, monkeypatch):
    _vastaa_429(router_client, monkeypatch)
    loki = logging.getLogger("testi")
    pisteet = [(60.1234, 24.5678), (60.2, 24.9)]
    with pytest.raises(RuntimeError) as virhe:
        await OSRMRouterClient(base_url="https://osrm.invalid").matriisi(pisteet)
    # Kuten app/main.py:n 500-käsittelijä: traceback ja koko virheketju.
    loki.error("Odottamaton virhe", exc_info=virhe.value)

    assert "OSRM-kutsu epäonnistui: HTTPStatusError 429" in caplog.text
    assert "60.1234" not in caplog.text


# --- 2. Välimuistit -----------------------------------------------------

async def test_ennen_anonymisointia_vaihdettu_osoite_poistuu(client, db_session):
    tuotanto_id = await oma_tuotanto_id(client)
    app.dependency_overrides[get_geocoder_client] = lambda: FakeGeocoder(
        {"Vanhakatu 1": (60.1, 24.1), "Uusikatu 2": (60.2, 24.2), "Studio 3": (60.3, 24.3)}
    )
    runko = {"tuotanto_id": tuotanto_id, "tyyppi": "cast", "nimi": "Testi"}
    henkilo_id = (await client.post("/henkilot", json={**runko, "osoite": "Vanhakatu 1"})).json()["id"]
    await client.post("/lokaatiot", json={"tuotanto_id": tuotanto_id, "nimi": "Studio", "osoite": "Studio 3"})
    await client.put(f"/henkilot/{henkilo_id}", json={**runko, "osoite": "Uusikatu 2"})
    for lat, lon in ((60.1, 24.1), (60.2, 24.2), (60.3, 24.3)):
        db_session.add(Matka(mista_lat=lat, mista_lon=lon, mihin_lat=60.3, mihin_lon=24.3,
                             ajoaika_s=60, matka_m=1000, lahde="t"))
    await db_session.commit()

    yv = await aja(db_session, henkilo_id=henkilo_id, vahvista=True, tanaan=date(2026, 12, 22))

    # Lokaation osoite ja piste ovat yhä käytössä, joten ne jäävät.
    assert set((await db_session.execute(select(Geokoodi.osoite))).scalars()) == {"studio 3"}
    assert set((await db_session.execute(select(Matka.mista_lat))).scalars()) == {60.3}
    assert (yv.geokoodit, yv.matkat) == (2, 2)


# --- 3. Kuskin näkyvyys -------------------------------------------------

async def test_kuski_ei_nae_tuotannon_hintoja(client, kuski_otsakkeet, koordi_otsakkeet):
    tuotanto_id = await oma_tuotanto_id(client)

    async def rivit(otsakkeet):
        lista = (await client.get("/tuotannot", headers=otsakkeet)).json()
        yksi = (await client.get(f"/tuotannot/{tuotanto_id}", headers=otsakkeet)).json()
        return [*lista, yksi]

    kuskin = await rivit(kuski_otsakkeet)
    assert len(kuskin) == 2
    for rivi in kuskin:
        assert not HINNAT & rivi.keys()
        assert rivi["id"] == tuotanto_id and "nimi" in rivi and "paattyy" in rivi
    for otsakkeet in ({}, koordi_otsakkeet):  # {} = clientin oma TUOTANTO-token
        for rivi in await rivit(otsakkeet):
            assert HINNAT <= rivi.keys()


async def test_kuski_ei_nae_version_kommenttia(client, db_session, kuski_otsakkeet, koordi_otsakkeet):
    paiva = Kuvauspaiva(tuotanto_id=await oma_tuotanto_id(client), pvm=date(2026, 7, 1), call_time=time(8))
    db_session.add(paiva)
    await db_session.flush()
    versio = AjolistaVersio(paiva_id=paiva.id, versio_nro=1, julkaistu=True, kommentti="X sairastui")
    db_session.add(versio)
    await db_session.commit()

    for polku in ("/versiot", f"/versiot/{versio.id}"):
        kuskin = await client.get(polku, headers=kuski_otsakkeet)
        assert kuskin.status_code == 200
        assert "versio_nro" in kuskin.text and "kommentti" not in kuskin.text
        assert "X sairastui" in (await client.get(polku, headers=koordi_otsakkeet)).text
