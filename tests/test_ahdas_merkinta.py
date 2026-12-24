"""ROADMAP V2c: ahdas-merkintä keikoille (Tanjan päätös #72, kohta 3A).

Keikka on ahdas, jos autossa on keikan aikana enemmän henkilöitä kuin
mukavuuspaikkoja ("AHDAS 4/3"). Merkintä lasketaan vastaushetkellä
(app/services/ahdas.py) ja näkyy optimoinnin tuloksessa, ajolistan
keikoissa (GET /keikat) ja kuskin omissa keikoissa. KUSKI näkee merkinnän
(esihyväksytty V2:lle), kustannukset pysyvät piilossa.
"""

from datetime import date, time

from app.models import (
    Ajoneuvo,
    AjolistaVersio,
    KayttajaRooli,
    Keikka,
    Kuski,
    Kuvauspaiva,
    PaivaKuski,
    SopimusTyyppi,
    Tehtava,
    TehtavaTyyppi,
)
from app.schemas import AhdasMerkinta
from app.services.ahdas import KeikanKuorma, laske_ahtaat
from tests.apu_tuotanto import hae_testituotanto
from tests.test_ahdas_kyyti import (  # noqa: F401 (fixture)
    _optimoi,
    _pk_runko,
    _seed_bandi,
    feikki_reititin,
)


def _k(avain, nouto, jatto, henkiloita, auto=1) -> KeikanKuorma:
    return KeikanKuorma(avain=avain, auto=auto, nouto_min=nouto, jatto_min=jatto, henkiloita=henkiloita)


# ---------------------------------------------------------------------------
# Laskenta
# ---------------------------------------------------------------------------


def test_yhtaaikaiset_kyydit_ylittavat_mukavuuspaikat():
    tulos = laske_ahtaat([_k("a", 420, 480, 2), _k("b", 425, 470, 2)], {1: 3})
    assert tulos == {
        "a": AhdasMerkinta(henkiloita=4, mukavuuspaikat=3),
        "b": AhdasMerkinta(henkiloita=4, mukavuuspaikat=3),
    }


def test_perakkaiset_kyydit_eivat_ole_ahtaita():
    # Jättö ja seuraava nouto samalla minuutilla: ensimmäinen on jo poissa.
    assert laske_ahtaat([_k("a", 420, 480, 3), _k("b", 480, 540, 3)], {1: 3}) == {}


def test_mukavuuspaikat_tasan_ei_ole_ahdas():
    assert laske_ahtaat([_k("a", 420, 480, 3)], {1: 3}) == {}


def test_yksin_liian_iso_ryhma_on_ahdas():
    assert laske_ahtaat([_k("a", 420, 480, 4)], {1: 3}) == {
        "a": AhdasMerkinta(henkiloita=4, mukavuuspaikat=3)
    }


def test_merkinta_vain_keikoille_joiden_aikana_auto_on_ahdas():
    """a 7:00–8:00 (2), b 7:30–8:30 (2), c 8:00–9:00 (1): ahdasta vain
    7:30–8:00, joten c ei ole ahdas, vaikka se on autossa b:n kanssa."""
    keikat = [_k("a", 420, 480, 2), _k("b", 450, 510, 2), _k("c", 480, 540, 1)]
    tulos = laske_ahtaat(keikat, {1: 3})
    assert set(tulos) == {"a", "b"}
    assert tulos["a"].henkiloita == 4


def test_tavarakeikka_ei_vie_paikkoja():
    assert laske_ahtaat([_k("a", 420, 480, 3), _k("tavara", 420, 480, 0)], {1: 3}) == {}


def test_eri_autot_lasketaan_erikseen():
    keikat = [_k("a", 420, 480, 2, auto=1), _k("b", 420, 480, 2, auto=2)]
    assert laske_ahtaat(keikat, {1: 3, 2: 3}) == {}


def test_tuntematon_auto_ei_saa_merkintaa():
    assert laske_ahtaat([_k("a", 420, 480, 5)], {1: None}) == {}
    assert laske_ahtaat([_k("a", 420, 480, 5)], {}) == {}


