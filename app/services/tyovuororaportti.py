"""Työvuororaportti (ROADMAP Q1).

Kuskien vuorot ja viikkosaldo tuotantopäällikön tarkistukseen. Raportti on
tuotannon virallinen työaikakirjanpito (Tanjan päätös 29.11.).

Laskenta kuskeittain ja päivittäin:
- **Suunniteltu vuoro** tulee päivän julkaistusta ajolistaversiosta:
  kuskin ensimmäinen nouto → viimeinen jättö (sama määritelmä kuin
  kustannuslaskennassa, `optimoija.koosta_kuskien_yhteenveto`).
- **Toteutunut vuoro** on `paiva_kuski.toteutunut_alku/loppu`, jos
  molemmat on kirjattu. Se ohittaa suunnitellun tuntien laskennassa.
- **Ylityöportaat** (8–10 h, yli 10 h) lasketaan
  `kustannus.tyoaikaportaat`-funktiolla, jota kustannuslaskentakin käyttää.
- **Viikkosaldo** ISO-viikoittain verrattuna 37,5 tuntiin. Jos viikko on
  vain osittain aikavälillä, se merkitään osittaiseksi.

Päivä ilman julkaistua versiota näkyy merkinnällä, eikä suunniteltua
vuoroa lasketa. Jos kuskin toteutunut vuoro on kuitenkin kirjattu, se on
tehtyä työtä ja lasketaan mukaan (rivillä on silti merkintä).

Vuoro yli puolenyön: jos toteutunut loppu on aiemmin kuin alku, loppu
tulkitaan seuraavaksi päiväksi. Suunnitellun vuoron keikat tulkitaan
kuvauspäivän vuorokauden vaihdon mukaan (`kuvauspaiva.vuorokausi_vaihtuu`,
ks. `app/services/vuorokausi.py`): vaihtoa aiemmat kellonajat kuuluvat
seuraavaan vuorokauteen. Samaa tulkintaa käyttää optimoija, joten raportin
tunnit vastaavat ajolistaa. Ilman vaihtoa päivä on 00-24 kuten ennen.

Excel-vienti: tekstisolut, jotka alkavat merkeillä `=`, `+`, `-`, `@`,
sarkaimella tai rivinvaihdolla, saavat eteensä heittomerkin, jotta
Excel ei tulkitse niitä kaavaksi (CSV/Excel-injektio, ks. O1).
Kuskin nimi on käyttäjän syöttämää tekstiä, joten tämä on tarpeen.
"""

from __future__ import annotations

import io
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, time, timedelta

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AjolistaVersio, Keikka, Kuski, Kuvauspaiva, PaivaKuski
from app.services.kustannus import tyoaikaportaat
from app.services.vuorokausi import paivan_minuutit

VIIKKOTAVOITE_H = 37.5
MAX_PAIVIA = 62

EI_JULKAISTUA = "Ei julkaistua ajolistaa"
LAHDE_TOTEUTUNUT = "toteutunut"
LAHDE_SUUNNITELTU = "suunniteltu"

# Kaava-injektion aloitusmerkit (OWASP: CSV Injection).
_VAARALLISET_ALUT = ("=", "+", "-", "@", "\t", "\r", "\n")


def escape_solu(arvo: object) -> object:
    """Tekstisolu, joka alkaa kaavan aloitusmerkillä, saa eteensä
    heittomerkin. Numerot, päivämäärät ja None palautetaan sellaisinaan."""
    if isinstance(arvo, str) and arvo.startswith(_VAARALLISET_ALUT):
        return "'" + arvo
    return arvo


# ---------------------------------------------------------------------------
# Tietorakenteet
# ---------------------------------------------------------------------------

@dataclass
class RaporttiPaiva:
    paiva_id: int
    pvm: date
    paiva_nro: str | None
    paiva_kuski_id: int
    julkaistu_versio_id: int | None
    suunniteltu_alku: time | None
    suunniteltu_loppu: time | None
    toteutunut_alku: time | None
    toteutunut_loppu: time | None
    lahde: str | None            # "toteutunut" | "suunniteltu" | None (ei laskettu)
    tunnit: float
    yli8_h: float
    yli10_h: float
    merkinta: str | None

    @property
    def iso_viikko(self) -> tuple[int, int]:
        v = self.pvm.isocalendar()
        return v.year, v.week


