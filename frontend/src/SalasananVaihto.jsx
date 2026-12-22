/* Oman salasanan vaihto (ROADMAP L5). POST /auth/salasana mitätöi kaikki
   aiemmat tokenit ja palauttaa uuden, joka tallennetaan istuntoon, joten
   tämä välilehti pysyy kirjautuneena. */
import { useState } from "react";
import { vaihdaSalasana } from "./api.js";
import { tallennaIstunto } from "./istunto.js";
import { C, Nappi, KenttaOtsikolla, Kentta, vihje } from "./ui.jsx";

const MIN_PITUUS = 10; // sama kuin SALASANAN_MIN_PITUUS (app/auth.py)

const KENTAT = [
  ["nykyinen", "Nykyinen salasana", "current-password"],
  ["uusi", "Uusi salasana", "new-password"],
  ["toisto", "Uusi salasana uudelleen", "new-password"],
];

const TYHJA = { nykyinen: "", uusi: "", toisto: "" };

export default function SalasananVaihto({ email, onSulje }) {
  const [arvot, setArvot] = useState(TYHJA);
  const [virhe, setVirhe] = useState(null);
  const [valmis, setValmis] = useState(false);
  const [lahettaa, setLahettaa] = useState(false);

  const laheta = async (e) => {
    e.preventDefault();
    setValmis(false);
    if (!arvot.nykyinen) return setVirhe("Anna nykyinen salasana.");
    if (arvot.uusi.length < MIN_PITUUS) return setVirhe(`Uuden salasanan pitää olla vähintään ${MIN_PITUUS} merkkiä.`);
    if (arvot.uusi !== arvot.toisto) return setVirhe("Uudet salasanat eivät täsmää.");
    setLahettaa(true);
    setVirhe(null);
    try {
      tallennaIstunto(await vaihdaSalasana(arvot.nykyinen, arvot.uusi));
      setArvot(TYHJA);
      setValmis(true);
    } catch (err) {
      setVirhe(err.message);
    } finally {
      setLahettaa(false);
    }
  };

  return (
    <section
      aria-label="Salasanan vaihto"
      style={{ maxWidth: 420, background: C.card, border: `2px solid ${C.line}`, borderRadius: 16, padding: "18px 20px" }}
    >
      <h2 style={{ fontFamily: "'Fraunces',serif", fontWeight: 700, fontSize: 20, margin: "0 0 12px", color: C.inkSolid }}>
        Vaihda salasana
      </h2>
      <form onSubmit={laheta} noValidate style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        {/* Salasananhallinta yhdistää uuden salasanan oikeaan tunnukseen. */}
        <input type="text" name="username" autoComplete="username" value={email} readOnly hidden />
        {KENTAT.map(([avain, otsikko, autoComplete]) => (
          <KenttaOtsikolla key={avain} id={`salasana-${avain}`} otsikko={otsikko} style={{ display: "flex" }}>
            <Kentta
              id={`salasana-${avain}`}
              type="password"
              value={arvot[avain]}
              onChange={(arvo) => setArvot((a) => ({ ...a, [avain]: arvo }))}
              w="100%"
              autoComplete={autoComplete}
            />
          </KenttaOtsikolla>
        ))}
        {virhe && (
          <p role="alert" style={{ ...vihje, margin: 0, color: C.rust, fontWeight: 700 }}>
            ⚠ {virhe}
          </p>
        )}
        {valmis && (
          <p role="status" style={{ ...vihje, margin: 0, color: C.teal, fontWeight: 700 }}>
            Salasana vaihdettu. Muut laitteet kirjattiin ulos.
          </p>
        )}
        <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
          <Nappi type="submit" variant="orange" disabled={lahettaa}>
            {lahettaa ? "Vaihdetaan…" : "Vaihda"}
          </Nappi>
          <Nappi variant="ghost" onClick={onSulje}>
            Sulje
          </Nappi>
        </div>
      </form>
    </section>
  );
}
