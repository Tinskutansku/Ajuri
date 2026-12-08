"""Kuvauspäivän vuorokauden vaihto (yövuorot).

Keikkojen ja tehtävien ajat tallennetaan pelkkinä kellonaikoina. Päivä,
jonka call on 18:00 ja wrap 03:00, ei mahdu välille 00–24: klo 02:00
kotiinkuljetus näyttäisi tapahtuvan ennen klo 18:00 noutoa.

Kuvauspäivän `vuorokausi_vaihtuu` (esim. 05:00) kertoo, mihin asti
kellonajat kuuluvat edelliseen kuvauspäivään. Sitä aiemmat kellonajat
tulkitaan seuraavan vuorokauden puolelle eli niihin lisätään 24 h:
vaihto 05:00 → 02:00 on 26:00 eli 1560 minuuttia päivän alusta.

Tyhjä arvo (None) tarkoittaa vanhaa käytöstä: päivä on 00:00–24:00.

Tallennettava muoto ei muutu: kanta saa yhä kellonajan (`_min_to_time`
kiertää 24 h:n ympäri). Tulkinta tehdään aina, kun kellonaika muutetaan
minuuteiksi optimointia, järjestämistä tai tuntien laskentaa varten.

Optimoijan aika-akseli on 30 h (`optimoija.py`, Time-dimension kapasiteetti),
joten vaihto voi olla enintään 06:00: silloin myöhäisin aika 05:59 on
29:59 ja mahtuu akselille.
"""

from __future__ import annotations

from datetime import time

VUOROKAUSI_MIN = 24 * 60
VAIHTO_MAX = time(6, 0)
# Yön yli menevälle päivälle optimoijan oletusnoutoikkunan yläraja, kun
# tehtävällä ei ole omaa nouto_viimeistaan-aikaa: akselin loppu (30 h).
YOPAIVAN_NOUTO_VIIMEISTAAN_MIN = 30 * 60


def kellonaika_min(t: time) -> int:
    return t.hour * 60 + t.minute


def paivan_minuutit(t: time | None, vaihto: time | None) -> int | None:
    """Kellonaika minuutteina kuvauspäivän alusta (00:00).

    Jos `vaihto` on asetettu ja kellonaika on sitä aiemmin, se kuuluu
    seuraavaan vuorokauteen (+24 h)."""
    if t is None:
        return None
    m = kellonaika_min(t)
    if vaihto is not None and m < kellonaika_min(vaihto):
        m += VUOROKAUSI_MIN
    return m


def ikkuna_min(
    aikaisintaan: time | None,
    viimeistaan: time | None,
    vaihto: time | None,
    ankkuri: str,
) -> tuple[int | None, int | None]:
    """Aikaikkuna minuutteina niin, ettei se koskaan käänny väärin päin.

    Kumpikin raja muunnetaan erikseen `paivan_minuutit`-funktiolla, paitsi
    jos ikkuna osuu vuorokauden vaihdon kohdalle (esim. vaihto 05:00,
    ikkuna 04:40–05:10). Silloin ankkuriraja muunnetaan ja toinen raja
    lasketaan siitä kellonaikojen erotuksella. `ankkuri` on
    "viimeistaan" perilläoloikkunalle (call ratkaisee) ja "aikaisintaan"
    noutoikkunalle (wrap ratkaisee)."""
    a = paivan_minuutit(aikaisintaan, vaihto)
    v = paivan_minuutit(viimeistaan, vaihto)
    if a is None or v is None or a <= v:
        return a, v
    erotus = (kellonaika_min(viimeistaan) - kellonaika_min(aikaisintaan)) % VUOROKAUSI_MIN
    if ankkuri == "viimeistaan":
        return max(0, v - erotus), v
    return a, a + erotus
