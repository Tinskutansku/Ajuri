// Shuttle-valmiusikkunan apurit (ROADMAP W3, päätös #84 A), yhteiset
// Tehtävät-, Tulos-, Tulostus- ja kuskin näkymille.
//
// Shuttle on tehtävä tyypillä "shuttle": kuskille lukittu, kiinteä ikkuna
// (alku = nouto_aikaisintaan, loppu = perilla_viimeistaan), jonka aikana
// kuski ajaa edestakaista lenkkiä päätepisteiden välillä. Optimointivastauksen
// keikalla ei ole tyyppiä, joten se katsotaan tehtävältä tehtava_id:llä.

export const SHUTTLE = "shuttle";

export const onShuttle = (tt) => tt?.tyyppi === SHUTTLE;

// Optimoijan syy sijoittamattomalle shuttlelle (W2). Taksia ei tarjota.
export const SHUTTLE_SYY = "shuttle_ei_mahdu";

const lyhyt = (s) => (s ? String(s).slice(0, 5) : "");

// "06:00–10:00" tehtävän omista kentistä.
export const shuttleIkkuna = (tt) => `${lyhyt(tt?.nouto_aikaisintaan)}–${lyhyt(tt?.perilla_viimeistaan)}`;

// Päätepisteet: "Basecamp ↔ LOC 1".
export const shuttleLenkki = (mista, mihin) => `${mista || "?"} ↔ ${mihin || "?"}`;
