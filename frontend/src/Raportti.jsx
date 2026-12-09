/* Työvuororaportti (ROADMAP Q2).

   Kuskien vuorot, tunnit, ylityöportaat ja viikkosaldo valitulta
   aikaväliltä. Laskenta on backendissä (GET /tuotannot/{id}/tyovuororaportti,
   app/services/tyovuororaportti.py), tämä näkymä vain esittää sen.
   "Lataa Excel" hakee saman raportin xlsx-tiedostona.

   Toteutuneet ajat kirjataan Pohjatiedot-välilehdellä päivän kuskeille. */

import { useEffect, useState } from "react";
import { C, Kortti, Nappi, Kentta, KenttaOtsikolla, Badge, pikkuLabel, vihje } from "./ui.jsx";
import * as api from "./api.js";

const MAX_PAIVIA = 62; // sama raja kuin backendissä (palvelu.MAX_PAIVIA)
const OLETUS_PAIVIA = 14;

const valintaTyyli = {
  fontFamily: "'Archivo',sans-serif",
  fontWeight: 600,
  fontSize: 13,
  padding: "6px 8px",
  border: `2px solid ${C.line}`,
  borderRadius: 8,
  background: C.card,
  color: C.inkSolid,
  cursor: "pointer",
};

const solu = {
  padding: "6px 8px",
  borderBottom: `1px solid ${C.ink}`,
  textAlign: "left",
  whiteSpace: "nowrap",
  fontFamily: "'IBM Plex Mono',monospace",
  fontSize: 12,
  color: C.inkSolid,
};
const otsikkoSolu = { ...pikkuLabel, ...solu, fontFamily: "'Archivo',sans-serif", fontSize: 10, color: C.olive };
const numSolu = { ...solu, textAlign: "right" };

// "YYYY-MM-DD" ilman aikavyöhykesotkuja (Date UTC:nä).
const pvmMs = (s) => Date.parse(`${s}T00:00:00Z`);
const lisaaPaivia = (s, n) => new Date(pvmMs(s) + n * 86400000).toISOString().slice(0, 10);
const paivia = (alku, loppu) => Math.round((pvmMs(loppu) - pvmMs(alku)) / 86400000) + 1;

const VIIKONPAIVA = ["su", "ma", "ti", "ke", "to", "pe", "la"];
const pvmTeksti = (s) => {
  const d = new Date(pvmMs(s));
  return `${VIIKONPAIVA[d.getUTCDay()]} ${d.getUTCDate()}.${d.getUTCMonth() + 1}.`;
};
const klo = (s) => (s ? s.slice(0, 5) : "");
const vali = (a, b) => (a || b ? `${klo(a) || "?"}–${klo(b) || "?"}` : "–");
const h = (x) => (x ? x.toLocaleString("fi-FI", { maximumFractionDigits: 2 }) : "–");
const hEtumerkki = (x) => `${x > 0 ? "+" : ""}${x.toLocaleString("fi-FI", { maximumFractionDigits: 2 })}`;

const LAHDE_NIMI = { toteutunut: "toteutunut", suunniteltu: "ajolista" };
const SOPIMUS_NIMI = { kuukausi: "kk-sopimus", paiva: "päiväpalkka", tunti: "extra/tunti" };

// Aikavälin oletus: ensimmäisestä kuvauspäivästä kaksi viikkoa eteenpäin,
// kuitenkin enintään viimeiseen kuvauspäivään. Ilman päiviä kuluva viikko.
function oletusVali(kuvauspaivat) {
  const pvmt = kuvauspaivat.map((p) => p.pvm).filter(Boolean).sort();
  if (!pvmt.length) {
    const nyt = new Date();
    const ma = new Date(Date.UTC(nyt.getFullYear(), nyt.getMonth(), nyt.getDate() - ((nyt.getDay() + 6) % 7)));
    const alku = ma.toISOString().slice(0, 10);
    return { alku, loppu: lisaaPaivia(alku, 6) };
  }
  const alku = pvmt[0];
  const viimeinen = pvmt[pvmt.length - 1];
  const loppu = paivia(alku, viimeinen) <= OLETUS_PAIVIA ? viimeinen : lisaaPaivia(alku, OLETUS_PAIVIA - 1);
  return { alku, loppu };
}

function tarkistaVali(alku, loppu) {
  if (!alku || !loppu) return "Valitse aikavälin alku ja loppu.";
  if (loppu < alku) return "Aikavälin loppu on ennen alkua.";
  if (paivia(alku, loppu) > MAX_PAIVIA) return `Aikaväli saa olla enintään ${MAX_PAIVIA} päivää.`;
  return null;
}