def test_yon_yli_ilman_vuorokauden_vaihtoa():
    """Vanha päivä ilman vaihtoa: 23:30–00:30 käännetään, ei katoa."""
    keikat = [_k("a", 23 * 60 + 30, 30, 2), _k("b", 23 * 60 + 45, 20, 2)]
    assert set(laske_ahtaat(keikat, {1: 3})) == {"a", "b"}


def test_nollan_mittainen_keikka_lasketaan_noutohetkella():
    keikat = [_k("a", 420, 420, 2), _k("b", 420, 480, 2)]
    assert set(laske_ahtaat(keikat, {1: 3})) == {"a", "b"}


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------


async def test_optimoinnin_tulos_merkitsee_ahtaan_kyydin(client, db_session, feikki_reititin):
    paiva_id, pk_id = await _seed_bandi(db_session)
    runko = await _pk_runko(client, pk_id)
    await client.put(f"/paiva-kuskit/{pk_id}", json={**runko, "ahdas_sallittu": True})

    tulos = await _optimoi(client, paiva_id)
    keikat = [kk for kuski in tulos["kuskit"] for kk in kuski["keikat"]]
    assert [kk["nimi"] for kk in keikat] == ["Bändi"]
    assert keikat[0]["ahdas"] == {"henkiloita": 4, "mukavuuspaikat": 3}

    ajolista = await client.get(f"/keikat?versio_id={tulos['versio_id']}")
    assert ajolista.status_code == 200, ajolista.text
    assert [k["ahdas"] for k in ajolista.json()] == [{"henkiloita": 4, "mukavuuspaikat": 3}]


async def test_mukava_kyyti_ei_saa_merkintaa(client, db_session, feikki_reititin):
    paiva_id, _ = await _seed_bandi(db_session)
    bandi = (await db_session.execute(
        Tehtava.__table__.update().where(Tehtava.nimi == "Bändi").values(henkiloita=3)
    ))
    assert bandi.rowcount == 1
    await db_session.commit()

    tulos = await _optimoi(client, paiva_id)
    keikat = [kk for kuski in tulos["kuskit"] for kk in kuski["keikat"]]
    assert [kk["ahdas"] for kk in keikat] == [None]
    ajolista = await client.get(f"/keikat?versio_id={tulos['versio_id']}")
    assert [k["ahdas"] for k in ajolista.json()] == [None]


async def _seed_julkaistu(db_session) -> dict:
    """Julkaistu versio, jossa Tiinan farmarissa (3/4) kaksi kahden hengen
    kyytiä menee päällekkäin (ahdas 4/3) ja Pekan farmarissa samat ajat
    yhdellä hengellä kumpikin (ei ahdas)."""
    tuotanto = await hae_testituotanto(db_session)
    paiva = Kuvauspaiva(tuotanto_id=tuotanto.id, pvm=date(2026, 7, 10), call_time=time(8, 0))
    tiina = Kuski(tuotanto_id=tuotanto.id, nimi="Tiina", sopimus=SopimusTyyppi.KUUKAUSI)
    pekka = Kuski(tuotanto_id=tuotanto.id, nimi="Pekka", sopimus=SopimusTyyppi.KUUKAUSI)
    auto_t = Ajoneuvo(tuotanto_id=tuotanto.id, nimi="ABC-111", mukavuuspaikat=3, max_paikat=4)
    auto_p = Ajoneuvo(tuotanto_id=tuotanto.id, nimi="ABC-222", mukavuuspaikat=3, max_paikat=4)
    db_session.add_all([paiva, tiina, pekka, auto_t, auto_p])
    await db_session.flush()
    pk_t = PaivaKuski(paiva_id=paiva.id, kuski_id=tiina.id, ajoneuvo_id=auto_t.id, ahdas_sallittu=True)
    pk_p = PaivaKuski(paiva_id=paiva.id, kuski_id=pekka.id, ajoneuvo_id=auto_p.id)
    db_session.add_all([pk_t, pk_p])
    await db_session.flush()

    def tehtava(nimi, henkiloita):
        return Tehtava(
            paiva_id=paiva.id, tyyppi=TehtavaTyyppi.HENKILO, nimi=nimi, henkiloita=henkiloita,
            mista_osoite="A", mihin_osoite="B",
        )

    t = {n: tehtava(n, h) for n, h in [("T1", 2), ("T2", 2), ("P1", 1), ("P2", 1)]}
    db_session.add_all(t.values())
    versio = AjolistaVersio(paiva_id=paiva.id, versio_nro=1, julkaistu=True, kokonaiskustannus_eur=100.0)
    db_session.add(versio)
    await db_session.flush()

    def keikka(nimi, pk, nro):
        alku = time(7, 0) if nro == 1 else time(7, 10)
        return Keikka(
            versio_id=versio.id, tehtava_id=t[nimi].id, paiva_kuski_id=pk.id,
            nouto_klo=alku, jatto_klo=time(8, 0), jarjestys=nro,
        )

    k = {
        "T1": keikka("T1", pk_t, 1), "T2": keikka("T2", pk_t, 2),
        "P1": keikka("P1", pk_p, 1), "P2": keikka("P2", pk_p, 2),
    }
    db_session.add_all(k.values())
    await db_session.commit()
    return {"versio": versio.id, "tiina": tiina.id, **{n: kk.id for n, kk in k.items()}}


