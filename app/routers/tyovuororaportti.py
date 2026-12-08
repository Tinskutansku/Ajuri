"""Työvuororaportti (ROADMAP Q1).

`GET /tuotannot/{id}/tyovuororaportti?alku=...&loppu=...` palauttaa
kuskien vuorot, tunnit, ylityöportaat ja viikkosaldot JSONina, ja
`&muoto=xlsx` saman Excel-tiedostona. Laskenta on
`app/services/tyovuororaportti.py`:ssä.

Vain TUOTANTO ja KOORDI. KUSKI saa 403 (kuskin omasta raportista
päätetään myöhemmin, ROADMAP Q1).
"""

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import Kayttaja
from app.omistus import hae_tuotanto, on_kuski
from app.rooli import kirjautunut_kayttaja
from app.schemas import (
    PaivaIlmanJulkaisua,
    Tyovuororaportti,
    TyovuoroKuski,
    TyovuoroPaiva,
    TyovuoroViikko,
)
from app.services import tyovuororaportti as palvelu

router = APIRouter(prefix="/tuotannot", tags=["tyovuororaportti"])

XLSX_MEDIATYYPPI = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
EI_KUSKILLE = "Työvuororaportti näkyy vain tuotannolle ja koordinaattorille."
LOPPU_ENNEN_ALKUA = "Aikavälin loppu on ennen alkua."
LIIAN_PITKA = f"Aikaväli saa olla enintään {palvelu.MAX_PAIVIA} päivää."


def _vastaus(r: palvelu.Tyovuororaportti) -> Tyovuororaportti:
    return Tyovuororaportti(
        tuotanto_id=r.tuotanto_id,
        alku=r.alku,
        loppu=r.loppu,
        viikkotavoite_h=r.viikkotavoite_h,
        kuskit=[
            TyovuoroKuski(
                kuski_id=k.kuski_id,
                nimi=k.nimi,
                sopimus=k.sopimus,
                tunnit=k.tunnit,
                yli_8_h=k.yli8_h,
                yli_10_h=k.yli10_h,
                paivat=[
                    TyovuoroPaiva(
                        paiva_id=p.paiva_id,
                        pvm=p.pvm,
                        paiva_nro=p.paiva_nro,
                        paiva_kuski_id=p.paiva_kuski_id,
                        iso_vuosi=p.iso_viikko[0],
                        iso_viikko=p.iso_viikko[1],
                        julkaistu_versio_id=p.julkaistu_versio_id,
                        suunniteltu_alku=p.suunniteltu_alku,
                        suunniteltu_loppu=p.suunniteltu_loppu,
                        toteutunut_alku=p.toteutunut_alku,
                        toteutunut_loppu=p.toteutunut_loppu,
                        lahde=p.lahde,
                        tunnit=p.tunnit,
                        yli_8_h=p.yli8_h,
                        yli_10_h=p.yli10_h,
                        merkinta=p.merkinta,
                    )
                    for p in k.paivat
                ],
                viikot=[
                    TyovuoroViikko(
                        iso_vuosi=v.iso_vuosi,
                        iso_viikko=v.iso_viikko,
                        tunnit=v.tunnit,
                        yli_8_h=v.yli8_h,
                        yli_10_h=v.yli10_h,
                        tavoite_h=v.tavoite_h,
                        erotus_h=v.erotus_h,
                        ylittyy=v.ylittyy,
                        osittainen=v.osittainen,
                    )
                    for v in k.viikot
                ],
            )
            for k in r.kuskit
        ],
        paivat_ilman_julkaisua=[
            PaivaIlmanJulkaisua(paiva_id=i, pvm=pvm) for i, pvm in r.paivat_ilman_julkaisua
        ],
    )


@router.get(
    "/{tuotanto_id}/tyovuororaportti",
    response_model=Tyovuororaportti,
    responses={
        200: {"content": {XLSX_MEDIATYYPPI: {}}, "description": "JSON, tai Excel kun muoto=xlsx"},
        403: {"description": EI_KUSKILLE},
        422: {"description": f"{LOPPU_ENNEN_ALKUA} / {LIIAN_PITKA}"},
    },
)
async def tyovuororaportti(
    tuotanto_id: int,
    alku: date = Query(..., description="Ensimmäinen päivä (mukaan lukien)"),
    loppu: date = Query(..., description="Viimeinen päivä (mukaan lukien)"),
    muoto: Literal["json", "xlsx"] = "json",
    db: AsyncSession = Depends(get_db),
    kayttaja: Kayttaja = Depends(kirjautunut_kayttaja),
):
    if on_kuski(kayttaja):
        raise HTTPException(status_code=403, detail=EI_KUSKILLE)
    tuotanto = await hae_tuotanto(db, tuotanto_id, kayttaja)
    if loppu < alku:
        raise HTTPException(status_code=422, detail=LOPPU_ENNEN_ALKUA)
    if (loppu - alku).days + 1 > palvelu.MAX_PAIVIA:
        raise HTTPException(status_code=422, detail=LIIAN_PITKA)

    raportti = await palvelu.laske_tyovuororaportti(db, tuotanto.id, alku, loppu)
    if muoto == "xlsx":
        sisalto = palvelu.tyovuororaportti_xlsx(raportti, tuotanto.nimi)
        nimi = palvelu.tiedostonimi(alku, loppu)
        return Response(
            content=sisalto,
            media_type=XLSX_MEDIATYYPPI,
            headers={"Content-Disposition": f'attachment; filename="{nimi}"'},
        )
    return _vastaus(raportti)
