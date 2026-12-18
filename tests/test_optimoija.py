"""Pieni synteettinen skenaario suoraan optimoija-funktiolle, ei
tietokantaa eikä HTTP:tä — varmistaa mallin rakentumisen ja perusrajoitteet."""

from app.models import SopimusTyyppi
from app.services.optimoija import (
    KuskiRow,
    OptimointiParametrit,
    TehtavaRow,
    analysoi_sijoittamattomat,
    koosta_kuskien_yhteenveto,
    ratkaise,
)

KOTI = (0.0, 0.0)
NOUTOPISTE = (0.1, 0.0)
JATTOPISTE = (0.2, 0.0)

AJOAIKA = {
    (KOTI, NOUTOPISTE): (300, 1000.0),
    (NOUTOPISTE, KOTI): (300, 1000.0),
    (KOTI, JATTOPISTE): (600, 2000.0),
    (JATTOPISTE, KOTI): (600, 2000.0),
    (NOUTOPISTE, JATTOPISTE): (300, 1000.0),
    (JATTOPISTE, NOUTOPISTE): (300, 1000.0),
}


def _kuski(paiva_kuski_id: int) -> KuskiRow:
    return KuskiRow(
        paiva_kuski_id=paiva_kuski_id,
        kuski_id=paiva_kuski_id,
        nimi=f"Kuski {paiva_kuski_id}",
        sopimus=SopimusTyyppi.KUUKAUSI,
        tuntihinta=20.0,
        paikkoja=4,
        aloitus=KOTI,
    )


def test_kaksi_tehtavaa_kaksi_kuskia_molemmat_sijoittuvat():
    tehtavat = [
        TehtavaRow(
            id=1, nimi="Tehtava A", mista=NOUTOPISTE, mihin=JATTOPISTE,
            henkiloita=1, perilla_viimeistaan=8 * 60,
        ),
        TehtavaRow(
            id=2, nimi="Tehtava B", mista=NOUTOPISTE, mihin=JATTOPISTE,
            henkiloita=1, perilla_viimeistaan=8 * 60,
        ),
    ]
    kuskit = [_kuski(1), _kuski(2)]
    tulos = ratkaise(tehtavat, kuskit, AJOAIKA, OptimointiParametrit(aikaraja_s=5))

    assert tulos.ratkeaa
    assert tulos.sijoittamatta == []
    assert len(tulos.keikat) == 2


def test_yksin_tehtava_ei_jaa_kyytia_toisen_kanssa():
    tehtavat = [
        TehtavaRow(
            id=1, nimi="Yksinäinen", mista=NOUTOPISTE, mihin=JATTOPISTE,
            henkiloita=1, perilla_viimeistaan=8 * 60, yksin=True,
        ),
        TehtavaRow(
            id=2, nimi="Toinen", mista=NOUTOPISTE, mihin=JATTOPISTE,
            henkiloita=1, perilla_viimeistaan=8 * 60,
        ),
    ]
    kuskit = [_kuski(1), _kuski(2)]
    tulos = ratkaise(tehtavat, kuskit, AJOAIKA, OptimointiParametrit(aikaraja_s=5))

    assert tulos.ratkeaa
    assert tulos.sijoittamatta == []

    # "yksin" tarkoittaa ettei kyytiä jaeta SAMANAIKAISESTI jonkun toisen
    # kanssa — sama auto saa silti ajaa molemmat, kunhan ne eivät mene
    # ajallisesti päällekkäin.
    yksinainen = next(k for k in tulos.keikat if k.tehtava_id == 1)
    toinen = next(k for k in tulos.keikat if k.tehtava_id == 2)
    if yksinainen.paiva_kuski_id == toinen.paiva_kuski_id:
        paallekkain = (
            yksinainen.nouto_min < toinen.jatto_min
            and toinen.nouto_min < yksinainen.jatto_min
        )
        assert not paallekkain


def test_mahdoton_aikaikkuna_paatyy_sijoittamattomiin_syykoodilla():
    mahdoton = TehtavaRow(
        id=99, nimi="Mahdoton", mista=NOUTOPISTE, mihin=JATTOPISTE,
        henkiloita=1, nouto_aikaisintaan=0, nouto_viimeistaan=1,
        perilla_viimeistaan=2,
    )
    kuskit = [_kuski(1)]
    tulos = ratkaise([mahdoton], kuskit, AJOAIKA, OptimointiParametrit(aikaraja_s=5))

    assert tulos.sijoittamatta == [99]

    syyt = analysoi_sijoittamattomat(
        tulos.sijoittamatta, [mahdoton], kuskit, AJOAIKA, OptimointiParametrit(aikaraja_s=5)
    )
    assert syyt[0]["tehtava_id"] == 99
    assert syyt[0]["syy"] == "aikaikkuna"