@dataclass
class RaporttiViikko:
    iso_vuosi: int
    iso_viikko: int
    tunnit: float
    yli8_h: float
    yli10_h: float
    tavoite_h: float
    erotus_h: float              # positiivinen = yli 37,5 h
    ylittyy: bool
    osittainen: bool             # viikko on vain osittain aikavälillä


@dataclass
class RaporttiKuski:
    kuski_id: int
    nimi: str
    sopimus: str
    paivat: list[RaporttiPaiva] = field(default_factory=list)
    viikot: list[RaporttiViikko] = field(default_factory=list)
    tunnit: float = 0.0
    yli8_h: float = 0.0
    yli10_h: float = 0.0


@dataclass
class Tyovuororaportti:
    tuotanto_id: int
    alku: date
    loppu: date
    viikkotavoite_h: float
    kuskit: list[RaporttiKuski]
    paivat_ilman_julkaisua: list[tuple[int, date]]


# ---------------------------------------------------------------------------
# Laskenta
# ---------------------------------------------------------------------------

def _minuutit(t: time) -> int:
    return t.hour * 60 + t.minute


def vuoron_minuutit(alku: time, loppu: time, yli_puolenyon: bool) -> int:
    """Vuoron kesto minuutteina. `yli_puolenyon=True`: loppu ennen alkua
    tarkoittaa seuraavan päivän kellonaikaa."""
    erotus = _minuutit(loppu) - _minuutit(alku)
    if erotus < 0:
        return erotus + 24 * 60 if yli_puolenyon else 0
    return erotus


def _r(x: float) -> float:
    return round(x, 2)


