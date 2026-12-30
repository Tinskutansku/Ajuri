import { useEffect, useState } from "react";
import { haeTehtavat } from "./api.js";
import { aikaikkunaTeksti } from "./taksi.js";
import { C, Kortti, Badge, Nappi, riviTyyli, vihje, tPaiva, SOPIMUS_NIMI, ahdasTeksti } from "./ui.jsx";
import Korjausehdotukset from "./Korjausehdotukset.jsx";
import { SHUTTLE_SYY, onShuttle, shuttleLenkki } from "./shuttle.js";

// Päivän shuttlet (ROADMAP W3): optimointivastauksen keikalla ei ole
// tehtävän tyyppiä, joten shuttlet haetaan tehtävistä (tehtava_id -> tehtävä).
// Jos haku epäonnistuu, keikat näytetään tavallisina.
function usePaivanShuttlet(paivaId, versioId) {
  const [shuttlet, setShuttlet] = useState(() => new Map());
  useEffect(() => {
    if (!paivaId) return;
    let peruttu = false;
    haeTehtavat(paivaId, { sisallaPassiiviset: true })
      .then((data) => !peruttu && setShuttlet(new Map(data.filter(onShuttle).map((x) => [x.id, x]))))
      .catch(() => {});
    return () => {
      peruttu = true;
    };
  }, [paivaId, versioId]);
  return shuttlet;
}

// Taksimerkinnän vaihto (ROADMAP T3): vahvistus, sitten kutsujan
// (Optimointi.jsx) onTaksi tallentaa merkinnän ja optimoi päivän uudelleen.
function useTaksiVaihto(onTaksi) {
  const [kesken, setKesken] = useState(null); // tehtava_id
  const [virhe, setVirhe] = useState(null);
  const vaihda = async (tehtavaId, nimi, taksilla) => {
    const teksti = taksilla
      ? `${nimi} merkitään hoidettavaksi taksilla. Se jää pois optimoinnista, ja ajolistaan tulee TAKSI-rivi (hinta-arvio, jos tuotannolle on asetettu taksihinnat).`
      : `${nimi} palautetaan kuskien hoidettavaksi, ja sen TAKSI-rivi poistuu.`;
    if (!window.confirm(`${teksti}\n\nSen jälkeen koko päivä optimoidaan uudelleen, ja muiden kuskien keikat voivat muuttua. Jatketaanko?`))
      return;
    setKesken(tehtavaId);
    setVirhe(null);
    try {
      await onTaksi(tehtavaId, taksilla);
    } catch (e) {
      setVirhe(e.message);
    } finally {
      setKesken(null);
    }
  };
  return { kesken, virhe, vaihda };
}

const pieniNappi = { fontSize: 11, padding: "3px 10px" };

const YLITYO_RAJA_MIN = 8 * 60;

function Aikajana({ keikat, MIN, W, t, shuttlet }) {
  const tunnit = [];
  for (let h = Math.ceil(MIN / 60); h * 60 <= MIN + W; h += 2) tunnit.push(h);

  return (
    <div
      style={{
        position: "relative",
        height: 34,
        background: C.paper,
        border: `2px solid ${C.line}`,
        borderRadius: 8,
        marginBottom: 12,
        overflow: "hidden",
      }}
    >
      {tunnit.map((h) => (
        <div
          key={h}
          style={{
            position: "absolute",
            left: `${((h * 60 - MIN) / W) * 100}%`,
            top: 0,
            bottom: 0,
            borderLeft: `1px dashed ${C.ink}`,
            fontSize: 9,
            fontFamily: "'IBM Plex Mono',monospace",
            paddingLeft: 2,
          }}
        >
          {h % 24}
        </div>
      ))}
      {keikat.map((k, j) => {
        const nouto = t(k.nouto_klo);
        const jatto = t(k.jatto_klo);
        const shuttle = shuttlet.has(k.tehtava_id);
        return (
          <div
            key={j}
            title={`${shuttle ? "SHUTTLE " : ""}${k.nimi} ${k.nouto_klo}–${k.jatto_klo}${k.ahdas ? ` · ${ahdasTeksti(k.ahdas)}` : ""}`}
            style={{
              position: "absolute",
              top: 6,
              height: 18,
              borderRadius: 6,
              border: k.ahdas ? `2px dashed ${C.rust}` : `2px solid ${C.line}`,
              // Shuttle: raidoitettu palkki koko valmiusikkunan ajalle.
              background: shuttle
                ? `repeating-linear-gradient(135deg, ${C.teal} 0 6px, ${C.card} 6px 9px)`
                : k.lukittu
                  ? C.teal
                  : C.orange,
              left: `${((nouto - MIN) / W) * 100}%`,
              width: `${Math.max(1.2, ((jatto - nouto) / W) * 100)}%`,
            }}
          />
        );
      })}
    </div>
  );
}

