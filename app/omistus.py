"""Käyttäjä näkee vain oman tuotantonsa datan (ROADMAP K2).

Jokainen käyttäjä kuuluu yhteen tuotantoon (`kayttaja.tuotanto_id`,
sama arvo kuin tokenissa). Toisen tuotannon rivi näyttää käyttäjälle
samalta kuin olematon rivi: 404 samalla viestillä. Näin vastaus ei
paljasta, onko jollain toisella tuotannolla esim. henkilöä id:llä 7.

Resurssit kuuluvat tuotantoon kolmella tavalla:
- suoraan `tuotanto_id`-kentällä (henkilö, kuski, ajoneuvo, lokaatio,
  kuvauspäivä) tai tuotanto itse
- kuvauspäivän kautta `paiva_id`-kentällä (päivän henkilöt/kuskit/
  lokaatiot, tehtävät, ajolistaversiot)
- versio -> kuvauspäivä -ketjun kautta (keikat)

KUSKI-rooli (ROADMAP N1) näkee lisäksi vain julkaistut ajolistaversiot
ja niistä vain omat keikkansa (`kayttaja.kuski_id`). Julkaisematon
versio näyttää kuskille samalta kuin olematon: 404. Säännöt ovat tässä
tiedostossa, jotta jokainen versioihin ja keikkoihin koskeva reitti
käyttää samoja.

ROADMAP P1b (Tanjan päätös 3A, PR #47): KUSKI näkee henkilöistä,
tehtävistä ja päivän henkilöistä vain ne, jotka liittyvät hänen omiin
keikkoihinsa julkaistuissa versioissa ("omat kyytiläiset"). Muut näyttävät
kuskille samalta kuin olemattomat: 404. Muiden kuskien rivien kenttärajaus
(vain id ja nimi) on `app/response_filter.py`:ssä.
"""

from typing import Any

from fastapi import HTTPException
from sqlalchemy import Select, false, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    AjolistaVersio,
    Henkilo,
    Kayttaja,
    KayttajaRooli,
    Keikka,
    Kuvauspaiva,
    PaivaHenkilo,
    PaivaKuski,
    Tehtava,
    Tuotanto,
)

TUOTANTOA_EI_LOYTYNYT = "Tuotantoa ei löytynyt"
PAIVAA_EI_LOYTYNYT = "Kuvauspäivää ei löytynyt"
VERSIOTA_EI_LOYTYNYT = "Versiota ei löytynyt"


def _404(viesti: str) -> HTTPException:
    return HTTPException(status_code=404, detail=viesti)


def tarkista_tuotanto(tuotanto_id: int, kayttaja: Kayttaja) -> None:
    """Pyynnössä annettu tuotanto_id (esim. luonnin runko tai listauksen
    suodatin) on oltava käyttäjän oma."""
    if tuotanto_id != kayttaja.tuotanto_id:
        raise _404(TUOTANTOA_EI_LOYTYNYT)


async def hae_tuotanto(db: AsyncSession, tuotanto_id: int, kayttaja: Kayttaja) -> Tuotanto:
    tarkista_tuotanto(tuotanto_id, kayttaja)
    tuotanto = await db.get(Tuotanto, tuotanto_id)
    if tuotanto is None:
        raise _404(TUOTANTOA_EI_LOYTYNYT)
    return tuotanto


async def hae_tuotannon_rivi(db: AsyncSession, malli: type, rivi_id: int, kayttaja: Kayttaja, viesti: str) -> Any:
    """Rivi mallista, jolla on oma `tuotanto_id` (Henkilo, Kuski, ...)."""
    rivi = await db.get(malli, rivi_id)
    if rivi is None or rivi.tuotanto_id != kayttaja.tuotanto_id:
        raise _404(viesti)
    return rivi


async def hae_paiva(
    db: AsyncSession, paiva_id: int, kayttaja: Kayttaja, viesti: str = PAIVAA_EI_LOYTYNYT
) -> Kuvauspaiva:
    return await hae_tuotannon_rivi(db, Kuvauspaiva, paiva_id, kayttaja, viesti)


