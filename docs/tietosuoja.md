# Tietosuoja: henkilötietojen kartoitus (ROADMAP P1)

Tämä dokumentti kertoo, mitä henkilötietoja AJURI käsittelee, missä ne
ovat, kuka ne näkee ja mihin niitä käytetään. Lisäksi siinä on Tanjan
29.11.2026 tekemät säilytyspäätökset ja tarkka luettelo kentistä, jotka
anonymisointi (ROADMAP P2) ylikirjoittaa.

> Tämä on tekninen kartoitus, ei juridinen arvio. Säilytysajat ja
> kanneaika on kirjattu Tanjan päätöksinä. Rekisterinpitäjä (tuotantoyhtiö)
> vastaa siitä, että ne vastaavat sen omaa tulkintaa.

Tila 5.12.2026: kartoitus valmis, anonymisointikomento tehty
(`python -m app.anonymisoi`, ROADMAP P2a, ohje README:ssä) ja muistutus
erääntyneistä tehty (P2b: `GET /tietosuoja/eraantyneet`, keltainen palkki
Tuotanto- ja Koordinaattori-roolille, varoitus lokiin käynnistyksessä). Kartoituksen herättämät kolme kysymystä on päätetty, ks.
[Päätökset 1.12.2026](#päätökset-1122026).

---

## Datakartta yhdellä sivulla

Tila 22.12.2026, tarkistettu koodista (main `95a34b7`). Ajuri pyörii vain Tanjan omalla koneella. Kartta kertoo, mitä tietoa Ajuriin **voi** tallentua, ei mitä kannassa on juuri nyt. Tarkemmat tiedot kentittäin ovat kohdissa 1–5.

**Luokat:** *Sisäinen* = vain tuotannon väelle. *Luottamuksellinen* = vain niille, jotka tarvitsevat tietoa työssään. *Salainen* = ei jaeta kenellekään.

**Roolit:** T = Tuotanto, K = Koordinaattori. Jokainen näkee vain oman tuotantonsa tiedot. Koneen ylläpitäjä pääsee kaikkeen koneella olevaan.

### Mitä tietoa, missä ja kuka näkee

| Tieto | Missä | Kuka näkee | Kuinka kauan | Luokka |
|---|---|---|---|---|
| **Kyytiläiset:** nimi, rooli, puhelin, osoite, koordinaatit, huomiot | Kanta. Nimi ja osoite kopioituvat myös tehtäviin | T, K. Kuski vain omat kyytiläisensä | 90 pv ¹ | Luottamuksellinen |
| **Kuskin yhteystiedot:** puhelin, kotiosoite, koordinaatit | Kanta | T, K ja kuski itse | 90 pv ¹ | Luottamuksellinen |
| **Kuskin työsuhde:** nimi, sopimus, tuntihinta, työajat | Kanta, työvuororaportti | T, K. Kuski ei näe omaa tuntihintaansa, mutta näkee muiden nimet ja kirjatut työajat | Nimi 2 v viimeisen työvuoden lopusta ¹, sitten tunnit ilman nimeä | Luottamuksellinen |
| **Ajolistat ja kuittaukset:** kuka, mistä, mihin, milloin | Kanta | T, K. Kuski vain julkaistut omat keikkansa | Rivit jäävät, nimet ja osoitteet poistuvat 90 pv ¹ | Luottamuksellinen |
| **Vapaat tekstit:** päivän ja tehtävän huomiot, version kommentti | Kanta | T, K. Kuski osan | 90 pv ¹ | Luottamuksellinen. Älä kirjoita terveystietoja |
| **Kuvauspaikat:** nimi, osoite, ajo-ohjeet | Kanta | T, K, kuskit | Ei poistoaikaa | Sisäinen. Yksityiskoti: Luottamuksellinen |
| **Autot:** nimi, rekisterinumero, huomiot | Kanta | T, K, kuskit | Ei poistoaikaa | Sisäinen. Yksityisauto: Luottamuksellinen |
| **Käyttäjät:** nimi, sähköposti, viimeisin kirjautuminen | Kanta, selaimen välilehti | Käyttäjä itse | 90 pv ¹. Selaimesta, kun välilehti suljetaan | Luottamuksellinen |
| **Salasanat ja avaimet** | Kannassa vain salasanan tiiviste. Kannan salasana `.env`-tiedostossa | Ei kukaan sovelluksessa | Tiiviste 90 pv ¹, `.env` toistaiseksi | Salainen |
| **Välimuistit:** osoitteet, koordinaatit, ajoajat | Kanta | Ei näy sovelluksessa | Ei vanhene itsestään. Anonymisointi siivoaa | Luottamuksellinen |
| **Lokit:** pyynnöt, IP-osoitteet, virheet | Backend-ikkuna. Käynnistysloki `kaynnistys.log` | Koneen käyttäjä | Kunnes ikkuna suljetaan. Käynnistysloki korvautuu joka kerta | Luottamuksellinen, voi sisältää osoitteita |
| **Tulosteet ja Excelit:** ajolista, työvuororaportti, tuotava henkilölista | Paperi, Lataukset-kansio | Kuka tahansa, joka saa ne käsiinsä | **Ajuri ei poista näitä.** Hävitä itse | Luottamuksellinen |
| **Varmuuskopiot** | Koneen kansio `AjuriVarmuuskopiot`, salattu | Se, jolla on kopion salasana | 14 pv. Vanhat poistuvat vasta, kun uusi kopio otetaan | Luottamuksellinen, salasana Salainen |

¹ 90 päivää lasketaan tuotannon päättymispäivästä. **Poisto ei tapahdu itsestään:** Ajuri muistuttaa, ja anonymisointi ajetaan komennolla. Jos päättymispäivä puuttuu, aika ei ala kulua. Pyynnöstä anonymisoidaan heti, mutta kuskin nimi ja työtunnit jäävät. Rekisterin "poista" vain piilottaa rivin, se ei poista tietoja.

**Tunnukset:** kun kuski poistetaan rekisteristä, hänen tunnuksensa lakkaa toimimasta heti. Salasanan voi vaihtaa itse.

### Mitä lähtee koneelta ulos

Nimiä tai puhelinnumeroita ei lähetetä mihinkään näistä erillisinä tietoina. Kotiosoite on silti henkilötieto ilman nimeäkin.

| Palvelu | Mitä lähtee | Milloin |
|---|---|---|
| **Photon** (Komoot) | Osoitekenttään kirjoitettu teksti | Jo kirjoittaessa, 3 merkistä alkaen |
| **Nominatim** (OpenStreetMap Foundation) | Koko osoite | Kun osoite tallennetaan ilman valittua ehdotusta tai koordinaatit täydennetään Excel-tuonnin jälkeen |
| **OSRM** (julkinen demopalvelin) | Päivän noutojen, jättöjen ja kuskien kotien koordinaatit noin 10 metrin tarkkuudella | Optimoinnissa ja korjausehdotuksissa, jos ajoaika ei ole välimuistissa |
| **Google Maps** | Noudon tai jätön koordinaatit tai osoite | Vain, kun kuski napauttaa karttalinkkiä |
| **Google Fonts** | IP-osoite ja selaimen tiedot, ei Ajurin tietoja | Kun sivu avataan |

Lokien säilytysaikaa näissä palveluissa ei ole selvitetty. Se pitää tarkistaa palvelujen ehdoista ennen oikeiden henkilötietojen käyttöä.

---

## 1. Päätökset (Tanja 29.11.2026)

- **Säilytysaika 90 päivää** tuotannon viimeisestä kuvauspäivästä.
- **Työvuororaportti (vaihe Q) on tuotannon virallinen
  työaikakirjanpito.** Se säilytetään kanneajan loppuun eli kaksi vuotta
  sen kalenterivuoden lopusta, jolloin saatava syntyi. Poisto-oikeus ei
  koske lakisääteisesti säilytettävää tietoa.
- **Anonymisointi ajetaan komennolla**, ei ajastettuna. Sovellus
  muistuttaa, kun komento pitää ajaa.
- **Anonymisointi on aitoa:** tieto ylikirjoitetaan, ei vain piiloteta.
  Rivit säilyvät, jotta vanhat ajolistat ja kustannukset pysyvät ehjinä.

| Kenen tiedot | Pyynnöstä | 90 pv viimeisen kuvauspäivän jälkeen | Kanneajan jälkeen |
|---|---|---|---|
| Henkilö (cast, crew) | kaikki heti | kaikki | – |
| Kuski | osoite, koordinaatit ja puhelin heti; nimi ja tunnit jäävät | osoite, koordinaatit ja puhelin | nimi ja loputkin |
| Käyttäjätunnus | poisto tai passivointi + email ylikirjoitetaan | sama | – |

"Kaikki" = nimi, rooli/titteli, puhelin, osoite, koordinaatit, huomiot.
Lisäksi geokoodausvälimuistista poistetaan osoiterivit, joita mikään
anonymisoimaton rivi ei enää käytä.

### Kanneajan laskeminen

Kuskin saatava syntyy jokaisena työpäivänä. Kuskin nimi ja tunnit
säilytetään siihen asti, että **viimeisen** työpäivän kanneaika on
kulunut. Esimerkki: viimeinen työpäivä 15.11.2026 → kanneaika päättyy
31.12.2028 → nimi anonymisoidaan aikaisintaan 1.1.2029.

Työpäivä = kuvauspäivä, jolla kuski on päivän kuskilistalla
(`paiva_kuski`). Tunnit lasketaan julkaistun version keikoista ja
toteutuneista ajoista (vaihe Q).

---

## 2. Henkilötiedot tauluittain

Merkinnät:
- **HT** = henkilötieto suoraan (nimi, puhelin, osoite, email)
- **S** = sijaintitieto, josta voi päätellä kodin (koordinaatit)
- **V** = vapaa teksti, johon käyttäjä voi kirjoittaa mitä tahansa,
  myös henkilötietoja tai terveystietoja ("Näyttelijä X sairastui")
- **L** = linkki henkilöön id:llä (ei itsessään tunnista ketään, kun
  linkitetty rivi on anonymisoitu)

### Perusdata

| Taulu | Kenttä | Laji | Käyttötarkoitus |
|---|---|---|---|
| `henkilo` | `nimi` | HT | Ajolista, kuskin päivänäkymä, tulostus |
| | `roolinimi` (cast), `titteli` (crew) | HT | Tunnistaminen ajolistassa |
| | `puhelin` | HT | Kuski soittaa noudossa |
| | `osoite` | HT | Nouto- ja paluuosoite (koti tai hotelli) |
| | `lat`, `lon` | S | Optimointi |
| | `huomiot` | V | Kuskin ohjeet |
| | `oletus_oma_auto`, `oletus_yksin`, `nouto_bufferi_min`, `max_etuajassa_min` | – | Optimoinnin asetukset (eivät tunnista) |
| `kuski` | `nimi` | HT | Ajolista, työvuororaportti |
| | `puhelin` | HT | Koordin yhteydenpito |
| | `koti_osoite` | HT | Päivän alku- ja loppupiste |
| | `koti_lat`, `koti_lon` | S | Optimointi (pakollinen: ilman niitä optimointi antaa 422) |
| | `sopimus`, `tuntihinta_eur` | HT* | Kustannuslaskenta. *Palkkatieto on henkilötietoa, kun nimi on vielä tallessa. |
| `kayttaja` | `email` | HT | Kirjautuminen |
| | `nimi` | HT | Yläpalkki |
| | `salasana_hash` | – | Kirjautuminen (argon2, ei palautettavissa) |
| | `viimeksi_kirjautunut` | HT | Lokitieto käyttäjän toiminnasta |
| | `kuski_id` | L | KUSKI-roolin omat keikat |
| `ajoneuvo` | `rekisteri`, `nimi`, `huomiot` | (HT), V | Yleensä yhtiön auto. Osastojen omat autot voivat olla yksityishenkilön autoja, jolloin rekisterinumero on henkilötieto. |
| `lokaatio` | `nimi`, `osoite`, `lat`, `lon`, `ajo_ohjeet` | (HT), V | Kuvauspaikka. Voi olla yksityiskoti ("Hamarin talo"). |

### Päiväkohtainen data

| Taulu | Kenttä | Laji | Käyttötarkoitus |
|---|---|---|---|
| `kuvauspaiva` | `huomiot` | V | Päivän yleiset huomiot |
| `paiva_henkilo` | `henkilo_id` | L | Kuka on mukana päivänä |
| | `oma_call`, `siirtyma_klo`, `oma_auto`, `ei_paluuta` | – | Aikataulu (yhdessä nimen kanssa kertoo työpäivän) |
| | `huomiot` | V | "muistuta matkatavarat" |
| `paiva_kuski` | `kuski_id`, `ajoneuvo_id` | L | Kuka ajaa ja millä autolla |
| | `vuoro_aikaisintaan/viimeistaan`, `toteutunut_alku/loppu` | HT* | **Työaikakirjanpito.** *Henkilötietoa, kun kuskin nimi on tallessa. Säilytetään kanneajan loppuun. |
| `tehtava` | `nimi` | **HT** | **Snapshot:** tehtävägenerointi kopioi henkilön nimen, esim. "Nouto: Matti Meikäläinen" (`app/routers/tehtava_generointi.py`). |
| | `mista_osoite`, `mihin_osoite` | **HT** | **Snapshot:** henkilön kotiosoite kopioituu nouto- ja paluutehtäviin. Ei muutu, vaikka henkilön osoitetta muutetaan. |
| | `mista_lat/lon`, `mihin_lat/lon` | **S** | Snapshot koordinaateista |
| | `henkilo_id` | L | Yhteystiedot ajolistaan |
| | `huomiot` | V | "lento laskeutuu 15:25" |
| | `lukittu_kuski_id` | L | "Tiina hakee aina X:n" |
| | `tyyppi` = `shuttle` | L | W2: shuttle-valmiusikkuna (kuski ajaa lenkkiä päätepisteiden välillä). Ei henkilöä eikä kyytiläisiä: nimi on vapaata tekstiä ("SHUTTLE Basecamp ↔ LOC 1") ja päätepisteet ovat lokaatioita. Ei uutta henkilötietoa, joten anonymisointi (P2) käsittelee sen kuten muut tehtävät. |

### Versiot ja keikat

| Taulu | Kenttä | Laji | Käyttötarkoitus |
|---|---|---|---|
| `ajolista_versio` | `luoja_id` | L | Kuka optimoi |
| | `kommentti` | V | Esimerkkiteksti koodissa on "Näyttelijä X sairastui, v2", eli **terveystieto** on mahdollinen. |
| | `syote_tiivisteet` | S | S2: optimointisyötteiden tiivisteet (sha256, 16 merkkiä) vanhentuneen ajolistan tunnistukseen. Ei selväkielisiä osoitteita, mutta koordinaateista laskettu tiiviste on arvattavissa osoitelistaa vasten. |
| `keikka` | `tehtava_id`, `paiva_kuski_id` | L | Kenet kuski hakee ja milloin |
| | `kyydissa_klo`, `perilla_klo`, `tila` | HT* | Kuskin kuittaukset. Kertovat, missä kuski ja kyytiläinen olivat milloinkin. |
| `taksikeikka` | `tehtava_id`, `matka_km`, `kesto_min`, `arvio_eur` | L | T2: TAKSI-rivi (tehtävä hoidetaan taksilla). Ei nimiä eikä osoitteita; matka ja kesto kertovat noudon etäisyyden kohteesta mutta eivät osoitetta, joten anonymisointi ei koske niitä. |

Keikoissa ja TAKSI-riveissä ei ole omia nimi- tai osoitekenttiä. Ne näyttävät nimen ja
osoitteen tehtävän kautta, joten tehtävän anonymisointi anonymisoi myös
vanhat ajolistat, versiodiffin ja tulostusversion.

### Välimuistit

| Taulu | Sisältö | Laji | Huomio |
|---|---|---|---|
| `geokoodi` | `osoite` (normalisoitu: pienet kirjaimet, välilyönnit siistitty), `lat`, `lon` | HT, S | Avain on osoite itse. Rivi ei linkity henkilöön, mutta kotiosoite on luettavissa suoraan. Positiivinen osuma ei vanhene koskaan. |
| `matka` | `mista_lat/lon`, `mihin_lat/lon` (pyöristetty 4 desimaaliin ≈ 10 m), ajoaika, matka | S | Ei osoitetta eikä linkkiä henkilöön. Kodin koordinaatti on silti tallessa noin 10 metrin tarkkuudella. Poistetaan anonymisoinnissa (päätös 2A). |

### Muut paikat tietokannan ulkopuolella

| Paikka | Mitä | Huomio |
|---|---|---|
| Palvelimen loki (virheet) | Virhe osoitehaussa, geokoodauksessa tai reitityksessä | Korjattu P4:ssä: lokiin menee vain virheen tyyppi ja HTTP-koodi (`app/services/verkkovirhe.py`). P2a:n korjaus ei riittänyt, koska httpx:n virheviestissä on koko URL ja siinä osoite tai koordinaatit. |
| Palvelimen loki (anonymisointi) | `Anonymisointi ajettu: ...` (`app/anonymisoi.py`) | Kirjanpito vahvistetuista ajoista. Vain id:t ja määrät, ei nimiä eikä osoitteita. |
| Palvelimen loki (uvicorn access log) | IP-osoite ja pyynnön polku kyselyparametreineen | `GET /osoitteet/ehdota?q=...` → **kirjoitettu osoite päätyy access-lokiin**. Korjaus vaatii uvicornin lokiasetuksen muutoksen (deploy-asetus, ei esihyväksytty). |
| Palvelimen loki (500-virheet) | `logger.exception` tracebackin kanssa | SQLAlchemyn virheviestit voivat sisältää SQL-parametreja, eli nimiä tai osoitteita. Vastaukseen ne eivät päädy (L1). |
| Pyyntörajoitukset (`app/rajoitukset.py`) | IP-osoite ja käyttäjä-id laskurin avaimena | Vain prosessin muistissa, nollautuu minuutissa ja uudelleenkäynnistyksessä. |
| JWT-token | käyttäjä-id, rooli, tuotanto-id | Ei nimeä eikä emailia. |
| Selaimen `sessionStorage` (`frontend/src/istunto.js`) | token ja kirjautunut käyttäjä (email, nimi) | Häviää, kun välilehti suljetaan (K3). |
| Excel-tuonti | ladattu tiedosto | Ei tallenneta. Esikatselu lukee muistissa, vahvistus tallentaa vain rivit. |
| Ulkoiset palvelut | Photon (osoite-ehdotukset: kirjoitettu teksti), Nominatim (geokoodaus: osoite), OSRM (reititys: koordinaatit), Google Maps (kuskin karttalinkki: sijainti), Google Fonts (selaimen IP-osoite) | Osoitteet ja koordinaatit lähtevät kolmansille osapuolille. Tämä kuuluu tietosuojaselosteeseen (P3). Pyynnöissä ei ole nimiä. Kirjattu selostepohjaan ([tietosuojaseloste-pohja.md](tietosuojaseloste-pohja.md), kohta 6). |
| Varmuuskopiot | Salattu kopio koneen kansiossa ([varmuuskopiot.md](varmuuskopiot.md)) | Anonymisointi ei ulotu jo otettuihin varmuuskopioihin. Säilytysaika kerrotaan selosteessa (pohjan kohta 8, tuotanto täyttää). |

---

## 3. Kuka näkee mitä (tila 3.12.2026, P1b)

Kaikki roolit näkevät vain oman tuotantonsa datan (K2).

| Tieto | TUOTANTO | KOORDI | KUSKI |
|---|---|---|---|
| Henkilöiden nimet, puhelimet, osoitteet, koordinaatit, huomiot (`GET /henkilot`) | ✅ | ✅ | vain omat kyytiläiset (P1b), bufferikentät piilossa |
| Kuskien nimet, puhelimet, kotiosoitteet (`GET /kuskit`) | ✅ | ✅ | oma rivi (tuntihinta ja bufferi piilossa); muista vain id ja nimi (P1b) |
| Tehtävät osoitteineen (`GET /tehtavat`) | ✅ | ✅ | vain omien keikkojen tehtävät (P1b) |
| Päivän henkilöt (`GET /paiva-henkilot`) | ✅ | ✅ | vain omat kyytiläiset sinä päivänä (P1b) |
| Päivän kuskit, toteutuneet ajat (`GET /paiva-kuskit`) | ✅ | ✅ | ✅ (ei yhteystietoja) |
| Ajolistaversiot ja keikat | ✅ | ✅ | vain julkaistut, vain omat keikat (N1) |
| Kustannukset, tuntihinnat ja taksihinnat (myös tuotannon oletukset, P4) | ✅ | ✅ | ❌ |
| Ajolistaversion kommentti (P4) | ✅ | ✅ | ❌ |
| Käyttäjät | vain oma tunnus (`GET /auth/mina`) | sama | sama |

"Oma kyytiläinen" = henkilö, jonka tehtävään kuskilla on keikka jossain
julkaistussa ajolistaversiossa. Luonnosversion keikat eivät riitä. Muut
henkilöt, tehtävät ja päivän henkilöt näyttävät kuskille samalta kuin
olemattomat (404). Säännöt ovat `app/omistus.py`:ssä (`rajaa_kuskin_*`)
ja kuskirivien kenttärajaus `app/response_filter.py`:ssä (`kuski_json`).

**Historia:** P1-kartoitus (1.12.2026) havaitsi, että N1 rajasi kuskin
näkymän omiin keikkoihin vain versioissa ja keikoissa, ja rekisterin
reitit palauttivat KUSKI-roolille kaikkien henkilöiden ja kuskien
puhelinnumerot ja kotiosoitteet. Tanja päätti 1.12. rajata näkyvyyden
omiin kyytiläisiin (päätös 3A), ja se toteutettiin kohdassa P1b.

---

## 4. Mitä anonymisointi (P2) ylikirjoittaa

Periaate: rivit säilyvät, henkilötieto ylikirjoitetaan. Ei-tyhjät
pakolliset kentät saavat paikkamerkin, valinnaiset kentät `NULL`. `#n`
on rivin oma id, jotta vanhassa ajolistassa erottuu, että kyse oli eri
ihmisistä.

### Henkilö (pyynnöstä ja 90 pv)

| Kenttä | Uusi arvo |
|---|---|
| `henkilo.nimi` | `Poistettu henkilö #12` |
| `henkilo.roolinimi`, `titteli`, `puhelin`, `osoite`, `lat`, `lon`, `huomiot` | `NULL` |
| `henkilo.aktiivinen` | `false` (piiloon listoista) |
| `paiva_henkilo.huomiot` (kaikki henkilön rivit) | `NULL` |
| `tehtava.nimi` (tehtävät, joissa `henkilo_id` = henkilö) | nimiosa korvataan: `Nouto: Poistettu henkilö #12` |
| `tehtava.mista_osoite` / `mihin_osoite`, jos se on henkilön osoite | `""` (sarake on pakollinen; generointi käyttää samaa tyhjää arvoa puuttuvalle osoitteelle) |
| vastaavat `tehtava.*_lat`, `*_lon` | `NULL` |
| `tehtava.huomiot` (henkilön tehtävät) | `NULL` |

Lokaation osoite tehtävän toisessa päässä jää ennalleen: se on
kuvauspaikka, ei henkilön tieto. Toteutus (P2a) tunnistaa lokaation
osoitteesta tai, jos osoite puuttuu, koordinaateista, ja vertaa tuotannon
kaikkiin lokaatioihin (myös passivoituihin). Pää, joka ei ole lokaatio,
tyhjennetään: se on henkilön koti, hotelli tai muu hänen oma paikkansa,
kuten lentokenttä käsin lisätyssä tehtävässä.

Tehtävän nimi on vapaata tekstiä, kun tehtävä on lisätty käsin. P2
korvaa nimestä henkilön nykyisen nimen. Jos käsin kirjoitettu nimi ei
sisällä sitä (esim. kutsumanimi), koko nimi korvataan muodolla
`Tehtävä #id (poistettu henkilö)`.

### Kuski

| Kenttä | Pyynnöstä ja 90 pv | Kanneajan jälkeen |
|---|---|---|
| `kuski.puhelin`, `koti_osoite`, `koti_lat`, `koti_lon` | `NULL` | (jo tyhjä) |
| `kuski.nimi` | säilyy | `Poistettu kuski #5` |
| `kuski.aktiivinen` | `false` (ilman kotikoordinaatteja optimointi ei onnistu) | `false` |
| `kuski.sopimus`, `tuntihinta_eur`, `paiva_kuski.*`, `keikka.*` | säilyvät (tunnit ja kustannukset) | säilyvät, mutta eivät enää yhdisty nimeen |

Jos pyynnöstä anonymisoitava kuski on tulevan päivän kuskilistalla,
kuiva-ajo varoittaa siitä.

Kuski, jolla ei ole yhtään työpäivää, ei ole tehnyt tunteja, joten
`--erääntyneet` anonymisoi hänen nimensä samalla kuin yhteystiedot.
Kanneaika lasketaan kuskeittain tuotannon päättymispäivästä riippumatta.

### Käyttäjätunnus

| Kenttä | Uusi arvo |
|---|---|
| `kayttaja.email` | `poistettu-<id>@poistettu.invalid` (uniikki, `.invalid` ei voi olla oikea osoite) |
| `kayttaja.nimi` | `Poistettu käyttäjä #<id>` |
| `kayttaja.salasana_hash`, `viimeksi_kirjautunut` | `NULL` |
| `kayttaja.aktiivinen` | `false` |

Tunnusta ei poisteta, koska `ajolista_versio.luoja_id` viittaa siihen.
Passivointi ja ylikirjoitus täyttävät päätöksen ("poisto tai
passivointi"). KUSKI-roolin tunnus anonymisoidaan samalla kun kuskin
yhteystiedot.

### Välimuisti

- `geokoodi`: poistetaan rivit, joiden osoitetta (normalisoituna) ei
  enää käytä mikään anonymisoimaton `henkilo.osoite`, `kuski.koti_osoite`,
  `lokaatio.osoite`, `tehtava.mista_osoite` tai `tehtava.mihin_osoite`.
- `matka`: poistetaan rivit, joiden alku- tai loppupistettä (pyöristettynä
  4 desimaaliin) ei enää käytä mikään anonymisoimaton henkilö, kuski,
  lokaatio tai tehtävä (päätös 2A). Poistetut rivit haetaan OSRM:stä uudelleen, jos
  niitä tarvitaan.

Siivous käy läpi koko välimuistin (P4), joten myös ennen anonymisointia
vaihdetut ja väärin kirjoitetut osoitteet poistuvat seuraavassa ajossa.

### Vapaat tekstit (päätös 2A)

| Tilanne | Mitä tyhjennetään (`NULL`) |
|---|---|
| Henkilö pyynnöstä | henkilön omien tehtävien `huomiot` ja hänen `paiva_henkilo.huomiot` (yllä) |
| Tuotannon 90 pv täynnä | kaikkien tuotannon päivien `kuvauspaiva.huomiot`, kaikkien versioiden `ajolista_versio.kommentti` ja `ajolista_versio.syote_tiivisteet` sekä kaikkien tehtävien `tehtava.huomiot` |

Ajoneuvojen ja lokaatioiden tekstit (`ajoneuvo.huomiot`,
`lokaatio.ajo_ohjeet`) jäävät, koska ne kuvaavat autoa tai paikkaa eivätkä
ihmistä.

### Milloin 90 päivää on täynnä

P2 laskee erääntymisen tuotannoittain:
`tuotanto.paattyy + 90 pv < tänään` (päätös 1B). Kuvauspäivien
päivämääriä ei käytetä, jotta keskeneräinen tuotanto ei erääny liian
aikaisin.

Jos tuotannolla ei ole `paattyy`-päivää, sen tiedot eivät erääny
koskaan. Muistutus (`GET /tietosuoja/eraantyneet` ja frontin palkki)
kertoo silloin, että päättymispäivä puuttuu, kun tuotannon viimeisestä
kuvauspäivästä on kulunut yli 90 päivää. Kanneaika lasketaan edelleen
kuskin viimeisestä työpäivästä (kohta 1).

---

## 5. Vaatiiko P2 skeemamuutoksen?

**Ei vaadi.** Kaikki tarvittava on jo tauluissa:

- Erääntyminen lasketaan `tuotanto.paattyy`:stä.
- Kanneaika lasketaan kuskin viimeisestä `paiva_kuski`-rivin päivästä.
- Se, onko rivi jo anonymisoitu, näkyy kentistä: henkilöllä on
  paikkamerkkinimi ja tyhjät yhteystiedot. Anonymisointi on
  idempotentti: toinen ajo ei muuta mitään.
- Muistutusreitti (`GET /tietosuoja/eraantyneet`) laskee erääntyneet,
  joilla on vielä jokin henkilötietokenttä täytettynä.

Valinnainen parannus myöhemmin: `anonymisoitu_klo`-sarake henkilölle,
kuskille ja käyttäjälle. Se toisi kirjanpidon siitä, milloin
anonymisointi tehtiin (osoitusvelvollisuus), ja tekisi tarkistuksesta
suoraviivaisemman. Komennon tuloste ja palvelimen loki riittävät tähän
aluksi, joten issueta ei avattu.

---

## Päätökset 1.12.2026

Tanja vastasi kartoituksen kysymyksiin PR #47:ssä.

1. **Viimeinen kuvauspäivä = tuotannon `paattyy`-päivä (1B).** Ilman
   päättymispäivää mikään ei erääny, ja muistutus kehottaa asettamaan sen.
   Ks. kohta 4, "Milloin 90 päivää on täynnä".
2. **Anonymisointi tyhjentää myös vapaat tekstit ja matka-välimuistin
   (2A).** Ks. kohta 4, "Välimuisti" ja "Vapaat tekstit".
3. **KUSKI näkee vain omien kyytiläistensä tiedot (3A).** Toteutus on
   ROADMAPin kohta P1b (tehty 3.12.2026, ks. kohta 3).