const tunteina = (x) => x.toLocaleString("fi-FI", { maximumFractionDigits: 1 });

// Viikkosaldo (ROADMAP U3, päätös #67): vain kuukausikuskille.
// viikkoa_jaljella_h on jäljellä ennen tätä päivää (37,5 h − saman viikon
// aiemmat päivät), viikkoylityo_h tämän päivän viikkoylityö (×1,5).
// Kentät puuttuvat KUSKI-roolilta ja tallennetusta versiosta, ja muille
// sopimuksille ne ovat null, joten silloin ei näytetä mitään.
function viikkosaldoTeksti(kuski) {
  if (typeof kuski.viikkoa_jaljella_h !== "number") return "";
  if (typeof kuski.viikkoylityo_h === "number" && kuski.viikkoylityo_h > 0)
    return `viikkoylityötä +${tunteina(kuski.viikkoylityo_h)} h`;
  return `viikkoa jäljellä ${tunteina(kuski.viikkoa_jaljella_h)} h`;
}

function KuskinKortti({ kuski, nro, MIN, W, t, shuttlet }) {
  const ylitoita = kuski.kesto_min > YLITYO_RAJA_MIN;
  const viikkosaldo = viikkosaldoTeksti(kuski);
  const lisa =
    `${kuski.vuoro_alku}–${kuski.vuoro_loppu} · ` +
    `${Math.floor(kuski.kesto_min / 60)}h ${String(kuski.kesto_min % 60).padStart(2, "0")}min · ` +
    (SOPIMUS_NIMI[kuski.sopimus] ?? kuski.sopimus ?? "") +
    // Tallennetussa versiossa ja KUSKI-roolilla kuskikohtaista kustannusta ei ole.
    (typeof kuski.lisakustannus_eur === "number" ? ` · +${Math.round(kuski.lisakustannus_eur)} €` : "") +
    (viikkosaldo ? ` · ${viikkosaldo}` : "") +
    (ylitoita ? " · YLITYÖTÄ" : "");

  return (
    <Kortti otsikko={kuski.nimi} nro={String(nro)} lisa={lisa}>
      <Aikajana keikat={kuski.keikat} MIN={MIN} W={W} t={t} shuttlet={shuttlet} />
      {kuski.keikat.map((k, j) => {
        const shuttle = shuttlet.get(k.tehtava_id);
        return (
          <div key={j} style={{ ...riviTyyli, padding: "5px 0" }}>
            <span style={{ fontFamily: "'IBM Plex Mono',monospace", fontWeight: 600, fontSize: 13, width: 96 }}>
              {k.nouto_klo}–{k.jatto_klo}
            </span>
            <span
              style={{
                width: 8,
                height: 8,
                borderRadius: 99,
                background: k.lukittu ? C.teal : C.orange,
                flexShrink: 0,
              }}
            />
            {shuttle && <Badge color={C.teal}>SHUTTLE</Badge>}
            <span style={{ fontFamily: "'Archivo',sans-serif", fontWeight: 600, fontSize: 13 }}>{k.nimi}</span>
            {k.lukittu && !shuttle && <Badge color={C.teal}>LUKITTU</Badge>}
            {k.ahdas && (
              <span title="Autossa on tämän keikan aikana enemmän henkilöitä kuin mukavuuspaikkoja (ahtaan kyydin lupa annettu).">
                <Badge color={C.ochre}>{ahdasTeksti(k.ahdas)}</Badge>
              </span>
            )}
            <span style={{ fontFamily: "'IBM Plex Mono',monospace", fontSize: 11, color: C.olive, marginLeft: "auto" }}>
              {shuttle ? shuttleLenkki(k.mista, k.mihin) : `${k.mista} → ${k.mihin}`}
              {shuttle?.huomiot ? ` · ${shuttle.huomiot}` : ""}
            </span>
          </div>
        );
      })}
    </Kortti>
  );
}

