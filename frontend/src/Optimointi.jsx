import { useEffect, useRef, useState } from "react";
import {
  haeKuvauspaivat,
  haeOptimoinninTila,
  haePaivaKuskit,
  haeTehtava,
  luoPaivaKuski,
  optimoiPaiva,
  paivitaPaivaKuski,
  paivitaTehtava,
} from "./api.js";
import { haeTallennettuAjolista } from "./tallennettuAjolista.js";
import { C, Nappi, Kortti, pikkuLabel, kelloNyt } from "./ui.jsx";
import Tulos from "./Tulos.jsx";
import Tulostus from "./Tulostus.jsx";
import KuskitPelissa from "./KuskitPelissa.jsx";
import Versiodiff from "./Versiodiff.jsx";
import VanhentunutPalkki from "./VanhentunutPalkki.jsx";

export default function Optimointi({ voiMuokata = true }) {
  const [paivat, setPaivat] = useState([]);
  const [paivatVirhe, setPaivatVirhe] = useState(null);
  const [paivatLadattu, setPaivatLadattu] = useState(false);
  const [valittuId, setValittuId] = useState("");

  const [tulos, setTulos] = useState(null);
  const [laskee, setLaskee] = useState(false);
  const [virhe, setVirhe] = useState(null);
  // Laskenta käynnissä backendissä, mutta ei tämän sivun pyynnöstä (sivu
  // päivitetty kesken laskennan, toinen välilehti, tai oma pyyntö aikakatkaistiin).
  const [taustalla, setTaustalla] = useState(false);
  // Kasvatetaan, kun tila pitää tarkistaa uudelleen (oma optimointi epäonnistui).
  const [tarkistus, setTarkistus] = useState(0);
  // Kasvatetaan, kun päivän kuskit muuttuvat muualla kuin KuskitPelissa-
  // kortissa (korjausehdotuksen käyttö), jotta kortti hakee rivit uudelleen.
  const [kuskitMuuttui, setKuskitMuuttui] = useState(0);
  // S2: julkaistu ajolista vanhentunut ({ vanhentunut, vanhentunut_syyt }).
  const [vanhentuneisuus, setVanhentuneisuus] = useState(null);
  const tulosVersioRef = useRef(null);
  useEffect(() => {
    tulosVersioRef.current = tulos?.versio_id ?? null;
  }, [tulos]);

  useEffect(() => {
    haeKuvauspaivat()
      .then((data) => {
        setPaivat(data);
        if (data.length) setValittuId(String(data[0].id));
      })
      .catch((e) => setPaivatVirhe(e.message))
      .finally(() => setPaivatLadattu(true));
  }, []);

  const valittuPaiva = paivat.find((p) => String(p.id) === valittuId);

  // Päivän valinta / sivun lataus: näytä viimeisin tallennettu ajolista heti.
  // Jos päivälle on optimointi kesken, kysele tilaa 3 s välein ja hae tulos,
  // kun se valmistuu.
  useEffect(() => {
    if (!valittuPaiva) return;
    let peruttu = false;
    let ajastin = null;
    const tarkista = async () => {
      try {
        const tila = await haeOptimoinninTila(valittuPaiva.id);
        if (peruttu) return;
        if (tila.kaynnissa) {
          setTaustalla(true);
          ajastin = setTimeout(tarkista, 3000);
          return;
        }
        setTaustalla(false);
        setVanhentuneisuus(tila);
        if (tila.viimeisin_versio_id && tila.viimeisin_versio_id !== tulosVersioRef.current) {
          const data = await haeTallennettuAjolista(valittuPaiva, tila.viimeisin_versio_id);
          if (!peruttu) setTulos(data);
        }
      } catch (e) {
        if (!peruttu) {
          setTaustalla(false);
          setVirhe(`Tallennetun ajolistan haku epäonnistui: ${e.message}`);
        }
      }
    };
    tarkista();
    return () => {
      peruttu = true;
      clearTimeout(ajastin);
    };
  }, [valittuPaiva, tarkistus]);

  // Uuden tuloksen jälkeen tarkistetaan vanhentuneisuus uudelleen (esim.
  // korjausehdotuksen "Käytä" muutti päivän kuskeja ennen optimointia).
  const tulosVersioId = tulos?.versio_id;
  useEffect(() => {
    if (!valittuPaiva || !tulosVersioId) return;
    let peruttu = false;
    haeOptimoinninTila(valittuPaiva.id)
      .then((tila) => !peruttu && setVanhentuneisuus(tila))
      // Palkki on lisätieto: virhe ei saa estää ajolistan näyttämistä.
      .catch(() => {});
    return () => {
      peruttu = true;
    };
  }, [valittuPaiva, tulosVersioId]);

  const valitsePaiva = (id) => {
    setValittuId(id);
    setVanhentuneisuus(null);
    setTulos(null);
    setVirhe(null);
    setTaustalla(false);
  };

  const optimoi = async (pyynto) => {
    if (!valittuId) return;
    setLaskee(true);
    setVirhe(null);
    const edellinen = tulos;
    setTulos(null);
    try {
      const data = await optimoiPaiva(Number(valittuId), pyynto);
      setTulos(data);
    } catch (e) {
      // Edellinen ajolista jää näkyviin virheen alle, ettei kiireessä
      // (esim. "pois pelistä" -reoptimointi) jää tyhjän ruudun eteen.
      setTulos(edellinen);
      setVirhe(e.message);
      // Esim. selaimen aikaraja: laskenta voi yhä jatkua backendissä, joten
      // tarkistetaan tila ja haetaan tulos, kun se valmistuu.
      setTarkistus((n) => n + 1);
    } finally {
      setLaskee(false);
    }
  };

  // "Kuski pois pelistä" / "Takaisin peliin": jos ajolista on jo näkyvissä,
  // reoptimoidaan se tästä hetkestä (kuitatut ja alkaneet keikat lukitaan).
  // Skenaariovertailu jätetään pois, jotta uusi lista valmistuu nopeasti.
  const reoptimoi = () =>
    tulos
      ? optimoi({ aikaraja_s: 8, nyt: kelloNyt(), pohjaversio_id: tulos.versio_id, skenaariot: false })
      : optimoi();

  // Korjausehdotuksen "Käytä" (ROADMAP R2): kuski tarjolle tai päivään,
  // sitten koko päivän uusi optimointi. Ehdotukset laskettiin koko päivälle
  // ilman nyt-hetkeä, joten uusikin optimointi tehdään samoin. Skenaariot
  // jätetään pois, jotta uusi lista valmistuu nopeasti.
  // V2b: "salli_ahdas" ei lisää kuskia vaan antaa tarjolla olevan kuskin
  // päiväriville ahtaan kyydin luvan (ahdas_sallittu), jolloin auto saa
  // käyttää max-paikkoja tänään.
  const kaytaEhdotus = async (e) => {
    if (e.toimenpide === "tarjolle" || e.toimenpide === "salli_ahdas") {
      const rivit = await haePaivaKuskit(valittuPaiva.id);
      const rivi = rivit.find((r) => r.id === e.paiva_kuski_id);
      if (!rivi) throw new Error("Kuskin päivärivi on poistettu. Hae ehdotukset uudelleen.");
      const { id, ...data } = rivi;
      const muutos = e.toimenpide === "tarjolle" ? { tarjolla: true } : { ahdas_sallittu: true };
      await paivitaPaivaKuski(id, { ...data, ...muutos });
    } else {
      await luoPaivaKuski({
        paiva_id: valittuPaiva.id,
        kuski_id: e.kuski_id,
        ajoneuvo_id: e.ajoneuvo_id,
        tarjolla: true,
      });
    }
    setKuskitMuuttui((n) => n + 1);
    await optimoi({ aikaraja_s: 8, skenaariot: false });
  };

  // Taksimerkintä (ROADMAP T3): "Taksille" sijoittamattomalle tai "Peru taksi"
  // TAKSI-riviltä. PUT /tehtavat korvaa kaikki kentät, joten tehtävä haetaan
  // ensin. TAKSI-rivi syntyy (tai poistuu) vasta uudessa versiossa, joten
  // päivä optimoidaan heti uudelleen kuten korjausehdotuksen jälkeen.
  const vaihdaTaksi = async (tehtavaId, taksilla) => {
    const { id, ...data } = await haeTehtava(tehtavaId);
    await paivitaTehtava(id, { ...data, taksilla });
    await optimoi({ aikaraja_s: 8, skenaariot: false });
  };

  const kiireinen = laskee || taustalla;

  return (
    <>
      <Kortti otsikko="Kuvauspäivä" nro="1">
        {paivatVirhe && (
          <p style={{ color: C.rust, fontFamily: "'Archivo',sans-serif", fontSize: 13, fontWeight: 600 }}>
            Kuvauspäivien haku epäonnistui: {paivatVirhe}
          </p>
        )}
        {!paivatLadattu && (
          <p style={{ fontFamily: "'Archivo',sans-serif", fontSize: 13, color: C.olive }}>Haetaan kuvauspäiviä…</p>
        )}
        {paivatLadattu && !paivatVirhe && !paivat.length && (
          <p style={{ fontFamily: "'Archivo',sans-serif", fontSize: 13, color: C.olive }}>
            Ei kuvauspäiviä. Aja esim. <code>python -m app.seed</code> backendissä.
          </p>
        )}
        {!!paivat.length && (
          <div style={{ display: "flex", gap: 14, alignItems: "flex-end", flexWrap: "wrap" }}>
            <div>
              <div style={pikkuLabel}>Valitse päivä</div>
              <select
                value={valittuId}
                onChange={(e) => valitsePaiva(e.target.value)}
                style={{
                  fontFamily: "'IBM Plex Mono',monospace",
                  fontWeight: 600,
                  fontSize: 13,
                  padding: "8px 10px",
                  border: `2px solid ${C.line}`,
                  borderRadius: 8,
                  background: C.card,
                  color: C.inkSolid,
                  cursor: "pointer",
                }}
              >
                {paivat.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.pvm}
                    {p.paiva_nro ? ` (${p.paiva_nro})` : ""}
                  </option>
                ))}
              </select>
            </div>
            {valittuPaiva && (
              <span style={{ fontFamily: "'IBM Plex Mono',monospace", fontSize: 12, color: C.olive }}>
                call {valittuPaiva.call_time.slice(0, 5)}
                {valittuPaiva.wrap_arvio ? ` · wrap ${valittuPaiva.wrap_arvio.slice(0, 5)}` : ""}
              </span>
            )}
            {voiMuokata && (
              <Nappi variant="orange" onClick={() => optimoi()} disabled={kiireinen || !valittuId} style={{ marginLeft: "auto" }}>
                {kiireinen ? "Lasketaan…" : tulos ? "↻ Optimoi uudelleen" : "★ Optimoi"}
              </Nappi>
            )}
          </div>
        )}
      </Kortti>

      {voiMuokata && !kiireinen && vanhentuneisuus?.vanhentunut && (
        <VanhentunutPalkki
          syyt={vanhentuneisuus.vanhentunut_syyt ?? []}
          onOptimoi={() => optimoi()}
        />
      )}

      <KuskitPelissa
        paiva={valittuPaiva}
        onReoptimoi={reoptimoi}
        laskee={kiireinen}
        voiMuokata={voiMuokata}
        paivitys={kuskitMuuttui}
      />

      {virhe && (
        <div
          style={{
            border: `2px solid ${C.rust}`,
            background: "#F7DFD2",
            borderRadius: 12,
            padding: "10px 14px",
            marginBottom: 16,
            fontFamily: "'Archivo',sans-serif",
            fontWeight: 600,
            fontSize: 13,
            color: C.rust,
          }}
        >
          ⚠ Optimointi epäonnistui: {virhe}
        </div>
      )}

      {!kiireinen && valittuId && <Versiodiff paivaId={Number(valittuId)} nykyinenVersioId={tulos?.versio_id} />}

      {tulos && <Tulostus tulos={tulos} paiva={valittuPaiva} />}
      {tulos && (
        <Tulos
          tulos={tulos}
          paiva={valittuPaiva}
          onKaytaEhdotus={voiMuokata ? kaytaEhdotus : undefined}
          onTaksi={voiMuokata ? vaihdaTaksi : undefined}
          laskee={kiireinen}
        />
      )}

      {taustalla && !laskee && (
        <div style={{ textAlign: "center", padding: "40px 20px", fontFamily: "'Archivo',sans-serif", color: C.olive, fontWeight: 600 }}>
          Laskenta käynnissä… tulos ilmestyy tähän, kun se valmistuu.
          <div style={{ fontWeight: 400, fontSize: 13, marginTop: 8 }}>
            Optimointi aloitettiin aiemmin (esim. ennen sivun päivitystä) ja jatkuu backendissä.
            {tulos ? " Alla edellinen tallennettu versio." : ""}
          </div>
        </div>
      )}

      {!tulos && !kiireinen && !virhe && (
        <div style={{ textAlign: "center", padding: "60px 20px", fontFamily: "'Archivo',sans-serif", color: C.olive, fontWeight: 600 }}>
          {voiMuokata ? "Valitse päivä ja paina ★ Optimoi." : "Päivälle ei ole vielä ajolistaa."}
        </div>
      )}
      {laskee && (
        <div style={{ textAlign: "center", padding: "60px 20px", fontFamily: "'Archivo',sans-serif", color: C.olive, fontWeight: 600 }}>
          Lasketaan… OR-Tools + OSRM voivat viedä hetken.
          <div style={{ fontWeight: 400, fontSize: 13, marginTop: 8 }}>
            Mukana skenaariovertailu (montako kuskia kannattaa ottaa): yksi ratkaisu jokaiselle kuskimäärälle,
            joten tämä vie noin 10 s jokaista päivän kuskia kohden (5 kuskilla noin minuutin). Muut
            välilehdet toimivat sillä välin, ja sivun voi päivittää: laskenta jatkuu backendissä.
          </div>
        </div>
      )}
    </>
  );
}
