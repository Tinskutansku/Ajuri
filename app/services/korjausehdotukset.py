"""Korjausehdotukset sijoittamatta jääneille tehtäville (ROADMAP R1).

"Näyttelijä 3 jäi ilman kyytiä -> ota Kalle käyttöön, +88 €."

Tämä moduuli vain paketoi olemassa olevaa optimoijaa: jokainen ehdokas
(kuski + ajoneuvo) lisätään päivän tarjolla olevien kuskien joukkoon, ja
koko päivä ratkaistaan uudelleen samalla `ratkaise()`-funktiolla kuin
tavallisessa optimoinnissa, lyhyellä aikarajalla. Optimoijan
tavoitefunktioon, rajoitteisiin ja kustannuslogiikkaan ei kosketa.

Ehdokkaat kokeillaan yksi kerrallaan, joten tulos kertoo, mitä tapahtuisi,
jos juuri tämä yksi kuski otettaisiin lisää. Vertailukohta ("nykyinen") on
se ajolistaversio, jolle ehdotuksia pyydettiin: sen sijoittamatta jääneet
tehtävät ja kokonaiskustannus.

Funktio ajetaan työprosessissa (app/services/laskenta.py), joten sen
argumentit ovat picklattavia dataclasseja.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from app.services.optimoija import (
    AjoaikaMatriisi,
    KuskiRow,
    OptimointiParametrit,
    TehtavaRow,
    koosta_kuskien_yhteenveto,
    ratkaise,
)

MAX_EHDOTUKSIA = 3


@dataclass
class Ehdokas:
    """Kuski, joka voitaisiin ottaa päivään lisää.

    `kuski.paiva_kuski_id` on olemassa olevan päivän kuskin id (tarjolla =
    false) tai rekisterin kuskille keksitty negatiivinen tunniste, jota ei
    tallenneta mihinkään."""

    kuski: KuskiRow
    ajoneuvo_id: int
    ajoneuvo_nimi: str
    toimenpide: str  # "tarjolle" (päivän kuski) tai "lisaa_paivaan" (rekisteristä)
    paiva_kuski_id: int | None = None


@dataclass
class Ehdotus:
    ehdokas: Ehdokas
    sijoitettuja: int  # montako sijoittamatonta vähemmän kuin nyt
    sijoitetut_tehtava_idt: list[int]  # nyt sijoittamatta olleet, jotka sijoittuivat
    sijoittamatta_jaa: int
    kokonaiskustannus_eur: float
    lisakustannus_eur: float


def arvioi_ehdokkaat(
    tehtavat: list[TehtavaRow],
    kuskit: list[KuskiRow],
    ehdokkaat: list[Ehdokas],
    ajoaika: AjoaikaMatriisi,
    parametrit: OptimointiParametrit,
    sijoittamatta_nyt: list[int],
    kustannus_nyt: float,
    aikaraja_s: int,
    max_ehdotuksia: int = MAX_EHDOTUKSIA,
) -> list[Ehdotus]:
    """Kokeilee jokaisen ehdokkaan erikseen ja palauttaa enintään
    `max_ehdotuksia` parasta: eniten sijoitettuja ensin, sitten halvin.
    Ehdokas, joka ei sijoita yhtään nykyistä sijoittamatonta lisää, ei ole
    ehdotus."""
    if not sijoittamatta_nyt:
        return []
    lyhyt = replace(parametrit, aikaraja_s=aikaraja_s)
    sijoittamatta_ennen = set(sijoittamatta_nyt)

    ehdotukset: list[Ehdotus] = []
    for ehdokas in ehdokkaat:
        kokeilu = [*kuskit, ehdokas.kuski]
        tulos = ratkaise(tehtavat, kokeilu, ajoaika, lyhyt)
        if not tulos.ratkeaa:
            continue
        # Nettomuutos: lyhyt aikaraja voi joskus pudottaa aiemmin sijoitetun
        # tehtävän, joten lasketaan sijoittamattomien määrän muutos eikä
        # pelkkiä uusia sijoituksia.
        sijoitettuja = len(sijoittamatta_ennen) - len(tulos.sijoittamatta)
        if sijoitettuja <= 0:
            continue
        yhteenveto = koosta_kuskien_yhteenveto(tulos.keikat, kokeilu)
        kustannus = round(sum(y.lisakustannus_eur for y in yhteenveto), 2)
        ehdotukset.append(
            Ehdotus(
                ehdokas=ehdokas,
                sijoitettuja=sijoitettuja,
                sijoitetut_tehtava_idt=sorted(sijoittamatta_ennen - set(tulos.sijoittamatta)),
                sijoittamatta_jaa=len(tulos.sijoittamatta),
                kokonaiskustannus_eur=kustannus,
                lisakustannus_eur=round(kustannus - kustannus_nyt, 2),
            )
        )

    ehdotukset.sort(key=lambda e: (-e.sijoitettuja, e.lisakustannus_eur, e.ehdokas.kuski.kuski_id))
    return ehdotukset[:max_ehdotuksia]
