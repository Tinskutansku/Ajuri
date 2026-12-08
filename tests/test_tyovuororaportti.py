"""Työvuororaportti (ROADMAP Q1): tunnit, ylityöportaat, ISO-viikot,
toteutunut vs. suunniteltu, päivät ilman julkaisua, Excel-vienti ja
kaava-injektion escapetus."""

import io
from datetime import date, time, timedelta

import pytest
from openpyxl import load_workbook

from app.models import (
    AjolistaVersio,
    Keikka,
    Kuski,
    Kuvauspaiva,
    PaivaKuski,
    SopimusTyyppi,
    Tehtava,
    TehtavaTyyppi,
    Tuotanto,
)
from app.services.kustannus import lisakustannus_eur, tyoaikaportaat
from app.services.tyovuororaportti import EI_JULKAISTUA, escape_solu, vuoron_minuutit
from tests.apu_tuotanto import hae_testituotanto

# Ma 3.8.2026 = ISO-viikko 32. Su 9.8. = viikko 32, ma 10.8. = viikko 33.
MA = date(2026, 8, 3)


async def _kuski(db, nimi="Kalle Kuski", sopimus=SopimusTyyppi.KUUKAUSI) -> Kuski:
    tuotanto = await hae_testituotanto(db)
    kuski = Kuski(tuotanto_id=tuotanto.id, nimi=nimi, sopimus=sopimus)
    db.add(kuski)
    await db.flush()
    return kuski


async def _paiva(
    db, kuski: Kuski, pvm: date, vuoro: tuple[time, time] | None = None, *,
    julkaistu: bool = True, toteutunut: tuple[time, time] | None = None,
    tarjolla: bool = True, tuotanto_id: int | None = None,
) -> PaivaKuski:
    """Päivä, jolla kuskilla on (julkaistussa) versiossa kaksi keikkaa:
    ensimmäinen nouto vuoro[0] ja viimeinen jättö vuoro[1]."""
    if tuotanto_id is None:
        tuotanto_id = (await hae_testituotanto(db)).id
    paiva = Kuvauspaiva(tuotanto_id=tuotanto_id, pvm=pvm, call_time=time(8, 0), paiva_nro="1/2")
    db.add(paiva)
    await db.flush()
    pk = PaivaKuski(paiva_id=paiva.id, kuski_id=kuski.id, tarjolla=tarjolla)
    if toteutunut:
        pk.toteutunut_alku, pk.toteutunut_loppu = toteutunut
    db.add(pk)
    await db.flush()
    if vuoro is not None:
        versio = AjolistaVersio(paiva_id=paiva.id, versio_nro=1, julkaistu=julkaistu)
        db.add(versio)
        await db.flush()
        for nro, (nouto, jatto) in enumerate([(vuoro[0], time(9, 0)), (time(9, 30), vuoro[1])], 1):
            t = Tehtava(paiva_id=paiva.id, tyyppi=TehtavaTyyppi.HENKILO, nimi=f"T{nro}",
                        mista_osoite="A", mihin_osoite="B")
            db.add(t)
            await db.flush()
            db.add(Keikka(versio_id=versio.id, tehtava_id=t.id, paiva_kuski_id=pk.id,
                          nouto_klo=nouto, jatto_klo=jatto, jarjestys=nro))
    await db.commit()
    return pk


async def _raportti(client, alku: date, loppu: date, **params):
    tuotanto_id = (await client.get("/auth/mina")).json()["tuotanto_id"]
    return await client.get(
        f"/tuotannot/{tuotanto_id}/tyovuororaportti",
        params={"alku": alku.isoformat(), "loppu": loppu.isoformat(), **params},
    )


async def _json(client, alku: date, loppu: date) -> dict:
    vastaus = await _raportti(client, alku, loppu)
    assert vastaus.status_code == 200, vastaus.text
    return vastaus.json()


