/* Design-tokenit ja pienet jaetut komponentit — tyyli ja komponenttirakenne
   poimittu docs/ajolista_ui_luonnos_v2.jsx:stä. */

export const C = {
  paper: "#F4EBD7",
  card: "#FBF5E6",
  ink: "#33241691",
  inkSolid: "#332416",
  orange: "#DE6A1F",
  ochre: "#D9A32B",
  olive: "#77762F",
  teal: "#3F6F68",
  rust: "#B04327",
  line: "#332416",
};

export const FONTS = `
@import url('https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,500;9..144,700;9..144,900&family=Archivo:wght@400;500;600;700&family=IBM+Plex+Mono:wght@400;500;600&display=swap');
`;

// "HH:MM" -> minuutteja keskiyöstä, ja takaisin.
export const t = (s) => {
  const [h, m] = s.split(":").map(Number);
  return h * 60 + (m || 0);
};
// Yön yli menevän päivän minuutit (yli 24:00) näytetään kellonaikana.
export const hhmm = (m) => {
  const k = ((m % 1440) + 1440) % 1440;
  return `${String(Math.floor(k / 60)).padStart(2, "0")}:${String(k % 60).padStart(2, "0")}`;
};

// Kuvauspäivän minuutit yövuoro huomioiden (backend: app/services/vuorokausi.py).
// Kellonaika ennen päivän vuorokauden vaihtoa (esim. 05:00) kuuluu seuraavaan
// vuorokauteen: 02:00 -> 26:00. Ilman vaihtoa sama kuin t().
export const tPaiva = (s, vaihto) => {
  const m = t(s);
  return vaihto && m < t(vaihto) ? m + 1440 : m;
};

// Selaimen kellonaika "HH:MM" (reoptimoinnin nyt-hetki).
export const kelloNyt = () => {
  const d = new Date();
  return hhmm(d.getHours() * 60 + d.getMinutes());
};

export const SOPIMUS_NIMI = {
  kuukausi: "kk-sopimus",
  paiva: "päiväpalkka",
  tunti: "extra/tunti",
};

// Ahdas-merkintä (ROADMAP V3, päätös #72): autossa on keikan aikana enemmän
// kyytiläisiä kuin mukavuuspaikkoja. Backend laskee sen (V2c, app/services/
// ahdas.py). Optimoija ahtaa autoa vain koordinaattorin luvalla.
export const ahdasTeksti = (a) => `AHDAS ${a.henkiloita}/${a.mukavuuspaikat}`;

export const pikkuLabel = {
  fontFamily: "'Archivo',sans-serif",
  fontSize: 10,
  fontWeight: 700,
  textTransform: "uppercase",
  letterSpacing: "0.08em",
  color: C.olive,
  marginBottom: 3,
};

export const vihje = {
  fontFamily: "'Archivo',sans-serif",
  fontSize: 11,
  color: C.olive,
  fontWeight: 500,
  marginTop: 10,
  marginBottom: 0,
};

export const riviTyyli = {
  display: "flex",
  alignItems: "center",
  gap: 12,
  padding: "8px 0",
  borderBottom: `1px solid ${C.ink}`,
  color: C.inkSolid,
};

export function Nappi({ children, onClick, variant = "ink", disabled = false, style = {}, type = "button" }) {
  return (
    <button
      type={type}
      onClick={onClick}
      disabled={disabled}
      style={{
        fontFamily: "'Archivo',sans-serif",
        fontWeight: 700,
        fontSize: 14,
        padding: "10px 18px",
        cursor: disabled ? "not-allowed" : "pointer",
        opacity: disabled ? 0.5 : 1,
        borderRadius: 999,
        border: `2px solid ${C.line}`,
        background: variant === "orange" ? C.orange : variant === "ghost" ? "transparent" : C.inkSolid,
        color: variant === "ghost" ? C.inkSolid : C.card,
        boxShadow: variant === "ghost" ? "none" : `3px 3px 0 ${C.line}`,
        ...style,
      }}
    >
      {children}
    </button>
  );
}

