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

## Vaihe M — Julkaisu demoksi (portfolio)

**Esihyväksytty (Tanja 13.11.):** deploy-asetukset (Render-blueprint,
ympäristömuuttujat, käynnistyskomennot). Tanja luo itse tilin ja asettaa
salaisuudet; Claude ei koske niihin.

### M1 `[x]` Render-julkaisu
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
ja soft delete säilyttää ne pysyvästi. Ennen kuin AJURIa käytetään
oikealla tuotannolla, pitää olla tapa poistaa henkilötiedot pyynnöstä ja
tuotannon päätyttyä. Tanja päätti 29.11., että tämä tehdään ennen muita
ominaisuuksia.

### P0 `[ ]` README ja tuotekartta ajan tasalle
- README:n "Tilanne ja jatkokehitys": N3 ja O1–O2 valmiiksi, seuraavaksi
  tämän ROADMAPin vaiheet P–T. Lisää README:hen lyhyt kuvaus kuittauksista
  ja Excel-tuonnin frontista, sekä kuvakaappaukset niistä
  (`docs/kuvakaappaukset/`).
- `docs/tuotekartta.md`:n alun tilannekuvaus vastaamaan nykytilaa
- **Valmis kun:** linkit ja kuvat toimivat GitHubissa

### P1 `[ ]` Kartoitus ja suunnitelma (issue)
- `docs/tietosuoja.md`: mitä henkilötietoja on missä taulussa ja
  kentässä (myös `kayttaja`, geokoodausvälimuisti, keikkojen kopiot
  versioissa, lokit), kuka ne näkee roolin mukaan, ja mihin niitä käytetään
- Ehdotus kolmeen asiaan, kustakin vähintään kaksi vaihtoehtoa:
  1. **Anonymisointi pyynnöstä:** henkilön nimi, puhelin, osoite ja
     koordinaatit korvataan (esim. "Poistettu henkilö #12"), rivi säilyy,
     jotta vanhat ajolistat pysyvät ehjinä. Vai kova poisto?
  2. **Säilytysaika:** esim. tuotannon henkilötiedot anonymisoidaan N
     päivää viimeisen kuvauspäivän jälkeen. Komento vai ajastettu ajo?
  3. **Mitä jää jäljelle:** pitääkö kustannus- ja tuntitiedot säilyttää
     kirjanpitoa varten (työvuororaportti, vaihe Q)
- Avaa `needs-decision`-issue, jossa on yllä olevat vaihtoehdot ja oma
  suositus. Älä toteuta mitään tietokantaan liittyvää tässä kohdassa.
- **Valmis kun:** dokumentti PR:nä ja issue auki

### P2 `[ ]` Toteutus P1:n päätöksen mukaan
- Tee vasta, kun Tanja on vastannut P1:n issueen. Jos ei ole, ohita ja
  siirry vaiheeseen Q.
- Päätöksen tarkka sisältö kirjataan tähän kohtaan ennen toteutusta.
  Mahdollinen skeemamuutos on hyväksytty vain siinä laajuudessa kuin
  päätös sanoo.
- **Valmis kun:** testit anonymisoinnille (vanha ajolista avautuu yhä,
  henkilötieto ei näy missään reitissä, geokoodausvälimuistikaan ei paljasta
  osoitetta), ja KUSKI ei voi käynnistää anonymisointia (403)

### P3 `[ ]` Tietosuojaseloste ja käyttöohje
- `docs/tietosuojaseloste-pohja.md`: pohja, jonka tuotanto täyttää
  (rekisterinpitäjä = tuotantoyhtiö, AJURI käsittelijänä). Merkitse
  selvästi pohjaksi, ei juridiseksi neuvoksi.
- Kirjautumissivulle linkki tietosuojaselosteeseen (osoite
  ympäristömuuttujasta, ei linkkiä jos muuttujaa ei ole)
- **Valmis kun:** lint + build, ohje kokeiluun

## Vaihe Q — Työvuororaportti (V2 #4)

Kuskien vuorot ja viikkosaldo (37,5 h/vko) TP:n tarkistukseen ja
vuoroilmoituksiin. Data on jo olemassa: julkaistujen versioiden keikat ja
`paiva_kuski.toteutunut_alku/loppu`. Ei skeemamuutosta.

Excel-vienti tehdään `openpyxl`:llä, joka on jo riippuvuutena (O1), joten
uutta riippuvuutta ei tarvita.

### Q1 `[ ]` Backend: raportti ja Excel-vienti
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

