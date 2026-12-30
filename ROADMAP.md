# ROADMAP — yöajojen tehtävälista

Claude ottaa ylimmän kohdan, jonka tila on `[ ]`. Tanja hyväksyy tämän
listan etukäteen. Järjestyksen tai sisällön muutos tehdään muokkaamalla
tätä tiedostoa. Tarkemmat taustat ovat `docs/tuotekartta.md`:ssä.

Jos kohdassa on rivi **Esihyväksytty**, siinä luetellut asiat saa tehdä
kysymättä tässä kohdassa, vaikka ne ovat CLAUDE.md:n "Pysähdy ja kysy"
-listalla. Kaikki muu listan asia vaatii edelleen päätöksen.

Tilat
- `[ ]` tekemättä
- `[PR #n]` PR auki, odottaa mergeä
- `[odottaa päätöstä #n]` poikkeama, ks. PR tai issue
- `[x]` mergetty

---

## Valmiit (5.–13.11.2026)

G1 Pohjatiedot · G2 Tehtävät · H1+H2 osoite-ehdotukset (Photon) ·
I1 tulostusversio · I2 kuski pois pelistä · J1+J2 versiodiffi ·
503-virhe tietokantakatkoon · `GET /` · kenttäotsikot Rekisteriin ·
optimointi muistaa tuloksen · seedin kyydit generoiduiksi ·
optimointi omassa prosessissaan (#12, #13) · käynnistysnappi (#4–#11)

Tarkat kuvaukset ovat git-historiassa ja PR:issä.

---

## Vaihe K — Kirjautuminen (roolit oikeasti voimaan)

Nyt rooli luetaan `X-Rooli`-otsakkeesta, jonka kuka tahansa voi asettaa
(`app/rooli.py`: "EI TURVAOMINAISUUS"). Tämä vaihe on edellytys sille,
että kukaan muu kuin Tanja käyttää sovellusta.

**Esihyväksytty koko vaiheelle (Tanja 13.11.):** riippuvuudet `PyJWT` ja
`argon2-cffi`; `kayttaja`-taulun laajennus (salasana-hash, aktiivinen,
viimeksi kirjautunut) ja sen Alembic-migraatio; roolin lukeminen tokenista
`X-Rooli`-otsakkeen sijaan. Roolikohtainen kenttien näkyvyys
(`response_filter.py`) pysyy ennallaan.

### K1 `[x]` Backend: kirjautuminen ja token
- `kayttaja`-tauluun `salasana_hash` (argon2), `aktiivinen`,
  `viimeksi_kirjautunut` + migraatio
- `POST /auth/kirjaudu` (email + salasana) → JWT (HS256, voimassa 12 h,
  sisältää käyttäjä-id:n, roolin ja tuotanto-id:n). Väärä tunnus tai
  salasana → aina sama 401-viesti (ei paljasteta kumpi oli väärin).
- `GET /auth/mina` → kirjautunut käyttäjä ilman hashia
- `JWT_SECRET` ympäristömuuttujasta. Kehityksessä (`AJURI_YMPARISTO=dev`)
  saa olla oletus, muuten puuttuva salaisuus kaataa käynnistyksen.
- Komentorivityökalu ensimmäisen käyttäjän luontiin:
  `python -m app.luo_kayttaja --email ... --rooli tuotanto` (kysyy salasanan)
- Seed luo demokäyttäjät (tuotanto, koordi, kuski) tunnetuilla
  demosalasanoilla, jotka kerrotaan README:ssä
- **Valmis kun:** testit kirjautumiselle (oikea, väärä salasana, tuntematon
  email, passivoitu käyttäjä), token-sisällölle ja migraatiolle (CI:n
  `alembic check`)

### K2 `[x]` Backend: kaikki reitit vaativat kirjautumisen
- `nykyinen_rooli` lukee roolin tokenista (kutsupaikat eivät muutu, ks.
  `app/rooli.py`:n ohje). `X-Rooli` poistuu.
- Kaikki reitit vaativat voimassa olevan tokenin, paitsi `GET /`,
  `GET /health`, `POST /auth/kirjaudu` ja kehityksessä `/docs`
- Puuttuva tai vanhentunut token → 401, väärä rooli muokkaukseen → 403
  (KUSKI ei saa muokata mitään)
- Käyttäjä näkee vain oman tuotantonsa datan (`tuotanto_id` tokenista)
- `tests/conftest.py`: `client` kirjautuu oletuksena TUOTANTO-roolilla,
  ja testeille apufixturet muille rooleille
- **Valmis kun:** testi jokaiselle reitille ilman tokenia (401), KUSKI-
  muokkaukselle (403) ja toisen tuotannon datalle (404). Kaikki vanhat testit
  menevät läpi kirjautuneena.
- Päätetty (Tanja 15.11., PR #25, vaihtoehto A): `POST /tuotannot` → 403
  kaikille; uusi tuotanto luodaan `python -m app.luo_kayttaja --uusi-tuotanto`

### K3 `[x]` Frontend: kirjautumissivu
- Kirjautumissivu (email, salasana, näkyvät kenttäotsikot), uloskirjautuminen
  yläpalkista, kirjautuneen nimi ja rooli näkyviin
- Token muistiin ja `sessionStorage`en (ei `localStorage`: välilehden
  sulkeminen kirjaa ulos). `api.js` lisää `Authorization`-otsakkeen.
- 401 → takaisin kirjautumissivulle viestillä "Istunto vanheni"
- KUSKI-roolille piilotetaan muokkausnapit (backend estää ne joka tapauksessa)
- **Valmis kun:** lint + build läpi, kuvakaappaukset kirjautumissivusta
  leveänä ja mobiilina

## Vaihe L — Kovennukset

Tanja kävi 16.11. läpi listan "15 tapaa, joilla sovellus hakkeroidaan"
AJURIa vasten. Löydökset on lisätty tähän vaiheeseen sekä kohtaan O1.

**Esihyväksytty (Tanja 13.11. ja 16.11.):** riippuvuus `slowapi`;
CI-muutos L4:n haavoittuvuusskannausta varten (vain se).

### L0 `[x]` Tietokannan ja backendin portit vain omalle koneelle
Tehty Tanjan kanssa 16.11. `docker-compose.yml` sitoo portit 5433 ja 8000
osoitteeseen `127.0.0.1`. Aiemmin PostgreSQL (salasana `ajuri`) näkyi
koneen kaikkiin verkkoliitäntöihin.

### L1 `[x]` Tuotantoasetukset ja turvallinen oletus
- `AJURI_YMPARISTO` = `dev` | `prod`. Prodissa käynnistys kaatuu selkeään
  virheeseen, jos `JWT_SECRET` puuttuu tai on lyhyt, tai jos tietokannan
  salasana on `ajuri`.
- Prodissa: `/docs` ja `/openapi.json` pois, CORS vain `CORS_ORIGINS`-
  muuttujan osoitteet, virhevastauksissa ei tracebackeja eikä SQL:ää
- Turvaotsakkeet (`X-Content-Type-Options`, `Referrer-Policy`,
  `X-Frame-Options`)
- **Valmis kun:** testit prod-asetusten tarkistuksille ja otsakkeille

### L2 `[x]` Pyyntörajoitukset
- `POST /auth/kirjaudu`: esim. 5 yritystä / min / IP → 429
- `GET /osoitteet/ehdota`: esim. 60 / min / käyttäjä (Photonin
  reilun käytön periaate)
- `POST /paivat/{id}/optimoi`: esim. 6 / min / käyttäjä. Yksi kutsu
  varaa työprosessin noin minuutiksi, joten toistuvat kutsut eri päiville
  voisivat tukkia laskennan kaikilta. Saman päivän päällekkäisyys on jo
  estetty (409).
- Rajoitus lasketaan kirjautuneen käyttäjän mukaan, ja kirjautumisessa
  IP-osoitteen mukaan. Kerro PR:ssä, miten IP luetaan Renderin
  välityspalvelimen takaa.
- **Valmis kun:** testit 429-rajoille

### L3 `[x]` Syötteiden rajat
- Tarkista, että kaikilla merkkijonokentillä on `max_length` ja numeroilla
  järkevät rajat (esim. henkilömäärä, aikaraja). Lisää puuttuvat.
- Erityisesti `OptimointiPyynto.aikaraja_s`: yläraja, esim. 60 s. Nyt
  asiakas voi pyytää kuinka pitkän ratkaisun tahansa.
- Ei negatiivisia määriä, hintoja eikä bufferiaikoja
- **Valmis kun:** testit liian pitkille ja negatiivisille arvoille (422)

### L4 `[x]` Riippuvuuksien haavoittuvuusskannaus CI:hin
- Uusi CI-job: `pip-audit -r requirements.txt` ja frontissa
  `npm audit --audit-level=high --omit=dev`
- Job ei aluksi ole pakollinen tarkistus (Tanja lisää sen branch
  protectioniin itse, jos haluaa), jotta uusi haavoittuvuustieto ei estä
  kaikkia mergejä yhdessä yössä
- Jos skannaus löytää haavoittuvuuden nyt, korjaa päivittämällä riippuvuus
  (versiopäivitys on esihyväksytty vain tähän kohtaan), tai kerro PR:ssä,
  miksi päivitys ei onnistu
- **Valmis kun:** job ajautuu PR:ssä ja tulos näkyy

### L5 `[x]` Tunnusten sulkeminen ja salasanan vaihto
Tanjan pyyntö 22.12. tietoturvatarkistuksen jälkeen: poistettu kuski pääsi
yhä kirjautumaan, eikä salasanaa voinut vaihtaa.
- Rekisteristä poistetun kuskin tunnus lakkaa toimimasta heti
- `POST /auth/salasana` + "Vaihda salasana" yläpalkissa, kaikille rooleille.
  Vaihto katkaisee käyttäjän muut istunnot.
- `python -m app.hallitse_kayttajaa`: sulje, avaa, vaihda salasana
- **Valmis kun:** testit sulkemiselle, vaihdolle ja vanhojen istuntojen
  katkeamiselle

## Vaihe M — Julkaisu demoksi (portfolio)

**Esihyväksytty (Tanja 13.11.):** deploy-asetukset (Render-blueprint,
ympäristömuuttujat, käynnistyskomennot). Tanja luo itse tilin ja asettaa
salaisuudet; Claude ei koske niihin.

### M1 `[x]` Render-julkaisu
- **Tila 22.12.2026:** asetukset ja ohje ovat valmiit, mutta demoa ei ole
  vielä julkaistu. Tanja julkaisee itse myöhemmin, ei yöajon tehtävä.
- `render.yaml`: backend (Docker), frontend (static site), Render Postgres
- Backend ajaa `alembic upgrade head` ennen käynnistystä
- `VITE_API_BASE` frontin buildiin, `CORS_ORIGINS` backendille
- `docs/julkaisu.md`: Tanjan askeleet (tili, blueprint, salaisuudet,
  demodatan seed), ja tieto ilmaisen tason rajoista (uniminen, tietokannan
  vanheneminen)
- Julkinen OSRM-demopalvelin ja Photon kelpaavat demoon. Rajat
  kirjataan dokumenttiin.
- **Valmis kun:** CI buildaa tuotantoversion, ja ohjeen mukaan julkaisu
  onnistuu (Tanja testaa)

### M2 `[x]` Demotila
- Kirjautumissivulla prodissa "Kokeile demoa" -napit (tuotanto / kuski),
  vain jos `DEMO=true`
- Demodata palautetaan seedillä (komento tai yöllinen ajo, ks. Renderin
  rajat). Kerro PR:ssä, mikä vaihtoehto on käytettävissä ilmaiseksi.
- **Valmis kun:** testi demokirjautumiselle, ja ilman `DEMO=true` napit
  eivät näy

### M3 `[x]` README ja arkkitehtuurikuvaus
- README: mikä AJURI on, kuvakaappaukset, demo-linkki, teknologiat,
  käynnistys
- `docs/arkkitehtuuri.md`: kerrokset, optimointiputki (Mermaid-kaavio),
  keskeiset ratkaisut ja niiden syyt (abstraktiot, prosessipooli ja GIL,
  versiointi, soft delete, Photon vs. Nominatim)
- **Valmis kun:** Mermaid renderöityy GitHubissa ja linkit toimivat

## Vaihe N — Kuskin mobiilinäkymä (V2 #1)

**Esihyväksytty (Tanja 13.11.):** roolinäkyvyyden muutos niin, että KUSKI
näkee vain omat keikkansa.

### N1 `[x]` Backend: kuski näkee vain omat keikkansa
- KUSKI-roolin token → `kuski_id` → vain hänen keikkansa julkaistusta
  versiosta. Muiden kuskien keikat ja kustannukset eivät näy.
- **Valmis kun:** testit, ettei KUSKI saa toisen kuskin keikkoja millään
  reitillä

### N2 `[x]` Frontend: kuskin päivänäkymä puhelimelle
- KUSKI kirjautuu → näkee oman päivänsä: keikat aikajärjestyksessä,
  nouto-osoite karttalinkkinä, kyytiläiset ja puhelinnumerot
- Suunniteltu ensisijaisesti puhelimelle (iso teksti, isot napit)
- **Valmis kun:** lint + build, kuvakaappaus mobiilileveydellä

### N3 `[x]` "Kyydissä" / "Perillä" -kuittaukset
- Keikalle tila (odottaa / kyydissä / perillä) ja aikaleimat
- Tämä vaatii keikka-tauluun uusia sarakkeita, eli tietokantamuutoksen,
  jota ei ole esihyväksytty. Avaa ensin `needs-decision`-issue, jossa on
  ehdotettu skeema.
- Päätetty (Tanja 27.11., issue #38, vaihtoehto A): `tila`, `kyydissa_klo`
  ja `perilla_klo` keikka-tauluun. KUSKI saa kuitata oman keikkansa
  (`POST /keikat/{id}/tila`) vain eteenpäin; koordi ja tuotanto voivat perua.

## Vaihe O — Excel-tuonti rekisteriin (V2 #2)

**Esihyväksytty (Tanja 13.11.):** riippuvuus `openpyxl`.

### O1 `[x]` Backend: tuonti esikatselulla
- `POST /tuotannot/{id}/tuonti/esikatselu` (xlsx) → rivit tulkittuina,
  virheet riveittäin, tunnistetut sarakkeet
- `POST /tuotannot/{id}/tuonti` vahvistaa ja tallentaa (osoitteet
  geokoodataan normaalisti)
- Rajat: tiedostokoko (esim. 2 Mt), rivimäärä (esim. 500)
- Tiedoston todellinen tyyppi tarkistetaan sisällöstä eikä päätteestä
  (xlsx on zip: tarkista zip-rakenne ja `[Content_Types].xml`)
- Suoja zip-pommia vastaan: purettu koko ja tiedostomäärä rajattu ennen
  kuin openpyxl lukee tiedoston. Kaavoja ei suoriteta, vain arvot luetaan
  (`data_only=True`).
- Tuotu teksti tallennetaan tekstinä. Jos joskus tehdään Excel-vienti,
  `=`-, `+`-, `-`- ja `@`-alkuiset solut pitää escapettaa (CSV/Excel-injektio).
- **Valmis kun:** testit esimerkkitiedostoilla (`tests/data/`), myös
  rikkinäinen tiedosto, puuttuvat sarakkeet, `.xlsx`-päätteinen muu tiedosto
  ja zip-pommi

### O2 `[x]` Frontend: tuonti Rekisteriin
- "Tuo Excelistä" → esikatselutaulukko → vahvista
- Ladattava pohjatiedosto oikeilla sarakkeilla
- **Valmis kun:** lint + build, ohje kokeiluun pohjatiedostolla

## Vaihe P — Tietosuoja ennen pilottia

Rekisterissä on oikeiden ihmisten nimiä, osoitteita ja puhelinnumeroita,
ja soft delete säilyttää ne pysyvästi. Tietosuoja-asetuksen säilytyksen
rajoittamisen periaate vaatii, että tiedot säilytetään vain niin kauan
kuin niitä tarvitaan. Ennen kuin AJURIa käytetään
oikealla tuotannolla, pitää olla tapa poistaa henkilötiedot pyynnöstä ja
tuotannon päätyttyä. Tanja päätti 29.11., että tämä tehdään ennen muita
ominaisuuksia.

### P0 `[x]` README ja tuotekartta ajan tasalle
- README:n "Tilanne ja jatkokehitys": N3 ja O1–O2 valmiiksi, seuraavaksi
  tämän ROADMAPin vaiheet P–T. Lisää README:hen lyhyt kuvaus kuittauksista
  ja Excel-tuonnin frontista, sekä kuvakaappaukset niistä
  (`docs/kuvakaappaukset/`).
- `docs/tuotekartta.md`:n alun tilannekuvaus vastaamaan nykytilaa
- **Valmis kun:** linkit ja kuvat toimivat GitHubissa

### Päätökset (Tanja 29.11.)

- **Säilytysaika 90 päivää** tuotannon viimeisestä kuvauspäivästä
- **AJURIn työvuororaportti (vaihe Q) on tuotannon virallinen
  työaikakirjanpito.** Työaikalain mukaan se säilytetään kanneajan loppuun
  eli kaksi vuotta sen kalenterivuoden lopusta, jolloin saatava syntyi.
  Poisto-oikeus ei koske lakisääteisesti säilytettävää tietoa.
- **Anonymisointi ajetaan komennolla**, ei ajastettuna. Sovellus muistuttaa,
  kun komento pitää ajaa.
- Anonymisointi on aitoa: tieto ylikirjoitetaan, ei vain piiloteta.
  Rivit säilyvät, jotta vanhat ajolistat ja kustannukset pysyvät ehjinä.

| Kenen tiedot | Pyynnöstä | 90 pv viimeisen kuvauspäivän jälkeen | Kanneajan jälkeen |
|---|---|---|---|
| Henkilö (cast, crew) | kaikki heti | kaikki | – |
| Kuski | osoite, koordinaatit ja puhelin heti; nimi ja tunnit jäävät | osoite, koordinaatit ja puhelin | nimi ja loputkin |
| Käyttäjätunnus | poisto tai passivointi + email ylikirjoitetaan | sama | – |

"Kaikki" = nimi, rooli/titteli, puhelin, osoite, koordinaatit, huomiot.
Lisäksi geokoodausvälimuistista poistetaan osoiterivit, joita mikään
anonymisoimaton rivi ei enää käytä.

### P1 `[x]` Kartoitus (`docs/tietosuoja.md`)
- Mitä henkilötietoja on missä taulussa ja kentässä (myös `kayttaja`,
  geokoodausvälimuisti, matka-välimuisti, keikkojen tiedot versioissa,
  lokit), kuka ne näkee roolin mukaan ja mihin niitä käytetään
- Yllä olevat päätökset ja taulukko kirjataan dokumenttiin. Lisäksi
  luettelo kentistä, jotka P2 ylikirjoittaa, ja mitä niihin kirjoitetaan
  (esim. nimi → "Poistettu henkilö #12", osoite ja koordinaatit → NULL).
- Jos P2 vaatii skeemamuutoksen (esim. `anonymisoitu_klo`-sarake), kirjaa
  ehdotus dokumenttiin ja avaa `needs-decision`-issue. Jos ei vaadi, issueta
  ei tarvita.
- **Valmis kun:** dokumentti PR:nä

### P1b `[x]` KUSKI näkee vain omien kyytiläistensä tiedot
P1-kartoitus löysi: `GET /henkilot` ja `GET /kuskit` palauttavat
KUSKI-roolille kaikkien henkilöiden ja kuskien puhelinnumerot ja
kotiosoitteet. N1 rajasi vain versiot ja keikat.

**Esihyväksytty (Tanja 1.12., PR #47, päätös 3A):** roolinäkyvyyden
muutos (`app/omistus.py`, `app/response_filter.py`) tämän kohdan
mukaisesti.

- KUSKI näkee henkilöistä vain ne, jotka ovat hänen omissa keikoissaan
  julkaistuissa versioissa. Muut henkilöt → 404 (kuten N1:ssä).
- KUSKI näkee kuskeista oman rivinsä kokonaan, muista vain id:n ja nimen
  (ei puhelinta, kotiosoitetta eikä koordinaatteja).
- Sama rajaus tehtäviin (`GET /tehtavat`: vain omien keikkojen tehtävät)
  ja päivän henkilöihin (`GET /paiva-henkilot`: vain omat kyytiläiset),
  koska niissäkin on osoitteet ja huomiot.
- Kuskin päivänäkymä (`frontend/src/KuskinPaiva.jsx`) toimii rajatulla
  datalla: kyytiläisten nimet ja puhelinnumerot näkyvät edelleen.
- API-sopimus ei muutu TUOTANTO- ja KOORDI-rooleille.
- **Valmis kun:** testit jokaiselle rajatulle reitille (oma kyytiläinen
  näkyy, muu ei; toisen kuskin puhelin ja osoite eivät näy), lint + build,
  ohje kokeiluun demokuskilla

### P2 Anonymisointi ja muistutus
Jaettu 4.12. kahteen osaan (yksi kohta = yksi PR): **P2a** komento ja
**P2b** muistutus. Alla oleva kuvaus koskee molempia.
**Päätetty (Tanja 1.12., PR #47):**
- **1B:** 90 päivää lasketaan vain tuotannon `paattyy`-päivästä. Jos sitä
  ei ole asetettu, tuotannon tiedot eivät erääny, ja muistutus kehottaa
  asettamaan päättymispäivän.
- **2A:** 90 päivän kohdalla tyhjennetään myös tuotannon vapaat tekstit
  (päivien huomiot, versioiden kommentit, tehtävien huomiot) ja poistetaan
  matka-välimuistin rivit, joiden piste on anonymisoidun osoitteen
  koordinaatti eikä mikään muu rivi käytä sitä. Pyynnöstä tehtävässä
  anonymisoinnissa vain henkilön omat tehtävät.
- Kentät ja arvot: `docs/tietosuoja.md` kohta 4. Skeemamuutosta ei tarvita.

- **P2a `[x]`** Komento `python -m app.anonymisoi`:
  - `--henkilo-id N` / `--kuski-id N`: pyynnöstä, taulukon mukaan
  - `--erääntyneet`: kaikki, joiden 90 päivää tai kanneaika on täynnä
  - `--kuiva-ajo` oletuksena: listaa mitä tehtäisiin. Varsinainen ajo
    vaatii `--vahvista`.
  - Tulostaa yhteenvedon (montako henkilöä, kuskia, käyttäjää)
- **P2b `[x]`** **Muistutus:**
  - `GET /tietosuoja/eraantyneet` (TUOTANTO, KOORDI) → montako odottaa
    anonymisointia ja milloin seuraava erääntyy
  - Frontissa TUOTANTO- ja KOORDI-roolille keltainen palkki, kun jotain on
    erääntynyt: "N henkilön tiedot ovat yli 90 päivää vanhoja. Aja
    anonymisointi (ohje)". Linkki README:n ohjeeseen.
  - Sama tieto lokiin varoituksena sovelluksen käynnistyessä
- Rajaus: P2 ei tee ajastettua ajoa eikä API-reittiä anonymisoinnin
  käynnistämiseen (päätös: komento)
- **Valmis kun:** testit
  - pyyntö- ja eräpäiväanonymisointi henkilölle ja kuskille taulukon mukaan
  - kuskin tunnit ja nimi säilyvät kanneajan, osoite ja puhelin eivät
  - vanha ajolista, versiodiffi ja tulostusversio avautuvat yhä
  - henkilötieto ei näy missään reitissä anonymisoinnin jälkeen
  - geokoodausvälimuisti ei paljasta osoitetta
  - kuiva-ajo ei muuta mitään
  - muistutusreitti: oikea määrä, KUSKI 403
  - tuotanto ilman `paattyy`-päivää ei erääny, ja muistutus kertoo sen
  - vapaat tekstit tyhjenevät ja matka-välimuistin rivit poistuvat 90 pv
    kohdalla, mutta lokaatioiden pisteet jäävät
  - lint + build, ohje kokeiluun

### P3 `[x]` Tietosuojaseloste ja käyttöohje
- `docs/tietosuojaseloste-pohja.md`: pohja, jonka tuotanto täyttää
  (rekisterinpitäjä = tuotantoyhtiö, AJURI käsittelijänä). Merkitse
  selvästi pohjaksi, ei juridiseksi neuvoksi.
- Kirjautumissivulle linkki tietosuojaselosteeseen (osoite
  ympäristömuuttujasta, ei linkkiä jos muuttujaa ei ole)
- **Valmis kun:** lint + build, ohje kokeiluun

### P4 `[x]` Kolme tietosuoja-aukkoa
Tanjan pyyntö 22.12. datakartoituksen jälkeen.
- Osoite tai koordinaatti ei päädy lokiin, kun Nominatim, Photon tai OSRM
  vastaa virheellä
- Anonymisointi poistaa välimuisteista kaikki käyttämättömät osoitteet, myös
  ennen anonymisointia vaihdetut
- KUSKI ei näe tuotannon oletustuntihintaa, taksihintoja eikä version
  kommenttia (roolinäkyvyyden muutos, Tanja hyväksyi 22.12.)
- **Valmis kun:** testit kaikille kolmelle

### P5 `[x]` Datakartta
Tanjan pyyntö 22.12.: yhden sivun yleiskuva `docs/tietosuoja.md`:n alkuun.
- Mitä tietoa, missä, kuka näkee, kuinka kauan, luokitus ja mitä lähtee
  ulkoisiin palveluihin
- **Valmis kun:** kartta on dokumentissa ja vastaa koodia

## Vaihe Q — Työvuororaportti (V2 #4)

Kuskien vuorot ja viikkosaldo (37,5 h/vko) TP:n tarkistukseen ja
vuoroilmoituksiin. Data on jo olemassa: julkaistujen versioiden keikat ja
`paiva_kuski.toteutunut_alku/loppu`. Ei skeemamuutosta.

Raportti on tuotannon virallinen työaikakirjanpito (Tanja 29.11.), joten
siinä pitää näkyä tehdyt tunnit sekä lisä- ja ylityötunnit eriteltyinä,
ja kuskin tunnit säilyvät anonymisoinnissa kanneajan loppuun (ks. P).

Excel-vienti tehdään `openpyxl`:llä, joka on jo riippuvuutena (O1), joten
uutta riippuvuutta ei tarvita.

### Q1 `[x]` Backend: raportti ja Excel-vienti
- `GET /tuotannot/{id}/tyovuororaportti?alku=...&loppu=...` → per kuski ja
  päivä: suunniteltu vuoro julkaistusta versiosta, toteutunut vuoro jos
  kirjattu, tunnit, ylityöportaat (8–10 h, yli 10 h) ja viikkosaldo
  ISO-viikoittain verrattuna 37,5 tuntiin. Käytä `kustannus.py`:n
  porraslogiikkaa, älä kopioi sitä.
- Sama Excelinä (`?muoto=xlsx`). **Escapettaa** `=`-, `+`-, `-`- ja
  `@`-alkuiset tekstisolut (CSV/Excel-injektio, ks. O1).
- Päivä ilman julkaistua versiota näkyy raportissa merkinnällä, ei laskettuna
- Aikaväli enintään esim. 62 päivää (422)
- KUSKI: 403 (kuskin omasta raportista päätetään myöhemmin)
- **Valmis kun:** testit tunneille, porraslaskennalle, viikon vaihtumiselle,
  toteutunut vs. suunniteltu, Excel-sisällölle ja injektio-escapetukselle

### Q2 `[x]` Frontend: raportti ja toteutuneiden aikojen kirjaus
- Pohjatiedot-välilehdelle päivän kuskeille kentät toteutunut alku / loppu
  (olemassa oleva `PUT /paiva-kuskit/{id}`)
- Uusi välilehti **Raportti**: aikavälin valinta, taulukko kuskeittain,
  viikkosaldon ylitys korostettuna, "Lataa Excel" -nappi
- **Valmis kun:** lint + build, kuvakaappaus, ohje kokeiluun seed-datalla

## Vaihe Y — Yövuorot

Tehty päivällä Tanjan kanssa 8.12. (issue #53). Ennen tätä koko AJURI oletti,
että kuvauspäivä mahtuu välille 00–24: call 18:00 ja wrap 03:00 tuotti
järjettömän ajolistan tai sijoittamattomia keikkoja.

### Y1 `[x]` Vuorokauden vaihto kuvauspäivälle
- **Päätetty (Tanja 8.12.):** kevyt korjaus. Kuvauspäivälle kenttä
  `vuorokausi_vaihtuu` (tyhjä = päivä 00–24, enintään 06:00). Sitä aiemmat
  kellonajat kuuluvat seuraavaan vuorokauteen. Skeemamuutos ja migraatio
  hyväksytty. Keikkojen ja tehtävien ajat tallentuvat yhä kellonaikoina.
- Muunnos yhdessä paikassa: `app/services/vuorokausi.py`. Käyttäjät:
  optimointi (myös reoptimoinnin nyt-hetki ja lukitut keikat),
  työvuororaportti, frontin ajolista, aikajana, tulostusversio ja kuskin
  näkymä.
- Optimoijan tavoitefunktio ja rajoitteet ennallaan. Aika-akseli oli jo
  30 h. Ainoa muutos: tehtävän oletusnoutoikkunan yläraja on parametri
  (oletus 26:00 ennallaan, yöpäivällä 30:00).
- Korvaa issuen #53 vaihtoehdot A–C. Raportti laskee suunnitellun yövuoron
  saman tulkinnan mukaan kuin optimoija.

## Vaihe R — Korjausehdotukset sijoittamattomille (V2 #5)

"Näyttelijä 3 jäi ilman kyytiä → ota Kalle käyttöön, +88 €." Paketoi
olemassa olevaa optimoijaa, **ei muuta optimoijan mallia**.

### R1 `[x]` Backend: ehdotukset
- Uusi moduuli `app/services/korjausehdotukset.py`, joka kutsuu
  olemassa olevaa `ratkaise()`-funktiota. `optimoija.py`:n tavoitefunktioon,
  rajoitteisiin tai kustannuslogiikkaan ei kosketa.
- Ehdokkaat: päivän kuskit, joilla `tarjolla=false`, sekä rekisterin
  aktiiviset kuskit, jotka eivät ole päivällä. Jälkimmäisille pariksi
  vapaa ajoneuvo (käytössä sinä päivänä autolistan jaksojen mukaan, eikä
  kenenkään päivän kuskin auto); jos sellaista ei ole, ehdokas jätetään pois ja
  syy kerrotaan vastauksessa.
- Kokeillaan yksi ehdokas kerrallaan lyhyellä aikarajalla. Tulos: montako
  sijoittamatonta saadaan sijoitettua ja lisäkustannus nykyiseen
  verrattuna. Järjestys: eniten sijoitettuja, sitten halvin. Enintään 3
  ehdotusta.
- `POST /versiot/{id}/korjausehdotukset`, ajetaan samassa prosessipoolissa
  kuin optimointi, ja samat pyyntörajat ja päällekkäisyyden esto (409).
- KUSKI: 403. Ei tallenna mitään.
- **Valmis kun:** testit synteettisellä päivällä (ehdotus löytyy, ehdokasta
  ei ole, auto puuttuu, kaikki jo sijoitettu → tyhjä lista)

### R2 `[x]` Frontend: ehdotukset tulosnäkymään
- Sijoittamattomien listan alle "Etsi korjausehdotukset" → kortit
  ("Ota Kalle käyttöön: sijoittaa 2/2, +88 €")
- "Käytä" lisää kuskin päivään (tai `tarjolla=true`) ja käynnistää
  uuden optimoinnin. Vahvistus ennen muutosta.
- **Valmis kun:** lint + build, ohje kokeiluun seed-datalla

## Vaihe S — "Julkaistu versio vanhentunut" (V2 #10)

Nyt varoitus tulee vain tehtävien generoinnista. Sama pätee, kun tehtäviä,
kuskeja tai henkilöitä muutetaan käsin julkaisun jälkeen.

### S1 `[x]` Ratkaisuehdotus (issue #58)
- Todennäköisesti vaatii aikaleiman (esim. `kuvauspaiva.data_muuttunut_klo`
  tai `paivitetty`-kentät tauluihin), eli skeemamuutoksen. Avaa
  `needs-decision`-issue: mitkä muutokset lasketaan, mihin aikaleima
  tallennetaan, ja vaihtoehtona ratkaisu ilman skeemamuutosta (esim.
  vertailu version keikkojen ja nykyisten tehtävien välillä).
- **Valmis kun:** issue auki, ei koodia

### S2 `[x]` Toteutus päätöksen mukaan
- **Päätetty (Tanja 12.12., issue #58, vaihtoehto C):** uusi sarake
  `ajolista_versio.syote_tiivisteet` (JSON, NULL) ja sen migraatio.
  Optimointi tallentaa jokaisesta optimoijalle annetusta tehtävästä ja
  kuskista tiivisteen niistä kentistä, joita optimoija käyttää
  (`TehtavaRow`, `KuskiRow`). Lukuhetkellä samat tiivisteet lasketaan
  nykyisestä datasta samalla funktiolla ja verrataan päivän uusimpaan
  julkaistuun versioon (ei julkaistua → `vanhentunut=false`). Versioille,
  joilla sarake on tyhjä, ei varoitusta.
- Lasketaan vain optimointiin vaikuttavat muutokset (issue #58 kohta 1).
  Ei lasketa huomioita, puhelinnumeroita, nimiä, toteutuneita aikoja eikä
  kuittauksia.
- **Esihyväksytty:** skeemamuutos ja migraatio yllä; `vanhentunut` ja
  syyt piilotetaan KUSKI-roolilta (`app/response_filter.py`).
- Anonymisointi (P2) tyhjentää `syote_tiivisteet` 90 päivän kohdalla
  samalla kun versioiden kommentit.
- Versio- ja optimoinnin tilavastaukseen kenttä `vanhentunut` +
  syy. Frontissa keltainen palkki "Julkaistun ajolistan jälkeen on
  muutettu: …, optimoi uudelleen". Kuski ei näe palkkia.
- **Valmis kun:** testit jokaiselle laskettavalle muutostyypille, lint + build

## Vaihe T — Taksi-fallback (V2 #3)

Sijoittamaton keikka → "merkitse taksille", näkyy ajolistassa
TAKSI-rivinä kustannusarvion kanssa.

### T1 `[x]` Ratkaisuehdotus (issue #59)
- Vaatii tiedon siitä, että tehtävä hoidetaan taksilla, ja
  hinta-arvion parametrit (aloitusmaksu, €/km, €/min tuotannon
  asetuksissa). Avaa `needs-decision`-issue ehdotetulla skeemalla:
  mihin merkintä (tehtävä vai versio), miten taksitehtävä käsitellään
  seuraavassa optimoinnissa (pois optimoinnista vai uudelleen
  ehdokkaaksi), ja näkyykö se kuskille.
- **Valmis kun:** issue auki, ei koodia

### T2 `[x]` Backend päätöksen mukaan
- **Päätetty (Tanja 12.12., issue #59, vaihtoehto A):** `tehtava.taksilla`
  (bool, oletus false) ja uusi taulu `taksikeikka` (versio_id, tehtava_id,
  matka_km, kesto_min, arvio_eur) + migraatio. Tuotannon asetuksiin
  `taksi_aloitus_eur`, `taksi_eur_km`, `taksi_eur_min` (NULL = ei arviota).
  Taksilla merkitty tehtävä jää pois optimoinnista, kunnes merkintä
  perutaan; optimoijan malliin ei kosketa. Seed asettaa demolle
  esimerkkihinnat.
- **Esihyväksytty:** yllä oleva skeemamuutos ja migraatio; TAKSI-rivit
  näkyvät myös KUSKI-roolille, mutta ilman hinta-arviota (kustannukset
  piilotetaan kuskilta kuten nyt).
- Taksimerkinnän muutos vanhentaa julkaistun ajolistan (S2).
- Hinta-arvio OSRM-matkan pituudesta ja kestosta (olemassa oleva
  `RouterClient` ja välimuisti, ei uusia ulkoisia palveluita). Taksit
  mukaan version kokonaiskustannukseen omana rivinään.
- **Valmis kun:** testit merkinnälle, hinta-arviolle ja reoptimoinnille

### T3 `[x]` Frontend
- Sijoittamattoman keikan kohdalla "Taksille", ajolistassa ja
  tulostusversiossa TAKSI-rivi
- **Valmis kun:** lint + build, ohje kokeiluun

## Vaihe U — Viikkosaldo optimoinnin rajoitteena (V2 #8)

Työvuororaportti (Q) laskee viikkosaldon jälkikäteen. Tässä vaiheessa
optimoija ottaa sen huomioon jo päivän keikkoja jakaessaan: kuski, jolla
on viikon tunteja jäljellä, on halvempi kuin kuski, joka menisi ylitöille.

Tanja päätti 16.12., että vaiheet U, V ja W tehdään. Esihyväksyntöjä ei
ole: kaikki kolme muuttavat optimoijan mallia, joten jokainen alkaa
`needs-decision`-issuella ja toteutus odottaa Tanjan vastausta.

### U0 `[x]` Bugi: sijoittamaton tehtävä tyhjentää ajolistan
- **Päätetty (Tanja 17.12., issue #66): A**, korjataan malli.
- Löytyi U1:n tutkimisessa (issue #66). Kun yksikin henkilötehtävä jää
  sijoittamatta ja kuskeja on vähintään kaksi, optimointi ei ratkea ja
  kaikki päivän tehtävät näkyvät sijoittamattomina. Korjaus koskee
  optimoijan mallia, joten se odottaa päätöstä.
- Suositus: korjataan ennen U2:ta, koska viikkosaldon raja tuottaa juuri
  näitä tilanteita.
- **Valmis kun:** päätöksen mukainen korjaus ja regressiotestit issuen
  #66 taulukon tapauksille

### U1 `[x]` Ratkaisuehdotus (issue #67)
- **Päätetty (Tanja 17.12., issue #67): "Ehdottomasti A".** Tulkittu
  koskemaan kohtia 1–5 ja lisäehdotusta (korjaa issuessa, jos väärin). Pehmeä
  raja kuukausikuskeille (viikkoylityö ×1,5), käytetyt tunnit saman
  ISO-viikon aiemmista päivistä (toteutunut, muuten julkaistu), vakio
  `VIIKKOTAVOITE_H`, ei skeemamuutosta. Kuukausikuskin 8–10 h hakuhinta
  korjataan samalla. Aiemman päivän tuntikirjaus ei vanhenna julkaistua
  ajolistaa.
- **Esihyväksytty U2:lle (päätös 5A):** `app/response_filter.py`:n muutos,
  joka piilottaa viikkosaldon KUSKI-roolilta kuten kustannukset.
- Avaa `needs-decision`-issue. Ratkaistavat kysymykset:
  1. Mistä viikon käytetyt tunnit lasketaan: toteutuneet vuorot
     (`paiva_kuski`), saman viikon muiden päivien julkaistut versiot
     vai molemmat (toteutunut jos on, muuten suunniteltu)
  2. Raja: kova (ei yli 37,5 h) vai pehmeä (ylitys sallittu, mutta
     kustannus nousee ylityökertoimella). Koskeeko eri tavalla kuukausi-,
     päivä- ja tuntipalkkaisia (`SopimusTyyppi`)
  3. Mallinnus OR-Toolsissa: kuskikohtainen span-yläraja vai pehmeä
     yläraja ja sakko Time-dimensiossa, ja miten se sovitetaan nykyisen
     8 h / 10 h -logiikan ja 13 h kovan katon kanssa. Bufferit pysyvät
     vain aikadimensiossa.
  4. Tarvitaanko skeemamuutos (esim. viikkotavoite kuskille tai
     tuotannolle) vai riittääkö vakio `VIIKKOTAVOITE_H`
  5. Näkyykö tulosnäkymässä kuskikohtainen "tunteja jäljellä ennen
     ylitöitä", ja piilotetaanko se KUSKI-roolilta
- Anna A/B-vaihtoehdot ja oma suositus. Laske suositukselle esimerkki
  demodatalla (miten jako muuttuu, kun yhdellä kuskilla on viikkoa
  jäljellä 4 h).
- **Valmis kun:** issue auki, ei koodia

### U2 `[x]` Backend päätöksen mukaan
- Toteuta U1:n päätös optimoijaan ja kustannuslaskentaan. Sama logiikka
  myös reoptimointiin ja korjausehdotuksiin (R), jotta ne eivät ehdota
  kuskia, joka menisi rajan yli kovalla rajalla.
- Muutos kuskin viikkosaldoon vaikuttavaan dataan vanhentaa julkaistun
  ajolistan (S2), jos päätös niin sanoo.
- **Valmis kun:** testit rajan alle ja yli jäävälle kuskille, eri
  sopimustyypeille ja yön yli menevälle päivälle (Y1); `docs/optimoija-spec.md`
  päivitetty

### U3 `[x]` Frontend
- Tulosnäkymän kuskiyhteenvetoon viikkosaldo ("viikkoa jäljellä 6,5 h"
  tai "ylityötä +2 h") päätöksen mukaisesti
- **Valmis kun:** lint + build, ohje kokeiluun

## Vaihe V — Max-paikat hyväksynnällä (V2 #8)

Autolla on mukavuuspaikat (optimoijan kapasiteetti nyt) ja `max_paikat`
(ahdas hätävara, kenttä on jo kannassa mutta ei käytössä). Kun keikkaa ei
saada sijoitettua, ahdas kyyti voi olla parempi kuin taksi, mutta vain
koordinaattorin hyväksymänä.

### V1 `[x]` Ratkaisuehdotus (issue #72)
- **Päätetty (Tanja 21.12., issue #72): "Ehdottomasti A".** Issuen mukaan
  A koskee myös kohtia 1–5 (kaikissa A) ja lueteltuja esihyväksyntöjä
  (korjaa issuessa, jos väärin). Ahdas kyyti on korjausehdotus, ei
  perusoptimoinnin keino. Koordinaattorin lupa tallennetaan päivän kuskiin
  ja on voimassa sinä päivänä; ilman lupaa optimoija käyttää vain
  mukavuuspaikkoja, joten hyväksymätöntä ahdasta kyytiä ei synny.
- **Esihyväksytty V2:lle (päätös #72):** Alembic-migraatio
  `paiva_kuski.ahdas_sallittu`; optimoijan malli (luvallisen auton
  kapasiteetti max_paikat + pehmeä yläraja mukavuuspaikoissa); uusi
  `toimenpide`-arvo `"salli_ahdas"` korjausehdotuksiin; ajoneuvon
  tallennukseen tarkistus `max_paikat >= mukavuuspaikat` (422);
  roolinäkyvyys: KUSKI näkee ahdas-merkinnän omissa keikoissaan.
- Avaa `needs-decision`-issue. Ratkaistavat kysymykset:
  1. Missä max-paikat otetaan käyttöön: (a) vain korjausehdotuksena (R)
     "salli ahdas kyyti autossa X, sijoittaa 2 keikkaa" ilman muutosta
     perusoptimointiin, vai (b) optimoija saa käyttää lisäpaikkoja
     sakkokustannuksella ja tulos merkitään hyväksyttäväksi
  2. Mihin hyväksyntä tallennetaan (versio, ajoneuvo päivälle vai
     keikka) ja mitä tapahtuu, jos sitä ei hyväksytä ennen julkaisua
  3. Näkyykö ahdas kyyti kuskille ja kyytiläisille ajolistassa
  4. Miten se suhteutuu taksi-fallbackiin (T): ehdotetaanko ahdasta
     kyytiä ennen taksia
- Anna A/B-vaihtoehdot ja oma suositus.
- **Valmis kun:** issue auki, ei koodia

### V2 `[x]` Backend päätöksen mukaan
Jaettu 22.12. kolmeen osaan (yksi kohta = yksi PR).
- Toteuta V1:n päätös. Hyväksymätöntä ahdasta kyytiä ei voi julkaista.
- **V2a `[x]`** Lupa ja optimoija:
  - `paiva_kuski.ahdas_sallittu` + migraatio; `/paiva-kuskit` lukee ja
    tallentaa sen (puuttuva kenttä PUTissa = ennallaan)
  - Optimoija: luvallisen auton kapasiteetti max_paikat, mukavuuspaikkojen
    ylitys pehmeänä ylärajana (kohta 1A). Sama korjausehdotuksissa.
  - Luvan muutos vanhentaa julkaistun ajolistan (S2)
  - Ajoneuvon tallennus: `max_paikat >= mukavuuspaikat` (422, kohta 5A)
- **V2b `[x]`** Korjausehdotus "salli_ahdas": päivän tarjolla olevalle
  kuskille, jonka autossa max > mukavuus ja lupaa ei ole. Kokeillaan
  korvaamalla kuskin rivi luvallisella. Frontin "Käytä" asettaa luvan
  (pieni muutos `Optimointi.jsx`:ään, ettei se yritä lisätä kuskia
  päivään uudelleen); näkyvä UI V3:ssa.
- **V2c `[x]`** Ahdas-merkintä: keikalle tieto, että autossa on keikan
  aikana enemmän henkilöitä kuin mukavuuspaikkoja ("AHDAS 4/3"),
  versio-, ajolista- ja kuskin omat keikat -vastauksiin. KUSKI näkee
  merkinnän omissa keikoissaan (esihyväksytty, kohta 3A).
- **Valmis kun:** testit ahtaalle sijoitukselle, hyväksynnälle ja
  hylkäykselle; mukavuuspaikat pysyvät oletuksena kaikissa vanhoissa
  testeissä

### V3 `[x]` Frontend
- Tulosnäkymässä "Ahdas kyyti, vaatii hyväksynnän" -merkintä ja
  hyväksy/hylkää-painike, ajolistaan ja tulostusversioon merkintä
  päätöksen mukaisesti
- **Valmis kun:** lint + build, ohje kokeiluun

## Vaihe W — Shuttle-valmiusikkunat (V2 #8)

Kuski varataan aikaikkunaksi ajamaan edestakaista lenkkiä (esim.
basecamp ↔ kuvauspaikka klo 6–10). Optimoija ei anna hänelle muita
keikkoja ikkunan sisällä, ja shuttle näkyy ajolistassa.

### W1 `[x]` Ratkaisuehdotus (issue #84)
- **Päätetty (Tanja 28.12., issue #84): "Joo A on hyvä!"** Issuen mukaan
  A koskee myös kohtia 1–5 (kaikissa A) ja lueteltuja esihyväksyntöjä
  (korjaa issuessa, jos väärin). Shuttle on tehtävä tyypillä `shuttle`:
  lukittu kuski, alku ja loppu, päätepisteet, nimi; vuoroväli huomioihin.
  Optimoija käsittelee sen kiinteänä, kuskille lukittuna keikkana, joka
  varaa auton koko ikkunaksi. Shuttle lasketaan työaikaan, näkyy
  SHUTTLE-rivinä kaikissa näkymissä (kuskin näkymässä ilman kuittauksia) ja
  sen muutos vanhentaa julkaistun ajolistan.
- **Esihyväksytty W2:lle (päätös #84):** Alembic-migraatio
  (`tehtavatyyppi`-enumiin arvo `SHUTTLE`); optimoija: shuttlen
  pudottamiselle suurempi sakko kuin tavalliselle tehtävälle,
  korjausehdotukset (R) ja taksi (T) ohittavat shuttlen; API:
  `tyyppi`-kenttään arvo `shuttle`, validointi (lukittu kuski, alku ja
  loppu, henkilöitä 0, muuten 422); roolinäkyvyys: KUSKI näkee omat
  shuttlensa kuten muutkin omat keikkansa.
- Avaa `needs-decision`-issue ehdotetulla skeemalla. Ratkaistavat
  kysymykset:
  1. Mitä shuttlesta tallennetaan: kuski (ja auto), kuvauspäivä, alku ja
     loppu, päätepisteet, vuoroväli tai pelkkä "valmiudessa"
  2. Miten optimoija käsittelee ikkunan: kuskin aika varattu
     (break interval Time-dimensiossa), kuski kokonaan pois optimoinnista
     ikkunan ajaksi, vai shuttle-ajat kiinteinä keikkoina
  3. Lasketaanko shuttle-aika kuskin vuoroon, työvuororaporttiin (Q) ja
     viikkosaldoon (U)
  4. Miten shuttle näkyy ajolistassa, tulostusversiossa ja kuskin
     puhelinnäkymässä (N)
- Anna A/B-vaihtoehdot ja oma suositus.
- **Valmis kun:** issue auki, ei koodia

### W2 `[x]` Backend päätöksen mukaan
- Toteuta W1:n päätös: shuttlejen CRUD kuvauspäivälle ja optimoijan
  käsittely. Shuttle-muutos vanhentaa julkaistun ajolistan (S2).
  Anonymisointi (P2) ja tietosuojakartoitus päivitetään, jos shuttleen
  tallennetaan henkilötietoa.
- **Valmis kun:** testit ikkunan sisään ja ulkopuolelle osuville
  keikoille, vuoron pituudelle ja yön yli menevälle päivälle (Y1)

### W3 `[PR #TBD]` Frontend
- Shuttlen lisäys Tehtävät- tai Pohjatiedot-näkymään, SHUTTLE-rivi
  ajolistaan, tulostusversioon ja kuskin näkymään
- **Valmis kun:** lint + build, ohje kokeiluun

## Vaihe VK — Varmuuskopiot

Tanja pyysi 22.12. tietoturvatarkistuksen jälkeen. Vaaditaan ennen kuin
AJURIssa on oikeiden ihmisten tietoja.

### VK1 `[x]` Salattu varmuuskopio ja palautuskoe
- `scripts/varmuuskopio.py`: `ota`, `koe`, `palauta`. Ohje
  `docs/varmuuskopiot.md`.
- Ei uusia riippuvuuksia, ei skeema-, CI- eikä julkaisumuutoksia
- **Valmis kun:** kopio palautuu oikeaan PostgreSQLiin samansisältöisenä,
  väärä salasana ja vioittunut tiedosto hylätään, testit

## Myöhemmin (ei vielä yöajolla, päätetään yhdessä)

Kuskin statusviestit ja offline-jono (spec §9) · itseoppivat bufferit ·
asynkroninen optimointi · osastoautot hätävarana ·
oma reititinpalvelu. Ks. `docs/tuotekartta.md`.
