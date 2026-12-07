"""Tietosuojamuistutus (ROADMAP P2b).

`GET /tietosuoja/eraantyneet` kertoo TUOTANTO- ja KOORDI-roolille, montako
henkilöä, kuskia ja käyttäjätunnusta odottaa anonymisointia omassa
tuotannossa ja milloin seuraava erääntyy. Frontti näyttää tämän perusteella
keltaisen palkin.

Reitti vain lukee. Itse anonymisointi ajetaan komennolla
`python -m app.anonymisoi --erääntyneet` (päätös: komento, ei API-reittiä).
"""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import Kayttaja
from app.omistus import on_kuski
from app.rooli import kirjautunut_kayttaja
from app.schemas import TietosuojaEraantyneet, TuotantoLyhyt
from app.services.anonymisointi import laske_eraantyneet

router = APIRouter(prefix="/tietosuoja", tags=["tietosuoja"])

EI_KUSKILLE = "Tietosuojamuistutus näkyy vain tuotannolle ja koordinaattorille."


@router.get("/eraantyneet", response_model=TietosuojaEraantyneet)
async def eraantyneet(
    db: AsyncSession = Depends(get_db),
    kayttaja: Kayttaja = Depends(kirjautunut_kayttaja),
):
    if on_kuski(kayttaja):
        raise HTTPException(status_code=403, detail=EI_KUSKILLE)
    tila = await laske_eraantyneet(db, date.today(), tuotanto_id=kayttaja.tuotanto_id)
    return TietosuojaEraantyneet(
        odottaa=tila.odottaa,
        henkiloita=tila.henkilot,
        kuskeja=tila.kuskit,
        kayttajia=tila.kayttajat,
        vapaita_teksteja=tila.vapaat_tekstit,
        eraantyneet_tuotannot=tila.eraantyneet_tuotannot,
        seuraava_eraantyy=tila.seuraava_eraantyy,
        ilman_paattymispaivaa=[TuotantoLyhyt(id=i, nimi=n) for i, n in tila.ilman_paattymispaivaa],
    )
