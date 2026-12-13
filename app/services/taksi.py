"""Taksi-fallback (ROADMAP T2, Tanjan päätös issuessa #59, vaihtoehto A).

Taksilla merkitty tehtävä (`tehtava.taksilla`) jää pois optimoinnista, ja
optimointi luo uuteen versioon sille TAKSI-rivin (`Taksikeikka`) matkan,
keston ja hinta-arvion kanssa. Optimoijan malliin ei kosketa: sille vain
annetaan vähemmän tehtäviä.

Hinta-arvio = aloitusmaksu + €/km x km + €/min x min tuotannon
asetuksista. Jos yhtäkään hintaa ei ole asetettu, arviota ei lasketa
(None). Jos osa on asetettu, puuttuvat lasketaan nollana.

Matka ja kesto tulevat olemassa olevasta matka-välimuistista ja
`RouterClient`ista (app/services/matka_cache.py), ei uusia ulkoisia
palveluita.
"""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Taksikeikka, Tehtava, Tuotanto
from app.services.matka_cache import hae_ajoajat, pyorista_piste
from app.services.router_client import RouterClient


def arvioi_hinta(tuotanto: Tuotanto, matka_km: float, kesto_min: int) -> float | None:
    hinnat = (tuotanto.taksi_aloitus_eur, tuotanto.taksi_eur_km, tuotanto.taksi_eur_min)
    if all(h is None for h in hinnat):
        return None
    aloitus, eur_km, eur_min = (h or 0.0 for h in hinnat)
    return round(aloitus + eur_km * matka_km + eur_min * kesto_min, 2)


async def arvioi_taksikeikat(
    db: AsyncSession,
    tehtavat: list[Tehtava],
    tuotanto: Tuotanto,
    router_client: RouterClient,
) -> list[Taksikeikka]:
    """TAKSI-rivit annetuille tehtäville. Rivejä ei lisätä sessioon:
    kutsuja asettaa `versio_id`:n, kun versio on luotu. Haetaan ennen
    version luontia, koska matka-välimuisti committaa uudet matkat.
    Tehtävillä on koordinaatit, koska optimointi tarkistaa ne kaikilta."""
    if not tehtavat:
        return []
    pisteet = []
    for t in tehtavat:
        pisteet += [(t.mista_lat, t.mista_lon), (t.mihin_lat, t.mihin_lon)]
    ajoajat = await hae_ajoajat(db, pisteet, router_client)

    rivit = []
    for t in sorted(tehtavat, key=lambda t: t.id):
        mista = pyorista_piste((t.mista_lat, t.mista_lon))
        mihin = pyorista_piste((t.mihin_lat, t.mihin_lon))
        ajoaika_s, matka_m = ajoajat[(mista, mihin)]
        matka_km = round(matka_m / 1000, 1)
        kesto_min = round(ajoaika_s / 60)
        rivit.append(
            Taksikeikka(
                tehtava_id=t.id,
                matka_km=matka_km,
                kesto_min=kesto_min,
                arvio_eur=arvioi_hinta(tuotanto, matka_km, kesto_min),
            )
        )
    return rivit


async def taksien_summa(db: AsyncSession, versio_id: int) -> float:
    """Version TAKSI-rivien hinta-arvioiden summa (arviottomat = 0)."""
    summa = (
        await db.execute(
            select(func.coalesce(func.sum(Taksikeikka.arvio_eur), 0.0)).where(
                Taksikeikka.versio_id == versio_id
            )
        )
    ).scalar_one()
    return round(float(summa), 2)
