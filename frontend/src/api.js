import { haeToken, istuntoVanheni } from "./istunto.js";

const API_BASE = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

// Pyynnön aikaraja: jumiutunut backend näkyy selkeänä virheenä eikä
// ikuisena latauksena tai harhaanjohtavana "ei kuvauspäiviä" -tilana.
const OLETUS_AIKARAJA_MS = 20000;

async function pyyda(polku, options = {}) {
  const {
    aikarajaMs = OLETUS_AIKARAJA_MS,
    signal: kutsujanSignal,
    headers: lisaOtsakkeet,
    // "json" (oletus) tai "blob" (tiedostolataus, esim. Excel-vienti)
    vastausMuoto = "json",
    ...loput
  } = options;
  const ohjain = new AbortController();
  const ajastin = setTimeout(() => ohjain.abort("aikaraja"), aikarajaMs);
  const peru = () => ohjain.abort(kutsujanSignal.reason);
  kutsujanSignal?.addEventListener("abort", peru);
  // Kaikki reitit paitsi kirjautuminen vaativat tokenin (ROADMAP K2).
  const token = haeToken();
  const otsakkeet = { "Content-Type": "application/json" };
  if (token) otsakkeet.Authorization = `Bearer ${token}`;
  // Kutsujan otsakkeet (esim. tiedoston Content-Type) yhdistetään, eivät
  // korvaa koko otsakejoukkoa, jotta Authorization säilyy.
  Object.assign(otsakkeet, lisaOtsakkeet);
  let vastaus;
  try {
    vastaus = await fetch(`${API_BASE}${polku}`, {
      headers: otsakkeet,
      ...loput,
      signal: ohjain.signal,
    });
  } catch (e) {
    if (ohjain.signal.reason === "aikaraja") {
      throw new Error(
        `Backend ei vastannut ${Math.round(aikarajaMs / 1000)} sekunnissa. Onko se käynnissä? (katso AJURI backend -ikkuna)`
      );
    }
    if (e.name === "AbortError") throw e; // kutsuja perui itse (esim. osoitehaku)
    throw new Error("Backendiin ei saatu yhteyttä. Onko se käynnissä? (katso AJURI backend -ikkuna)");
  } finally {
    clearTimeout(ajastin);
    kutsujanSignal?.removeEventListener("abort", peru);
  }
  // 401 tokenin kanssa = token vanhentunut tai käyttäjä passivoitu:
  // takaisin kirjautumissivulle. Ilman tokenia 401 on kirjautumisen
  // "väärä sähköposti tai salasana", joka näytetään lomakkeella.
  if (vastaus.status === 401 && token) {
    istuntoVanheni();
    throw new Error("Istunto vanheni. Kirjaudu uudelleen.");
  }
  if (!vastaus.ok) {
    let viesti = `${vastaus.status} ${vastaus.statusText}`;
    try {
      const data = await vastaus.json();
      if (data.detail) viesti = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail);
    } catch {
      // vastauksessa ei ollut JSON-runkoa
    }
    throw new Error(viesti);
  }
  if (vastaus.status === 204) return null; // esim. DELETE, ei runkoa
  if (vastausMuoto === "blob") return vastaus.blob();
  return vastaus.json();
}

// --- Kirjautuminen ---

// Vastaus: { access_token, token_type, voimassa_s, kayttaja }
export function kirjaudu(email, salasana) {
  return pyyda("/auth/kirjaudu", { method: "POST", body: JSON.stringify({ email, salasana }) });
}
// Demotila (ROADMAP M2). Vastaus: { kaytossa, roolit: ["tuotanto", "kuski"] }.
// Lyhyt aikaraja: jos backend vasta herää, demonapit vain jäävät näyttämättä.
export function haeDemoTila() {
  return pyyda("/auth/demo", { aikarajaMs: 8000 });
}
// Kirjautuu seedin demokäyttäjäksi ilman salasanaa. Vastaus kuin kirjaudu():lla.
export function kirjauduDemoon(rooli) {
  return pyyda("/auth/demo", { method: "POST", body: JSON.stringify({ rooli }) });
}
// Vastaus kuin kirjaudu():lla: uusi token, koska vaihto mitätöi vanhat.
export function vaihdaSalasana(nykyinen, uusi) {
  return pyyda("/auth/salasana", { method: "POST", body: JSON.stringify({ nykyinen, uusi }) });
}
export function haeMina() {
  return pyyda("/auth/mina");
}