# ---------------------------------------------------------------------------
# Porraslogiikka (yhteinen kustannuslaskennan kanssa)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("minuutit", "tunnit", "yli8", "yli10"),
    [(0, 0, 0, 0), (7 * 60, 7, 0, 0), (8 * 60, 8, 0, 0), (9 * 60, 9, 1, 0),
     (10 * 60, 10, 2, 0), (11 * 60 + 30, 11.5, 2, 1.5)],
)
def test_tyoaikaportaat(minuutit, tunnit, yli8, yli10):
    p = tyoaikaportaat(minuutit)
    assert (p.tunnit, p.yli8_h, p.yli10_h) == (tunnit, yli8, yli10)


def test_kustannus_kayttaa_samoja_portaita():
    # 11,5 h kuukausipalkalla: 2 h × 1,5 + 1,5 h × 2,0 = 6 tuntihintaa.
    assert lisakustannus_eur(SopimusTyyppi.KUUKAUSI, 690, 10.0) == pytest.approx(60.0)


def test_vuoron_minuutit_yli_puolenyon():
    assert vuoron_minuutit(time(20, 0), time(2, 0), yli_puolenyon=True) == 6 * 60
    assert vuoron_minuutit(time(20, 0), time(2, 0), yli_puolenyon=False) == 0
    assert vuoron_minuutit(time(7, 15), time(16, 45), yli_puolenyon=True) == 9 * 60 + 30


# ---------------------------------------------------------------------------
# Raportti JSONina
# ---------------------------------------------------------------------------

async def test_suunniteltu_vuoro_tunnit_ja_portaat(client, db_session):
    kuski = await _kuski(db_session)
    await _paiva(db_session, kuski, MA, (time(6, 30), time(17, 30)))  # 11 h

    data = await _json(client, MA, MA)
    assert len(data["kuskit"]) == 1
    k = data["kuskit"][0]
    assert k["nimi"] == "Kalle Kuski"
    paiva = k["paivat"][0]
    assert paiva["suunniteltu_alku"] == "06:30:00"
    assert paiva["suunniteltu_loppu"] == "17:30:00"
    assert paiva["lahde"] == "suunniteltu"
    assert (paiva["tunnit"], paiva["yli_8_h"], paiva["yli_10_h"]) == (11.0, 2.0, 1.0)
    assert paiva["merkinta"] is None
    assert (paiva["iso_vuosi"], paiva["iso_viikko"]) == (2026, 32)
    assert (k["tunnit"], k["yli_8_h"], k["yli_10_h"]) == (11.0, 2.0, 1.0)


async def test_toteutunut_ohittaa_suunnitellun(client, db_session):
    kuski = await _kuski(db_session)
    await _paiva(db_session, kuski, MA, (time(7, 0), time(15, 0)),
                 toteutunut=(time(6, 45), time(16, 15)))  # 9,5 h

    paiva = (await _json(client, MA, MA))["kuskit"][0]["paivat"][0]
    assert paiva["suunniteltu_alku"] == "07:00:00"
    assert paiva["toteutunut_alku"] == "06:45:00"
    assert paiva["lahde"] == "toteutunut"
    assert (paiva["tunnit"], paiva["yli_8_h"], paiva["yli_10_h"]) == (9.5, 1.5, 0.0)


async def test_puoliksi_kirjattu_toteutunut_ei_ohita(client, db_session):
    kuski = await _kuski(db_session)
    pk = await _paiva(db_session, kuski, MA, (time(7, 0), time(15, 0)))
    pk.toteutunut_alku = time(6, 0)
    await db_session.commit()

    paiva = (await _json(client, MA, MA))["kuskit"][0]["paivat"][0]
    assert paiva["lahde"] == "suunniteltu"
    assert paiva["tunnit"] == 8.0


async def test_toteutunut_yli_puolenyon(client, db_session):
    kuski = await _kuski(db_session)
    await _paiva(db_session, kuski, MA, (time(18, 0), time(23, 0)),
                 toteutunut=(time(18, 0), time(1, 30)))

    paiva = (await _json(client, MA, MA))["kuskit"][0]["paivat"][0]
    assert paiva["tunnit"] == 7.5