def test_lukittu_kuski_id_kayttaa_kuski_id_ei_paiva_kuski_id():
    # paiva_kuski_id ja kuski_id ovat TARKOITUKSELLA eri arvoja, jotta testi
    # paljastaisi jos lukitus verrataan väärään id-avaruuteen (regressio:
    # lukittu_kuski_id viittaa kuski.id:hen, ei paiva_kuski.id:hen).
    kuski_a = KuskiRow(
        paiva_kuski_id=101, kuski_id=5, nimi="Kuski A",
        sopimus=SopimusTyyppi.KUUKAUSI, tuntihinta=20.0, paikkoja=4, aloitus=KOTI,
    )
    kuski_b = KuskiRow(
        paiva_kuski_id=102, kuski_id=6, nimi="Kuski B",
        sopimus=SopimusTyyppi.KUUKAUSI, tuntihinta=20.0, paikkoja=4, aloitus=KOTI,
    )
    tehtava = TehtavaRow(
        id=1, nimi="Lukittu tehtävä", mista=NOUTOPISTE, mihin=JATTOPISTE,
        henkiloita=1, perilla_viimeistaan=8 * 60, lukittu_kuski_id=6,
    )
    tulos = ratkaise([tehtava], [kuski_a, kuski_b], AJOAIKA, OptimointiParametrit(aikaraja_s=5))

    assert tulos.sijoittamatta == []
    assert tulos.keikat[0].paiva_kuski_id == 102  # kuski_b (kuski_id=6), ei kuski_a


def test_lukittu_kuski_ei_tarjolla_paatyy_sijoittamattomiin_lukituskonfliktilla():
    kuski_a = KuskiRow(
        paiva_kuski_id=101, kuski_id=5, nimi="Kuski A",
        sopimus=SopimusTyyppi.KUUKAUSI, tuntihinta=20.0, paikkoja=4, aloitus=KOTI,
    )
    tehtava = TehtavaRow(
        id=1, nimi="Lukittu poissaolevalle", mista=NOUTOPISTE, mihin=JATTOPISTE,
        henkiloita=1, perilla_viimeistaan=8 * 60, lukittu_kuski_id=999,
    )
    tulos = ratkaise([tehtava], [kuski_a], AJOAIKA, OptimointiParametrit(aikaraja_s=5))

    assert tulos.ratkeaa
    assert tulos.sijoittamatta == [1]

    syyt = analysoi_sijoittamattomat(
        tulos.sijoittamatta, [tehtava], [kuski_a], AJOAIKA, OptimointiParametrit(aikaraja_s=5)
    )
    assert syyt[0]["syy"] == "lukituskonflikti"


def _kuski_bufferilla(bufferi: int) -> KuskiRow:
    return KuskiRow(
        paiva_kuski_id=1, kuski_id=1, nimi="Kuski 1", sopimus=SopimusTyyppi.KUUKAUSI,
        tuntihinta=20.0, paikkoja=4, aloitus=KOTI, pickup_bufferi_min=bufferi,
    )


def _tehtava_bufferilla(henkilo_bufferi: int = 0) -> TehtavaRow:
    # nouto_aikaisintaan=0 ja perilla_aikaisintaan=0 asetettu EKSPLISIITTISESTI
    # (oletusarvot 5*60 / None söisivät bufferin vaikutuksen: solveri
    # kompensoisi bufferin lähtemällä varhemmin, koska ikkunan alaraja
    # muuten dominoisi). Näin ASAP-ajoitus on aidosti deterministinen ja
    # nouto_min heijastaa suoraan pelkän ajoajan + bufferien summan.
    return TehtavaRow(
        id=1, nimi="Tehtava A", mista=NOUTOPISTE, mihin=JATTOPISTE,
        henkiloita=1, nouto_aikaisintaan=0, nouto_viimeistaan=600,
        perilla_aikaisintaan=0, perilla_viimeistaan=600,
        henkilo_bufferi_min=henkilo_bufferi,
    )


