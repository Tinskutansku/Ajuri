"""P1b: KUSKI näkee vain omien kyytiläistensä tiedot (Tanjan päätös 3A, PR #47).

- henkilöt, tehtävät ja päivän henkilöt: vain ne, jotka liittyvät kuskin
  omiin keikkoihin julkaistuissa versioissa. Muut -> 404 kuten N1:ssä.
- kuskit: oma rivi kokonaan, muista vain id ja nimi.
- TUOTANTO ja KOORDI näkevät kaiken kuten ennenkin.

Säännöt ovat app/omistus.py:ssä (rajaa_kuskin_*) ja kuskirivien kenttärajaus
app/response_filter.py:ssä (kuski_json).
"""

from datetime import date, time

import pytest

from tests.apu_tuotanto import hae_testituotanto

from app.models import (
    AjolistaVersio,
    Henkilo,
    HenkiloTyyppi,
    KayttajaRooli,
    Keikka,
    Kuski,
    Kuvauspaiva,
    PaivaHenkilo,
    PaivaKuski,
    SopimusTyyppi,
    Tehtava,
    TehtavaTyyppi,
)


async def _seed(db_session) -> dict:
    """Päivä 1, kuskit Tiina ja Pekka:

    v1 julkaistu:  Tiina: Ansa (henkilö) + Tavarat (ei henkilöä)   Pekka: Bertta
    v2 luonnos:    Tiina: Cecilia

    Päivä 2: Ansa on päivän henkilö, mutta Tiinalla ei ole sinä päivänä keikkaa.
    Daniel on rekisterissä, mutta ei missään keikassa.
    """
    tuotanto = await hae_testituotanto(db_session)
    p1 = Kuvauspaiva(tuotanto_id=tuotanto.id, pvm=date(2026, 7, 10), call_time=time(8, 0))
    p2 = Kuvauspaiva(tuotanto_id=tuotanto.id, pvm=date(2026, 7, 11), call_time=time(8, 0))
    tiina = Kuski(
        tuotanto_id=tuotanto.id, nimi="Tiina", sopimus=SopimusTyyppi.KUUKAUSI,
        puhelin="040 111", koti_osoite="Tiinankatu 1", koti_lat=60.1, koti_lon=24.1,
    )
    pekka = Kuski(
        tuotanto_id=tuotanto.id, nimi="Pekka", sopimus=SopimusTyyppi.TUNTI,
        puhelin="040 222", koti_osoite="Pekankatu 2", koti_lat=60.2, koti_lon=24.2,
    )
    h = {
        nimi: Henkilo(
            tuotanto_id=tuotanto.id, tyyppi=HenkiloTyyppi.CAST, nimi=nimi,
            puhelin=f"050 {nro}", osoite=f"{nimi}nkuja {nro}",
        )
        for nro, nimi in enumerate(("Ansa", "Bertta", "Cecilia", "Daniel"), start=1)
    }
    db_session.add_all([p1, p2, tiina, pekka, *h.values()])
    await db_session.flush()

    pk_tiina = PaivaKuski(paiva_id=p1.id, kuski_id=tiina.id)
    pk_pekka = PaivaKuski(paiva_id=p1.id, kuski_id=pekka.id)
    v1 = AjolistaVersio(paiva_id=p1.id, versio_nro=1, julkaistu=True)
    v2 = AjolistaVersio(paiva_id=p1.id, versio_nro=2, julkaistu=False)
    ph = {
        "ansa_p1": PaivaHenkilo(paiva_id=p1.id, henkilo_id=h["Ansa"].id, huomiot="matkalaukku"),
        "bertta_p1": PaivaHenkilo(paiva_id=p1.id, henkilo_id=h["Bertta"].id),
        "cecilia_p1": PaivaHenkilo(paiva_id=p1.id, henkilo_id=h["Cecilia"].id),
        "ansa_p2": PaivaHenkilo(paiva_id=p2.id, henkilo_id=h["Ansa"].id),
    }
    db_session.add_all([pk_tiina, pk_pekka, v1, v2, *ph.values()])
    await db_session.flush()

    def tehtava(nimi, henkilo):
        return Tehtava(
            paiva_id=p1.id, tyyppi=TehtavaTyyppi.HENKILO, nimi=nimi,
            henkilo_id=henkilo.id if henkilo else None, mista_osoite="A", mihin_osoite="B",
        )

    t = {
        "ansa": tehtava("Nouto Ansa", h["Ansa"]),
        "tavarat": tehtava("Tavarat", None),
        "bertta": tehtava("Nouto Bertta", h["Bertta"]),
        "cecilia": tehtava("Nouto Cecilia", h["Cecilia"]),
    }
    db_session.add_all(t.values())
    await db_session.flush()

    def keikka(versio, teht, pk, minuutti):
        return Keikka(
            versio_id=versio.id, tehtava_id=teht.id, paiva_kuski_id=pk.id,
            nouto_klo=time(7, minuutti), jatto_klo=time(7, minuutti + 20), jarjestys=1,
        )

    db_session.add_all([
        keikka(v1, t["ansa"], pk_tiina, 0),
        keikka(v1, t["tavarat"], pk_tiina, 5),
        keikka(v1, t["bertta"], pk_pekka, 0),
        keikka(v2, t["cecilia"], pk_tiina, 10),
    ])
    await db_session.commit()
    return {
        "p1": p1.id, "p2": p2.id, "tiina": tiina.id, "pekka": pekka.id,
        **{f"h_{nimi.lower()}": henkilo.id for nimi, henkilo in h.items()},
        **{f"t_{nimi}": teht.id for nimi, teht in t.items()},
        **{f"ph_{nimi}": rivi.id for nimi, rivi in ph.items()},
    }


