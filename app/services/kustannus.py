"""Kuskin päivän lisäkustannus sopimustyypin mukaan (spec §2).

Tämä on tarkka jälkilaskenta valmiille ratkaisulle — eri asia kuin
OR-Toolsin hakua ohjaava kustannusmalli (ks. optimoija.py).

Ylityöportaat (`tyoaikaportaat`) ovat yksi funktio, jota käyttävät sekä
kustannuslaskenta että työvuororaportti (ROADMAP Q1), jotta portaiden
rajat ovat vain yhdessä paikassa.

Viikkosaldo (ROADMAP U2, Tanjan päätös #67 "A"): kuukausikuskilla on
viikossa 37,5 h peruspalkalla. Kun viikkoa on jäljellä J tuntia, päivän
0–8 h osuus, joka ylittää J:n, on viikkoylityötä ×1,5. Päivän 8–10 h ja
yli 10 h portaat pysyvät ennallaan, eikä samaa tuntia lasketa kahdesti
(työaikalaissa vuorokautista ylityötä ei lueta viikoittaiseen).
Päivä- ja tuntipalkkaisille viikkorajaa ei ole.
"""

from dataclasses import dataclass

from app.models import SopimusTyyppi

YLITYORAJA_1_H = 8.0
YLITYORAJA_2_H = 10.0
TUNTI_MINIMI_H = 4.0
VIIKKOYLITYO_KERROIN = 1.5


@dataclass(frozen=True)
class Tyoaikaportaat:
    """Päivän työaika jaettuna ylityöportaisiin (tunteina)."""

    tunnit: float      # koko päivän työaika
    perus_h: float     # 0–8 h
    yli8_h: float      # 8–10 h (1. porras, ×1,5)
    yli10_h: float     # yli 10 h (2. porras, ×2,0)


def tyoaikaportaat(minuutit: int) -> Tyoaikaportaat:
    h = max(0, minuutit) / 60
    return Tyoaikaportaat(
        tunnit=h,
        perus_h=min(h, YLITYORAJA_1_H),
        yli8_h=max(0.0, min(h, YLITYORAJA_2_H) - YLITYORAJA_1_H),
        yli10_h=max(0.0, h - YLITYORAJA_2_H),
    )


def viikkoylityo_h(
    sopimus: SopimusTyyppi, minuutit: int, viikkoa_jaljella_min: int | None
) -> float:
    """Päivän viikkoylityötunnit: 0–8 h osuus, joka ylittää viikosta
    jäljellä olevat tunnit. Vain kuukausikuskille; None = ei viikkorajaa."""
    if sopimus != SopimusTyyppi.KUUKAUSI or viikkoa_jaljella_min is None:
        return 0.0
    jaljella_h = max(0, viikkoa_jaljella_min) / 60
    return max(0.0, tyoaikaportaat(minuutit).perus_h - jaljella_h)


def lisakustannus_eur(
    sopimus: SopimusTyyppi,
    minuutit: int,
    tuntihinta: float,
    viikkoa_jaljella_min: int | None = None,
) -> float:
    """minuutit = työaika ensimmäisestä noudosta viimeiseen jättöön.

    viikkoa_jaljella_min: kuukausikuskin viikosta jäljellä oleva aika ennen
    tätä päivää (ROADMAP U2). None = viikkosaldoa ei huomioida."""
    portaat = tyoaikaportaat(minuutit)
    h = portaat.tunnit

    if sopimus == SopimusTyyppi.KUUKAUSI:
        perus = 0.0
    elif sopimus == SopimusTyyppi.PAIVA:
        perus = YLITYORAJA_1_H * tuntihinta if minuutit > 0 else 0.0
    elif sopimus == SopimusTyyppi.TUNTI:
        h_veloitettava = max(h, TUNTI_MINIMI_H)
        perus = min(h_veloitettava, YLITYORAJA_1_H) * tuntihinta
    else:
        raise ValueError(f"Tuntematon sopimustyyppi: {sopimus}")

    viikko = viikkoylityo_h(sopimus, minuutit, viikkoa_jaljella_min) * tuntihinta * VIIKKOYLITYO_KERROIN
    return perus + viikko + portaat.yli8_h * tuntihinta * 1.5 + portaat.yli10_h * tuntihinta * 2.0
