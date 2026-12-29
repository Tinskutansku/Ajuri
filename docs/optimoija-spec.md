# AJURI — Optimoijaservicen speksi (v1)

Tämä dokumentti määrittelee reittioptimoinnin rajapinnan, logiikan ja reunaehdot.
Toteutus: Python + Google OR-Tools (pohja: `ajolista_optimoija.py`), FastAPI-service.
Tietomalli: `models.py` (SQLAlchemy 2.0). Skeemaa ei muuteta ilman erillistä päätöstä.

---

## 1. Endpoint

### POST /paivat/{paiva_id}/optimoi

Request body (kaikki kentät valinnaisia, oletukset alla):

```json
{
  "aikaraja_s": 15,
  "max_etuajassa_min": 30,
  "max_kyytiaika_lisa_min": 25,
  "nyt": null,
  "pohjaversio_id": null,
  "skenaariot": true
}
```

| Kenttä | Merkitys |
|---|---|
| `aikaraja_s` | OR-Tools-ratkaisijan hakuaika sekunteina |
| `max_etuajassa_min` | Kuinka paljon ennen deadlinea saa olla perillä (näyttelijää ei jätetä tunniksi odottamaan) |
| `max_kyytiaika_lisa_min` | Henkilön kyytiaika enintään suora ajoaika + tämä (kimppakyytien kiertelyvara) |
| `nyt` | `"HH:MM"` → päivänsisäinen uudelleenoptimointi tästä hetkestä. `null` = koko päivä. |
| `pohjaversio_id` | Versio, josta lukitut keikat luetaan reoptimoinnissa. `null` + `nyt` annettu → käytä uusinta julkaistua versiota. |
| `skenaariot` | Laske myös kuskimäärävertailu |

Vastaus luo aina uuden `ajolista_versio`-rivin ja palauttaa sen:

```json
{
  "versio_id": 3,
  "versio_nro": 3,
  "kokonaiskustannus_eur": 336.0,
  "kuskit": [
    {
      "paiva_kuski_id": 1,
      "nimi": "Tiina M.",
      "sopimus": "kuukausi",
      "vuoro_alku": "06:59",
      "vuoro_loppu": "14:32",
      "kesto_min": 453,
      "lisakustannus_eur": 0.0,
      "keikat": [
        {
          "keikka_id": 55,
          "tehtava_id": 12,
          "nimi": "Näyttelijä 1 (pääosa)",
          "nouto_klo": "06:59",
          "jatto_klo": "07:12",
          "mista": "Hotelli A", "mihin": "LOC1",
          "kuitattu": false, "lukittu": false
        }
      ]
    }
  ],
  "sijoittamatta": [
    {
      "tehtava_id": 14,
      "nimi": "Paluu: Näyttelijä 2 + 4",
      "syy": "aikaikkuna",
      "selite": "Kaikki autot varattuja 17:30–17:55, nouto ei ehdi ikkunaan"
    }
  ],
  "skenaariot": [
    { "kuskeja_tarjolla": 3, "kuskeja_kaytossa": 3, "kustannus_eur": 336.0, "ratkeaa": true, "halvin": true },
    { "kuskeja_tarjolla": 4, "kuskeja_kaytossa": 4, "kustannus_eur": 353.0, "ratkeaa": true, "halvin": false }
  ]
}
```

MVP on synkroninen. Rajapinta on kuitenkin muotoiltu versio-objektin ympärille,
jotta V2:ssa sama endpoint voi palauttaa heti `{"versio_id": N, "tila": "lasketaan"}`
ja UI pollaa — sopimus ei muutu.

---

## 2. Kustannusmalli

Työaika = ensimmäisestä noudosta viimeiseen jättöön (odottelu välissä lasketaan).
Kotimatkat eivät ole työaikaa. Tuntihinta: kuskin oma tai tuotannon oletus.

