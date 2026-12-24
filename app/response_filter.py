"""Roolipohjainen kenttäsuodatus API-vastauksiin (docs/tuotekartta.md,
vaihe D "Roolinäkyvyys"). EI TURVAOMINAISUUS - ks. app/rooli.py.

Piilotettavat-vakiot ovat kaikki tässä yhdessä paikassa (ei kunkin
routerin sisällä) - yksi tarkistettava lista siitä mitä KUSKI-rooli ei
näe koko API:ssa, helppo auditoida jatkossa.
"""

from pydantic import BaseModel
from fastapi.responses import JSONResponse

from app.models import Kayttaja, KayttajaRooli

HENKILO_KUSKILTA_PIILOTETTAVAT = {"nouto_bufferi_min", "max_etuajassa_min"}
KUSKI_KUSKILTA_PIILOTETTAVAT = {"pickup_bufferi_min", "tuntihinta_eur"}
# P4: tuotannon oletustuntihinta ja taksihinnat ovat kustannustietoa.
TUOTANTO_KUSKILTA_PIILOTETTAVAT = {
    "tuntihinta_eur", "taksi_aloitus_eur", "taksi_eur_km", "taksi_eur_min",
}
# S2 (Tanjan päätös #58): vanhentuneisuus näkyy vain TUOTANTO- ja KOORDI-roolille.
VANHENTUNUT_KUSKILTA_PIILOTETTAVAT = {"vanhentunut", "vanhentunut_syyt"}
# P4: kommentti on koordin vapaata tekstiä, jossa voi olla terveystieto.
AJOLISTAVERSIO_KUSKILTA_PIILOTETTAVAT = {
    "kokonaiskustannus_eur", "kommentti",
} | VANHENTUNUT_KUSKILTA_PIILOTETTAVAT
OPTIMOINNINTILA_KUSKILTA_PIILOTETTAVAT = VANHENTUNUT_KUSKILTA_PIILOTETTAVAT
VERSIODIFF_KUSKILTA_PIILOTETTAVAT = {
    "kokonaiskustannus_a_eur",
    "kokonaiskustannus_b_eur",
    "kustannusmuutos_eur",
}
# P1b (Tanjan päätös 3A): KUSKI näkee muista kuskeista vain nämä kentät.
# Oma rivi näkyy kokonaan (KUSKI_KUSKILTA_PIILOTETTAVAT pois lukien).
MUU_KUSKI_KUSKILLE_NAKYVAT = {"id", "nimi"}
# V2c (päätös #72, 3A, esihyväksytty): `ahdas`-merkintä näkyy KUSKIlle
# tarkoituksella, jotta kuski tietää raivata takapenkin.
KEIKKA_KUSKILTA_PIILOTETTAVAT: set[str] = set()  # ei vielä mitään, mutta sama putki
# T2 (Tanjan päätös #59): TAKSI-rivit näkyvät kuskille ilman hinta-arviota.
TAKSIKEIKKA_KUSKILTA_PIILOTETTAVAT = {"arvio_eur"}
OPTIMOINTIVASTAUS_KUSKILTA_PIILOTETTAVAT = {
    "kokonaiskustannus_eur": True,
    # U2 (päätös #67, 5A): viikkosaldo piilotetaan kuten kustannukset.
    "kuskit": {"__all__": {"lisakustannus_eur", "viikkoa_jaljella_h", "viikkoylityo_h"}},
    "skenaariot": True,
    "taksit": {"__all__": TAKSIKEIKKA_KUSKILTA_PIILOTETTAVAT},
    "taksit_eur": True,
}


def _suodata(malli: BaseModel, rooli: KayttajaRooli, piilotettavat) -> dict:
    if rooli != KayttajaRooli.KUSKI:
        return malli.model_dump(mode="json")
    return malli.model_dump(mode="json", exclude=piilotettavat)


def json_vastaus(data, rooli: KayttajaRooli, piilotettavat, *, status_code: int = 200) -> JSONResponse:
    """data: yksi BaseModel TAI lista BaseModeleja."""
    if isinstance(data, list):
        sisalto = [_suodata(m, rooli, piilotettavat) for m in data]
    else:
        sisalto = _suodata(data, rooli, piilotettavat)
    return JSONResponse(sisalto, status_code=status_code)


def kuski_json(kuski: BaseModel, kayttaja: Kayttaja) -> dict:
    """Yksi kuskirivi roolin mukaan (P1b). TUOTANTO ja KOORDI: kaikki
    kentät. KUSKI: oma rivi ilman tuntihintaa ja bufferia, muista kuskeista
    vain id ja nimi (ei puhelinta, kotiosoitetta eikä koordinaatteja)."""
    if kayttaja.rooli != KayttajaRooli.KUSKI:
        return kuski.model_dump(mode="json")
    if kuski.id == kayttaja.kuski_id:
        return kuski.model_dump(mode="json", exclude=KUSKI_KUSKILTA_PIILOTETTAVAT)
    return kuski.model_dump(mode="json", include=MUU_KUSKI_KUSKILLE_NAKYVAT)


def kuski_vastaus(data, kayttaja: Kayttaja, *, status_code: int = 200) -> JSONResponse:
    """data: yksi KuskiRead TAI lista niitä."""
    if isinstance(data, list):
        sisalto = [kuski_json(k, kayttaja) for k in data]
    else:
        sisalto = kuski_json(data, kayttaja)
    return JSONResponse(sisalto, status_code=status_code)