async def test_viikkosaldo_ja_viikon_vaihtuminen(client, db_session):
    kuski = await _kuski(db_session)
    # Viikko 32: ma–pe 8 h = 40 h (yli 37,5). Viikko 33: ma 9 h.
    for i in range(5):
        await _paiva(db_session, kuski, MA + timedelta(days=i), (time(7, 0), time(15, 0)))
    await _paiva(db_session, kuski, MA + timedelta(days=7), (time(7, 0), time(16, 0)))

    data = await _json(client, MA, MA + timedelta(days=13))
    viikot = data["kuskit"][0]["viikot"]
    assert [(v["iso_viikko"], v["tunnit"]) for v in viikot] == [(32, 40.0), (33, 9.0)]
    assert viikot[0]["tavoite_h"] == 37.5
    assert viikot[0]["erotus_h"] == 2.5
    assert viikot[0]["ylittyy"] is True
    assert viikot[0]["osittainen"] is False
    assert viikot[1]["erotus_h"] == -28.5
    assert viikot[1]["ylittyy"] is False
    assert viikot[1]["yli_8_h"] == 1.0
    assert data["kuskit"][0]["tunnit"] == 49.0


async def test_tasan_37_5_ei_ylity(client, db_session):
    kuski = await _kuski(db_session)
    for i in range(5):
        await _paiva(db_session, kuski, MA + timedelta(days=i), (time(7, 0), time(14, 30)))
    viikko = (await _json(client, MA, MA + timedelta(days=6)))["kuskit"][0]["viikot"][0]
    assert viikko["tunnit"] == 37.5
    assert viikko["ylittyy"] is False


async def test_osittainen_viikko(client, db_session):
    kuski = await _kuski(db_session)
    await _paiva(db_session, kuski, MA + timedelta(days=2), (time(7, 0), time(15, 0)))
    # Aikaväli alkaa keskiviikkona: viikon alku jää pois.
    viikko = (await _json(client, MA + timedelta(days=2), MA + timedelta(days=6)))["kuskit"][0]["viikot"][0]
    assert viikko["osittainen"] is True


async def test_vuodenvaihde_iso_viikko(client, db_session):
    kuski = await _kuski(db_session)
    # 31.12.2026 (to) ja 1.1.2027 (pe) ovat molemmat ISO-viikkoa 2026-W53.
    await _paiva(db_session, kuski, date(2026, 12, 31), (time(7, 0), time(15, 0)))
    await _paiva(db_session, kuski, date(2027, 1, 1), (time(7, 0), time(15, 0)))
    viikot = (await _json(client, date(2026, 12, 28), date(2027, 1, 3)))["kuskit"][0]["viikot"]
    assert [(v["iso_vuosi"], v["iso_viikko"], v["tunnit"]) for v in viikot] == [(2026, 53, 16.0)]


async def test_paiva_ilman_julkaistua_versiota_merkitaan_ei_lasketa(client, db_session):
    kuski = await _kuski(db_session)
    pk = await _paiva(db_session, kuski, MA, (time(7, 0), time(18, 0)), julkaistu=False)

    data = await _json(client, MA, MA)
    assert data["paivat_ilman_julkaisua"] == [{"paiva_id": pk.paiva_id, "pvm": MA.isoformat()}]
    paiva = data["kuskit"][0]["paivat"][0]
    assert paiva["merkinta"] == EI_JULKAISTUA
    assert paiva["lahde"] is None
    assert paiva["julkaistu_versio_id"] is None
    assert paiva["suunniteltu_alku"] is None   # luonnoksen keikkoja ei käytetä
    assert paiva["tunnit"] == 0.0
    assert data["kuskit"][0]["viikot"][0]["tunnit"] == 0.0


async def test_julkaisematon_paiva_jossa_toteutunut_lasketaan(client, db_session):
    kuski = await _kuski(db_session)
    await _paiva(db_session, kuski, MA, None, toteutunut=(time(8, 0), time(16, 0)))
    paiva = (await _json(client, MA, MA))["kuskit"][0]["paivat"][0]
    assert paiva["merkinta"] == EI_JULKAISTUA
    assert paiva["lahde"] == "toteutunut"
    assert paiva["tunnit"] == 8.0


async def test_kuski_ilman_keikkoja_julkaistulla_paivalla_ei_nay(client, db_session):
    kalle = await _kuski(db_session, "Kalle")
    ville = await _kuski(db_session, "Ville")
    pk = await _paiva(db_session, kalle, MA, (time(7, 0), time(15, 0)))
    db_session.add(PaivaKuski(paiva_id=pk.paiva_id, kuski_id=ville.id))
    await db_session.commit()

    data = await _json(client, MA, MA)
    assert [k["nimi"] for k in data["kuskit"]] == ["Kalle"]