export default function Raportti() {
  const [tuotannot, setTuotannot] = useState([]);
  const [tuotantoId, setTuotantoId] = useState("");
  const [alku, setAlku] = useState("");
  const [loppu, setLoppu] = useState("");
  const [raportti, setRaportti] = useState(null);
  const [lataa, setLataa] = useState(false);
  const [ladataanExcel, setLadataanExcel] = useState(false);
  const [virhe, setVirhe] = useState(null);

  useEffect(() => {
    api
      .haeTuotannot()
      .then((d) => {
        setTuotannot(d);
        if (d.length) setTuotantoId(String(d[0].id));
      })
      .catch((e) => setVirhe(e.message));
  }, []);

  const hae = async (tId, a, l) => {
    const vaaraVali = tarkistaVali(a, l);
    if (vaaraVali) {
      setVirhe(vaaraVali);
      return;
    }
    setLataa(true);
    setVirhe(null);
    try {
      setRaportti(await api.haeTyovuororaportti(tId, a, l));
    } catch (e) {
      setVirhe(e.message);
      setRaportti(null);
    } finally {
      setLataa(false);
    }
  };

  // Tuotannon vaihtuessa: oletusaikaväli kuvauspäivistä ja raportti heti.
  useEffect(() => {
    if (!tuotantoId) return;
    let peruttu = false;
    api
      .haeKuvauspaivatTuotannolle(tuotantoId)
      .then((paivat) => {
        if (peruttu) return;
        setRaportti(null);
        const v = oletusVali(paivat);
        setAlku(v.alku);
        setLoppu(v.loppu);
        hae(tuotantoId, v.alku, v.loppu);
      })
      .catch((e) => !peruttu && setVirhe(e.message));
    return () => {
      peruttu = true;
    };
  }, [tuotantoId]);

  const lataaExcel = async () => {
    const vaaraVali = tarkistaVali(alku, loppu);
    if (vaaraVali) {
      setVirhe(vaaraVali);
      return;
    }
    setLadataanExcel(true);
    setVirhe(null);
    try {
      const blob = await api.lataaTyovuororaporttiExcel(tuotantoId, alku, loppu);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `tyovuororaportti_${alku}_${loppu}.xlsx`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) {
      setVirhe(e.message);
    } finally {
      setLadataanExcel(false);
    }
  };

  const ylittavia = raportti
    ? raportti.kuskit.reduce((n, k) => n + k.viikot.filter((v) => v.ylittyy).length, 0)
    : 0;

  return (
    <div>
      <Kortti otsikko="Työvuororaportti" nro="■" lisa={raportti ? `${raportti.kuskit.length} kuskia` : null}>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            hae(tuotantoId, alku, loppu);
          }}
          style={{ display: "flex", gap: 12, alignItems: "flex-end", flexWrap: "wrap" }}
        >
          {tuotannot.length > 1 && (
            <KenttaOtsikolla id="raportti-tuotanto" otsikko="Tuotanto">
              <select
                id="raportti-tuotanto"
                value={tuotantoId}
                onChange={(e) => setTuotantoId(e.target.value)}
                style={valintaTyyli}
              >
                {tuotannot.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.nimi}
                  </option>
                ))}
              </select>
            </KenttaOtsikolla>
          )}
          <KenttaOtsikolla id="raportti-alku" otsikko="Alku">
            <Kentta id="raportti-alku" type="date" value={alku} onChange={setAlku} w={150} />
          </KenttaOtsikolla>
          <KenttaOtsikolla id="raportti-loppu" otsikko="Loppu">
            <Kentta id="raportti-loppu" type="date" value={loppu} onChange={setLoppu} w={150} />
          </KenttaOtsikolla>
          <Nappi type="submit" disabled={lataa || !tuotantoId}>
            {lataa ? "Haetaan…" : "Näytä"}
          </Nappi>
          <Nappi variant="orange" onClick={lataaExcel} disabled={ladataanExcel || !tuotantoId}>
            {ladataanExcel ? "Ladataan…" : "Lataa Excel"}
          </Nappi>
        </form>
        {virhe && (
          <p role="alert" style={{ ...vihje, color: C.rust, fontSize: 13, fontWeight: 700 }}>
            {virhe}
          </p>
        )}
        <p style={vihje}>
          Tunnit lasketaan kirjatusta toteutuneesta vuorosta, tai sen puuttuessa julkaistusta
          ajolistasta (ensimmäinen nouto – viimeinen jättö). Viikkosaldoa verrataan{" "}
          {raportti ? h(raportti.viikkotavoite_h) : "37,5"} tuntiin. Aikaväli enintään {MAX_PAIVIA}{" "}
          päivää. Toteutuneet ajat kirjataan Pohjatiedot-välilehdellä.
        </p>
      </Kortti>

      {raportti && (
        <>
          {ylittavia > 0 && (
            <div
              role="status"
              style={{
                background: C.ochre,
                border: `2px solid ${C.line}`,
                borderRadius: 12,
                padding: "10px 14px",
                marginBottom: 18,
                fontFamily: "'Archivo',sans-serif",
                fontWeight: 700,
                fontSize: 14,
                color: C.inkSolid,
              }}
            >
              {ylittavia === 1
                ? "Yhden kuskin viikkosaldo ylittää "
                : `${ylittavia} kuskiviikon saldo ylittää `}
              {h(raportti.viikkotavoite_h)} h. Ylittävät viikot on korostettu alla.
            </div>
          )}

          {raportti.paivat_ilman_julkaisua.length > 0 && (
            <p style={{ ...vihje, marginTop: 0, marginBottom: 18, fontSize: 12, color: C.rust }}>
              Ei julkaistua ajolistaa:{" "}
              {raportti.paivat_ilman_julkaisua.map((p) => pvmTeksti(p.pvm)).join(", ")} – näiltä
              päiviltä lasketaan vain kirjatut toteutuneet vuorot.
            </p>
          )}

          {!raportti.kuskit.length && (
            <p style={{ fontFamily: "'Archivo',sans-serif", fontSize: 14, color: C.olive }}>
              Aikavälillä ei ole kuskien vuoroja. Vuoro näkyy, kun päivän ajolista on julkaistu tai
              kuskille on kirjattu toteutunut aika.
            </p>
          )}

          {raportti.kuskit.map((k, i) => (
            <KuskinRaportti key={k.kuski_id} kuski={k} nro={i + 1} />
          ))}
        </>
      )}
    </div>
  );
}