function Sijoittamattomat({ sijoittamatta, versioId, onKaytaEhdotus, onTaksi, laskee }) {
  const { kesken, virhe, vaihda } = useTaksiVaihto(onTaksi);
  if (!sijoittamatta.length) return null;
  return (
    <div
      style={{
        border: `2px solid ${C.rust}`,
        background: "#F7DFD2",
        borderRadius: 12,
        padding: "12px 16px",
        marginBottom: 16,
      }}
    >
      <div style={{ fontFamily: "'Archivo',sans-serif", fontWeight: 700, fontSize: 13, color: C.rust, marginBottom: 6 }}>
        ⚠ Sijoittamatta jäi {sijoittamatta.length} tehtävää
      </div>
      {sijoittamatta.map((s) => (
        <div
          key={s.tehtava_id}
          style={{
            fontFamily: "'Archivo',sans-serif",
            fontSize: 12,
            color: C.inkSolid,
            marginBottom: 4,
            display: "flex",
            gap: 8,
            alignItems: "center",
            flexWrap: "wrap",
          }}
        >
          <span style={{ flex: "1 1 220px", minWidth: 0 }}>
            <b>{s.nimi}</b>{" "}
            {s.syy && <span style={{ fontFamily: "'IBM Plex Mono',monospace", fontSize: 10, color: C.rust }}>[{s.syy}] </span>}
            — {s.selite}
          </span>
          {/* Jo taksille merkitty (tallennettu versio ennen uutta optimointia)
              saa TAKSI-rivin optimoimalla uudelleen, joten nappia ei näytetä. */}
          {/* Shuttlea (W2) ei voi hoitaa taksilla. */}
          {onTaksi && !s.taksilla && s.syy !== SHUTTLE_SYY && (
            <Nappi
              variant="ghost"
              onClick={() => vaihda(s.tehtava_id, s.nimi, true)}
              disabled={laskee || kesken !== null}
              style={pieniNappi}
            >
              {kesken === s.tehtava_id ? "Tallennetaan…" : "🚕 Taksille"}
            </Nappi>
          )}
        </div>
      ))}
      {virhe && (
        <p style={{ color: C.rust, fontFamily: "'Archivo',sans-serif", fontSize: 12, fontWeight: 600, margin: "6px 0 0" }}>
          ⚠ Taksimerkintä epäonnistui: {virhe}
        </p>
      )}
      {onKaytaEhdotus && <Korjausehdotukset key={versioId} versioId={versioId} onKayta={onKaytaEhdotus} laskee={laskee} />}
    </div>
  );
}

