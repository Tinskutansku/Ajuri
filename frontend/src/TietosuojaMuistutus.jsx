import { useEffect, useState } from "react";
import { C } from "./ui.jsx";
import { haeEraantyneet } from "./api.js";

// Tietosuojamuistutus TUOTANTO- ja KOORDI-roolille (ROADMAP P2b).
// Keltainen palkki, kun henkilötietoja odottaa anonymisointia. Itse
// anonymisointi ajetaan komennolla palvelimella (ohje README:ssä).

const OHJE_URL = "https://github.com/Tinskutansku/ajuri#henkil%C3%B6tietojen-anonymisointi";

const teksti = {
  fontFamily: "'Archivo',sans-serif",
  fontSize: 13,
  color: C.inkSolid,
  lineHeight: 1.45,
  margin: 0,
};

function Ohjelinkki({ children = "ohje" }) {
  return (
    <a href={OHJE_URL} target="_blank" rel="noreferrer" style={{ color: C.inkSolid, fontWeight: 700 }}>
      {children}
    </a>
  );
}

export default function TietosuojaMuistutus() {
  const [tila, setTila] = useState(null);

  useEffect(() => {
    let voimassa = true;
    haeEraantyneet()
      .then((t) => voimassa && setTila(t))
      // Muistutus ei saa estää muuta käyttöä: virhe näkyy välilehdillä.
      .catch(() => {});
    return () => {
      voimassa = false;
    };
  }, []);

  if (!tila) return null;

  const ihmisia = tila.henkiloita + tila.kuskeja;
  const ilmanPaattymista = tila.ilman_paattymispaivaa ?? [];

  return (
    <>
      {tila.odottaa && (
        <div
          role="alert"
          style={{
            background: C.ochre,
            border: `2px solid ${C.line}`,
            borderRadius: 10,
            boxShadow: `3px 3px 0 ${C.line}`,
            padding: "10px 14px",
            marginBottom: 16,
          }}
        >
          <p style={{ ...teksti, fontWeight: 600 }}>
            {ihmisia > 0
              ? `${ihmisia} henkilön tiedot ovat yli 90 päivää vanhoja.`
              : "Tuotannon tiedot ovat yli 90 päivää vanhoja."}{" "}
            Aja anonymisointi (<Ohjelinkki />).
          </p>
        </div>
      )}
      {ilmanPaattymista.length > 0 && (
        <p style={{ ...teksti, fontSize: 12, color: C.olive, marginBottom: 14 }}>
          Tuotannolle {ilmanPaattymista.map((t) => t.nimi).join(", ")} ei ole asetettu
          päättymispäivää, joten henkilötiedot eivät vanhene eikä AJURI muistuta
          anonymisoinnista. Aseta päättymispäivä (<Ohjelinkki />).
        </p>
      )}
    </>
  );
}