| Sopimus | Päivän lisäkustannus |
|---|---|
| `kuukausi` (37,5 h/vko) | 0 € ≤ 8 h asti (peruspalkka maksettu). Ylityöt: 8–10 h ×1,5 · yli 10 h ×2. Lisäksi viikkoylityö ×1,5, ks. alla. |
| `paiva` | 8 h × tuntihinta jos käytössä + ylityöt kuten yllä |
| `tunti` (extra) | max(4 h, toteuma) × tuntihinta, portaat 8 h / 10 h kuten yllä |

Optimoinnin tavoitefunktio = päivän lisäkustannus + pieni ajoaikatermi.
Käytännössä: sopimuskuskien tunnit täytetään ensin (ilmaisia 8 h asti),
ylitöitä vältetään, extra otetaan vain jos halvempi kuin ylityöt.
OR-Toolsissa: fixed cost per vehicle sopimuksen mukaan, span cost coefficient,
soft span upper bound 8 h (kuukausikuskilla min(8 h, viikkoa jäljellä), ks. alla)
+ kvadraattinen sakko 10 h (tarkka € lasketaan jälkikäteen).
Pehmeän rajan jälkeen minuutti maksaa haussa yhteensä noin ×1,5 tuntihinta
kaikilla sopimustyypeillä. (Ennen U2:ta kuukausikuskin 8–10 h maksoi haussa vain
1 snt/min, mikä korjattiin samalla.)

### Viikkosaldo (ROADMAP U2, Tanjan päätös issue #67 "A")

- **Keitä koskee:** vain `kuukausi`-sopimus. Päivä- ja tuntipalkkaisille ei viikkorajaa.
- **Viikosta jäljellä J** = 37,5 h − saman ISO-viikon *aiempien* kuvauspäivien tunnit
  (toteutunut vuoro, jos kirjattu, muuten julkaistun version suunniteltu vuoro).
  Laskenta on sama kuin työvuororaportissa (`app/services/viikkosaldo.py` kutsuu
  `tyovuororaportti.laske_tyovuororaportti`), myös yön yli menevillä päivillä (Y1).
  Vakio `VIIKKOTAVOITE_H = 37.5`, ei skeemamuutosta.
- **Pehmeä raja:** päivän 0–8 h osuus, joka ylittää J:n, on viikkoylityötä ×1,5.
  Päivän 8–10 h ja yli 10 h portaat pysyvät ennallaan, eikä samaa tuntia lasketa
  kahdesti. Ajolista ei koskaan jää tyhjäksi viikkorajan takia.
- **Haku:** kuukausikuskin pehmeä span-raja on min(8 h, J), hinta ×1,5 tuntihinta.
  Kova 13 h katto ja 10 h:n kvadraattinen sakko ennallaan. Bufferit vain aikadimensiossa.
- **Sama logiikka** optimoinnissa, reoptimoinnissa, skenaariovertailussa ja
  korjausehdotuksissa (R): kaikki saavat J:n `KuskiRow.viikkoa_jaljella_min`-kentässä,
  ja tarkka € lasketaan `kustannus.lisakustannus_eur(..., viikkoa_jaljella_min)`.
- **Vastaus:** `kuskit[].viikkoa_jaljella_h` (J ennen tätä päivää) ja
  `kuskit[].viikkoylityo_h` (tämän päivän viikkoylityö). Muille kuin kuukausikuskeille
  `null`. Piilotettu KUSKI-roolilta kuten kustannukset.
- **Vanhentuminen (S2):** aiemman päivän tuntikirjaus ei vanhenna myöhempien päivien
  julkaistua ajolistaa. Uusi optimointi käyttää aina ajantasaista saldoa.

---

## 3. Rajoitteet (kovat)

