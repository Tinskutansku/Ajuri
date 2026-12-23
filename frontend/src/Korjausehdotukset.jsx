/* Korjausehdotukset sijoittamattomille (ROADMAP R2).

   "Etsi korjausehdotukset" kutsuu POST /versiot/{id}/korjausehdotukset,
   joka kokeilee optimoijalla, sijoittaisiko jokin käyttämätön kuski
   jääneet tehtävät ja paljonko se maksaisi. Haku ei tallenna mitään.

   "Käytä" kysyy vahvistuksen ja antaa ehdotuksen kutsujalle
   (Optimointi.jsx), joka lisää kuskin päivään, asettaa hänet tarjolle tai
   sallii hänen autolleen ahtaan kyydin (V2b), ja käynnistää uuden
   optimoinnin. */
import { useState } from "react";
import { haeKorjausehdotukset } from "./api.js";
import { C, Nappi, vihje } from "./ui.jsx";

const euroa = (x) => `${x >= 0 ? "+" : "−"}${Math.abs(Math.round(x))} €`;

function toimenpideTeksti(e) {
  if (e.toimenpide === "salli_ahdas")
    return `Salli ahdas kyyti: ${e.nimi} / ${e.ajoneuvo_nimi} (${e.max_paikat} hlöä)`;
  return e.toimenpide === "tarjolle"
    ? `Ota ${e.nimi} käyttöön (${e.ajoneuvo_nimi})`
    : `Lisää ${e.nimi} päivään autolla ${e.ajoneuvo_nimi}`;
}

function vahvistusTeksti(e, sijoittamatta) {
  const muutos =
    e.toimenpide === "salli_ahdas"
      ? `Autossa ${e.ajoneuvo_nimi} (${e.nimi}) saa tänään olla ${e.max_paikat} henkeä mukavuuspaikkojen sijaan. Ahdas kyyti käytetään vain, jos keikka ei muuten mahdu.`
      : e.toimenpide === "tarjolle"
        ? `${e.nimi} merkitään päivälle tarjolle.`
        : `${e.nimi} lisätään päivän kuskeihin autolla ${e.ajoneuvo_nimi}.`;
  return (
    `${muutos}\n\n` +
    `Arvio: sijoittaa ${e.sijoitettuja}/${sijoittamatta}, lisäkustannus ${euroa(e.lisakustannus_eur)}.\n\n` +
    "Sen jälkeen koko päivä optimoidaan uudelleen, ja muiden kuskien keikat voivat muuttua. Jatketaanko?"
  );
}

function EhdotusKortti({ e, sijoittamatta, onKayta, estetty }) {
  return (
    <div
      style={{
        background: C.card,
        border: `2px solid ${C.line}`,
        borderRadius: 10,
        padding: "10px 12px",
        marginTop: 8,
        display: "flex",
        gap: 12,
        alignItems: "center",
        flexWrap: "wrap",
      }}
    >
      <div style={{ flex: "1 1 220px", minWidth: 0 }}>
        <div style={{ fontFamily: "'Archivo',sans-serif", fontWeight: 700, fontSize: 13, color: C.inkSolid }}>
          {toimenpideTeksti(e)}
        </div>
        <div style={{ fontFamily: "'IBM Plex Mono',monospace", fontSize: 12, fontWeight: 600, marginTop: 2 }}>
          sijoittaa {e.sijoitettuja}/{sijoittamatta} ·{" "}
          <span style={{ color: e.lisakustannus_eur > 0 ? C.rust : C.teal }}>{euroa(e.lisakustannus_eur)}</span>
          {e.sijoittamatta_jaa > 0 && <span style={{ color: C.olive }}> · {e.sijoittamatta_jaa} jää yhä</span>}
        </div>
        {!!e.sijoitetut.length && (
          <div style={{ fontFamily: "'Archivo',sans-serif", fontSize: 11, color: C.olive, marginTop: 2 }}>
            {e.sijoitetut.map((s) => s.nimi).join(", ")}
          </div>
        )}
      </div>
      <Nappi variant="orange" onClick={() => onKayta(e)} disabled={estetty} style={{ fontSize: 12, padding: "6px 14px" }}>
        Käytä
      </Nappi>
    </div>
  );
}