export function haeKuvauspaivat() {
  return pyyda("/kuvauspaivat");
}

// Vastauksen kuskit[] sisältää U2:sta lähtien viikkoa_jaljella_h (ennen tätä
// päivää) ja viikkoylityo_h (tämän päivän viikkoylityö ×1,5). Vain
// kuukausikuskille, muille null; KUSKI-rooli ei saa kenttiä lainkaan.
// aikaraja_s pienennetty API:n oletuksesta (15 s), jotta selaindemo pysyy
// ripeänä myös skenaariovertailun neljän ratkaisun summana.
export function optimoiPaiva(paivaId, pyynto = { aikaraja_s: 8 }) {
  return pyyda(`/paivat/${paivaId}/optimoi`, {
    method: "POST",
    body: JSON.stringify(pyynto),
    // ajoaikojen haku OSRM:stä + ratkaisu voi kestää hitaalla yhteydellä
    aikarajaMs: 120000,
  });
}

export function haeTuotannot() {
  return pyyda("/tuotannot");
}

export function haeHenkilot(tuotantoId) {
  return pyyda(`/henkilot?tuotanto_id=${tuotantoId}`);
}
export function luoHenkilo(data) {
  return pyyda("/henkilot", { method: "POST", body: JSON.stringify(data) });
}
export function paivitaHenkilo(id, data) {
  return pyyda(`/henkilot/${id}`, { method: "PUT", body: JSON.stringify(data) });
}
export function poistaHenkilo(id) {
  return pyyda(`/henkilot/${id}`, { method: "DELETE" });
}
export function haeHenkiloKaytto(id) {
  return pyyda(`/henkilot/${id}/kaytto`);
}

// --- Excel-tuonti rekisteriin (ROADMAP O1/O2) ---
// Tiedosto lähetetään sellaisenaan pyynnön runkona, ei multipart-lomakkeena.

const XLSX_TYYPPI = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
const tiedostoRunkona = (tiedosto) => ({
  method: "POST",
  body: tiedosto,
  headers: { "Content-Type": XLSX_TYYPPI },
  aikarajaMs: 60000,
});

// Vastaus: { sarakkeet: [{otsikko, kentta}], rivit: [{rivi, henkilo, virheet, varoitukset}],
//            kelvollisia, virheellisia }. Ei tallenna mitään.
export function esikatseleTuonti(tuotantoId, tiedosto) {
  return pyyda(`/tuotannot/${tuotantoId}/tuonti/esikatselu`, tiedostoRunkona(tiedosto));
}
// Vastaus: { tallennettu, ohitetut_rivit, geokoodaamatta }
export function tallennaTuonti(tuotantoId, tiedosto) {
  return pyyda(`/tuotannot/${tuotantoId}/tuonti`, tiedostoRunkona(tiedosto));
}
// Täydentää koordinaatittomat osoitteet erissä (Nominatim 1 kutsu/s).
// Vastaus: { henkilot_paivitetty, henkilot_epaonnistui, ..., jaljella }.
// Kutsu uudestaan kunnes jaljella on 0.
export function geokoodaaTuotanto(tuotantoId) {
  return pyyda(`/tuotannot/${tuotantoId}/geokoodaa`, { method: "POST", aikarajaMs: 90000 });
}

export function haeKuskit(tuotantoId, { sisallaPassiiviset = false } = {}) {
  return pyyda(`/kuskit?tuotanto_id=${tuotantoId}${sisallaPassiiviset ? "&sisalla_passiiviset=true" : ""}`);
}
export function luoKuski(data) {
  return pyyda("/kuskit", { method: "POST", body: JSON.stringify(data) });
}
export function paivitaKuski(id, data) {
  return pyyda(`/kuskit/${id}`, { method: "PUT", body: JSON.stringify(data) });
}
export function poistaKuski(id) {
  return pyyda(`/kuskit/${id}`, { method: "DELETE" });
}
export function haeKuskiKaytto(id) {
  return pyyda(`/kuskit/${id}/kaytto`);
}