// TAKSI-rivit (ROADMAP T3). Optimointivastauksessa ja TAKSI-rivillä ei ole
// osoitteita eikä aikoja, joten ne haetaan tehtävältä. Jos haku epäonnistuu,
// rivi näytetään ilman niitä. KUSKI-roolilla arvio_eur puuttuu.
function TaksiKortti({ taksit, taksitEur, paiva, onTaksi, laskee }) {
  const [tehtavat, setTehtavat] = useState(null);
  const { kesken, virhe, vaihda } = useTaksiVaihto(onTaksi);
  const paivaId = paiva?.id;
  const onTakseja = taksit.length > 0;

  useEffect(() => {
    if (!paivaId || !onTakseja) return;
    let peruttu = false;
    haeTehtavat(paivaId, { sisallaPassiiviset: true })
      .then((data) => !peruttu && setTehtavat(new Map(data.map((x) => [x.id, x]))))
      .catch(() => {});
    return () => {
      peruttu = true;
    };
  }, [paivaId, onTakseja, taksit]);

  if (!onTakseja) return null;
  const hinnat = taksit.some((r) => "arvio_eur" in r);
  const lisa =
    `${taksit.length} ${taksit.length === 1 ? "kyyti" : "kyytiä"}` +
    (hinnat && typeof taksitEur === "number" ? ` · arvio yht. +${Math.round(taksitEur)} €` : "");

  return (
    <Kortti otsikko="Taksit" nro="T" lisa={lisa}>
      {taksit.map((r) => {
        const tt = tehtavat?.get(r.tehtava_id);
        const ikkuna = aikaikkunaTeksti(tt);
        return (
          <div key={r.id ?? r.tehtava_id} style={{ ...riviTyyli, padding: "6px 0", flexWrap: "wrap" }}>
            <Badge color={C.ochre}>TAKSI</Badge>
            <span style={{ fontFamily: "'Archivo',sans-serif", fontWeight: 600, fontSize: 13 }}>{r.nimi}</span>
            {ikkuna && (
              <span style={{ fontFamily: "'IBM Plex Mono',monospace", fontSize: 11, color: C.olive }}>{ikkuna}</span>
            )}
            <span style={{ fontFamily: "'IBM Plex Mono',monospace", fontSize: 12, fontWeight: 600, marginLeft: "auto" }}>
              {r.matka_km} km · {r.kesto_min} min
              {hinnat && (
                <span style={{ color: r.arvio_eur == null ? C.olive : C.rust }}>
                  {" · "}
                  {r.arvio_eur == null ? "ei hinta-arviota" : `~${Math.round(r.arvio_eur)} €`}
                </span>
              )}
            </span>
            {onTaksi && (
              <Nappi
                variant="ghost"
                onClick={() => vaihda(r.tehtava_id, r.nimi, false)}
                disabled={laskee || kesken !== null}
                style={pieniNappi}
              >
                {kesken === r.tehtava_id ? "Tallennetaan…" : "Peru taksi"}
              </Nappi>
            )}
            {tt && (
              <div style={{ flexBasis: "100%", fontFamily: "'IBM Plex Mono',monospace", fontSize: 11, color: C.olive }}>
                {tt.mista_osoite} → {tt.mihin_osoite}
              </div>
            )}
          </div>
        );
      })}
      {hinnat && taksit.some((r) => r.arvio_eur == null) && (
        <p style={vihje}>Hinta-arvio puuttuu, koska tuotannolle ei ole asetettu taksihintoja.</p>
      )}
      {virhe && (
        <p style={{ color: C.rust, fontFamily: "'Archivo',sans-serif", fontSize: 12, fontWeight: 600, margin: "6px 0 0" }}>
          ⚠ Taksimerkinnän peruminen epäonnistui: {virhe}
        </p>
      )}
    </Kortti>
  );
}

function Skenaariot({ skenaariot }) {
  if (!skenaariot) return null;
  return (
    <Kortti otsikko="Montako kuskia kannattaa ottaa?" nro="€">
      {skenaariot.map((s) => (
        <div
          key={s.kuskeja_tarjolla}
          style={{ ...riviTyyli, fontFamily: "'IBM Plex Mono',monospace", fontSize: 13, fontWeight: 600 }}
        >
          <span>
            {s.kuskeja_tarjolla} tarjolla → {s.kuskeja_kaytossa} käytössä
          </span>
          <span style={{ marginLeft: "auto", fontWeight: 700, color: s.halvin ? C.orange : C.inkSolid }}>
            {s.ratkeaa ? `${Math.round(s.kustannus_eur)} €` : "ei ratkea"}
            {s.halvin ? "  ★ halvin" : ""}
          </span>
        </div>
      ))}
      <p style={vihje}>Sopimus-ensin-järjestys: kk-sopimus- ja päiväpalkkakuskit otetaan käyttöön ennen extroja.</p>
    </Kortti>
  );
}