async def hae_paivan_rivi(db: AsyncSession, malli: type, rivi_id: int, kayttaja: Kayttaja, viesti: str) -> Any:
    """Rivi mallista, joka kuuluu tuotantoon kuvauspäivän (`paiva_id`) kautta."""
    rivi = await db.get(malli, rivi_id)
    if rivi is None:
        raise _404(viesti)
    await hae_paiva(db, rivi.paiva_id, kayttaja, viesti)
    return rivi


def on_kuski(kayttaja: Kayttaja) -> bool:
    return kayttaja.rooli == KayttajaRooli.KUSKI


async def hae_versio(
    db: AsyncSession, versio_id: int, kayttaja: Kayttaja, viesti: str = VERSIOTA_EI_LOYTYNYT
) -> AjolistaVersio:
    versio = await hae_paivan_rivi(db, AjolistaVersio, versio_id, kayttaja, viesti)
    # N1: kuski ei näe luonnoksia eikä vanhoja versioita, vain julkaistun.
    if on_kuski(kayttaja) and not versio.julkaistu:
        raise _404(viesti)
    return versio


async def hae_keikka(db: AsyncSession, keikka_id: int, kayttaja: Kayttaja, viesti: str) -> Keikka:
    keikka = await db.get(Keikka, keikka_id)
    if keikka is None:
        raise _404(viesti)
    await hae_versio(db, keikka.versio_id, kayttaja, viesti)
    return keikka


async def tarkista_viite(
    db: AsyncSession, malli: type, rivi_id: int | None, kayttaja: Kayttaja, viesti: str
) -> None:
    """Rungossa viitattu rivi (esim. päivän henkilön henkilo_id) ei saa
    kuulua toiseen tuotantoon. Puuttuva viite (None) tai olematon rivi
    käsitellään kuten ennenkin, eli tämä ei muuta niiden käytöstä."""
    if rivi_id is None:
        return
    rivi = await db.get(malli, rivi_id)
    if rivi is None:
        return
    tuotanto_id = rivi.tuotanto_id if hasattr(rivi, "tuotanto_id") else None
    if tuotanto_id is None and hasattr(rivi, "paiva_id"):
        paiva = await db.get(Kuvauspaiva, rivi.paiva_id)
        tuotanto_id = paiva.tuotanto_id if paiva else None
    if tuotanto_id != kayttaja.tuotanto_id:
        raise _404(viesti)


def rajaa_tuotantoon(stmt: Select, malli: type, kayttaja: Kayttaja) -> Select:
    """Listaus mallista, jolla on oma tuotanto_id."""
    return stmt.where(malli.tuotanto_id == kayttaja.tuotanto_id)


def rajaa_paivan_kautta(stmt: Select, malli: type, kayttaja: Kayttaja) -> Select:
    """Listaus mallista, joka kuuluu tuotantoon kuvauspäivän kautta."""
    return stmt.join(Kuvauspaiva, Kuvauspaiva.id == malli.paiva_id).where(
        Kuvauspaiva.tuotanto_id == kayttaja.tuotanto_id
    )


def rajaa_kuskin_versiot(stmt: Select, kayttaja: Kayttaja) -> Select:
    """N1: KUSKI-roolille vain julkaistut versiot. Muille ennallaan.
    `stmt` valitsee AjolistaVersio-rivejä tai on jo liitetty siihen."""
    if not on_kuski(kayttaja):
        return stmt
    return stmt.where(AjolistaVersio.julkaistu.is_(True))


def rajaa_kuskin_keikat(stmt: Select, kayttaja: Kayttaja) -> Select:
    """N1: KUSKI-roolille vain omat keikat julkaistuista versioista.
    `stmt` valitsee Keikka-rivejä ja on jo liitetty AjolistaVersioon.
    Kuski-käyttäjä, jota ei ole linkitetty kuskiin (kuski_id puuttuu),
    ei näe yhtään keikkaa."""
    if not on_kuski(kayttaja):
        return stmt
    stmt = rajaa_kuskin_versiot(stmt, kayttaja)
    if kayttaja.kuski_id is None:
        return stmt.where(false())
    return stmt.join(PaivaKuski, PaivaKuski.id == Keikka.paiva_kuski_id).where(
        PaivaKuski.kuski_id == kayttaja.kuski_id
    )