async def test_vain_aikavalin_ja_oman_tuotannon_paivat(client, db_session):
    kuski = await _kuski(db_session)
    await _paiva(db_session, kuski, MA - timedelta(days=1), (time(7, 0), time(15, 0)))
    await _paiva(db_session, kuski, MA, (time(7, 0), time(15, 0)))
    await _paiva(db_session, kuski, MA + timedelta(days=1), (time(7, 0), time(15, 0)))
    muu = Tuotanto(nimi="Muu tuotanto")
    db_session.add(muu)
    await db_session.flush()
    await _paiva(db_session, kuski, MA, (time(6, 0), time(18, 0)), tuotanto_id=muu.id)

    data = await _json(client, MA, MA)
    paivat = data["kuskit"][0]["paivat"]
    assert [p["pvm"] for p in paivat] == [MA.isoformat()]
    assert paivat[0]["tunnit"] == 8.0


async def test_tyhja_aikavali(client):
    data = await _json(client, MA, MA + timedelta(days=6))
    assert data["kuskit"] == []
    assert data["paivat_ilman_julkaisua"] == []


# ---------------------------------------------------------------------------
# Rajat ja roolit
# ---------------------------------------------------------------------------

async def test_aikavali_enintaan_62_paivaa(client):
    assert (await _raportti(client, MA, MA + timedelta(days=61))).status_code == 200
    assert (await _raportti(client, MA, MA + timedelta(days=62))).status_code == 422


async def test_loppu_ennen_alkua_422(client):
    assert (await _raportti(client, MA, MA - timedelta(days=1))).status_code == 422


async def test_tuntematon_muoto_422(client):
    assert (await _raportti(client, MA, MA, muoto="csv")).status_code == 422


async def test_kuski_403(client, kuski_otsakkeet):
    tuotanto_id = (await client.get("/auth/mina")).json()["tuotanto_id"]
    vastaus = await client.get(
        f"/tuotannot/{tuotanto_id}/tyovuororaportti",
        params={"alku": MA.isoformat(), "loppu": MA.isoformat()},
        headers=kuski_otsakkeet,
    )
    assert vastaus.status_code == 403


async def test_koordi_saa_raportin(client, koordi_otsakkeet):
    tuotanto_id = (await client.get("/auth/mina")).json()["tuotanto_id"]
    vastaus = await client.get(
        f"/tuotannot/{tuotanto_id}/tyovuororaportti",
        params={"alku": MA.isoformat(), "loppu": MA.isoformat()},
        headers=koordi_otsakkeet,
    )
    assert vastaus.status_code == 200


async def test_toisen_tuotannon_raportti_404(client, db_session):
    muu = Tuotanto(nimi="Muu tuotanto")
    db_session.add(muu)
    await db_session.commit()
    vastaus = await client.get(
        f"/tuotannot/{muu.id}/tyovuororaportti",
        params={"alku": MA.isoformat(), "loppu": MA.isoformat()},
    )
    assert vastaus.status_code == 404


async def test_ilman_tokenia_401(anon_client):
    vastaus = await anon_client.get(
        "/tuotannot/1/tyovuororaportti", params={"alku": MA.isoformat(), "loppu": MA.isoformat()}
    )
    assert vastaus.status_code == 401


# ---------------------------------------------------------------------------
# Excel
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("arvo", "odotettu"),
    [("=SUM(A1)", "'=SUM(A1)"), ("+358 40", "'+358 40"), ("-1+1", "'-1+1"),
     ("@cmd", "'@cmd"), ("\tx", "'\tx"), ("Kalle", "Kalle"), (12.5, 12.5), (None, None),
     ("", "")],
)
def test_escape_solu(arvo, odotettu):
    assert escape_solu(arvo) == odotettu


