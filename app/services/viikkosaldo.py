"""Kuukausikuskin viikkosaldo optimoinnin syötteeksi (ROADMAP U2).

Tanjan päätös (issue #67, "A" kaikissa kohdissa):
- Käytetyt tunnit lasketaan saman ISO-viikon **aiemmista** kuvauspäivistä:
  toteutunut vuoro, jos se on kirjattu, muuten julkaistun version
  suunniteltu vuoro. Laskenta on täsmälleen sama kuin työvuororaportissa
  (`tyovuororaportti.laske_tyovuororaportti`), joten raportti ja optimoija
  ovat samaa mieltä tunneista, myös yön yli menevillä päivillä (Y1).
- Koskee vain `kuukausi`-sopimusta. Viikkotavoite on vakio
  `VIIKKOTAVOITE_H` (37,5 h), ei skeemamuutosta.
- Aiemman päivän tuntikirjaus ei vanhenna myöhempien päivien julkaistua
  ajolistaa (S2): viikkosaldo ei ole mukana syötteiden tiivisteissä.
"""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Kuvauspaiva, SopimusTyyppi
from app.services.tyovuororaportti import VIIKKOTAVOITE_H, laske_tyovuororaportti

VIIKKOTAVOITE_MIN = round(VIIKKOTAVOITE_H * 60)


async def viikon_kaytetyt_minuutit(db: AsyncSession, paiva: Kuvauspaiva) -> dict[int, int]:
    """kuski_id -> saman ISO-viikon aiempien päivien työaika minuutteina."""
    maanantai = paiva.pvm - timedelta(days=paiva.pvm.isoweekday() - 1)
    edellinen = paiva.pvm - timedelta(days=1)
    if edellinen < maanantai:
        return {}
    raportti = await laske_tyovuororaportti(db, paiva.tuotanto_id, maanantai, edellinen)
    return {
        k.kuski_id: round(sum(r.tunnit for r in k.paivat) * 60) for k in raportti.kuskit
    }


def viikkoa_jaljella_min(sopimus: SopimusTyyppi, kaytetty_min: int) -> int | None:
    """Kuukausikuskille viikosta jäljellä oleva aika (ei negatiivinen),
    muille None (ei viikkorajaa)."""
    if sopimus != SopimusTyyppi.KUUKAUSI:
        return None
    return max(0, VIIKKOTAVOITE_MIN - kaytetty_min)