// --- Pohjatiedot: kuvauspäivät, lokaatiot, ajoneuvot ja päiväkohtaiset rivit ---

const json = (method, data) => ({ method, body: JSON.stringify(data) });

export function haeKuvauspaivatTuotannolle(tuotantoId) {
  return pyyda(`/kuvauspaivat?tuotanto_id=${tuotantoId}`);
}
export function luoKuvauspaiva(data) {
  return pyyda("/kuvauspaivat", json("POST", data));
}
export function paivitaKuvauspaiva(id, data) {
  return pyyda(`/kuvauspaivat/${id}`, json("PUT", data));
}

export function haeLokaatiot(tuotantoId) {
  return pyyda(`/lokaatiot?tuotanto_id=${tuotantoId}`);
}
export function luoLokaatio(data) {
  return pyyda("/lokaatiot", json("POST", data));
}

export function haeAjoneuvot(tuotantoId) {
  return pyyda(`/ajoneuvot?tuotanto_id=${tuotantoId}`);
}

export function haePaivaLokaatiot(paivaId) {
  return pyyda(`/paiva-lokaatiot?paiva_id=${paivaId}`);
}
export function luoPaivaLokaatio(data) {
  return pyyda("/paiva-lokaatiot", json("POST", data));
}
export function paivitaPaivaLokaatio(id, data) {
  return pyyda(`/paiva-lokaatiot/${id}`, json("PUT", data));
}
export function poistaPaivaLokaatio(id) {
  return pyyda(`/paiva-lokaatiot/${id}`, { method: "DELETE" });
}

export function haePaivaHenkilot(paivaId) {
  return pyyda(`/paiva-henkilot?paiva_id=${paivaId}`);
}
export function luoPaivaHenkilo(data) {
  return pyyda("/paiva-henkilot", json("POST", data));
}
export function paivitaPaivaHenkilo(id, data) {
  return pyyda(`/paiva-henkilot/${id}`, json("PUT", data));
}
export function poistaPaivaHenkilo(id) {
  return pyyda(`/paiva-henkilot/${id}`, { method: "DELETE" });
}

export function haePaivaKuskit(paivaId) {
  return pyyda(`/paiva-kuskit?paiva_id=${paivaId}`);
}
export function luoPaivaKuski(data) {
  return pyyda("/paiva-kuskit", json("POST", data));
}
export function paivitaPaivaKuski(id, data) {
  return pyyda(`/paiva-kuskit/${id}`, json("PUT", data));
}
export function poistaPaivaKuski(id) {
  return pyyda(`/paiva-kuskit/${id}`, { method: "DELETE" });
}

// --- Tehtävät: generointi ja käsin lisätyt ---

export function haeTehtavat(paivaId, { sisallaPassiiviset = false } = {}) {
  return pyyda(`/tehtavat?paiva_id=${paivaId}${sisallaPassiiviset ? "&sisalla_passiiviset=true" : ""}`);
}
export function haeTehtava(id) {
  return pyyda(`/tehtavat/${id}`);
}
export function luoTehtava(data) {
  return pyyda("/tehtavat", json("POST", data));
}
export function paivitaTehtava(id, data) {
  return pyyda(`/tehtavat/${id}`, json("PUT", data));
}
export function poistaTehtava(id) {
  return pyyda(`/tehtavat/${id}`, { method: "DELETE" });
}
// Vastaus: { tehtavat: [...], varoitus: string | null }
export function generoiTehtavat(paivaId) {
  return pyyda(`/paivat/${paivaId}/generoi-tehtavat`, { method: "POST" });
}

// --- Osoite-ehdotukset (Photon backendin kautta) ---

export function ehdotaOsoitteita(q, signal) {
  return pyyda(`/osoitteet/ehdota?q=${encodeURIComponent(q)}`, { signal });
}

// --- Ajolistaversiot ja niiden vertailu ---

