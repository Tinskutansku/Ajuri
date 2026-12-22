"""L5: poistetun kuskin tunnus sulkeutuu, salasanan voi vaihtaa ja vaihto
katkaisee vanhat istunnot. Lisäksi komento app.hallitse_kayttajaa."""

import pytest
from sqlalchemy import select

from app.auth import hashaa_salasana, luo_token
from app.config import settings
from app.hallitse_kayttajaa import HallintaVirhe, avaa, sulje, vaihda_salasana
from app.models import Kayttaja, KayttajaRooli, Kuski, SopimusTyyppi
from app.routers.auth import DEMOTUNNUSTA_EI_VOI_MUUTTAA, SAMA_SALASANA, VAARA_NYKYINEN, VAARA_TUNNUS
from app.seed import DEMOKAYTTAJAT, seed

VANHA = "vanha-salasana-1"
UUSI = "uusi-salasana-22"
EMAIL = "kuski@example.com"


@pytest.fixture
async def kuskin_tunnus(db_session, tuotanto_id):
    kuski = Kuski(tuotanto_id=tuotanto_id, nimi="Kalle", sopimus=SopimusTyyppi.TUNTI)
    db_session.add(kuski)
    await db_session.flush()
    k = Kayttaja(
        tuotanto_id=tuotanto_id, email=EMAIL, nimi="Kalle", rooli=KayttajaRooli.KUSKI,
        kuski_id=kuski.id, salasana_hash=hashaa_salasana(VANHA), aktiivinen=True,
    )
    db_session.add(k)
    await db_session.commit()
    return k