async def laske_tyovuororaportti(
    db: AsyncSession, tuotanto_id: int, alku: date, loppu: date
) -> Tyovuororaportti:
    paivat = (
        await db.execute(
            select(Kuvauspaiva)
            .where(
                Kuvauspaiva.tuotanto_id == tuotanto_id,
                Kuvauspaiva.pvm >= alku,
                Kuvauspaiva.pvm <= loppu,
            )
            .order_by(Kuvauspaiva.pvm)
        )
    ).scalars().all()
    paiva_idt = [p.id for p in paivat]

    julkaistu_by_paiva: dict[int, int] = {}
    keikat_by_pk: dict[int, list[Keikka]] = defaultdict(list)
    paiva_kuskit: list[PaivaKuski] = []
    kuskit_by_id: dict[int, Kuski] = {}

    if paiva_idt:
        for v in (
            await db.execute(
                select(AjolistaVersio).where(
                    AjolistaVersio.paiva_id.in_(paiva_idt), AjolistaVersio.julkaistu.is_(True)
                )
            )
        ).scalars():
            # Julkaisu poistaa muiden versioiden julkaisun (versiot.py), joten
            # päivällä on enintään yksi. Varmuuden vuoksi uusin voittaa.
            if v.paiva_id not in julkaistu_by_paiva or v.id > julkaistu_by_paiva[v.paiva_id]:
                julkaistu_by_paiva[v.paiva_id] = v.id

        if julkaistu_by_paiva:
            for k in (
                await db.execute(
                    select(Keikka).where(Keikka.versio_id.in_(julkaistu_by_paiva.values()))
                )
            ).scalars():
                keikat_by_pk[k.paiva_kuski_id].append(k)

        paiva_kuskit = list(
            (
                await db.execute(select(PaivaKuski).where(PaivaKuski.paiva_id.in_(paiva_idt)))
            ).scalars()
        )
        kuski_idt = {pk.kuski_id for pk in paiva_kuskit}
        if kuski_idt:
            for kuski in (
                await db.execute(select(Kuski).where(Kuski.id.in_(kuski_idt)))
            ).scalars():
                kuskit_by_id[kuski.id] = kuski

    paiva_by_id = {p.id: p for p in paivat}
    rivit_by_kuski: dict[int, list[RaporttiPaiva]] = defaultdict(list)

    for pk in paiva_kuskit:
        paiva = paiva_by_id[pk.paiva_id]
        versio_id = julkaistu_by_paiva.get(paiva.id)
        keikat = keikat_by_pk.get(pk.id, [])
        on_toteutunut = pk.toteutunut_alku is not None and pk.toteutunut_loppu is not None

        if versio_id is not None and not keikat and not on_toteutunut:
            continue  # julkaistulla päivällä ilman keikkoja: ei töissä
        if versio_id is None and not pk.tarjolla and not on_toteutunut:
            continue  # ei tarjolla eikä kirjattua työtä

        vaihto = paiva.vuorokausi_vaihtuu

        def _avain(klo: time) -> int:
            return paivan_minuutit(klo, vaihto)

        suun_alku = min((k.nouto_klo for k in keikat), key=_avain, default=None)
        suun_loppu = max((k.jatto_klo for k in keikat), key=_avain, default=None)

        if on_toteutunut:
            lahde = LAHDE_TOTEUTUNUT
            minuutit = vuoron_minuutit(pk.toteutunut_alku, pk.toteutunut_loppu, yli_puolenyon=True)
        elif suun_alku is not None and suun_loppu is not None:
            lahde = LAHDE_SUUNNITELTU
            minuutit = max(0, _avain(suun_loppu) - _avain(suun_alku))
        else:
            lahde = None
            minuutit = 0

        portaat = tyoaikaportaat(minuutit)
        rivit_by_kuski[pk.kuski_id].append(
            RaporttiPaiva(
                paiva_id=paiva.id,
                pvm=paiva.pvm,
                paiva_nro=paiva.paiva_nro,
                paiva_kuski_id=pk.id,
                julkaistu_versio_id=versio_id,
                suunniteltu_alku=suun_alku,
                suunniteltu_loppu=suun_loppu,
                toteutunut_alku=pk.toteutunut_alku,
                toteutunut_loppu=pk.toteutunut_loppu,
                lahde=lahde,
                tunnit=_r(portaat.tunnit),
                yli8_h=_r(portaat.yli8_h),
                yli10_h=_r(portaat.yli10_h),
                merkinta=EI_JULKAISTUA if versio_id is None else None,
            )
        )

    kuskit: list[RaporttiKuski] = []
    for kuski_id, rivit in rivit_by_kuski.items():
        kuski = kuskit_by_id[kuski_id]
        rivit.sort(key=lambda r: r.pvm)
        rk = RaporttiKuski(
            kuski_id=kuski.id,
            nimi=kuski.nimi,
            sopimus=kuski.sopimus.value,
            paivat=rivit,
            viikot=_viikot(rivit, alku, loppu),
        )
        rk.tunnit = _r(sum(r.tunnit for r in rivit))
        rk.yli8_h = _r(sum(r.yli8_h for r in rivit))
        rk.yli10_h = _r(sum(r.yli10_h for r in rivit))
        kuskit.append(rk)
    kuskit.sort(key=lambda k: (k.nimi.casefold(), k.kuski_id))

    julkaisemattomat = [(p.id, p.pvm) for p in paivat if p.id not in julkaistu_by_paiva]
    return Tyovuororaportti(
        tuotanto_id=tuotanto_id,
        alku=alku,
        loppu=loppu,
        viikkotavoite_h=VIIKKOTAVOITE_H,
        kuskit=kuskit,
        paivat_ilman_julkaisua=julkaisemattomat,
    )


def _viikot(rivit: list[RaporttiPaiva], alku: date, loppu: date) -> list[RaporttiViikko]:
    ryhmat: dict[tuple[int, int], list[RaporttiPaiva]] = defaultdict(list)
    for r in rivit:
        ryhmat[r.iso_viikko].append(r)

    viikot = []
    for (vuosi, viikko), omat in sorted(ryhmat.items()):
        maanantai = date.fromisocalendar(vuosi, viikko, 1)
        sunnuntai = maanantai + timedelta(days=6)
        tunnit = sum(r.tunnit for r in omat)
        erotus = tunnit - VIIKKOTAVOITE_H
        viikot.append(
            RaporttiViikko(
                iso_vuosi=vuosi,
                iso_viikko=viikko,
                tunnit=_r(tunnit),
                yli8_h=_r(sum(r.yli8_h for r in omat)),
                yli10_h=_r(sum(r.yli10_h for r in omat)),
                tavoite_h=VIIKKOTAVOITE_H,
                erotus_h=_r(erotus),
                ylittyy=round(erotus, 2) > 0,
                osittainen=maanantai < alku or sunnuntai > loppu,
            )
        )
    return viikot


