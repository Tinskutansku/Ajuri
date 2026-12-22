"""Ulkoisen palvelun virhe lokiin ilman henkilötietoja.

httpx:n virheviestissä on koko pyynnön URL, ja osoitehaussa ja
reitityksessä URL sisältää kotiosoitteen tai kodin koordinaatit. Siksi
lokiin ei saa kirjoittaa virheen viestiä eikä tracebackia, vaan vain
tämä kuvaus (docs/tietosuoja.md, kohta 2)."""

import httpx


def virheen_kuvaus(virhe: Exception) -> str:
    """Virheen tyyppi ja mahdollinen HTTP-tilakoodi, esim. "HTTPStatusError 429"."""
    kuvaus = type(virhe).__name__
    if isinstance(virhe, httpx.HTTPStatusError):
        kuvaus += f" {virhe.response.status_code}"
    return kuvaus
