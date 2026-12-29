"""Ajolistan optimointi OR-Toolsilla (docs/optimoija-spec.md).

Pohjana `ajolista_optimoija.py`-prototyyppi, mutta syöte tulee
tietokannasta kovakoodatun testidatan sijaan: solmugraafi rakennetaan
`TehtavaRow`/`KuskiRow`-riveistä ja ajoajat haetaan valmiiksi lasketusta
matriisista (ks. `matka_cache.py`).

Hakua ohjaava kustannusmalli (fixed cost, span cost coefficient) on
tarkoituksella karkeampi kuin `kustannus.lisakustannus_eur` — se vain
ohjaa OR-Toolsia oikeaan suuntaan, tarkka € lasketaan ratkaisun jälkeen.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

from ortools.constraint_solver import pywrapcp, routing_enums_pb2

from app.models import SopimusTyyppi
from app.services.kustannus import VIIKKOYLITYO_KERROIN, lisakustannus_eur, viikkoylityo_h

Piste = tuple[float, float]
AjoaikaMatriisi = dict[tuple[Piste, Piste], tuple[int, float]]

RUUHKA_ALKU_MIN = 6 * 60
RUUHKA_LOPPU_MIN = 9 * 60
RUUHKA_KERROIN = 1.2
MAX_VUORO_MIN = 13 * 60
SOFT_BOUND_8H_MIN = 8 * 60
SOFT_BOUND_10H_MIN = 10 * 60
YKSIN_KAPASITEETTI = 1000  # "Yksin"-dimension kapasiteetti, ks. ratkaise()
STABILITEETTI_SAKKO_SNT = 500  # 5 € — pieni sakko tehtävän kuskin vaihtumisesta reoptimoinnissa
# ROADMAP V2 (päätös #72, kohta 1A): koordinaattorin sallimassa autossa
# jokainen mukavuuspaikkojen yli menevä paikka maksaa haussa tämän verran
# jokaisessa reitin pisteessä, jossa auto on ahdas. Sakko ohjaa optimoijan
# ahtamaan auton vain siihen keikkaan, joka ei muuten mahdu, eikä koko
# päiväksi. Pienempi kuin sijoittamatta jättämisen sakko (1 000 000), joten
# hyväksytty ahdas kyyti on aina parempi kuin sijoittamaton tehtävä.
AHDAS_SAKKO_SNT = 1000
AHDAS_POHJA = 10_000  # Seats-dimension siirtymä, ks. ratkaise()
PUDOTUS_SAKKO_SNT = 1_000_000  # tehtävän jättäminen sijoittamatta
# ROADMAP W2 (päätös #84, 2A): shuttle on kiinteä, kuskille lukittu keikka,
# joka varaa kuskin koko ikkunaksi. Sen pudottaminen maksaa haussa enemmän
# kuin tavallisen tehtävän, jotta optimoija ei luovu shuttlesta antaakseen
# kuskille toisen keikan ikkunan sisältä.
SHUTTLE_PUDOTUS_SAKKO_SNT = 100 * PUDOTUS_SAKKO_SNT


@dataclass
class OptimointiParametrit:
    aikaraja_s: int = 15
    max_etuajassa_min: int = 30
    max_kyytiaika_lisa_min: int = 25
    # Noutoikkunan yläraja tehtävälle, jolla ei ole omaa nouto_viimeistaan-
    # aikaa. Yön yli menevällä kuvauspäivällä router nostaa sen aika-akselin
    # loppuun (app/services/vuorokausi.py), muuten oletus on ennallaan.
    oletus_nouto_viimeistaan_min: int = 26 * 60


@dataclass
class TehtavaRow:
    id: int
    nimi: str
    mista: Piste
    mihin: Piste
    henkiloita: int
    nouto_aikaisintaan: int | None = None
    nouto_viimeistaan: int | None = None
    perilla_aikaisintaan: int | None = None
    perilla_viimeistaan: int | None = None
    lukittu_kuski_id: int | None = None
    yksin: bool = False
    edellinen_paiva_kuski_id: int | None = None  # reoptimoinnin stabiliteettisakkoa varten
    henkilo_bufferi_min: int = 0  # henkilökohtainen palveluaika noudossa (spec §8)
    # ROADMAP W2: shuttle-valmiusikkuna (nouto = alku, perillä = loppu,
    # lukittu kuski, yksin). Vaikuttaa vain pudotussakkoon ja syyanalyysiin.
    shuttle: bool = False


@dataclass
class KuskiRow:
    paiva_kuski_id: int
    kuski_id: int
    nimi: str
    sopimus: SopimusTyyppi
    tuntihinta: float
    paikkoja: int
    aloitus: Piste
    vuoro_aikaisintaan: int | None = None
    vuoro_viimeistaan: int | None = None
    aloitus_aika_min: int | None = None  # reoptimoinnissa: viimeisen lukitun keikan jättöaika
    pickup_bufferi_min: int = 0  # kuskikohtainen palveluaika noudossa (spec §8)
    # ROADMAP U2: kuukausikuskin viikosta jäljellä oleva aika ennen tätä
    # päivää (37,5 h - saman ISO-viikon aiempien päivien tunnit). None =
    # viikkorajaa ei ole (päivä- ja tuntipalkkaiset) tai sitä ei tiedetä.
    viikkoa_jaljella_min: int | None = None
    # ROADMAP V2 (päätös #72): auton max-paikat, kun koordinaattori on
    # sallinut ahtaan kyydin tälle päivälle (`paiva_kuski.ahdas_sallittu`)
    # ja max_paikat > mukavuuspaikat. None = vain mukavuuspaikat.
    max_paikat: int | None = None

    @property
    def kapasiteetti(self) -> int:
        """Suurin henkilömäärä, jonka optimoija saa laittaa autoon."""
        if self.max_paikat is not None and self.max_paikat > self.paikkoja:
            return self.max_paikat
        return self.paikkoja


@dataclass
class KeikkaTulos:
    tehtava_id: int
    paiva_kuski_id: int
    nouto_min: int
    jatto_min: int
    lukittu: bool = False


@dataclass
class OptimointiTulos:
    keikat: list[KeikkaTulos] = field(default_factory=list)
    sijoittamatta: list[int] = field(default_factory=list)
    ratkeaa: bool = True


@dataclass
class KuskinYhteenveto:
    paiva_kuski_id: int
    alku_min: int
    loppu_min: int
    kesto_min: int
    lisakustannus_eur: float
    keikat: list[KeikkaTulos]
    viikkoa_jaljella_min: int | None = None  # ennen tätä päivää, ks. KuskiRow
    viikkoylityo_h: float = 0.0  # tämän päivän viikkoylityö (×1,5)


def _sopimus_kustannusparametrit(sopimus: SopimusTyyppi, tuntihinta: float) -> tuple[int, int]:
    """(fixed_cost_snt, span_cost_coefficient_snt_per_min) hakua ohjaavaan
    malliin. Ei tarkka €, ks. moduulin docstring."""
    c_min = round(tuntihinta / 60 * 100)
    if sopimus == SopimusTyyppi.KUUKAUSI:
        return 0, 1  # 0-8h jo maksettu -> vain pieni tie-breaker
    if sopimus == SopimusTyyppi.PAIVA:
        return round(8 * tuntihinta * 100), c_min
    if sopimus == SopimusTyyppi.TUNTI:
        return round(4 * tuntihinta * 100), c_min
    raise ValueError(f"Tuntematon sopimustyyppi: {sopimus}")


def _pehmea_raja(k: KuskiRow, span_snt: int) -> tuple[int, int]:
    """(raja_min, hinta_snt_per_min) pehmeälle span-ylärajalle, jonka
    jälkeen jokainen minuutti maksaa ylityönä ×1,5 (hakua ohjaava malli).

    - Päivä- ja tuntipalkkaiset: raja 8 h, lisähinta puolikas tuntihinta
      (span-kerroin on jo tuntihinta, yhteensä ×1,5).
    - Kuukausikuski (ROADMAP U2, päätös #67): raja min(8 h, viikosta
      jäljellä), lisähinta niin, että yhteensä ×1,5 tuntihinta. Ennen U2:ta
      kuukausikuskin 8–10 h ylityö maksoi haussa vain 1 snt/min, vaikka
      oikea hinta on noin 55 snt/min; tämä korjattiin samalla.
    """
    if k.sopimus == SopimusTyyppi.KUUKAUSI:
        c_min = k.tuntihinta / 60 * 100
        raja = SOFT_BOUND_8H_MIN
        if k.viikkoa_jaljella_min is not None:
            raja = max(0, min(raja, k.viikkoa_jaljella_min))
        return raja, max(round(VIIKKOYLITYO_KERROIN * c_min) - span_snt, 1)
    return SOFT_BOUND_8H_MIN, max(span_snt // 2, 1)


def ratkaise(
    tehtavat: list[TehtavaRow],
    kuskit: list[KuskiRow],
    ajoaika: AjoaikaMatriisi,
    parametrit: OptimointiParametrit,
) -> OptimointiTulos:
    if not tehtavat:
        return OptimointiTulos(ratkeaa=True)
    if not kuskit:
        return OptimointiTulos(sijoittamatta=[t.id for t in tehtavat], ratkeaa=True)

    T = len(tehtavat)
    n_kuskia = len(kuskit)
    n_nodes = 2 * T + 2 * n_kuskia

    def node_paikka(node: int) -> Piste:
        if node < T:
            return tehtavat[node].mista
        if node < 2 * T:
            return tehtavat[node - T].mihin
        k = (node - 2 * T) // 2
        return kuskit[k].aloitus

    def on_end(node: int) -> bool:
        return node >= 2 * T and (node - 2 * T) % 2 == 1

    starts = [2 * T + 2 * k for k in range(n_kuskia)]
    ends = [2 * T + 2 * k + 1 for k in range(n_kuskia)]

    manager = pywrapcp.RoutingIndexManager(n_nodes, n_kuskia, starts, ends)
    routing = pywrapcp.RoutingModel(manager)

    def ajoaika_min(a: Piste, b: Piste) -> int:
        """Time-dimensio on minuutteina (kuten Tehtava-taulun kellonajat),
        mutta Matka-välimuisti/reititys-API palauttaa ajoaika_s sekunteina."""
        if a == b:
            return 0
        return round(ajoaika[(a, b)][0] / 60)

    def transit_cb(from_i, to_i):
        f, to = manager.IndexToNode(from_i), manager.IndexToNode(to_i)
        if on_end(to):
            return 0
        kesto = ajoaika_min(node_paikka(f), node_paikka(to))
        if to < T:
            teht = tehtavat[to]
            alku = teht.nouto_aikaisintaan if teht.nouto_aikaisintaan is not None else 5 * 60
            if RUUHKA_ALKU_MIN <= alku < RUUHKA_LOPPU_MIN:
                kesto = round(kesto * RUUHKA_KERROIN)
        return kesto

    transit_idx = routing.RegisterTransitCallback(transit_cb)
    # Kustannusevaluaattori pysyy bufferittomana tarkoituksella: bufferi
    # kuvaa todellista kestoa, ei kuskin "kalleutta" - jos se menisi
    # kustannukseen, optimoija alkaisi systemaattisesti välttää kuskeja
    # joilla on realistinen bufferi kirjattuna.
    routing.SetArcCostEvaluatorOfAllVehicles(transit_idx)

    def tee_aika_transit_cb(v: int):
        pickup_bufferi = kuskit[v].pickup_bufferi_min

        def cb(from_i, to_i):
            kesto = transit_cb(from_i, to_i)
            to = manager.IndexToNode(to_i)
            if to < T:
                kesto += pickup_bufferi + tehtavat[to].henkilo_bufferi_min
            return kesto

        return cb

    aika_transit_indices = [
        routing.RegisterTransitCallback(tee_aika_transit_cb(v)) for v in range(n_kuskia)
    ]
    # Aika-akseli 30 h: yön yli menevän kuvauspäivän ajat ovat yli 24:00
    # (app/services/vuorokausi.py, vaihto enintään 06:00).
    routing.AddDimensionWithVehicleTransits(aika_transit_indices, 24 * 60, 30 * 60, False, "Time")
    time_dim = routing.GetDimensionOrDie("Time")

    for i, teht in enumerate(tehtavat):
        pick = manager.NodeToIndex(i)
        drop = manager.NodeToIndex(i + T)
        alku = teht.nouto_aikaisintaan if teht.nouto_aikaisintaan is not None else 5 * 60
        loppu = (
            teht.nouto_viimeistaan
            if teht.nouto_viimeistaan is not None
            else parametrit.oletus_nouto_viimeistaan_min
        )
        time_dim.CumulVar(pick).SetRange(alku, loppu)
        if teht.perilla_viimeistaan is not None:
            aik = (
                teht.perilla_aikaisintaan
                if teht.perilla_aikaisintaan is not None
                else teht.perilla_viimeistaan - parametrit.max_etuajassa_min
            )
            time_dim.CumulVar(drop).SetRange(aik, teht.perilla_viimeistaan)

    solver = routing.solver()
    for i, teht in enumerate(tehtavat):
        pick = manager.NodeToIndex(i)
        drop = manager.NodeToIndex(i + T)
        routing.AddPickupAndDelivery(pick, drop)
        solver.Add(routing.VehicleVar(pick) == routing.VehicleVar(drop))
        solver.Add(time_dim.CumulVar(pick) <= time_dim.CumulVar(drop))
        if teht.henkiloita > 0:
            suora = ajoaika_min(teht.mista, teht.mihin)
            solver.Add(
                time_dim.CumulVar(drop) - time_dim.CumulVar(pick)
                <= suora + parametrit.max_kyytiaika_lisa_min
            )
        sakko = SHUTTLE_PUDOTUS_SAKKO_SNT if teht.shuttle else PUDOTUS_SAKKO_SNT
        routing.AddDisjunction([pick], sakko)
        routing.AddDisjunction([drop], sakko)

        if teht.lukittu_kuski_id is not None:
            sallitut = [
                v for v, k in enumerate(kuskit) if k.kuski_id == teht.lukittu_kuski_id
            ]
            # SetAllowedVehiclesForIndex ei toimi luotettavasti tässä
            # OR-Tools-versiossa (absl::Span-sidonta rikki), joten rajataan
            # VehicleVar suoraan. Arvo -1 tarkoittaa "sijoittamatta": se
            # pitää sallia, muuten lukitus pakottaa sijoittamaan ja koko
            # malli kaatuu, jos lukittu kuski ei ehdi (issue #66).
            # PaivaKuskin UniqueConstraint(paiva_id, kuski_id) takaa ettei
            # sallittuja ajoneuvoja voi olla useampi kuin yksi.
            if sallitut:
                routing.VehicleVar(pick).SetValues([-1] + sallitut)
                routing.VehicleVar(drop).SetValues([-1] + sallitut)
            else:
                # Lukittu kuski ei ole tarjolla tänään -> tehtävä ei voi
                # koskaan sijoittua, pudotetaan aina disjunktion kautta.
                routing.ActiveVar(pick).SetValue(0)
                routing.ActiveVar(drop).SetValue(0)

        if teht.edellinen_paiva_kuski_id is not None:
            vastaavat = [
                v for v, k in enumerate(kuskit) if k.paiva_kuski_id == teht.edellinen_paiva_kuski_id
            ]
            if vastaavat:
                routing.AddSoftSameVehicleConstraint(
                    [routing.Start(vastaavat[0]), pick], STABILITEETTI_SAKKO_SNT
                )

    # --- Kapasiteetti ---
    # Kaksi erillistä dimensiota, molemmissa sama kysyntä kaikille autoille.
    # Aiemmin "yksin" toteutettiin autokohtaisella kysynnällä (yksin-tehtävä
    # vei auton koko kapasiteetin), mutta se teki mallista ratkeamattoman
    # heti kun yksikin tehtävä jäi sijoittamatta ja autoja oli useampi
    # (issue #66). Nyt:
    # - "Seats": henkilömäärä vs. auton mukavuuspaikat
    # - "Yksin": yksin-tehtävä kuluttaa koko kapasiteetin (1000), muut 1,
    #   joten yksin-tehtävän kanssa ei voi olla samaan aikaan muita kyydissä.
    #
    # Ahdas kyyti (ROADMAP V2, päätös #72): auton, jolle koordinaattori on
    # sallinut ahtaan kyydin, kapasiteetti on max_paikat, ja mukavuuspaikkojen
    # ylitys maksaa pehmeän ylärajan kautta. OR-Toolsin pehmeä yläraja on
    # solmukohtainen eikä autokohtainen, joten raja tehdään autokohtaiseksi
    # siirtämällä ahdas-auton Seats-kertymän alkuarvoa: auto lähtee arvosta
    # AHDAS_POHJA - mukavuuspaikat, jolloin kertymä ylittää AHDAS_POHJAn
    # täsmälleen niin monella kuin autossa on henkilöitä yli mukavuuspaikkojen.
    # Muut autot lähtevät nollasta eivätkä koskaan yllä rajaan. Jos yhdelläkään
    # autolla ei ole lupaa, malli on täsmälleen sama kuin ennen V2:ta.
    ahtaat = [v for v, k in enumerate(kuskit) if k.kapasiteetti > k.paikkoja]
    siirtymat = [
        AHDAS_POHJA - k.paikkoja if v in ahtaat else 0 for v, k in enumerate(kuskit)
    ]
    capacities = [siirtymat[v] + k.kapasiteetti for v, k in enumerate(kuskit)]

    def kysynta_cb(from_i):
        node = manager.IndexToNode(from_i)
        if node < T:
            return tehtavat[node].henkiloita
        if node < 2 * T:
            return -tehtavat[node - T].henkiloita
        return 0

    kysynta_idx = routing.RegisterUnaryTransitCallback(kysynta_cb)
    routing.AddDimensionWithVehicleCapacity(kysynta_idx, 0, capacities, not ahtaat, "Seats")
    if ahtaat:
        seats_dim = routing.GetDimensionOrDie("Seats")
        for v in range(n_kuskia):
            seats_dim.CumulVar(routing.Start(v)).SetValue(siirtymat[v])
        # Kertymä solmussa = kuorma saavuttaessa, joten noudon jälkeinen
        # kuorma näkyy seuraavassa solmussa. Raja kaikkiin tehtäväsolmuihin.
        for node in range(2 * T):
            seats_dim.SetCumulVarSoftUpperBound(
                manager.NodeToIndex(node), AHDAS_POHJA, AHDAS_SAKKO_SNT
            )

    def yksin_cb(from_i):
        node = manager.IndexToNode(from_i)
        if node < T:
            return YKSIN_KAPASITEETTI if tehtavat[node].yksin else 1
        if node < 2 * T:
            return -YKSIN_KAPASITEETTI if tehtavat[node - T].yksin else -1
        return 0

    yksin_idx = routing.RegisterUnaryTransitCallback(yksin_cb)
    routing.AddDimensionWithVehicleCapacity(
        yksin_idx, 0, [YKSIN_KAPASITEETTI] * n_kuskia, True, "Yksin"
    )

    # --- Kustannusmalli (hakua ohjaava) + vuororajoitteet per ajoneuvo ---
    for v, k in enumerate(kuskit):
        fixed_snt, span_snt = _sopimus_kustannusparametrit(k.sopimus, k.tuntihinta)
        routing.SetFixedCostOfVehicle(fixed_snt, v)
        time_dim.SetSpanCostCoefficientForVehicle(span_snt, v)
        time_dim.SetSpanUpperBoundForVehicle(MAX_VUORO_MIN, v)
        raja_min, raja_snt = _pehmea_raja(k, span_snt)
        time_dim.SetSoftSpanUpperBoundForVehicle(pywrapcp.BoundCost(raja_min, raja_snt), v)
        time_dim.SetQuadraticCostSoftSpanUpperBoundForVehicle(
            pywrapcp.BoundCost(SOFT_BOUND_10H_MIN, 2), v
        )
        routing.AddVariableMinimizedByFinalizer(time_dim.CumulVar(routing.End(v)))
        routing.AddVariableMaximizedByFinalizer(time_dim.CumulVar(routing.Start(v)))

        alku_idx = routing.Start(v)
        loppu_idx = routing.End(v)
        if k.aloitus_aika_min is not None:
            time_dim.CumulVar(alku_idx).SetRange(k.aloitus_aika_min, k.aloitus_aika_min)
        elif k.vuoro_aikaisintaan is not None:
            time_dim.CumulVar(alku_idx).SetMin(k.vuoro_aikaisintaan)
        if k.vuoro_viimeistaan is not None:
            time_dim.CumulVar(loppu_idx).SetMax(k.vuoro_viimeistaan)

    params = pywrapcp.DefaultRoutingSearchParameters()
    params.first_solution_strategy = (
        routing_enums_pb2.FirstSolutionStrategy.PARALLEL_CHEAPEST_INSERTION
    )
    params.local_search_metaheuristic = (
        routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    )
    params.time_limit.FromSeconds(parametrit.aikaraja_s)

    sol = routing.SolveWithParameters(params)
    if sol is None:
        return OptimointiTulos(sijoittamatta=[t.id for t in tehtavat], ratkeaa=False)

    sijoittamatta = [
        teht.id for i, teht in enumerate(tehtavat) if not sol.Value(routing.ActiveVar(manager.NodeToIndex(i)))
    ]

    keikat: list[KeikkaTulos] = []
    for v, k in enumerate(kuskit):
        idx = routing.Start(v)
        while not routing.IsEnd(idx):
            node = manager.IndexToNode(idx)
            if node < T:
                teht = tehtavat[node]
                drop_idx = manager.NodeToIndex(node + T)
                keikat.append(
                    KeikkaTulos(
                        tehtava_id=teht.id,
                        paiva_kuski_id=k.paiva_kuski_id,
                        nouto_min=sol.Value(time_dim.CumulVar(idx)),
                        jatto_min=sol.Value(time_dim.CumulVar(drop_idx)),
                        lukittu=False,
                    )
                )
            idx = sol.Value(routing.NextVar(idx))

    return OptimointiTulos(keikat=keikat, sijoittamatta=sijoittamatta, ratkeaa=True)


def koosta_kuskien_yhteenveto(
    keikat: list[KeikkaTulos], kuskit: list[KuskiRow]
) -> list[KuskinYhteenveto]:
    """Ryhmittelee keikat kuskeittain ja laskee tarkan päivän lisäkustannuksen
    (koko päivä — lukitut + uudet keikat yhdessä)."""
    kuski_by_id = {k.paiva_kuski_id: k for k in kuskit}
    per_kuski: dict[int, list[KeikkaTulos]] = {}
    for keikka in keikat:
        per_kuski.setdefault(keikka.paiva_kuski_id, []).append(keikka)

    yhteenvedot = []
    for paiva_kuski_id, omat in per_kuski.items():
        k = kuski_by_id[paiva_kuski_id]
        alku = min(kk.nouto_min for kk in omat)
        loppu = max(kk.jatto_min for kk in omat)
        kesto = loppu - alku
        yhteenvedot.append(
            KuskinYhteenveto(
                paiva_kuski_id=paiva_kuski_id,
                alku_min=alku,
                loppu_min=loppu,
                kesto_min=kesto,
                lisakustannus_eur=round(
                    lisakustannus_eur(k.sopimus, kesto, k.tuntihinta, k.viikkoa_jaljella_min), 2
                ),
                keikat=sorted(omat, key=lambda kk: kk.nouto_min),
                viikkoa_jaljella_min=(
                    k.viikkoa_jaljella_min if k.sopimus == SopimusTyyppi.KUUKAUSI else None
                ),
                viikkoylityo_h=round(viikkoylityo_h(k.sopimus, kesto, k.viikkoa_jaljella_min), 2),
            )
        )
    return yhteenvedot


def _selvita_syy(
    teht: TehtavaRow,
    kuskit: list[KuskiRow],
    ajoaika: AjoaikaMatriisi,
    parametrit: OptimointiParametrit,
) -> tuple[str, str]:
    if teht.shuttle:
        return _shuttlen_syy(teht, kuskit, ajoaika, parametrit)
    if teht.lukittu_kuski_id is not None:
        kandidaatit = [k for k in kuskit if k.kuski_id == teht.lukittu_kuski_id]
        if not kandidaatit:
            return (
                "lukituskonflikti",
                f"Lukittu kuski (paiva_kuski_id={teht.lukittu_kuski_id}) ei ole tarjolla tänään",
            )
    else:
        kandidaatit = list(kuskit)

    if not kandidaatit:
        return "ei_kuskia", "Yhtään kuskia ei ole tarjolla tänä ajankohtana"

    joku_ehtii_yksinaan = False
    for k in kandidaatit:
        tulos = ratkaise([teht], [k], ajoaika, parametrit)
        if tulos.ratkeaa and not tulos.sijoittamatta:
            joku_ehtii_yksinaan = True
            break

    if not joku_ehtii_yksinaan:
        if teht.henkiloita > 0 and not any(k.kapasiteetti >= teht.henkiloita for k in kandidaatit):
            suurin = max(k.kapasiteetti for k in kandidaatit)
            return "kapasiteetti", (
                f"Henkilömäärä ({teht.henkiloita}) ei mahdu mihinkään tarjolla olevaan "
                f"autoon (suurin kapasiteetti tarjolla: {suurin})"
            )
        return "aikaikkuna", (
            f"Yksikään tarjolla oleva kuski ei ehtisi tehtävään '{teht.nimi}' sen "
            "aikaikkunan puitteissa edes ilman muita tehtäviä"
        )

    return "aikaikkuna", (
        f"Tehtävä '{teht.nimi}' olisi teoriassa mahdollinen jollekin kuskille yksinään, "
        "mutta päivän muut tehtävät veivät kapasiteetin/ajan — kokeile lisätä kuskeja "
        "tai pidentää aikarajaa"
    )


def _shuttlen_syy(
    teht: TehtavaRow,
    kuskit: list[KuskiRow],
    ajoaika: AjoaikaMatriisi,
    parametrit: OptimointiParametrit,
) -> tuple[str, str]:
    """ROADMAP W2 (päätös #84, 2A): sijoittamaton shuttle näkyy syyllä
    "shuttle_ei_mahdu". Sille ei ehdoteta taksia eikä korjausehdotusta."""
    kandidaatit = [k for k in kuskit if k.kuski_id == teht.lukittu_kuski_id]
    if not kandidaatit:
        return "shuttle_ei_mahdu", (
            f"Shuttle '{teht.nimi}' ei mahdu: sen kuski ei ole tarjolla tänään"
        )
    tulos = ratkaise([teht], kandidaatit, ajoaika, parametrit)
    if not (tulos.ratkeaa and not tulos.sijoittamatta):
        return "shuttle_ei_mahdu", (
            f"Shuttle '{teht.nimi}' ei mahdu kuskin vuoroon: tarkista kuskin "
            "vuoron alku ja loppu sekä shuttlen ajat"
        )
    return "shuttle_ei_mahdu", (
        f"Shuttle '{teht.nimi}' ei mahdu: kuskin lukittu tai jo ajettu keikka "
        "osuu shuttlen päälle"
    )


def analysoi_sijoittamattomat(
    sijoittamatta_id: list[int],
    tehtavat: list[TehtavaRow],
    kuskit: list[KuskiRow],
    ajoaika: AjoaikaMatriisi,
    parametrit: OptimointiParametrit,
) -> list[dict]:
    tehtava_by_id = {t.id: t for t in tehtavat}
    tulokset = []
    for tid in sijoittamatta_id:
        teht = tehtava_by_id[tid]
        syy, selite = _selvita_syy(teht, kuskit, ajoaika, parametrit)
        tulokset.append({"tehtava_id": tid, "nimi": teht.nimi, "syy": syy, "selite": selite})
    return tulokset


_SOPIMUS_JARJESTYS = {
    SopimusTyyppi.KUUKAUSI: 0,
    SopimusTyyppi.PAIVA: 1,
    SopimusTyyppi.TUNTI: 2,
}


def vertaile_skenaarioita(
    tehtavat: list[TehtavaRow],
    kuskit: list[KuskiRow],
    ajoaika: AjoaikaMatriisi,
    parametrit: OptimointiParametrit,
    aikaraja_s: int = 10,
) -> list[dict]:
    """Montako kuskia kannattaa ottaa? Kuskit järjestetään sopimus-ensin
    (kuukausi -> paiva -> tunti, jo-maksetut/halvimmat ensin) ja kokeillaan
    kasvavia osajoukkoja."""
    sopimus_ensin = sorted(
        kuskit, key=lambda k: (_SOPIMUS_JARJESTYS[k.sopimus], k.paiva_kuski_id)
    )
    parametrit_lyhyt = replace(parametrit, aikaraja_s=aikaraja_s)

    skenaariot = []
    for n in range(1, len(sopimus_ensin) + 1):
        osajoukko = sopimus_ensin[:n]
        tulos = ratkaise(tehtavat, osajoukko, ajoaika, parametrit_lyhyt)
        ratkeaa = tulos.ratkeaa and not tulos.sijoittamatta
        kustannus_eur = None
        kuskeja_kaytossa = 0
        if ratkeaa:
            yhteenveto = koosta_kuskien_yhteenveto(tulos.keikat, osajoukko)
            kustannus_eur = round(sum(y.lisakustannus_eur for y in yhteenveto), 2)
            kuskeja_kaytossa = len(yhteenveto)
        skenaariot.append(
            {
                "kuskeja_tarjolla": n,
                "kuskeja_kaytossa": kuskeja_kaytossa,
                "kustannus_eur": kustannus_eur,
                "ratkeaa": ratkeaa,
                "halvin": False,
            }
        )

    kelvolliset = [s for s in skenaariot if s["ratkeaa"]]
    if kelvolliset:
        halvin = min(kelvolliset, key=lambda s: s["kustannus_eur"])
        halvin["halvin"] = True
    return skenaariot