def test_kuskin_pickup_bufferi_lisaa_noutoaikaan():
    """Vaihe C: kuskin pickup_bufferi_min lisätään noutosolmun kestoon.
    KOTI->NOUTOPISTE-ajoaika on 5 min; ilman bufferia nouto ajoittuu siis
    tasan minuuttiin 5, ja 15 min bufferilla minuuttiin 20."""
    ilman = ratkaise([_tehtava_bufferilla()], [_kuski_bufferilla(0)], AJOAIKA, OptimointiParametrit(aikaraja_s=5))
    assert ilman.sijoittamatta == []
    assert ilman.keikat[0].nouto_min == 5

    bufferilla = ratkaise([_tehtava_bufferilla()], [_kuski_bufferilla(15)], AJOAIKA, OptimointiParametrit(aikaraja_s=5))
    assert bufferilla.sijoittamatta == []
    assert bufferilla.keikat[0].nouto_min == 5 + 15


def test_henkilon_nouto_bufferi_lisaa_noutoaikaan():
    kuski = _kuski_bufferilla(0)

    ilman = ratkaise([_tehtava_bufferilla(0)], [kuski], AJOAIKA, OptimointiParametrit(aikaraja_s=5))
    assert ilman.sijoittamatta == []
    assert ilman.keikat[0].nouto_min == 5

    bufferilla = ratkaise([_tehtava_bufferilla(10)], [kuski], AJOAIKA, OptimointiParametrit(aikaraja_s=5))
    assert bufferilla.sijoittamatta == []
    assert bufferilla.keikat[0].nouto_min == 5 + 10


def test_kuskin_ja_henkilon_bufferit_summautuvat():
    tulos = ratkaise(
        [_tehtava_bufferilla(henkilo_bufferi=10)], [_kuski_bufferilla(15)],
        AJOAIKA, OptimointiParametrit(aikaraja_s=5),
    )
    assert tulos.sijoittamatta == []
    assert tulos.keikat[0].nouto_min == 5 + 15 + 10


def test_koosta_kuskien_yhteenveto_laskee_kuukausisopimuksen_ilmaiseksi():
    tehtavat = [
        TehtavaRow(
            id=1, nimi="Tehtava A", mista=NOUTOPISTE, mihin=JATTOPISTE,
            henkiloita=1, perilla_viimeistaan=8 * 60,
        ),
    ]
    kuskit = [_kuski(1)]
    tulos = ratkaise(tehtavat, kuskit, AJOAIKA, OptimointiParametrit(aikaraja_s=5))

    yhteenveto = koosta_kuskien_yhteenveto(tulos.keikat, kuskit)
    assert len(yhteenveto) == 1
    assert yhteenveto[0].lisakustannus_eur == 0.0


# --- Regressio issue #66: yksi sijoittamaton tehtävä ei saa tyhjentää koko
# ajolistaa, kun kuskeja on vähintään kaksi. Ennen korjausta OR-Tools ei
# löytänyt ratkaisua lainkaan (ratkeaa=False) ja kaikki tehtävät jäivät
# sijoittamatta.


def _kuski_3_paikkaa(paiva_kuski_id: int, **kw) -> KuskiRow:
    return KuskiRow(
        paiva_kuski_id=paiva_kuski_id, kuski_id=paiva_kuski_id,
        nimi=f"Kuski {paiva_kuski_id}", sopimus=SopimusTyyppi.KUUKAUSI,
        tuntihinta=20.0, paikkoja=3, aloitus=KOTI, **kw,
    )


def _samanaikainen(tid: int, henkiloita: int = 2, **kw) -> TehtavaRow:
    # Nouto tasan 07:50, perillä 07:55–08:00: yksi auto ehtii vain yhden
    # tällaisen keikan, joten samanaikaiset keikat vaativat eri autot.
    return TehtavaRow(
        id=tid, nimi=f"Keikka {tid}", mista=NOUTOPISTE, mihin=JATTOPISTE,
        henkiloita=henkiloita, nouto_aikaisintaan=7 * 60 + 50,
        nouto_viimeistaan=7 * 60 + 50, perilla_aikaisintaan=7 * 60 + 55,
        perilla_viimeistaan=8 * 60, **kw,
    )


def _ratkaise_ja_tarkista(tehtavat, kuskit, odotettu_sijoittamatta: int):
    tulos = ratkaise(tehtavat, kuskit, AJOAIKA, OptimointiParametrit(aikaraja_s=3))
    assert tulos.ratkeaa
    assert len(tulos.sijoittamatta) == odotettu_sijoittamatta
    assert len(tulos.keikat) == len(tehtavat) - odotettu_sijoittamatta
    return tulos


def test_ylikuorma_jattaa_vain_yhden_keikan_sijoittamatta():
    tehtavat = [_samanaikainen(1), _samanaikainen(2), _samanaikainen(3)]
    kuskit = [_kuski_3_paikkaa(1), _kuski_3_paikkaa(2)]

    tulos = _ratkaise_ja_tarkista(tehtavat, kuskit, odotettu_sijoittamatta=1)
    assert {k.paiva_kuski_id for k in tulos.keikat} == {1, 2}