// Ehdotukset koskevat yhtä versiota: kutsuja antaa key={versioId}, jolloin
// uusi ajolista nollaa tilan.
export default function Korjausehdotukset({ versioId, onKayta, laskee }) {
  const [tila, setTila] = useState("alku"); // alku | haetaan | valmis
  const [vastaus, setVastaus] = useState(null);
  const [virhe, setVirhe] = useState(null);
  const [kaytetaan, setKaytetaan] = useState(false);

  const etsi = async () => {
    setTila("haetaan");
    setVirhe(null);
    try {
      setVastaus(await haeKorjausehdotukset(versioId));
      setTila("valmis");
    } catch (e) {
      setVirhe(e.message);
      setTila("alku");
    }
  };

  const kayta = async (e) => {
    if (!window.confirm(vahvistusTeksti(e, vastaus.sijoittamatta))) return;
    setKaytetaan(true);
    setVirhe(null);
    try {
      await onKayta(e);
    } catch (err) {
      setVirhe(err.message);
    } finally {
      setKaytetaan(false);
    }
  };

  const estetty = laskee || kaytetaan || tila === "haetaan";

  return (
    <div style={{ marginTop: 10, paddingTop: 10, borderTop: `1px dashed ${C.rust}` }}>
      {tila !== "valmis" && (
        <Nappi variant="ink" onClick={etsi} disabled={estetty} style={{ fontSize: 12, padding: "6px 14px" }}>
          {tila === "haetaan" ? "Etsitään…" : "🔍 Etsi korjausehdotukset"}
        </Nappi>
      )}
      {tila === "haetaan" && (
        <p style={vihje}>Kokeillaan käyttämättömiä kuskeja yksi kerrallaan. Tämä vie noin 2 s ehdokasta kohden.</p>
      )}
      {virhe && (
        <p style={{ color: C.rust, fontFamily: "'Archivo',sans-serif", fontSize: 12, fontWeight: 600, margin: "6px 0 0" }}>
          ⚠ {virhe}
        </p>
      )}
      {tila === "valmis" && vastaus && (
        <>
          <div style={{ fontFamily: "'Archivo',sans-serif", fontWeight: 700, fontSize: 12, color: C.inkSolid }}>
            Korjausehdotukset
            <button
              type="button"
              onClick={etsi}
              disabled={estetty}
              style={{
                marginLeft: 8,
                border: "none",
                background: "none",
                color: C.olive,
                fontSize: 11,
                textDecoration: "underline",
                cursor: estetty ? "default" : "pointer",
                padding: 0,
              }}
            >
              hae uudelleen
            </button>
          </div>
          {!vastaus.ehdotukset.length && (
            <p style={{ ...vihje, marginTop: 4 }}>
              {vastaus.sijoittamatta === 0
                ? "Kaikki päivän tehtävät on jo sijoitettu."
                : "Mikään käyttämätön kuski ei sijoittaisi jääneitä tehtäviä."}
            </p>
          )}
          {vastaus.ehdotukset.map((e) => (
            <EhdotusKortti
              key={`${e.toimenpide}-${e.kuski_id}`}
              e={e}
              sijoittamatta={vastaus.sijoittamatta}
              onKayta={kayta}
              estetty={estetty}
            />
          ))}
          {kaytetaan && <p style={vihje}>Tallennetaan muutos ja optimoidaan päivä uudelleen…</p>}
          {!!vastaus.hylatyt.length && (
            <details style={{ marginTop: 8 }}>
              <summary style={{ fontFamily: "'Archivo',sans-serif", fontSize: 11, color: C.olive, cursor: "pointer" }}>
                {vastaus.hylatyt.length} kuskia ei voitu kokeilla
              </summary>
              {vastaus.hylatyt.map((h) => (
                <div key={h.kuski_id} style={{ fontFamily: "'Archivo',sans-serif", fontSize: 11, color: C.inkSolid, marginTop: 2 }}>
                  <b>{h.nimi}</b> — {h.syy}
                </div>
              ))}
            </details>
          )}
        </>
      )}
    </div>
  );
}
