"""Kuskin päivän lisäkustannus sopimustyypin mukaan (spec §2).

Tämä on tarkka jälkilaskenta valmiille ratkaisulle — eri asia kuin
OR-Toolsin hakua ohjaava kustannusmalli (ks. optimoija.py).

Ylityöportaat (`tyoaikaportaat`) ovat yksi funktio, jota käyttävät sekä
kustannuslaskenta että työvuororaportti (ROADMAP Q1), jotta portaiden
rajat ovat vain yhdessä paikassa.
"""

from dataclasses import dataclass

from app.models import SopimusTyyppi

YLITYORAJA_1_H = 8.0
YLITYORAJA_2_H = 10.0
TUNTI_MINIMI_H = 4.0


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


def lisakustannus_eur(sopimus: SopimusTyyppi, minuutit: int, tuntihinta: float) -> float:
    """minuutit = työaika ensimmäisestä noudosta viimeiseen jättöön."""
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

    return perus + portaat.yli8_h * tuntihinta * 1.5 + portaat.yli10_h * tuntihinta * 2.0
