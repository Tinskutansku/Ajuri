// Taksi-fallbackin apurit (ROADMAP T3), yhteiset Tulos- ja Tulostus-näkymille.

const lyhyt = (s) => (s ? s.slice(0, 5) : "");

// Tehtävän aikaikkuna TAKSI-riville, esim. "nouto 07:10–07:40 · perillä viim. 08:00".
// TAKSI-rivillä ei ole omia aikoja: taksi tilataan tehtävän ikkunan mukaan.
export function aikaikkunaTeksti(tt) {
  if (!tt) return "";
  const osa = (otsikko, a, b) => {
    if (a && b) return `${otsikko} ${lyhyt(a)}–${lyhyt(b)}`;
    if (a) return `${otsikko} aik. ${lyhyt(a)}`;
    if (b) return `${otsikko} viim. ${lyhyt(b)}`;
    return null;
  };
  return [
    osa("nouto", tt.nouto_aikaisintaan, tt.nouto_viimeistaan),
    osa("perillä", tt.perilla_aikaisintaan, tt.perilla_viimeistaan),
  ]
    .filter(Boolean)
    .join(" · ");
}