// onKaytaEhdotus ja onTaksi puuttuvat, kun käyttäjä ei saa muokata (KUSKI):
// silloin korjausehdotus- ja taksinappeja ei näytetä.
export default function Tulos({ tulos, paiva, onKaytaEhdotus, onTaksi, laskee = false }) {
  const taksit = tulos.taksit ?? [];
  // Yövuoro: puolenyön jälkeiset ajat aikajanalla illan jälkeen.
  const t = (s) => tPaiva(s, paiva?.vuorokausi_vaihtuu);
  const kaikkiAjat = tulos.kuskit.flatMap((k) => k.keikat.flatMap((kk) => [t(kk.nouto_klo), t(kk.jatto_klo)]));
  const MIN = kaikkiAjat.length ? Math.max(0, Math.floor(Math.min(...kaikkiAjat) / 60) * 60 - 30) : 6 * 60;
  const MAX = kaikkiAjat.length ? Math.ceil(Math.max(...kaikkiAjat) / 60) * 60 + 30 : 21 * 60;
  const W = MAX - MIN;
  const shuttlet = usePaivanShuttlet(paiva?.id, tulos.versio_id);
  const ahtaita = tulos.kuskit.reduce((n, k) => n + k.keikat.filter((kk) => kk.ahdas).length, 0);

  return (
    <div>
      <div style={{ fontFamily: "'Fraunces',serif", fontWeight: 900, fontSize: 30, marginBottom: 4 }}>
        {typeof tulos.kokonaiskustannus_eur === "number" && `+${Math.round(tulos.kokonaiskustannus_eur)} €`}
        <span style={{ fontFamily: "'Archivo',sans-serif", fontWeight: 600, fontSize: 12, marginLeft: 10, color: C.olive }}>
          {typeof tulos.kokonaiskustannus_eur === "number" && "päivän lisäkustannus · "}
          {tulos.kuskit.length} kuskia käytössä
          {!!taksit.length && ` · ${taksit.length} taksilla`}
          {ahtaita > 0 && ` · ${ahtaita} ${ahtaita === 1 ? "ahdas kyyti" : "ahdasta kyytiä"}`}
          {!!taksit.length && typeof tulos.taksit_eur === "number" && tulos.taksit_eur > 0 &&
            ` (sis. taksit ${Math.round(tulos.taksit_eur)} €)`}
        </span>
      </div>
      <div style={{ fontFamily: "'IBM Plex Mono',monospace", fontSize: 11, color: C.olive, marginBottom: 18 }}>
        versio {tulos.versio_nro}
        {tulos.tallennettu?.tunniste ? ` ${tulos.tallennettu.tunniste}` : ""} (id {tulos.versio_id})
        {tulos.tallennettu && (
          <>
            {" · "}tallennettu{" "}
            {new Date(tulos.tallennettu.luotu).toLocaleString("fi-FI", {
              day: "numeric",
              month: "numeric",
              hour: "2-digit",
              minute: "2-digit",
            })}
            {tulos.tallennettu.julkaistu ? " · julkaistu" : ""}
            {" · kuskikohtaiset kustannukset ja skenaariot näkyvät, kun optimoit uudelleen"}
          </>
        )}
      </div>

      <Sijoittamattomat
        sijoittamatta={tulos.sijoittamatta}
        versioId={tulos.versio_id}
        onKaytaEhdotus={onKaytaEhdotus}
        onTaksi={onTaksi}
        laskee={laskee}
      />

      {tulos.kuskit.map((k, i) => (
        <KuskinKortti key={k.paiva_kuski_id} kuski={k} nro={i + 1} MIN={MIN} W={W} t={t} shuttlet={shuttlet} />
      ))}

      <TaksiKortti taksit={taksit} taksitEur={tulos.taksit_eur} paiva={paiva} onTaksi={onTaksi} laskee={laskee} />

      <Skenaariot skenaariot={tulos.skenaariot} />
    </div>
  );
}
