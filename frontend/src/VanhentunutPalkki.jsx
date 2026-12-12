import { useState } from "react";
import { C, Nappi } from "./ui.jsx";

// "Julkaistu ajolista vanhentunut" (ROADMAP S2). Keltainen palkki
// TUOTANTO- ja KOORDI-roolille, kun päivän tehtäviä, kuskeja tai muita
// optimointiin vaikuttavia tietoja on muutettu uusimman julkaistun
// ajolistan jälkeen. KUSKI ei saa tietoa backendistä eikä näe palkkia.

const NAYTA_KERRALLA = 4;

const teksti = {
  fontFamily: "'Archivo',sans-serif",
  fontSize: 13,
  color: C.inkSolid,
  lineHeight: 1.45,
  margin: 0,
};

export default function VanhentunutPalkki({ syyt, onOptimoi }) {
  const [kaikki, setKaikki] = useState(false);
  const naytettavat = kaikki ? syyt : syyt.slice(0, NAYTA_KERRALLA);
  const piilossa = syyt.length - naytettavat.length;

  return (
    <div
      role="alert"
      style={{
        background: C.ochre,
        border: `2px solid ${C.line}`,
        borderRadius: 10,
        boxShadow: `3px 3px 0 ${C.line}`,
        padding: "10px 14px",
        marginBottom: 16,
        display: "flex",
        gap: 12,
        alignItems: "center",
        flexWrap: "wrap",
      }}
    >
      <div style={{ flex: "1 1 260px" }}>
        <p style={{ ...teksti, fontWeight: 700 }}>
          Julkaistun ajolistan jälkeen on muutettu: {naytettavat.join(", ")}
          {piilossa > 0 && (
            <>
              {" "}
              <button
                type="button"
                onClick={() => setKaikki(true)}
                style={{
                  ...teksti,
                  fontWeight: 700,
                  background: "none",
                  border: "none",
                  padding: 0,
                  textDecoration: "underline",
                  cursor: "pointer",
                }}
              >
                +{piilossa} muuta
              </button>
            </>
          )}
          .
        </p>
        <p style={{ ...teksti, marginTop: 4 }}>
          Optimoi uudelleen ja julkaise uusi versio, jotta kuskit saavat ajan tasalla olevan ajolistan.
        </p>
      </div>
      <Nappi variant="orange" onClick={onOptimoi}>
        ↻ Optimoi uudelleen
      </Nappi>
    </div>
  );
}