export function Kortti({ otsikko, nro, lisa, children }) {
  return (
    <section
      style={{
        background: C.card,
        border: `2px solid ${C.line}`,
        borderRadius: 16,
        boxShadow: `5px 5px 0 ${C.line}`,
        padding: "18px 20px",
        marginBottom: 22,
      }}
    >
      <div style={{ display: "flex", alignItems: "baseline", gap: 10, marginBottom: 10, flexWrap: "wrap" }}>
        <span
          style={{
            fontFamily: "'Fraunces',serif",
            fontWeight: 900,
            fontSize: 15,
            width: 28,
            height: 28,
            borderRadius: 99,
            background: C.inkSolid,
            color: C.card,
            display: "inline-flex",
            alignItems: "center",
            justifyContent: "center",
            flexShrink: 0,
            alignSelf: "center",
          }}
        >
          {nro}
        </span>
        <h2 style={{ fontFamily: "'Fraunces',serif", fontWeight: 700, fontSize: 20, margin: 0, color: C.inkSolid }}>
          {otsikko}
        </h2>
        {lisa && (
          <span style={{ fontFamily: "'IBM Plex Mono',monospace", fontSize: 12, fontWeight: 600, color: C.rust, marginLeft: "auto" }}>
            {lisa}
          </span>
        )}
      </div>
      {children}
    </section>
  );
}

// Näkyvä otsikko kentän yläpuolelle (WCAG 1.3.1 ja 3.3.2: placeholder ei
// kelpaa otsikoksi). Otsikko on <label htmlFor={id}>, joten ruudunlukija
// lukee sen kentän nimenä ja otsikon klikkaus vie kenttään. Otsikko ja kenttä
// ovat samassa laatikossa, joten kapealla näytöllä rivittyessä ne kulkevat
// yhdessä.
export function KenttaOtsikolla({ id, otsikko, children, style = {} }) {
  return (
    <div style={{ display: "inline-flex", flexDirection: "column", ...style }}>
      <label htmlFor={id} style={pikkuLabel}>
        {otsikko}
      </label>
      {children}
    </div>
  );
}

// id: kytkee kentän <label htmlFor>-otsikkoon. label: aria-label, kun
// näkyvää otsikkoa ei ole.
export function Kentta({ value, onChange, onBlur, w = 72, ph = "", type = "text", id, label, autoComplete }) {
  return (
    <input
      id={id}
      aria-label={label}
      autoComplete={autoComplete}
      value={value}
      placeholder={ph}
      type={type}
      onChange={(e) => onChange(e.target.value)}
      onBlur={onBlur}
      style={{
        width: w,
        fontFamily: "'IBM Plex Mono',monospace",
        fontSize: 13,
        fontWeight: 600,
        padding: "6px 8px",
        border: `2px solid ${C.line}`,
        borderRadius: 8,
        background: C.card,
        color: C.inkSolid,
      }}
    />
  );
}

export function Ruksi({ checked, onChange, label }) {
  return (
    <label
      style={{
        display: "inline-flex",
        alignItems: "center",
        gap: 6,
        fontSize: 12,
        fontFamily: "'Archivo',sans-serif",
        fontWeight: 600,
        cursor: "pointer",
        color: C.inkSolid,
      }}
    >
      <span
        onClick={() => onChange(!checked)}
        style={{
          width: 18,
          height: 18,
          borderRadius: 5,
          border: `2px solid ${C.line}`,
          background: checked ? C.orange : C.card,
          display: "inline-flex",
          alignItems: "center",
          justifyContent: "center",
          color: C.card,
          fontSize: 12,
        }}
      >
        {checked ? "✓" : ""}
      </span>
      {label}
    </label>
  );
}

export function Badge({ children, color = C.ochre }) {
  return (
    <span
      style={{
        fontSize: 10,
        fontFamily: "'Archivo',sans-serif",
        fontWeight: 700,
        background: color,
        border: `2px solid ${C.line}`,
        borderRadius: 99,
        padding: "1px 8px",
        color: C.inkSolid,
        whiteSpace: "nowrap",
      }}
    >
      {children}
    </span>
  );
}