async def test_excel_sisalto(client, db_session):
    kuski = await _kuski(db_session, "Kalle Kuski")
    for i in range(5):
        await _paiva(db_session, kuski, MA + timedelta(days=i), (time(7, 0), time(15, 0)))
    await _paiva(db_session, kuski, MA + timedelta(days=7), (time(7, 0), time(18, 0)))
    await _paiva(db_session, kuski, MA + timedelta(days=8), (time(7, 0), time(15, 0)),
                 julkaistu=False)

    vastaus = await _raportti(client, MA, MA + timedelta(days=13), muoto="xlsx")
    assert vastaus.status_code == 200
    assert vastaus.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert "attachment" in vastaus.headers["content-disposition"]
    assert "tyovuororaportti_2026-08-03_2026-08-16.xlsx" in vastaus.headers["content-disposition"]

    wb = load_workbook(io.BytesIO(vastaus.content))
    assert wb.sheetnames == ["Päivät", "Viikot"]

    ws = wb["Päivät"]
    rivit = list(ws.iter_rows(values_only=True))
    otsikko_i = next(i for i, r in enumerate(rivit) if r[0] == "Kuski")
    otsikot = rivit[otsikko_i]
    datarivit = [dict(zip(otsikot, r)) for r in rivit[otsikko_i + 1:] if r[0] == "Kalle Kuski"]
    assert len(datarivit) == 7
    pitka = next(r for r in datarivit if r["Tunnit"] == 11)
    assert (pitka["Ylityö 8–10 h"], pitka["Ylityö yli 10 h"]) == (2, 1)
    assert pitka["Suunniteltu alku"] == "07:00"
    assert pitka["ISO-viikko"] == "2026-W33"
    merkitty = next(r for r in datarivit if r["Merkintä"])
    assert merkitty["Merkintä"] == EI_JULKAISTUA
    assert merkitty["Tunnit"] == 0
    # Päivät ilman julkaisua -luettelo lopussa
    loppuosa = [r[0] for r in rivit[otsikko_i + 1:]]
    assert "Päivät ilman julkaistua ajolistaa (ei laskettu)" in loppuosa

    wv = wb["Viikot"]
    viikkorivit = list(wv.iter_rows(values_only=True))
    otsikot = viikkorivit[0]
    viikot = [dict(zip(otsikot, r)) for r in viikkorivit[1:]]
    assert [(v["ISO-viikko"], v["Tunnit"], v["Erotus (h)"]) for v in viikot] == [
        ("2026-W32", 40, 2.5), ("2026-W33", 11, -26.5),
    ]
    # Ylittävä viikko on korostettu
    assert wv.cell(row=2, column=1).fill.fgColor.rgb.endswith("FFF2CC")
    assert wv.cell(row=3, column=1).fill.fill_type is None


async def test_excel_escapettaa_kaavat(client, db_session):
    kuski = await _kuski(db_session, '=HYPERLINK("http://paha.example","klikkaa")')
    await _kuski(db_session, "@SUM(1+1)")
    await _paiva(db_session, kuski, MA, (time(7, 0), time(15, 0)))
    tuotanto = await hae_testituotanto(db_session, nimi="+Tuotanto")
    await db_session.commit()
    assert tuotanto.nimi == "+Tuotanto"

    vastaus = await _raportti(client, MA, MA, muoto="xlsx")
    wb = load_workbook(io.BytesIO(vastaus.content))
    for ws in wb.worksheets:
        for rivi in ws.iter_rows():
            for solu in rivi:
                assert solu.data_type != "f", f"kaava solussa {solu.coordinate}: {solu.value}"
                if isinstance(solu.value, str):
                    assert not solu.value.startswith(("=", "+", "-", "@")), solu.value
    nimet = [r[0] for r in wb["Viikot"].iter_rows(min_row=2, values_only=True)]
    assert nimet == ['\'=HYPERLINK("http://paha.example","klikkaa")']


async def test_excel_kuski_403(client, kuski_otsakkeet):
    tuotanto_id = (await client.get("/auth/mina")).json()["tuotanto_id"]
    vastaus = await client.get(
        f"/tuotannot/{tuotanto_id}/tyovuororaportti",
        params={"alku": MA.isoformat(), "loppu": MA.isoformat(), "muoto": "xlsx"},
        headers=kuski_otsakkeet,
    )
    assert vastaus.status_code == 403