1. Perillä `perilla_viimeistaan` mennessä, aikaisintaan `perilla_viimeistaan - max_etuajassa_min` (tai tehtävän oma `perilla_aikaisintaan`)
2. Nouto ikkunassa `[nouto_aikaisintaan, nouto_viimeistaan]` jos annettu
3. Henkilön kyytiaika ≤ suora ajoaika + `max_kyytiaika_lisa_min` (vain jos `henkiloita > 0`)
4. Auton **mukavuuspaikat** = kapasiteetti. `max_paikat` vain koordinaattorin luvalla, ks. "Ahdas kyyti" alla
5. `yksin`-lipulla merkittyä ei yhdistetä kimppakyytiin
6. `lukittu_kuski_id` → tehtävä vain tälle kuskille
7. Kuskin vuoro alkaa aikaisintaan `vuoro_aikaisintaan`, päättyy viimeistään `vuoro_viimeistaan` (jos annettu); kova katto 13 h
8. Nouto ja jättö samalla autolla, nouto ennen jättöä

**Sijoittamatta jättäminen.** Jokainen rajoite koskee vain sijoitettua
tehtävää: jos tehtävä ei mahdu (ylikuorma, liian iso ryhmä, lukittu kuski
ei tarjolla tai ei ehdi), se jää sijoittamatta ja muut sijoittuvat
normaalisti. Siksi paikkamäärä (kohta 4) ja `yksin` (kohta 5) ovat kaksi
erillistä kapasiteettidimensiota, joissa kysyntä on sama kaikille autoille,
ja lukitus sallii arvon "ei autoa" (issue #66).

**Ahdas kyyti (ROADMAP V2, Tanjan päätös issue #72 "A").** Kun
koordinaattori on sallinut päivän kuskille ahtaan kyydin
(`paiva_kuski.ahdas_sallittu`) ja auton `max_paikat` > `mukavuuspaikat`,
auton kova kapasiteetti on `max_paikat`. Mukavuuspaikkojen ylitys on
pehmeä yläraja: jokainen ylimääräinen henkilö maksaa haussa
`AHDAS_SAKKO_SNT` (10 €) jokaisessa reitin pisteessä, jossa auto on ahdas.
Sakko ohjaa optimoijan ahtamaan auton vain siihen keikkaan, joka ei muuten
mahdu, eikä koko päiväksi. Se on hakua ohjaava eikä näy ajolistan
kustannuksessa. Toteutus: OR-Toolsin pehmeä yläraja on solmukohtainen,
joten luvallisen auton Seats-kertymä alkaa arvosta
`AHDAS_POHJA - mukavuuspaikat` ja kaikissa tehtäväsolmuissa on pehmeä raja
`AHDAS_POHJA`. Muut autot alkavat nollasta eivätkä yllä rajaan. Ilman yhtään
lupaa malli on sama kuin ennen V2:ta. Auto, jonka `max_paikat` ≤
`mukavuuspaikat` (vanhat ristiriitaiset rivit), käyttää aina mukavuuspaikkoja.
Luvan muutos vanhentaa julkaistun ajolistan (S2).

**Shuttle-valmiusikkuna (ROADMAP W2, Tanjan päätös issue #84 "A").**
Shuttle on tehtävä tyypillä `shuttle`: kuski ajaa lenkkiä päätepisteiden
välillä (esim. basecamp ↔ LOC 1 klo 6–10). Optimoijalle se on kiinteä,
kuskille lukittu keikka olemassa olevilla mekanismeilla: nouto tasan
`nouto_aikaisintaan` (alku) lähtöpisteessä, perillä tasan
`perilla_viimeistaan` (loppu) loppupisteessä, `lukittu_kuski_id`, `yksin`
ja 0 henkilöä. "Yksin"-dimensio estää muut keikat ikkunan sisällä, ja
ikkunan jälkeen kuski jatkaa loppupisteestä. Vuoro on ensimmäinen nouto →
viimeinen jättö, joten shuttle lasketaan työaikaan, kustannukseen,
työvuororaporttiin ja viikkosaldoon. Ainoa ero tavalliseen tehtävään:
shuttlen pudottaminen maksaa haussa `SHUTTLE_PUDOTUS_SAKKO_SNT` (100 ×
tavallinen), jotta optimoija ei luovu shuttlesta toisen keikan hyväksi.
Tallennus täydentää ikkunan kiinteäksi (`nouto_viimeistaan` = alku,
`perilla_aikaisintaan` = loppu) ja vaatii lukitun kuskin, alun, lopun ja
0 henkilöä (muuten 422). Korjausehdotukset (R) ja taksi (T) ohittavat
shuttlen. Shuttlen muutos vanhentaa julkaistun ajolistan (S2) kuten
tehtävän muutos.

**Yön yli menevä kuvauspäivä.** Kaikki ajat ovat minuutteja kuvauspäivän
alusta. Jos päivälle on asetettu `vuorokausi_vaihtuu` (enintään 06:00),
sitä aiemmat kellonajat kuuluvat seuraavaan vuorokauteen: vaihto 05:00 →
02:00 on 26:00. Aika-akseli on 30 h. Muunnos tehdään ennen optimoijaa
(`app/services/vuorokausi.py`), joten rajoitteet ja kustannukset ovat samat.
Myös reoptimoinnin `nyt` tulkitaan samoin.

## 4. Uudelleenoptimointi päivän aikana (`nyt` annettu)

1. Lue pohjaversio (`pohjaversio_id` tai uusin julkaistu)
2. **Lukitut keikat** = `kuitattu = true` TAI `nouto_klo < nyt` → kopioidaan uuteen versioon sellaisinaan
3. Kuskin lähtötila optimoinnille = viimeisen lukitun keikan jättöpaikka ja -aika
4. Loput tehtävät ratkaistaan vapaasti
5. **Stabiliteettisakko**: pieni kustannus siitä, että tehtävä vaihtaa kuskia pohjaversioon
   nähden → pieni muutos ei mylläisi koko loppupäivää

## 5. Sijoittamattomien syyanalyysi

Kun ratkaisija pudottaa tehtävän (disjunktio), ajetaan jälkianalyysi:
kokeile tehtävää yksinään jokaista tarjolla olevaa kuskia vasten ja kirjaa
ensimmäinen estävä rajoite.

Syykoodit:
- `aikaikkuna` — kukaan ei ehdi ikkunaan
- `kapasiteetti` — henkilömäärä ei mahdu mihinkään autoon
- `lukituskonflikti` — lukittu kuski ei tarjolla / ei ehdi
- `ei_kuskia` — ei yhtään kuskia tarjolla ko. aikaan
- `shuttle_ei_mahdu` — shuttlen kuski ei ole tarjolla, shuttle ei mahdu
  kuskin vuoroon tai kuskin lukittu keikka osuu päälle (W2). Ei taksi- eikä
  korjausehdotusta.

Jokaiseen liitetään ihmisluettava `selite`.

## 6. Ajoaikamatriisi ja välimuisti

- Uusi taulu `matka`: `(mista_lat, mista_lon, mihin_lat, mihin_lon)` pyöristettynä
  4 desimaaliin (≈10 m) → `ajoaika_s`, `matka_m`, `haettu` (timestamp), `lahde`
- Optimoija kysyy ensin välimuistista; puuttuvat parit haetaan reititys-API:sta
  yhtenä matriisikutsuna ja tallennetaan
- Reitityslähde MVP: OSRM (julkinen palvelin) tai OpenRouteService (ilmainen avain).
  Abstrahoi `RouterClient`-rajapinnan taakse → Google Distance Matrix vaihdettavissa.
- Ruuhkat MVP:ssä kertoimella (esim. klo 6–9 noudot ×1,2), ei liikennedataa
- Geokoodaus (osoite → lat/lon) tehdään kun henkilö/lokaatio tallennetaan,
  EI optimoinnin aikana

## 7. Ei MVP:ssä (V2-lista)

- Korjausehdotukset sijoittamattomille ("ota Kalle käyttöön, +88 €")
- ~~Max-paikkojen käyttö hyväksynnällä~~ → ROADMAP V2 (kohta 3 "Ahdas kyyti")
- Shuttle-valmiusikkunat (kuski varattuna loop-ajoon aikaikkunassa)
- Viikkosaldo optimointirajoitteena
- Asynkroninen optimointi + pollaus
- Osastoautot hätävarakapasiteettina