async def test_ajolista_merkitsee_vain_ahtaan_auton_keikat(client, db_session):
    ids = await _seed_julkaistu(db_session)
    vastaus = await client.get(f"/keikat?versio_id={ids['versio']}")
    assert vastaus.status_code == 200, vastaus.text
    ahdas = {k["id"]: k["ahdas"] for k in vastaus.json()}
    merkinta = {"henkiloita": 4, "mukavuuspaikat": 3}
    assert ahdas == {ids["T1"]: merkinta, ids["T2"]: merkinta, ids["P1"]: None, ids["P2"]: None}

    # Ilman versio_id-rajausta sama tulos.
    kaikki = await client.get("/keikat")
    assert {k["id"]: k["ahdas"] for k in kaikki.json()} == ahdas


async def test_kuski_nakee_merkinnan_omissa_keikoissaan(client, db_session, kirjaudu):
    ids = await _seed_julkaistu(db_session)
    tiina = await kirjaudu(KayttajaRooli.KUSKI, kuski_id=ids["tiina"])

    vastaus = await client.get(f"/keikat?versio_id={ids['versio']}", headers=tiina)
    assert vastaus.status_code == 200, vastaus.text
    assert {k["id"]: k["ahdas"] for k in vastaus.json()} == {
        ids["T1"]: {"henkiloita": 4, "mukavuuspaikat": 3},
        ids["T2"]: {"henkiloita": 4, "mukavuuspaikat": 3},
    }

    # Yksittäisen keikan kuittaus palauttaa merkinnän, vaikka kuorma
    # lasketaan myös auton toisesta keikasta.
    kyydissa = await client.post(f"/keikat/{ids['T1']}/tila", json={"tila": "kyydissa"}, headers=tiina)
    assert kyydissa.status_code == 200, kyydissa.text
    assert kyydissa.json()["ahdas"] == {"henkiloita": 4, "mukavuuspaikat": 3}


async def test_kuittaus_palauttaa_merkinnan(client, db_session):
    ids = await _seed_julkaistu(db_session)
    vastaus = await client.patch(f"/keikat/{ids['T2']}/kuittaa")
    assert vastaus.status_code == 200, vastaus.text
    assert vastaus.json()["ahdas"] == {"henkiloita": 4, "mukavuuspaikat": 3}
    vastaus = await client.patch(f"/keikat/{ids['P1']}/kuittaa")
    assert vastaus.json()["ahdas"] is None


async def test_kuski_ilman_autoa_ei_saa_merkintaa(client, db_session):
    ids = await _seed_julkaistu(db_session)
    keikka = await db_session.get(Keikka, ids["T1"])
    pk = await db_session.get(PaivaKuski, keikka.paiva_kuski_id)
    pk.ajoneuvo_id = None
    await db_session.commit()
    vastaus = await client.get(f"/keikat?versio_id={ids['versio']}")
    assert {k["ahdas"] is None for k in vastaus.json()} == {True}