function KuskinRaportti({ kuski, nro }) {
  const ylitys = kuski.viikot.some((v) => v.ylittyy);
  return (
    <Kortti
      otsikko={kuski.nimi || "(nimetön)"}
      nro={nro}
      lisa={`${h(kuski.tunnit)} h${ylitys ? " · viikkosaldo ylittyy" : ""}`}
    >
      <p style={{ ...vihje, marginTop: -4, marginBottom: 10 }}>
        {SOPIMUS_NIMI[kuski.sopimus] ?? kuski.sopimus} · 8–10 h: {h(kuski.yli_8_h)} · yli 10 h:{" "}
        {h(kuski.yli_10_h)}
      </p>

      <div style={{ overflowX: "auto", marginBottom: 14 }}>
        <table style={{ borderCollapse: "collapse", width: "100%" }}>
          <caption style={{ ...pikkuLabel, textAlign: "left" }}>Päivät</caption>
          <thead>
            <tr>
              <th style={otsikkoSolu}>Päivä</th>
              <th style={otsikkoSolu}>Ajolista</th>
              <th style={otsikkoSolu}>Toteutunut</th>
              <th style={{ ...otsikkoSolu, textAlign: "right" }}>Tunnit</th>
              <th style={{ ...otsikkoSolu, textAlign: "right" }}>8–10 h</th>
              <th style={{ ...otsikkoSolu, textAlign: "right" }}>yli 10 h</th>
              <th style={otsikkoSolu}>Lähde</th>
            </tr>
          </thead>
          <tbody>
            {kuski.paivat.map((p) => (
              <tr key={p.paiva_kuski_id}>
                <td style={solu}>
                  {pvmTeksti(p.pvm)}
                  {p.paiva_nro ? <span style={{ color: C.olive }}> · {p.paiva_nro}</span> : null}
                </td>
                <td style={solu}>{vali(p.suunniteltu_alku, p.suunniteltu_loppu)}</td>
                <td style={solu}>{vali(p.toteutunut_alku, p.toteutunut_loppu)}</td>
                <td style={{ ...numSolu, fontWeight: 700 }}>{p.lahde ? h(p.tunnit) : "–"}</td>
                <td style={numSolu}>{h(p.yli_8_h)}</td>
                <td style={{ ...numSolu, color: p.yli_10_h ? C.rust : C.inkSolid }}>{h(p.yli_10_h)}</td>
                <td style={solu}>
                  {p.lahde ? LAHDE_NIMI[p.lahde] ?? p.lahde : ""}
                  {p.merkinta && (
                    <>
                      {p.lahde ? " " : ""}
                      <Badge color={C.ochre}>{p.merkinta}</Badge>
                    </>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div style={{ overflowX: "auto" }}>
        <table style={{ borderCollapse: "collapse", width: "100%" }}>
          <caption style={{ ...pikkuLabel, textAlign: "left" }}>Viikkosaldo</caption>
          <thead>
            <tr>
              <th style={otsikkoSolu}>Viikko</th>
              <th style={{ ...otsikkoSolu, textAlign: "right" }}>Tunnit</th>
              <th style={{ ...otsikkoSolu, textAlign: "right" }}>Tavoite</th>
              <th style={{ ...otsikkoSolu, textAlign: "right" }}>Erotus</th>
              <th style={otsikkoSolu}></th>
            </tr>
          </thead>
          <tbody>
            {kuski.viikot.map((v) => (
              <tr
                key={`${v.iso_vuosi}-${v.iso_viikko}`}
                style={{ background: v.ylittyy ? C.ochre : "transparent" }}
              >
                <td style={solu}>
                  vk {v.iso_viikko}/{v.iso_vuosi}
                </td>
                <td style={{ ...numSolu, fontWeight: 700 }}>{h(v.tunnit)}</td>
                <td style={numSolu}>{h(v.tavoite_h)}</td>
                <td style={{ ...numSolu, fontWeight: v.ylittyy ? 700 : 400 }}>{hEtumerkki(v.erotus_h)}</td>
                <td style={solu}>
                  {v.ylittyy && <Badge color={C.orange}>ylittyy</Badge>}
                  {v.osittainen && (
                    <span style={{ color: C.olive, marginLeft: v.ylittyy ? 6 : 0 }}>osa viikosta</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Kortti>
  );
}