@pytest.fixture
async def ids(db_session) -> dict:
    return await _seed(db_session)


@pytest.fixture
async def tiina(kirjaudu, ids) -> dict[str, str]:
    return await kirjaudu(KayttajaRooli.KUSKI, kuski_id=ids["tiina"])


# --- Henkilöt ---------------------------------------------------------------


async def test_kuski_nakee_henkiloista_vain_omat_kyytilaisensa(client, ids, tiina):
    rivit = (await client.get("/henkilot", headers=tiina)).json()
    assert [r["id"] for r in rivit] == [ids["h_ansa"]]
    # Oman kyytiläisen puhelin ja osoite näkyvät (kuskin päivänäkymä tarvitsee)
    assert rivit[0]["puhelin"] == "050 1"
    assert rivit[0]["osoite"] == "Ansankuja 1"


@pytest.mark.parametrize("henkilo", ["h_bertta", "h_cecilia", "h_daniel"])
async def test_kuski_ei_nae_muuta_henkiloa(client, ids, tiina, henkilo):
    """Bertta: toisen kuskin kyytiläinen. Cecilia: vain luonnosversiossa.
    Daniel: ei missään keikassa. Kaikki näyttävät olemattomilta."""
    olematon = await client.get("/henkilot/999999", headers=tiina)
    for polku in (f"/henkilot/{ids[henkilo]}", f"/henkilot/{ids[henkilo]}/kaytto"):
        vastaus = await client.get(polku, headers=tiina)
        assert vastaus.status_code == 404, polku
        assert vastaus.json() == olematon.json()


async def test_kuski_nakee_oman_kyytilaisensa_yksittain(client, ids, tiina):
    vastaus = await client.get(f"/henkilot/{ids['h_ansa']}", headers=tiina)
    assert vastaus.status_code == 200
    assert vastaus.json()["nimi"] == "Ansa"
    assert (await client.get(f"/henkilot/{ids['h_ansa']}/kaytto", headers=tiina)).status_code == 200


# --- Kuskit -----------------------------------------------------------------


async def test_kuski_nakee_oman_rivinsa_kokonaan_ja_muista_vain_nimen(client, ids, tiina):
    rivit = {r["id"]: r for r in (await client.get("/kuskit", headers=tiina)).json()}
    assert set(rivit) == {ids["tiina"], ids["pekka"]}

    oma = rivit[ids["tiina"]]
    assert oma["puhelin"] == "040 111"
    assert oma["koti_osoite"] == "Tiinankatu 1"
    assert oma["koti_lat"] == 60.1
    assert "tuntihinta_eur" not in oma and "pickup_bufferi_min" not in oma

    assert rivit[ids["pekka"]] == {"id": ids["pekka"], "nimi": "Pekka"}
    yksittain = await client.get(f"/kuskit/{ids['pekka']}", headers=tiina)
    assert yksittain.status_code == 200
    assert yksittain.json() == {"id": ids["pekka"], "nimi": "Pekka"}
    assert (await client.get(f"/kuskit/{ids['tiina']}", headers=tiina)).json()["puhelin"] == "040 111"