# ---------------------------------------------------------------------------
# Excel-vienti
# ---------------------------------------------------------------------------

_OTSIKKO = Font(bold=True)
_YLITYS = PatternFill("solid", fgColor="FFF2CC")


def _klo(t: time | None) -> str | None:
    return t.strftime("%H:%M") if t is not None else None


def _lisaa_rivi(ws, arvot: list[object]) -> None:
    ws.append([escape_solu(a) for a in arvot])


def tyovuororaportti_xlsx(raportti: Tyovuororaportti, tuotannon_nimi: str) -> bytes:
    wb = Workbook()

    ws = wb.active
    ws.title = "Päivät"
    _lisaa_rivi(ws, [f"Työvuororaportti: {tuotannon_nimi}"])
    _lisaa_rivi(ws, [f"Aikaväli {raportti.alku.isoformat()} – {raportti.loppu.isoformat()}"])
    ws.append([])
    otsikot = [
        "Kuski", "Sopimus", "Päivämäärä", "ISO-viikko", "Päivä nro",
        "Suunniteltu alku", "Suunniteltu loppu", "Toteutunut alku", "Toteutunut loppu",
        "Laskettu", "Tunnit", "Ylityö 8–10 h", "Ylityö yli 10 h", "Merkintä",
    ]
    _lisaa_rivi(ws, otsikot)
    for solu in ws[ws.max_row]:
        solu.font = _OTSIKKO
    for k in raportti.kuskit:
        for r in k.paivat:
            vuosi, viikko = r.iso_viikko
            _lisaa_rivi(ws, [
                k.nimi, k.sopimus, r.pvm, f"{vuosi}-W{viikko:02d}", r.paiva_nro,
                _klo(r.suunniteltu_alku), _klo(r.suunniteltu_loppu),
                _klo(r.toteutunut_alku), _klo(r.toteutunut_loppu),
                r.lahde, r.tunnit, r.yli8_h, r.yli10_h, r.merkinta,
            ])
            ws.cell(row=ws.max_row, column=3).number_format = "yyyy-mm-dd"
    if raportti.paivat_ilman_julkaisua:
        ws.append([])
        _lisaa_rivi(ws, ["Päivät ilman julkaistua ajolistaa (ei laskettu)"])
        ws.cell(row=ws.max_row, column=1).font = _OTSIKKO
        for _, pvm in raportti.paivat_ilman_julkaisua:
            ws.append([pvm])
            ws.cell(row=ws.max_row, column=1).number_format = "yyyy-mm-dd"

    wv = wb.create_sheet("Viikot")
    _lisaa_rivi(wv, [
        "Kuski", "ISO-viikko", "Tunnit", "Tavoite (h)", "Erotus (h)",
        "Ylityö 8–10 h", "Ylityö yli 10 h", "Osittainen viikko",
    ])
    for solu in wv[1]:
        solu.font = _OTSIKKO
    for k in raportti.kuskit:
        for v in k.viikot:
            _lisaa_rivi(wv, [
                k.nimi, f"{v.iso_vuosi}-W{v.iso_viikko:02d}", v.tunnit, v.tavoite_h,
                v.erotus_h, v.yli8_h, v.yli10_h, "kyllä" if v.osittainen else "",
            ])
            if v.ylittyy:
                for solu in wv[wv.max_row]:
                    solu.fill = _YLITYS

    for taul in (ws, wv):
        taul.column_dimensions["A"].width = 28
        for sarake in "BCDEFGHIJKLMN":
            taul.column_dimensions[sarake].width = 15

    puskuri = io.BytesIO()
    wb.save(puskuri)
    return puskuri.getvalue()


def tiedostonimi(alku: date, loppu: date) -> str:
    return f"tyovuororaportti_{alku.isoformat()}_{loppu.isoformat()}.xlsx"