# --- P1b: kuskin omat kyytiläiset ---------------------------------------


def _kuskin_omat_tehtava_idt(kayttaja: Kayttaja) -> Select:
    """Alikysely: tehtävät, joihin kuskilla on keikka jossain julkaistussa
    versiossa. Kutsutaan vain KUSKI-roolille."""
    return rajaa_kuskin_keikat(
        select(Keikka.tehtava_id).join(AjolistaVersio, AjolistaVersio.id == Keikka.versio_id),
        kayttaja,
    )


def _kuskin_omat_henkilo_idt(kayttaja: Kayttaja) -> Select:
    """Alikysely: henkilöt, jotka ovat kuskin omien keikkojen tehtävissä."""
    return select(Tehtava.henkilo_id).where(
        Tehtava.id.in_(_kuskin_omat_tehtava_idt(kayttaja)),
        Tehtava.henkilo_id.is_not(None),
    )


def rajaa_kuskin_tehtavat(stmt: Select, kayttaja: Kayttaja) -> Select:
    """P1b: KUSKI-roolille vain tehtävät, joihin hänellä on keikka
    julkaistussa versiossa. Muille ennallaan. `stmt` valitsee Tehtava-rivejä."""
    if not on_kuski(kayttaja):
        return stmt
    return stmt.where(Tehtava.id.in_(_kuskin_omat_tehtava_idt(kayttaja)))


def rajaa_kuskin_henkilot(stmt: Select, kayttaja: Kayttaja) -> Select:
    """P1b: KUSKI-roolille vain omat kyytiläiset. `stmt` valitsee Henkilo-rivejä."""
    if not on_kuski(kayttaja):
        return stmt
    return stmt.where(Henkilo.id.in_(_kuskin_omat_henkilo_idt(kayttaja)))


def rajaa_kuskin_paiva_henkilot(stmt: Select, kayttaja: Kayttaja) -> Select:
    """P1b: KUSKI-roolille päivän henkilöistä vain ne, jotka ovat samana
    päivänä kuskin omassa keikassa. `stmt` valitsee PaivaHenkilo-rivejä."""
    if not on_kuski(kayttaja):
        return stmt
    oma_keikka_samana_paivana = (
        select(Tehtava.id)
        .where(
            Tehtava.id.in_(_kuskin_omat_tehtava_idt(kayttaja)),
            Tehtava.paiva_id == PaivaHenkilo.paiva_id,
            Tehtava.henkilo_id == PaivaHenkilo.henkilo_id,
        )
        .exists()
    )
    return stmt.where(oma_keikka_samana_paivana)


async def _tarkista_nakyvyys(
    db: AsyncSession, malli: type, rivi_id: int, rajaus, kayttaja: Kayttaja, viesti: str
) -> None:
    if not on_kuski(kayttaja):
        return
    stmt = rajaus(select(malli.id).where(malli.id == rivi_id), kayttaja)
    if (await db.execute(stmt)).first() is None:
        raise _404(viesti)


async def tarkista_kuskin_henkilo(db: AsyncSession, henkilo_id: int, kayttaja: Kayttaja, viesti: str) -> None:
    await _tarkista_nakyvyys(db, Henkilo, henkilo_id, rajaa_kuskin_henkilot, kayttaja, viesti)


async def tarkista_kuskin_tehtava(db: AsyncSession, tehtava_id: int, kayttaja: Kayttaja, viesti: str) -> None:
    await _tarkista_nakyvyys(db, Tehtava, tehtava_id, rajaa_kuskin_tehtavat, kayttaja, viesti)


async def tarkista_kuskin_paiva_henkilo(db: AsyncSession, rivi_id: int, kayttaja: Kayttaja, viesti: str) -> None:
    await _tarkista_nakyvyys(db, PaivaHenkilo, rivi_id, rajaa_kuskin_paiva_henkilot, kayttaja, viesti)