def test_lukittu_poissaolevalle_ei_tyhjenna_muita_kahdella_kuskilla():
    tehtavat = [
        _samanaikainen(1, lukittu_kuski_id=999),
        _samanaikainen(2),
        _samanaikainen(3),
    ]
    kuskit = [_kuski_3_paikkaa(1), _kuski_3_paikkaa(2)]

    tulos = _ratkaise_ja_tarkista(tehtavat, kuskit, odotettu_sijoittamatta=1)
    assert tulos.sijoittamatta == [1]

    syyt = analysoi_sijoittamattomat(
        tulos.sijoittamatta, tehtavat, kuskit, AJOAIKA, OptimointiParametrit(aikaraja_s=1)
    )
    assert syyt[0]["syy"] == "lukituskonflikti"


def test_lukittu_kuski_ei_ehdi_jattaa_vain_lukitun_sijoittamatta():
    # Kuski 1:n vuoro loppuu 07:00, joten hänelle lukittu 07:50 nouto ei
    # mahdu. Ennen korjausta lukitusrajoite pakotti sijoittamaan ja koko
    # malli kaatui.
    tehtavat = [_samanaikainen(1, lukittu_kuski_id=1), _samanaikainen(2)]
    kuskit = [
        _kuski_3_paikkaa(1, vuoro_viimeistaan=7 * 60),
        _kuski_3_paikkaa(2),
    ]

    tulos = _ratkaise_ja_tarkista(tehtavat, kuskit, odotettu_sijoittamatta=1)
    assert tulos.sijoittamatta == [1]
    assert tulos.keikat[0].tehtava_id == 2
    assert tulos.keikat[0].paiva_kuski_id == 2


def test_lukittu_kuski_ei_ehdi_yhdella_kuskilla():
    tehtavat = [_samanaikainen(1, lukittu_kuski_id=1)]
    kuskit = [_kuski_3_paikkaa(1, vuoro_viimeistaan=7 * 60)]

    tulos = _ratkaise_ja_tarkista(tehtavat, kuskit, odotettu_sijoittamatta=1)
    assert tulos.sijoittamatta == [1]


def test_liian_iso_ryhma_jattaa_vain_ryhman_sijoittamatta():
    tehtavat = [_samanaikainen(1, henkiloita=7), _samanaikainen(2), _samanaikainen(3)]
    kuskit = [_kuski_3_paikkaa(1), _kuski_3_paikkaa(2)]

    tulos = _ratkaise_ja_tarkista(tehtavat, kuskit, odotettu_sijoittamatta=1)
    assert tulos.sijoittamatta == [1]

    syyt = analysoi_sijoittamattomat(
        tulos.sijoittamatta, tehtavat, kuskit, AJOAIKA, OptimointiParametrit(aikaraja_s=1)
    )
    assert syyt[0]["syy"] == "kapasiteetti"


def test_yksin_ja_toinen_samaan_aikaan_menevat_eri_autoihin():
    tehtavat = [_samanaikainen(1, henkiloita=1, yksin=True), _samanaikainen(2, henkiloita=1)]
    kuskit = [_kuski_3_paikkaa(1), _kuski_3_paikkaa(2)]

    tulos = _ratkaise_ja_tarkista(tehtavat, kuskit, odotettu_sijoittamatta=0)
    assert len({k.paiva_kuski_id for k in tulos.keikat}) == 2


def test_yksin_ja_toinen_samaan_aikaan_yhdella_autolla_toinen_jaa_pois():
    # Yksi auto, jossa paikkoja riittäisi molemmille: yksin-lippu estää
    # jakamisen, joten vain toinen sijoittuu - eikä koko malli kaadu.
    tehtavat = [_samanaikainen(1, henkiloita=1, yksin=True), _samanaikainen(2, henkiloita=1)]
    kuskit = [_kuski_3_paikkaa(1)]

    _ratkaise_ja_tarkista(tehtavat, kuskit, odotettu_sijoittamatta=1)


def test_ilman_yksin_lippua_kaksi_mahtuu_samaan_autoon():
    # Vastatesti edelliselle: "Yksin"-dimensio ei saa rajoittaa tavallista
    # kyydin jakamista.
    tehtavat = [_samanaikainen(1, henkiloita=1), _samanaikainen(2, henkiloita=1)]
    kuskit = [_kuski_3_paikkaa(1)]

    _ratkaise_ja_tarkista(tehtavat, kuskit, odotettu_sijoittamatta=0)