def _otsake(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _kirjaudu(ac, salasana=VANHA, email=EMAIL):
    return await ac.post("/auth/kirjaudu", json={"email": email, "salasana": salasana})


async def _vaihda(ac, otsake, nykyinen=VANHA, uusi=UUSI):
    return await ac.post("/auth/salasana", json={"nykyinen": nykyinen, "uusi": uusi}, headers=otsake)


# --- Kuskin poisto sulkee tunnuksen -----------------------------------------


async def test_poistettu_kuski_ei_paase_sisaan(client, kuskin_tunnus):
    otsake = _otsake(luo_token(kuskin_tunnus))
    assert (await client.get("/auth/mina", headers=otsake)).status_code == 200

    assert (await client.delete(f"/kuskit/{kuskin_tunnus.kuski_id}")).status_code == 204

    assert (await client.get("/auth/mina", headers=otsake)).status_code == 401
    assert (await client.get("/keikat", headers=otsake)).status_code == 401
    r = await _kirjaudu(client)
    assert r.status_code == 401
    assert r.json()["detail"] == VAARA_TUNNUS  # ei paljasta, että tunnus on suljettu


async def test_palautettu_kuski_paasee_taas_sisaan(client, db_session, kuskin_tunnus):
    kuski = await db_session.get(Kuski, kuskin_tunnus.kuski_id)
    kuski.aktiivinen = False
    await db_session.commit()
    assert (await _kirjaudu(client)).status_code == 401
    kuski.aktiivinen = True
    await db_session.commit()
    assert (await _kirjaudu(client)).status_code == 200


async def test_toisen_kuskin_poisto_ei_vaikuta(client, db_session, kuskin_tunnus, tuotanto_id):
    toinen = Kuski(tuotanto_id=tuotanto_id, nimi="Toinen", sopimus=SopimusTyyppi.TUNTI)
    db_session.add(toinen)
    await db_session.commit()
    assert (await client.delete(f"/kuskit/{toinen.id}")).status_code == 204
    assert (await _kirjaudu(client)).status_code == 200


# --- Salasanan vaihto -------------------------------------------------------


async def test_vaihto_katkaisee_vanhat_istunnot(client, kuskin_tunnus):
    """Myös KUSKI-rooli saa vaihtaa oman salasanansa."""
    vanha = _otsake((await _kirjaudu(client)).json()["access_token"])

    r = await _vaihda(client, vanha)

    assert r.status_code == 200
    assert "salasana_hash" not in r.json()["kayttaja"]
    assert (await client.get("/auth/mina", headers=vanha)).status_code == 401
    uusi = _otsake(r.json()["access_token"])
    assert (await client.get("/auth/mina", headers=uusi)).status_code == 200
    assert (await _kirjaudu(client, VANHA)).status_code == 401
    assert (await _kirjaudu(client, UUSI)).status_code == 200


@pytest.mark.parametrize(
    ("nykyinen", "uusi", "koodi", "viesti"),
    [("vaara-salasana", UUSI, 400, VAARA_NYKYINEN), (VANHA, VANHA, 400, SAMA_SALASANA),
     (VANHA, "lyhyt", 422, None), (VANHA, "x" * 201, 422, None)],
)
async def test_hylatty_vaihto_ei_muuta_mitaan(client, kuskin_tunnus, nykyinen, uusi, koodi, viesti):
    otsake = _otsake(luo_token(kuskin_tunnus))
    r = await _vaihda(client, otsake, nykyinen, uusi)
    assert r.status_code == koodi
    if viesti:
        assert r.json()["detail"] == viesti
    assert (await client.get("/auth/mina", headers=otsake)).status_code == 200
    assert (await _kirjaudu(client)).status_code == 200


async def test_nykyisen_salasanan_arvailu_rajoitettu(client, kuskin_tunnus):
    otsake = _otsake(luo_token(kuskin_tunnus))
    koodit = [(await _vaihda(client, otsake, "vaara-salasana")).status_code for _ in range(6)]
    assert koodit == [400] * 5 + [429]


async def test_demotunnuksen_salasanaa_ei_voi_vaihtaa(anon_client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "demo", True)
    await seed(db_session)
    email, _nimi, _rooli, salasana = DEMOKAYTTAJAT[0]
    otsake = _otsake((await _kirjaudu(anon_client, salasana, email)).json()["access_token"])
    r = await _vaihda(anon_client, otsake, salasana)
    assert r.status_code == 403
    assert r.json()["detail"] == DEMOTUNNUSTA_EI_VOI_MUUTTAA


async def test_seed_palauttaa_poistetun_demokuskin(anon_client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "demo", True)
    await seed(db_session)
    kuski = (await db_session.execute(select(Kuski).where(Kuski.nimi == "Kuski 1"))).scalar_one()
    kuski.aktiivinen = False
    await db_session.commit()
    assert (await anon_client.get("/auth/demo")).json()["roolit"] == ["tuotanto"]
    await seed(db_session)
    assert (await anon_client.get("/auth/demo")).json()["roolit"] == ["tuotanto", "kuski"]


# --- Komentorivityökalu -----------------------------------------------------


async def test_komento_sulkee_ja_avaa(client, db_session, kuskin_tunnus):
    otsake = _otsake(luo_token(kuskin_tunnus))
    await sulje(db_session, " Kuski@Example.com ")
    assert (await client.get("/auth/mina", headers=otsake)).status_code == 401
    await avaa(db_session, EMAIL)
    assert (await _kirjaudu(client)).status_code == 200


async def test_komento_ei_avaa_poistetun_kuskin_tunnusta(db_session, kuskin_tunnus):
    (await db_session.get(Kuski, kuskin_tunnus.kuski_id)).aktiivinen = False
    await db_session.commit()
    await sulje(db_session, EMAIL)
    with pytest.raises(HallintaVirhe):
        await avaa(db_session, EMAIL)
    await db_session.refresh(kuskin_tunnus)
    assert kuskin_tunnus.aktiivinen is False


async def test_komento_vaihtaa_salasanan(client, db_session, kuskin_tunnus):
    otsake = _otsake(luo_token(kuskin_tunnus))
    with pytest.raises(HallintaVirhe):
        await vaihda_salasana(db_session, EMAIL, "lyhyt")
    await vaihda_salasana(db_session, EMAIL, UUSI)
    assert (await client.get("/auth/mina", headers=otsake)).status_code == 401
    assert (await _kirjaudu(client, UUSI)).status_code == 200


async def test_komento_tuntematon_email(db_session):
    with pytest.raises(HallintaVirhe):
        await sulje(db_session, "ei@ole.test")
