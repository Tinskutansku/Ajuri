"""Henkilötietojen anonymisointi (ROADMAP P2a, docs/tietosuoja.md kohta 4).

Periaate: rivit säilyvät, henkilötieto ylikirjoitetaan. Vanhat ajolistat,
versiodiffi ja kustannukset pysyvät ehjinä, koska keikat viittaavat
tehtäviin ja kuskeihin id:llä eikä yhtään riviä poisteta (paitsi
välimuistien rivit, jotka haetaan tarvittaessa uudelleen).

Kaikki funktiot ovat idempotentteja: toinen ajo ei muuta mitään, ja
yhteenvedon luvut kertovat vain oikeasti muuttuneet rivit.

Mikään funktio ei committaa. Kutsuja (`app/anonymisoi.py`) committaa,
kun `--vahvista` on annettu, ja muuten perii, jolloin kuiva-ajo käyttää
täsmälleen samaa logiikkaa kuin oikea ajo.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import delete, func, or_, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    AjolistaVersio,
    Geokoodi,
    Henkilo,
    Kayttaja,
    KayttajaRooli,
    Kuski,
    Kuvauspaiva,
    Lokaatio,
    Matka,
    PaivaHenkilo,
    PaivaKuski,
    Tehtava,
    Tuotanto,
)
from app.services.geokoodaus_cache import normalisoi_avain, vertailuavain
from app.services.matka_cache import pyorista_piste

SAILYTYSAIKA_PV = 90  # Tanja 29.11.2026, docs/tietosuoja.md kohta 1
KANNEAIKA_VUOTTA = 2  # kaksi vuotta sen kalenterivuoden lopusta, jolloin saatava syntyi

Piste = tuple[float, float]


# ---------------------------------------------------------------------------
# Paikkamerkit
# ---------------------------------------------------------------------------

def henkilon_paikkamerkki(henkilo_id: int) -> str:
    return f"Poistettu henkilö #{henkilo_id}"


def kuskin_paikkamerkki(kuski_id: int) -> str:
    return f"Poistettu kuski #{kuski_id}"


def kayttajan_paikkamerkki(kayttaja_id: int) -> str:
    return f"Poistettu käyttäjä #{kayttaja_id}"


def kayttajan_email(kayttaja_id: int) -> str:
    # .invalid ei voi koskaan olla oikea osoite (RFC 2606), ja id pitää
    # sen uniikkina (kayttaja.email on UNIQUE).
    return f"poistettu-{kayttaja_id}@poistettu.invalid"


# ---------------------------------------------------------------------------
# Erääntyminen
# ---------------------------------------------------------------------------

def sailytys_paattyy(paattyy: date) -> date:
    """Viimeinen päivä, jona tiedot saa vielä säilyttää (päätös 1B)."""
    return paattyy + timedelta(days=SAILYTYSAIKA_PV)


def on_eraantynyt(tuotanto: Tuotanto, tanaan: date) -> bool:
    """`tuotanto.paattyy + 90 pv < tänään`. Ilman päättymispäivää ei erääny."""
    return tuotanto.paattyy is not None and sailytys_paattyy(tuotanto.paattyy) < tanaan


def kanneaika_paattyy(viimeinen_tyopaiva: date) -> date:
    """Esim. 15.11.2026 → 31.12.2028 (docs/tietosuoja.md, 'Kanneajan laskeminen')."""
    return date(viimeinen_tyopaiva.year + KANNEAIKA_VUOTTA, 12, 31)


# ---------------------------------------------------------------------------
# Yhteenveto
# ---------------------------------------------------------------------------

@dataclass
class Yhteenveto:
    henkilot: list[int] = field(default_factory=list)
    kuskien_yhteystiedot: list[int] = field(default_factory=list)
    kuskien_nimet: list[int] = field(default_factory=list)
    kayttajat: list[int] = field(default_factory=list)
    tehtavat: int = 0
    paiva_henkilot: int = 0
    vapaat_tekstit: int = 0
    geokoodit: int = 0
    matkat: int = 0
    tuotannot: list[int] = field(default_factory=list)
    varoitukset: list[str] = field(default_factory=list)

    # Ylikirjoitetut osoitteet ja pisteet. Välimuistien siivous (lopuksi)
    # poistaa näitä vastaavat rivit, jos mikään muu rivi ei enää käytä niitä.
    poistetut_osoitteet: set[str] = field(default_factory=set)
    poistetut_pisteet: set[Piste] = field(default_factory=set)

    def on_tyhja(self) -> bool:
        return not (
            self.henkilot or self.kuskien_yhteystiedot or self.kuskien_nimet or self.kayttajat
            or self.tehtavat or self.paiva_henkilot or self.vapaat_tekstit
            or self.geokoodit or self.matkat
        )

    def rivit(self) -> list[str]:
        """Komennon tulostama yhteenveto. Ei nimiä eikä osoitteita, vain id:t."""
        def idt(lista: list[int]) -> str:
            return f" (id {', '.join(map(str, sorted(lista))) })" if lista else ""

        rivit = []
        if self.tuotannot:
            rivit.append(f"Erääntyneet tuotannot: {len(self.tuotannot)}{idt(self.tuotannot)}")
        rivit += [
            f"Henkilöt: {len(self.henkilot)}{idt(self.henkilot)}",
            f"Kuskit, yhteystiedot: {len(self.kuskien_yhteystiedot)}{idt(self.kuskien_yhteystiedot)}",
            f"Kuskit, nimi (kanneaika täynnä): {len(self.kuskien_nimet)}{idt(self.kuskien_nimet)}",
            f"Käyttäjätunnukset: {len(self.kayttajat)}{idt(self.kayttajat)}",
            f"Tehtävät: {self.tehtavat}",
            f"Päivän henkilörivit: {self.paiva_henkilot}",
            f"Vapaat tekstit (päivät, versiot, tehtävät): {self.vapaat_tekstit}",
            f"Geokoodausvälimuistin rivit: {self.geokoodit}",
            f"Matka-välimuistin rivit: {self.matkat}",
        ]
        rivit += [f"VAROITUS: {v}" for v in self.varoitukset]
        return rivit


def _aseta(olio, kentta: str, arvo) -> bool:
    """Asettaa kentän ja kertoo, muuttuiko se (idempotenssin laskentaan)."""
    if getattr(olio, kentta) == arvo:
        return False
    setattr(olio, kentta, arvo)
    return True


def _piste(lat: float | None, lon: float | None) -> Piste | None:
    if lat is None or lon is None:
        return None
    return pyorista_piste((lat, lon))


# ---------------------------------------------------------------------------
# Henkilö
# ---------------------------------------------------------------------------

async def _lokaatioiden_tunnisteet(db: AsyncSession, tuotanto_id: int) -> tuple[set[str], set[Piste]]:
    """Tuotannon lokaatioiden osoitteet ja pisteet (myös passivoitujen).
    Tehtävän pää, joka on lokaatio, ei ole henkilön tieto ja jää ennalleen."""
    lokaatiot = (
        await db.execute(select(Lokaatio).where(Lokaatio.tuotanto_id == tuotanto_id))
    ).scalars().all()
    osoitteet = {a for l in lokaatiot if (a := vertailuavain(l.osoite))}
    pisteet = {p for l in lokaatiot if (p := _piste(l.lat, l.lon))}
    return osoitteet, pisteet


def _tyhjenna_tehtavan_paa(
    tehtava: Tehtava, paa: str, lok_osoitteet: set[str], lok_pisteet: set[Piste], yv: Yhteenveto,
) -> bool:
    """Tyhjentää tehtävän toisen pään (`mista` tai `mihin`), ellei se ole
    tuotannon lokaatio. Henkilön tehtävän pää, joka ei ole kuvauspaikka,
    on henkilön koti, hotelli tai muu hänen oma paikkansa (esim. lentokenttä
    käsin lisätyssä tehtävässä), joten se tyhjennetään varmuuden vuoksi."""
    osoite = getattr(tehtava, f"{paa}_osoite")
    piste = _piste(getattr(tehtava, f"{paa}_lat"), getattr(tehtava, f"{paa}_lon"))
    avain = vertailuavain(osoite)
    if avain is not None and avain in lok_osoitteet:
        return False
    if avain is None and piste is not None and piste in lok_pisteet:
        return False

    if (n := normalisoi_avain(osoite)):
        yv.poistetut_osoitteet.add(n)
    if piste is not None:
        yv.poistetut_pisteet.add(piste)
    muuttui = _aseta(tehtava, f"{paa}_osoite", "")  # sarake on pakollinen, generointi käyttää samaa
    muuttui |= _aseta(tehtava, f"{paa}_lat", None)
    muuttui |= _aseta(tehtava, f"{paa}_lon", None)
    return muuttui


def _tehtavan_uusi_nimi(tehtava: Tehtava, vanha_nimi: str, paikkamerkki: str) -> str:
    """Korvaa henkilön nimen tehtävän nimestä ("Nouto: Matti" → "Nouto:
    Poistettu henkilö #12"). Käsin kirjoitettu nimi, jossa henkilön nimeä
    ei ole (esim. kutsumanimi), korvataan kokonaan."""
    if paikkamerkki in tehtava.nimi:
        return tehtava.nimi
    if vanha_nimi and vanha_nimi in tehtava.nimi:
        return tehtava.nimi.replace(vanha_nimi, paikkamerkki)
    return f"Tehtävä #{tehtava.id} (poistettu henkilö)"


async def anonymisoi_henkilo(db: AsyncSession, henkilo: Henkilo, yv: Yhteenveto) -> None:
    """Henkilö (cast, crew): kaikki heti (pyynnöstä ja 90 pv)."""
    paikkamerkki = henkilon_paikkamerkki(henkilo.id)
    vanha_nimi = henkilo.nimi

    if (n := normalisoi_avain(henkilo.osoite)):
        yv.poistetut_osoitteet.add(n)
    if (p := _piste(henkilo.lat, henkilo.lon)):
        yv.poistetut_pisteet.add(p)

    muuttui = _aseta(henkilo, "nimi", paikkamerkki)
    for kentta in ("roolinimi", "titteli", "puhelin", "osoite", "lat", "lon", "huomiot"):
        muuttui |= _aseta(henkilo, kentta, None)
    muuttui |= _aseta(henkilo, "aktiivinen", False)

    lok_osoitteet, lok_pisteet = await _lokaatioiden_tunnisteet(db, henkilo.tuotanto_id)
    tehtavat = (
        await db.execute(select(Tehtava).where(Tehtava.henkilo_id == henkilo.id))
    ).scalars().all()
    for t in tehtavat:
        t_muuttui = _aseta(t, "nimi", _tehtavan_uusi_nimi(t, vanha_nimi, paikkamerkki))
        t_muuttui |= _tyhjenna_tehtavan_paa(t, "mista", lok_osoitteet, lok_pisteet, yv)
        t_muuttui |= _tyhjenna_tehtavan_paa(t, "mihin", lok_osoitteet, lok_pisteet, yv)
        t_muuttui |= _aseta(t, "huomiot", None)
        if t_muuttui:
            yv.tehtavat += 1
            muuttui = True

    paiva_henkilot = (
        await db.execute(select(PaivaHenkilo).where(PaivaHenkilo.henkilo_id == henkilo.id))
    ).scalars().all()
    for ph in paiva_henkilot:
        if _aseta(ph, "huomiot", None):
            yv.paiva_henkilot += 1
            muuttui = True

    if muuttui and henkilo.id not in yv.henkilot:
        yv.henkilot.append(henkilo.id)


# ---------------------------------------------------------------------------
# Käyttäjätunnus ja kuski
# ---------------------------------------------------------------------------

def anonymisoi_kayttaja(kayttaja: Kayttaja, yv: Yhteenveto) -> None:
    """Passivointi ja ylikirjoitus. Riviä ei poisteta, koska
    `ajolista_versio.luoja_id` viittaa siihen."""
    muuttui = _aseta(kayttaja, "email", kayttajan_email(kayttaja.id))
    muuttui |= _aseta(kayttaja, "nimi", kayttajan_paikkamerkki(kayttaja.id))
    muuttui |= _aseta(kayttaja, "salasana_hash", None)
    muuttui |= _aseta(kayttaja, "viimeksi_kirjautunut", None)
    muuttui |= _aseta(kayttaja, "aktiivinen", False)
    if muuttui and kayttaja.id not in yv.kayttajat:
        yv.kayttajat.append(kayttaja.id)


async def anonymisoi_kuskin_yhteystiedot(db: AsyncSession, kuski: Kuski, yv: Yhteenveto) -> None:
    """Kuski pyynnöstä ja 90 pv: osoite, koordinaatit ja puhelin. Nimi,
    sopimus, tuntihinta ja tunnit (`paiva_kuski`, `keikka`) säilyvät
    kanneajan loppuun, koska ne ovat työaikakirjanpitoa."""
    if (n := normalisoi_avain(kuski.koti_osoite)):
        yv.poistetut_osoitteet.add(n)
    if (p := _piste(kuski.koti_lat, kuski.koti_lon)):
        yv.poistetut_pisteet.add(p)

    muuttui = False
    for kentta in ("puhelin", "koti_osoite", "koti_lat", "koti_lon"):
        muuttui |= _aseta(kuski, kentta, None)
    # Ilman kotikoordinaatteja optimointi ei onnistu, joten kuski pois listoilta.
    muuttui |= _aseta(kuski, "aktiivinen", False)
    if muuttui and kuski.id not in yv.kuskien_yhteystiedot:
        yv.kuskien_yhteystiedot.append(kuski.id)

    # KUSKI-roolin tunnus anonymisoidaan samalla kuin kuskin yhteystiedot.
    tunnukset = (
        await db.execute(select(Kayttaja).where(Kayttaja.kuski_id == kuski.id))
    ).scalars().all()
    for kayttaja in tunnukset:
        anonymisoi_kayttaja(kayttaja, yv)


def anonymisoi_kuskin_nimi(kuski: Kuski, yv: Yhteenveto) -> None:
    """Kanneajan jälkeen: nimi. Tunnit ja kustannukset säilyvät rivejä
    myöten, mutta eivät enää yhdisty keneenkään."""
    if _aseta(kuski, "nimi", kuskin_paikkamerkki(kuski.id)) and kuski.id not in yv.kuskien_nimet:
        yv.kuskien_nimet.append(kuski.id)


async def kuskin_viimeinen_tyopaiva(db: AsyncSession, kuski_id: int) -> date | None:
    """Työpäivä = kuvauspäivä, jolla kuski on päivän kuskilistalla."""
    return (
        await db.execute(
            select(func.max(Kuvauspaiva.pvm))
            .join(PaivaKuski, PaivaKuski.paiva_id == Kuvauspaiva.id)
            .where(PaivaKuski.kuski_id == kuski_id)
        )
    ).scalar_one_or_none()


async def _kuskin_tulevat_paivat(db: AsyncSession, kuski_id: int, tanaan: date) -> list[date]:
    return list(
        (
            await db.execute(
                select(Kuvauspaiva.pvm)
                .join(PaivaKuski, PaivaKuski.paiva_id == Kuvauspaiva.id)
                .where(PaivaKuski.kuski_id == kuski_id, Kuvauspaiva.pvm >= tanaan)
                .order_by(Kuvauspaiva.pvm)
            )
        ).scalars()
    )


# ---------------------------------------------------------------------------
# Välimuistit
# ---------------------------------------------------------------------------

async def _kaytossa_olevat_osoitteet_ja_pisteet(db: AsyncSession) -> tuple[set[str], set[Piste]]:
    """Kaikkien tuotantojen anonymisoimattomien rivien osoitteet ja pisteet.
    Anonymisoiduilla riveillä nämä kentät ovat jo tyhjiä, joten ne eivät
    päädy joukkoon."""
    osoitteet: set[str] = set()
    pisteet: set[Piste] = set()

    def lisaa(osoite: str | None, lat: float | None, lon: float | None) -> None:
        if (n := normalisoi_avain(osoite)):
            osoitteet.add(n)
        if (p := _piste(lat, lon)):
            pisteet.add(p)

    for osoite, lat, lon in await db.execute(select(Henkilo.osoite, Henkilo.lat, Henkilo.lon)):
        lisaa(osoite, lat, lon)
    for osoite, lat, lon in await db.execute(select(Kuski.koti_osoite, Kuski.koti_lat, Kuski.koti_lon)):
        lisaa(osoite, lat, lon)
    for osoite, lat, lon in await db.execute(select(Lokaatio.osoite, Lokaatio.lat, Lokaatio.lon)):
        lisaa(osoite, lat, lon)
    for rivi in await db.execute(select(
        Tehtava.mista_osoite, Tehtava.mista_lat, Tehtava.mista_lon,
        Tehtava.mihin_osoite, Tehtava.mihin_lat, Tehtava.mihin_lon,
    )):
        lisaa(*rivi[:3])
        lisaa(*rivi[3:])
    return osoitteet, pisteet


async def siivoa_valimuistit(db: AsyncSession, yv: Yhteenveto) -> None:
    """Poistaa geokoodaus- ja matka-välimuistista ylikirjoitettujen
    osoitteiden ja pisteiden rivit, joita mikään anonymisoimaton rivi ei
    enää käytä (docs/tietosuoja.md kohta 4, päätös 2A). Esim. hotellin
    osoite jää, jos toinen henkilö asuu yhä samassa hotellissa."""
    await db.flush()
    kaytossa_osoitteet, kaytossa_pisteet = await _kaytossa_olevat_osoitteet_ja_pisteet(db)

    poistettavat = sorted(yv.poistetut_osoitteet - kaytossa_osoitteet)
    if poistettavat:
        tulos = await db.execute(delete(Geokoodi).where(Geokoodi.osoite.in_(poistettavat)))
        yv.geokoodit += tulos.rowcount or 0

    pisteet = sorted(yv.poistetut_pisteet - kaytossa_pisteet)
    if pisteet:
        tulos = await db.execute(delete(Matka).where(or_(
            tuple_(Matka.mista_lat, Matka.mista_lon).in_(pisteet),
            tuple_(Matka.mihin_lat, Matka.mihin_lon).in_(pisteet),
        )))
        yv.matkat += tulos.rowcount or 0


# ---------------------------------------------------------------------------
# Komennon kolme tilaa
# ---------------------------------------------------------------------------

class AnonymisointiVirhe(Exception):
    """Käyttäjälle näytettävä virhe (ei tracebackia)."""


async def anonymisoi_henkilo_pyynnosta(db: AsyncSession, henkilo_id: int) -> Yhteenveto:
    henkilo = await db.get(Henkilo, henkilo_id)
    if henkilo is None:
        raise AnonymisointiVirhe(f"Henkilöä {henkilo_id} ei ole.")
    yv = Yhteenveto()
    await anonymisoi_henkilo(db, henkilo, yv)
    await siivoa_valimuistit(db, yv)
    return yv


async def anonymisoi_kuski_pyynnosta(db: AsyncSession, kuski_id: int, tanaan: date) -> Yhteenveto:
    """Pyynnöstä: osoite, koordinaatit ja puhelin heti. Nimi ja tunnit
    jäävät kanneajan loppuun (poisto-oikeus ei koske lakisääteistä
    työaikakirjanpitoa)."""
    kuski = await db.get(Kuski, kuski_id)
    if kuski is None:
        raise AnonymisointiVirhe(f"Kuskia {kuski_id} ei ole.")
    yv = Yhteenveto()
    tulevat = await _kuskin_tulevat_paivat(db, kuski_id, tanaan)
    if tulevat:
        paivat = ", ".join(p.isoformat() for p in tulevat[:5]) + (" …" if len(tulevat) > 5 else "")
        yv.varoitukset.append(
            f"Kuski {kuski_id} on tulevien päivien kuskilistalla ({paivat}). "
            "Ilman kotiosoitetta näiden päivien optimointi ei onnistu: poista kuski "
            "päiviltä tai vaihda tilalle toinen."
        )
    await anonymisoi_kuskin_yhteystiedot(db, kuski, yv)
    await siivoa_valimuistit(db, yv)
    return yv


async def anonymisoi_kayttaja_pyynnosta(db: AsyncSession, kayttaja_id: int) -> Yhteenveto:
    kayttaja = await db.get(Kayttaja, kayttaja_id)
    if kayttaja is None:
        raise AnonymisointiVirhe(f"Käyttäjää {kayttaja_id} ei ole.")
    yv = Yhteenveto()
    if kayttaja.rooli == KayttajaRooli.KUSKI and kayttaja.kuski_id is not None:
        yv.varoitukset.append(
            f"Tunnus kuuluu kuskille {kayttaja.kuski_id}. Kuskin yhteystiedot jäävät, "
            f"ellei ajeta myös --kuski-id {kayttaja.kuski_id}."
        )
    anonymisoi_kayttaja(kayttaja, yv)
    return yv


async def anonymisoi_eraantyneet(db: AsyncSession, tanaan: date) -> Yhteenveto:
    """Kaikki, joiden 90 päivää tai kanneaika on täynnä.

    1. Tuotanto, jonka `paattyy + 90 pv < tänään`: kaikki henkilöt,
       kuskien yhteystiedot, käyttäjätunnukset ja vapaat tekstit (2A).
    2. Kuski, jonka viimeisen työpäivän kanneaika on päättynyt: myös nimi.
       Tämä lasketaan kuskeittain tuotannon päättymispäivästä riippumatta.
       Kuski, jolla ei ole yhtään työpäivää, ei ole tehnyt tunteja, joten
       hänen nimensä anonymisoidaan samalla kuin yhteystiedot.
    """
    yv = Yhteenveto()
    tuotannot = (await db.execute(select(Tuotanto).order_by(Tuotanto.id))).scalars().all()

    for tuotanto in tuotannot:
        if not on_eraantynyt(tuotanto, tanaan):
            continue
        yv.tuotannot.append(tuotanto.id)

        henkilot = (
            await db.execute(select(Henkilo).where(Henkilo.tuotanto_id == tuotanto.id).order_by(Henkilo.id))
        ).scalars().all()
        for henkilo in henkilot:
            await anonymisoi_henkilo(db, henkilo, yv)

        kuskit = (
            await db.execute(select(Kuski).where(Kuski.tuotanto_id == tuotanto.id).order_by(Kuski.id))
        ).scalars().all()
        for kuski in kuskit:
            await anonymisoi_kuskin_yhteystiedot(db, kuski, yv)
            if await kuskin_viimeinen_tyopaiva(db, kuski.id) is None:
                anonymisoi_kuskin_nimi(kuski, yv)

        kayttajat = (
            await db.execute(select(Kayttaja).where(Kayttaja.tuotanto_id == tuotanto.id).order_by(Kayttaja.id))
        ).scalars().all()
        for kayttaja in kayttajat:
            anonymisoi_kayttaja(kayttaja, yv)

        await _tyhjenna_vapaat_tekstit(db, tuotanto.id, yv)

    # Kanneaika kuskeittain, kaikista tuotannoista.
    kuskit = (await db.execute(select(Kuski).order_by(Kuski.id))).scalars().all()
    for kuski in kuskit:
        viimeinen = await kuskin_viimeinen_tyopaiva(db, kuski.id)
        if viimeinen is not None and kanneaika_paattyy(viimeinen) < tanaan:
            await anonymisoi_kuskin_yhteystiedot(db, kuski, yv)
            anonymisoi_kuskin_nimi(kuski, yv)

    await siivoa_valimuistit(db, yv)
    return yv


async def _tyhjenna_vapaat_tekstit(db: AsyncSession, tuotanto_id: int, yv: Yhteenveto) -> None:
    """Päätös 2A: päivien huomiot, versioiden kommentit ja tehtävien huomiot.
    Ajoneuvojen ja lokaatioiden tekstit jäävät (kuvaavat autoa tai paikkaa)."""
    paivat = (
        await db.execute(select(Kuvauspaiva).where(Kuvauspaiva.tuotanto_id == tuotanto_id))
    ).scalars().all()
    paiva_idt = [p.id for p in paivat]
    for p in paivat:
        yv.vapaat_tekstit += _aseta(p, "huomiot", None)
    if not paiva_idt:
        return
    versiot = (
        await db.execute(select(AjolistaVersio).where(AjolistaVersio.paiva_id.in_(paiva_idt)))
    ).scalars().all()
    for v in versiot:
        yv.vapaat_tekstit += _aseta(v, "kommentti", None)
        # S2: tiivisteet lasketaan mm. koordinaateista, joten ne voisi
        # arvata osoitelistaa vasten. Ei lasketa vapaisiin teksteihin.
        v.syote_tiivisteet = None
    tehtavat = (
        await db.execute(select(Tehtava).where(Tehtava.paiva_id.in_(paiva_idt)))
    ).scalars().all()
    for t in tehtavat:
        yv.vapaat_tekstit += _aseta(t, "huomiot", None)


# ---------------------------------------------------------------------------
# Muistutus (ROADMAP P2b): mitä --erääntyneet tekisi, kantaa muuttamatta
# ---------------------------------------------------------------------------
#
# Lasketaan pelkillä lukukyselyillä eikä kuiva-ajolla, koska muistutus
# haetaan joka sivunlatauksella: kuiva-ajo kirjoittaisi ja poistaisi
# rivejä transaktiossa (myös välimuisteista) ja lukitsisi ne hetkeksi.
# Ehdot vastaavat yllä olevia anonymisointifunktioita. Testi
# (tests/test_tietosuojamuistutus.py) varmistaa, että luvut ovat samat
# kuin komennon kuiva-ajossa ja nollia komennon jälkeen.

def _henkilo_anonymisoitu(h: Henkilo) -> bool:
    return (
        h.nimi == henkilon_paikkamerkki(h.id) and not h.aktiivinen
        and all(getattr(h, k) is None for k in
                ("roolinimi", "titteli", "puhelin", "osoite", "lat", "lon", "huomiot"))
    )


def _kuskin_yhteystiedot_anonymisoitu(k: Kuski) -> bool:
    return not k.aktiivinen and all(
        getattr(k, kentta) is None for kentta in ("puhelin", "koti_osoite", "koti_lat", "koti_lon")
    )


def _kayttaja_anonymisoitu(k: Kayttaja) -> bool:
    return (
        k.email == kayttajan_email(k.id) and k.nimi == kayttajan_paikkamerkki(k.id)
        and k.salasana_hash is None and k.viimeksi_kirjautunut is None and not k.aktiivinen
    )


@dataclass
class EraantyneetTila:
    """Montako odottaa `--erääntyneet`-ajoa ja milloin seuraava erääntyy."""
    henkilot: int = 0
    kuskit: int = 0
    kayttajat: int = 0
    vapaat_tekstit: int = 0
    eraantyneet_tuotannot: list[int] = field(default_factory=list)
    # Ensimmäinen päivä, jona jokin vielä erääntymätön erääntyy (90 pv
    # tai kuskin kanneaika). None, jos mikään ei ole tulossa.
    seuraava_eraantyy: date | None = None
    # Tuotannot, joilla ei ole päättymispäivää ja viimeisestä kuvauspäivästä
    # on yli 90 pv: niiden tiedot eivät erääny ennen kuin päivä asetetaan (1B).
    ilman_paattymispaivaa: list[tuple[int, str]] = field(default_factory=list)

    @property
    def odottaa(self) -> bool:
        return bool(self.henkilot or self.kuskit or self.kayttajat or self.vapaat_tekstit)


def _aikaisempi(a: date | None, b: date) -> date:
    return b if a is None or b < a else a


async def laske_eraantyneet(
    db: AsyncSession, tanaan: date, tuotanto_id: int | None = None,
) -> EraantyneetTila:
    """Lukee, mitä `anonymisoi_eraantyneet` tekisi. Ei muuta mitään.

    `tuotanto_id` rajaa laskennan yhteen tuotantoon (reitti näyttää vain
    käyttäjän oman tuotannon). None = kaikki tuotannot (käynnistysvaroitus).
    """
    tila = EraantyneetTila()
    kysely = select(Tuotanto).order_by(Tuotanto.id)
    if tuotanto_id is not None:
        kysely = kysely.where(Tuotanto.id == tuotanto_id)
    tuotannot = (await db.execute(kysely)).scalars().all()
    tuotanto_idt = [t.id for t in tuotannot]
    eraantyneet: set[int] = set()

    for t in tuotannot:
        if t.paattyy is None:
            # Päättymispäivän puutteesta muistutetaan vasta, kun viimeisestä
            # kuvauspäivästä on yli 90 pv (docs/tietosuoja.md kohta 4).
            viimeinen_paiva = (
                await db.execute(select(func.max(Kuvauspaiva.pvm)).where(Kuvauspaiva.tuotanto_id == t.id))
            ).scalar_one_or_none()
            if viimeinen_paiva is not None and sailytys_paattyy(viimeinen_paiva) < tanaan:
                tila.ilman_paattymispaivaa.append((t.id, t.nimi))
        elif on_eraantynyt(t, tanaan):
            eraantyneet.add(t.id)
            tila.eraantyneet_tuotannot.append(t.id)
        else:
            tila.seuraava_eraantyy = _aikaisempi(
                tila.seuraava_eraantyy, sailytys_paattyy(t.paattyy) + timedelta(days=1)
            )

    if not tuotanto_idt:
        return tila

    henkilot = (
        await db.execute(select(Henkilo).where(Henkilo.tuotanto_id.in_(eraantyneet)))
    ).scalars().all() if eraantyneet else []
    tila.henkilot = sum(not _henkilo_anonymisoitu(h) for h in henkilot)

    # Kuskit: yhteystiedot 90 pv kohdalla (tai kanneajan jälkeen), nimi
    # kanneajan jälkeen tai heti, jos kuskilla ei ole yhtään työpäivää.
    kuskit = (
        await db.execute(select(Kuski).where(Kuski.tuotanto_id.in_(tuotanto_idt)))
    ).scalars().all()
    kasiteltavat_kuskit: set[int] = set()
    for k in kuskit:
        viimeinen = await kuskin_viimeinen_tyopaiva(db, k.id)
        kanne_taynna = viimeinen is not None and kanneaika_paattyy(viimeinen) < tanaan
        nimi_jaljella = k.nimi != kuskin_paikkamerkki(k.id)
        if viimeinen is not None and not kanne_taynna and nimi_jaljella:
            # Nimi erääntyy myöhemmin kanneajan päätyttyä.
            tila.seuraava_eraantyy = _aikaisempi(
                tila.seuraava_eraantyy, kanneaika_paattyy(viimeinen) + timedelta(days=1)
            )
        if not (kanne_taynna or k.tuotanto_id in eraantyneet):
            continue
        kasiteltavat_kuskit.add(k.id)
        nimi_lahtee = kanne_taynna or viimeinen is None
        if not _kuskin_yhteystiedot_anonymisoitu(k) or (nimi_lahtee and nimi_jaljella):
            tila.kuskit += 1

    # Käyttäjätunnukset: erääntyneen tuotannon tunnukset ja käsiteltävien
    # kuskien KUSKI-tunnukset.
    ehdot = []
    if eraantyneet:
        ehdot.append(Kayttaja.tuotanto_id.in_(eraantyneet))
    if kasiteltavat_kuskit:
        ehdot.append(Kayttaja.kuski_id.in_(kasiteltavat_kuskit))
    if ehdot:
        kayttajat = (await db.execute(select(Kayttaja).where(or_(*ehdot)))).scalars().all()
        tila.kayttajat = sum(not _kayttaja_anonymisoitu(k) for k in kayttajat)

    # Kaikki tyhjennettävät vapaat tekstit. Komennon yhteenveto kirjaa
    # henkilöiden tehtävien huomiot `tehtavat`-lukuun, joten sen
    # `vapaat_tekstit` voi olla tätä pienempi.
    if eraantyneet:
        paiva_idt = select(Kuvauspaiva.id).where(Kuvauspaiva.tuotanto_id.in_(eraantyneet))
        for malli, kentta, ehto in (
            (Kuvauspaiva, Kuvauspaiva.huomiot, Kuvauspaiva.tuotanto_id.in_(eraantyneet)),
            (AjolistaVersio, AjolistaVersio.kommentti, AjolistaVersio.paiva_id.in_(paiva_idt)),
            (Tehtava, Tehtava.huomiot, Tehtava.paiva_id.in_(paiva_idt)),
        ):
            tila.vapaat_tekstit += (
                await db.execute(select(func.count()).select_from(malli).where(ehto, kentta.is_not(None)))
            ).scalar_one()

    return tila


def eraantyneet_lokiviesti(tila: EraantyneetTila) -> str | None:
    """Käynnistysvaroituksen teksti tai None, jos mitään ei odota."""
    if not tila.odottaa:
        return None
    return (
        f"Henkilötietoja odottaa anonymisointia: {tila.henkilot} henkilöä, "
        f"{tila.kuskit} kuskia, {tila.kayttajat} käyttäjätunnusta, "
        f"{tila.vapaat_tekstit} vapaata tekstiä (tuotannot "
        f"{', '.join(map(str, tila.eraantyneet_tuotannot)) or '-'}). "
        "Aja: python -m app.anonymisoi --erääntyneet (ohje README:ssä)."
    )