### Q2 `[ ]` Frontend: raportti ja toteutuneiden aikojen kirjaus
- Pohjatiedot-välilehdelle päivän kuskeille kentät toteutunut alku / loppu
  (olemassa oleva `PUT /paiva-kuskit/{id}`)
- Uusi välilehti **Raportti**: aikavälin valinta, taulukko kuskeittain,
  viikkosaldon ylitys korostettuna, "Lataa Excel" -nappi
- **Valmis kun:** lint + build, kuvakaappaus, ohje kokeiluun seed-datalla

## Vaihe R — Korjausehdotukset sijoittamattomille (V2 #5)

"Näyttelijä 3 jäi ilman kyytiä → ota Kalle käyttöön, +88 €." Paketoi
olemassa olevaa optimoijaa, **ei muuta optimoijan mallia**.

### R1 `[ ]` Backend: ehdotukset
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

### R2 `[ ]` Frontend: ehdotukset tulosnäkymään
- Sijoittamattomien listan alle "Etsi korjausehdotukset" → kortit
  ("Ota Kalle käyttöön: sijoittaa 2/2, +88 €")
- "Käytä" lisää kuskin päivään (tai `tarjolla=true`) ja käynnistää
  uuden optimoinnin. Vahvistus ennen muutosta.
- **Valmis kun:** lint + build, ohje kokeiluun seed-datalla

## Vaihe S — "Julkaistu versio vanhentunut" (V2 #10)

Nyt varoitus tulee vain tehtävien generoinnista. Sama pätee, kun tehtäviä,
kuskeja tai henkilöitä muutetaan käsin julkaisun jälkeen.

### S1 `[ ]` Ratkaisuehdotus (issue)
- Todennäköisesti vaatii aikaleiman (esim. `kuvauspaiva.data_muuttunut_klo`
  tai `paivitetty`-kentät tauluihin), eli skeemamuutoksen. Avaa
  `needs-decision`-issue: mitkä muutokset lasketaan, mihin aikaleima
  tallennetaan, ja vaihtoehtona ratkaisu ilman skeemamuutosta (esim.
  vertailu version keikkojen ja nykyisten tehtävien välillä).
- **Valmis kun:** issue auki, ei koodia

### S2 `[ ]` Toteutus päätöksen mukaan
- Tee vasta, kun S1:een on vastattu. Muuten ohita.
- Versio- ja optimoinnin tilavastaukseen kenttä `vanhentunut` +
  syy. Frontissa keltainen palkki "Julkaistun ajolistan jälkeen on
  muutettu: …, optimoi uudelleen". Kuski ei näe palkkia.
- **Valmis kun:** testit jokaiselle laskettavalle muutostyypille, lint + build

## Vaihe T — Taksi-fallback (V2 #3)

Sijoittamaton keikka → "merkitse taksille", näkyy ajolistassa
TAKSI-rivinä kustannusarvion kanssa.

### T1 `[ ]` Ratkaisuehdotus (issue)
- Vaatii tiedon siitä, että tehtävä hoidetaan taksilla, ja
  hinta-arvion parametrit (aloitusmaksu, €/km, €/min tuotannon
  asetuksissa). Avaa `needs-decision`-issue ehdotetulla skeemalla:
  mihin merkintä (tehtävä vai versio), miten taksitehtävä käsitellään
  seuraavassa optimoinnissa (pois optimoinnista vai uudelleen
  ehdokkaaksi), ja näkyykö se kuskille.
- **Valmis kun:** issue auki, ei koodia

### T2 `[ ]` Backend päätöksen mukaan
- Tee vasta, kun T1:een on vastattu. Muuten ohita.
- Hinta-arvio OSRM-matkan pituudesta ja kestosta (olemassa oleva
  `RouterClient` ja välimuisti, ei uusia ulkoisia palveluita). Taksit
  mukaan version kokonaiskustannukseen omana rivinään.
- **Valmis kun:** testit merkinnälle, hinta-arviolle ja reoptimoinnille

### T3 `[ ]` Frontend
- Sijoittamattoman keikan kohdalla "Taksille", ajolistassa ja
  tulostusversiossa TAKSI-rivi
- **Valmis kun:** lint + build, ohje kokeiluun

## Myöhemmin (ei vielä yöajolla, päätetään yhdessä)

Kuskin statusviestit ja offline-jono (spec §9) · itseoppivat bufferit ·
max-paikat, shuttle-ikkunat ja viikkosaldo optimointirajoitteena ·
oma reititinpalvelu. Ks. `docs/tuotekartta.md`.