async def test_kuski_ilman_kuskilinkkia_ei_nae_kenenkaan_yhteystietoja(client, ids, kirjaudu):
    otsakkeet = await kirjaudu(KayttajaRooli.KUSKI)  # kuski_id puuttuu
    for rivi in (await client.get("/kuskit", headers=otsakkeet)).json():
        assert set(rivi) == {"id", "nimi"}
    assert (await client.get("/henkilot", headers=otsakkeet)).json() == []
    assert (await client.get("/tehtavat", headers=otsakkeet)).json() == []
    assert (await client.get("/paiva-henkilot", headers=otsakkeet)).json() == []


# --- Tehtävät ---------------------------------------------------------------


async def test_kuski_nakee_vain_omien_keikkojensa_tehtavat(client, ids, tiina):
    odotetut = sorted([ids["t_ansa"], ids["t_tavarat"]])
    for params in ({}, {"paiva_id": ids["p1"]}, {"paiva_id": ids["p1"], "sisalla_passiiviset": True}):
        rivit = (await client.get("/tehtavat", params=params, headers=tiina)).json()
        assert sorted(r["id"] for r in rivit) == odotetut, params

    assert (await client.get(f"/tehtavat/{ids['t_ansa']}", headers=tiina)).status_code == 200
    olematon = await client.get("/tehtavat/999999", headers=tiina)
    for muu in ("t_bertta", "t_cecilia"):
        vastaus = await client.get(f"/tehtavat/{ids[muu]}", headers=tiina)
        assert vastaus.status_code == 404, muu
        assert vastaus.json() == olematon.json()


# --- Päivän henkilöt --------------------------------------------------------


async def test_kuski_nakee_paivan_henkiloista_vain_omat_kyytilaiset(client, ids, tiina):
    rivit = (await client.get("/paiva-henkilot", headers=tiina)).json()
    assert [r["id"] for r in rivit] == [ids["ph_ansa_p1"]]
    assert rivit[0]["huomiot"] == "matkalaukku"
    # Päivä 2: Ansa on päivällä, mutta Tiina ei aja häntä sinä päivänä
    assert (await client.get("/paiva-henkilot", params={"paiva_id": ids["p2"]}, headers=tiina)).json() == []

    assert (await client.get(f"/paiva-henkilot/{ids['ph_ansa_p1']}", headers=tiina)).status_code == 200
    olematon = await client.get("/paiva-henkilot/999999", headers=tiina)
    for muu in ("ph_bertta_p1", "ph_cecilia_p1", "ph_ansa_p2"):
        vastaus = await client.get(f"/paiva-henkilot/{ids[muu]}", headers=tiina)
        assert vastaus.status_code == 404, muu
        assert vastaus.json() == olematon.json()


async def test_kyytilainen_nakyy_kun_versio_julkaistaan(client, db_session, ids, tiina):
    """Cecilia on Tiinan kyydissä vain luonnoksessa. Kun luonnos julkaistaan,
    hän tulee näkyviin. Säännöt lasketaan pyynnön hetkellä, ei välimuistista."""
    assert (await client.get(f"/henkilot/{ids['h_cecilia']}", headers=tiina)).status_code == 404
    for v in (await client.get("/versiot", params={"paiva_id": ids["p1"]})).json():
        if not v["julkaistu"]:
            (await db_session.get(AjolistaVersio, v["id"])).julkaistu = True
    await db_session.commit()
    assert (await client.get(f"/henkilot/{ids['h_cecilia']}", headers=tiina)).status_code == 200


# --- Muut roolit ennallaan ----------------------------------------------------


@pytest.mark.parametrize("rooli", [KayttajaRooli.TUOTANTO, KayttajaRooli.KOORDI])
async def test_tuotanto_ja_koordi_nakevat_kaiken(client, ids, kirjaudu, rooli):
    otsakkeet = await kirjaudu(rooli)
    assert len((await client.get("/henkilot", headers=otsakkeet)).json()) == 4
    assert len((await client.get("/tehtavat", headers=otsakkeet)).json()) == 4
    assert len((await client.get("/paiva-henkilot", headers=otsakkeet)).json()) == 4
    kuskit = {r["id"]: r for r in (await client.get("/kuskit", headers=otsakkeet)).json()}
    assert kuskit[ids["pekka"]]["puhelin"] == "040 222"
    assert kuskit[ids["pekka"]]["koti_osoite"] == "Pekankatu 2"
    assert "tuntihinta_eur" in kuskit[ids["pekka"]]