export function haeVersiot(paivaId) {
  return pyyda(`/versiot?paiva_id=${paivaId}`);
}
export function haeKeikat(versioId) {
  return pyyda(`/keikat?versio_id=${versioId}`);
}
// N3: tila = "odottaa" | "kyydissa" | "perilla". KUSKI saa kuitata vain
// oman keikkansa eteenpäin; koordi ja tuotanto voivat myös perua.
export function asetaKeikanTila(keikkaId, tila) {
  return pyyda(`/keikat/${keikkaId}/tila`, json("POST", { tila }));
}
// Vastaus: { paiva_id, kaynnissa, viimeisin_versio_id, vanhentunut,
// vanhentunut_syyt }. Kevyt, kysellään muutaman sekunnin välein, kun
// laskenta on kesken. vanhentunut (S2): päivän dataa on muutettu uusimman
// julkaistun ajolistan jälkeen. KUSKI ei saa vanhentunut-kenttiä.
export function haeOptimoinninTila(paivaId) {
  return pyyda(`/paivat/${paivaId}/optimointi`);
}
// --- Korjausehdotukset sijoittamattomille (ROADMAP R1/R2) ---
// Vastaus: { versio_id, sijoittamatta, kokonaiskustannus_eur,
//            ehdotukset: [{ kuski_id, nimi, toimenpide: "tarjolle" | "lisaa_paivaan",
//                           paiva_kuski_id, ajoneuvo_id, ajoneuvo_nimi, sijoitettuja,
//                           sijoittamatta_jaa, sijoitetut: [{tehtava_id, nimi}],
//                           lisakustannus_eur, kokonaiskustannus_eur }],
//            hylatyt: [{ kuski_id, nimi, syy }] }.
// Ei tallenna mitään. Kokeilee enintään 10 ehdokasta noin 2 s kukin.
// Vain TUOTANTO ja KOORDI (KUSKI saa 403), 409 jos optimointi on käynnissä.
export function haeKorjausehdotukset(versioId) {
  return pyyda(`/versiot/${versioId}/korjausehdotukset`, { method: "POST", aikarajaMs: 120000 });
}
// T2: version TAKSI-rivit [{ id, versio_id, tehtava_id, nimi, matka_km,
// kesto_min, arvio_eur }]. arvio_eur on null, jos tuotannolla ei ole
// taksihintoja, ja puuttuu KUSKI-roolilta.
export function haeTaksikeikat(versioId) {
  return pyyda(`/versiot/${versioId}/taksikeikat`);
}
// a = vanha, b = uusi. KUSKI-roolilla kustannuskentät puuttuvat vastauksesta.
export function haeVersiodiff(aId, bId) {
  return pyyda(`/versiot/${aId}/diff/${bId}`);
}

// --- Tietosuojamuistutus (ROADMAP P2b) ---
// Vastaus: { odottaa, henkiloita, kuskeja, kayttajia, vapaita_teksteja,
//            eraantyneet_tuotannot, seuraava_eraantyy, ilman_paattymispaivaa: [{id, nimi}] }.
// Vain TUOTANTO ja KOORDI (KUSKI saa 403).
export function haeEraantyneet() {
  return pyyda("/tietosuoja/eraantyneet");
}

// --- Työvuororaportti (ROADMAP Q1/Q2) ---
// alku ja loppu muodossa "YYYY-MM-DD", aikaväli enintään 62 päivää (muuten 422).
// Vastaus: { tuotanto_id, alku, loppu, viikkotavoite_h,
//            kuskit: [{ kuski_id, nimi, sopimus, tunnit, yli_8_h, yli_10_h, paivat: [...], viikot: [...] }],
//            paivat_ilman_julkaisua: [{ paiva_id, pvm }] }.
// Vain TUOTANTO ja KOORDI (KUSKI saa 403).
export function haeTyovuororaportti(tuotantoId, alku, loppu) {
  const q = `alku=${encodeURIComponent(alku)}&loppu=${encodeURIComponent(loppu)}`;
  return pyyda(`/tuotannot/${tuotantoId}/tyovuororaportti?${q}`, { aikarajaMs: 60000 });
}
// Sama raportti Excel-tiedostona (Blob). Haetaan fetchillä eikä linkkinä,
// jotta Authorization-otsake kulkee mukana.
export function lataaTyovuororaporttiExcel(tuotantoId, alku, loppu) {
  const q = `alku=${encodeURIComponent(alku)}&loppu=${encodeURIComponent(loppu)}&muoto=xlsx`;
  return pyyda(`/tuotannot/${tuotantoId}/tyovuororaportti?${q}`, { aikarajaMs: 60000, vastausMuoto: "blob" });
}
