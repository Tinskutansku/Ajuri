# Tietosuojaseloste — POHJA (ROADMAP P3)

> **Tämä on pohja, ei valmis seloste eikä juridinen neuvo.** Tuotantoyhtiö
> on rekisterinpitäjä ja vastaa selosteen sisällöstä. Täytä kaikki
> `[HAKASULKEISSA]` olevat kohdat, poista kohdat, jotka eivät koske
> tuotantoasi, ja tarkistuta lopputulos tarvittaessa juristilla.
>
> Pohjan tiedot AJURIn käsittelemistä henkilötiedoista perustuvat
> tekniseen kartoitukseen [docs/tietosuoja.md](tietosuoja.md) (tila
> 6.12.2026). Jos AJURIa muutetaan, tarkista että seloste pitää yhä
> paikkansa.
>
> Julkaise valmis seloste tuotannon omilla sivuilla (tai esim. jaettuna
> PDF:nä) ja aseta sen osoite AJURIn kirjautumissivulle, ks. README,
> kohta "Tietosuojaseloste".

Pohja on kirjoitettu EU:n yleisen tietosuoja-asetuksen (2016/679,
"GDPR") artiklojen 13 ja 14 mukaisten tietojen pohjalta.

---

## Tietosuojaseloste: [TUOTANNON NIMI], kuljetusten suunnittelu

Päivitetty [PP.KK.VVVV]

### 1. Rekisterinpitäjä

[Tuotantoyhtiön nimi]
Y-tunnus [1234567-8]
[Postiosoite]

Yhteyshenkilö tietosuoja-asioissa: [nimi, rooli, sähköposti, puhelin]

[Jos yhtiöllä on tietosuojavastaava, hänen yhteystietonsa tähän.]

### 2. Mihin tietoja käytetään

Käsittelemme henkilötietoja kuvausten kuljetusten suunnitteluun ja
toteutukseen:

- noutojen ja paluukyytien suunnittelu kotoa, hotellilta tai muusta
  sovitusta paikasta kuvauspaikalle ja takaisin
- ajolistojen laatiminen kuljettajille ja niistä tiedottaminen
- kuljettajien ja kyytiläisten yhteydenpito kuvauspäivänä
- kuljettajien työvuorojen ja työaikojen kirjanpito sekä kuljetuskustannusten
  laskenta

Käytämme tähän AJURI-ajojärjestelysovellusta (kohta 6).

### 3. Käsittelyn oikeusperuste

[Valitse ja muokkaa. Alla tavallisimmat vaihtoehdot.]

- **Sopimus** (GDPR 6 artikla 1 b): kuljetukset ovat
  osa työ- tai toimeksiantosopimusta, jonka perusteella osallistut
  kuvauksiin.
- **Lakisääteinen velvoite** (6 artikla 1 c): kuljettajien työaikakirjanpito
  (työaikalaki 872/2019).
- **Oikeutettu etu** (6 artikla 1 f): [esim. tuotannon kuljetusten
  järjestäminen henkilöille, joiden kanssa ei ole suoraa sopimusta.
  Jos käytät tätä, kirjaa tasapainotesti erikseen.]

Emme pyydä erityisiä henkilötietoryhmiä (esim. terveystietoja). Pyydämme,
ettei vapaisiin tekstikenttiin (huomiot, kommentit) kirjoiteta niitä.

### 4. Keiden tietoja käsitellään ja mitä tietoja

| Ryhmä | Tiedot |
|---|---|
| Näyttelijät ja kuvausryhmä (kyytiläiset) | nimi, rooli tai tehtävänimike, puhelinnumero, nouto- ja paluuosoite sekä sen koordinaatit, kuvauspäivien aikataulu (call time, kyydin tarve), kuljettajalle tarkoitetut huomiot |
| Kuljettajat | nimi, puhelinnumero, kotiosoite ja sen koordinaatit (työpäivän alku- ja loppupiste), sopimustyyppi ja tuntihinta, työvuorot ja toteutuneet työajat, kyytien kuittaukset ("kyydissä" / "perillä" aikaleimoineen) |
| AJURIn käyttäjät (tuotanto, koordinaattori, kuljettaja) | nimi, sähköposti, salasanan tiiviste (salasanaa itseään ei tallenneta), viimeisin kirjautumisaika |
| Kuvauspaikat | osoite ja ajo-ohjeet. Jos kuvauspaikka on yksityiskoti, osoite voi olla henkilötietoa. |
| Ajoneuvot | rekisterinumero ja kuvaus. Henkilötietoa, jos auto on yksityishenkilön. |

### 5. Mistä tiedot saadaan

Tiedot saadaan sinulta itseltäsi tai tuotannolta (esim. yhteystietoluettelo,
kuvausaikataulu). [Kerro, jos tietoja saadaan muualta, esim.
näyttelijäagentuurilta.]

Osoitteen koordinaatit lasketaan osoitteesta automaattisesti (kohta 6).
Kuljettajan kuittaukset syntyvät, kun kuljettaja merkitsee kyydin
sovelluksessa.

### 6. Kenelle tietoja luovutetaan ja kuka niitä käsittelee

**Tuotannon sisällä** tietoja näkevät tuotannon ja kuljetuskoordinaattorin
tehtävissä toimivat henkilöt. **Kuljettaja** näkee vain omien
kyytiläistensä nimen, puhelinnumeron, nouto-osoitteen ja kyytiin liittyvät
huomiot sekä omat tietonsa. Kuljettaja ei näe muiden kuljettajien
yhteystietoja eikä kustannuksia.

**Henkilötietojen käsittelijä:** AJURI-sovelluksen ylläpitäjä
[nimi / yritys, yhteystiedot] käsittelee tietoja rekisterinpitäjän
lukuun. Käsittelystä on sovittu [käsittelysopimus, GDPR 28 artikla,
päivämäärä].

**Alihankkijat ja ulkoiset palvelut**, joille tietoja siirtyy:

| Palvelu | Mitä sinne lähtee | Sijainti |
|---|---|---|
| [Palvelin- ja tietokantapalvelu, esim. Render] | kaikki yllä luetellut tiedot tallennetaan sinne | [esim. Frankfurt, Saksa (EU)] |
| Nominatim (OpenStreetMap Foundation) | osoite, kun se muutetaan koordinaateiksi. Ei nimeä eikä muita tietoja. | [tarkista palvelun ehdoista] |
| Photon (Komoot) | osoitekenttään kirjoitettu teksti osoite-ehdotuksia varten. Ei nimeä. | [tarkista palvelun ehdoista] |
| OSRM-reitityspalvelu [julkinen demopalvelin tai oma palvelin] | pelkät koordinaatit ajoaikojen laskemiseen. Ei nimeä eikä osoitetta. | [tarkista] |

[Jos käytätte omia palvelimia ulkoisten palveluiden sijaan, korjaa
taulukko.]

Tietoja ei luovuteta muille eikä käytetä markkinointiin.

### 7. Siirrot EU:n ja ETA:n ulkopuolelle

[Valitse:
- "Tietoja ei siirretä EU:n tai ETA:n ulkopuolelle." TAI
- kerro mihin maahan, minkä palvelun kautta ja millä suojatoimilla
  (esim. komission vakiolausekkeet tai tietosuojakehys).
Tarkista erityisesti palvelin- ja tietokantapalvelun sekä kohdan 6
ulkoisten palveluiden sijainti.]

### 8. Kuinka kauan tietoja säilytetään

| Tieto | Säilytysaika |
|---|---|
| Kyytiläisten tiedot | 90 päivää tuotannon päättymispäivästä. Sen jälkeen nimi, yhteystiedot, osoitteet ja huomiot korvataan tai tyhjennetään pysyvästi. |
| Kuljettajien osoite, koordinaatit ja puhelinnumero | 90 päivää tuotannon päättymispäivästä |
| Kuljettajien nimi, työvuorot ja tunnit (työaikakirjanpito) | kaksi vuotta sen kalenterivuoden lopusta, jona viimeinen työpäivä oli (kanneaika). Sen jälkeen nimi poistetaan. |
| Vapaat tekstit (päivän ja tehtävien huomiot, ajolistan kommentit) | 90 päivää tuotannon päättymispäivästä |
| Käyttäjätunnukset | [esim. tuotannon päättymiseen tai 90 päivää sen jälkeen] |
| Varmuuskopiot | [palvelin- ja tietokantapalvelun varmuuskopioiden säilytysaika]. Poistot eivät ulotu jo otettuihin varmuuskopioihin, mutta ne poistuvat, kun varmuuskopio vanhenee. |

Ajolistat ja kustannukset säilyvät poistojen jälkeenkin, mutta niistä ei
enää voi tunnistaa henkilöitä.

### 9. Oikeutesi

Sinulla on oikeus

- saada tietää, mitä tietoja sinusta käsitellään, ja saada niistä kopio
- vaatia virheellisen tiedon korjaamista
- vaatia tietojesi poistamista. Kyytiläisten tiedot poistetaan pyynnöstä
  kokonaan. Kuljettajan yhteystiedot ja osoite poistetaan pyynnöstä, mutta
  nimi ja tunnit säilytetään kohdan 8 mukaan, koska työaikakirjanpito on
  lakisääteinen.
- vaatia käsittelyn rajoittamista
- vastustaa käsittelyä, jos se perustuu oikeutettuun etuun
- [siirtää tiedot järjestelmästä toiseen, jos käsittely perustuu
  sopimukseen ja tapahtuu automaattisesti]

Pyynnöt: [yhteyshenkilö, sähköposti]. Vastaamme kuukauden kuluessa.

Jos katsot, että tietojasi käsitellään lainvastaisesti, voit tehdä
valituksen valvontaviranomaiselle: Tietosuojavaltuutetun toimisto,
<https://tietosuoja.fi>.

### 10. Automaattinen päätöksenteko

AJURI ehdottaa automaattisesti, kuka kuljettaja hakee kenetkin ja
milloin. Ehdotus on suunnitelma, jonka koordinaattori tarkistaa ja
julkaisee. Siitä ei tehdä sinua koskevia päätöksiä, joilla olisi
oikeusvaikutuksia (GDPR 22 artikla).

### 11. Tietoturva

- Sovellukseen kirjaudutaan henkilökohtaisella tunnuksella ja salasanalla.
  Salasanoista tallennetaan vain tiiviste.
- Jokainen käyttäjä näkee vain oman tuotantonsa tiedot, ja kuljettaja
  vain omien kyytiensä tiedot (kohta 6).
- Yhteys sovellukseen on salattu (HTTPS).
- Kirjautuminen on voimassa enintään 12 tuntia, ja se päättyy, kun
  selaimen välilehti suljetaan.
- [Tuotannon omat käytännöt: kuka antaa tunnukset, miten ne poistetaan
  työsuhteen päättyessä, tulostettujen ajolistojen hävittäminen.]

### 12. Evästeet ja selaimen tallennus

AJURI ei käytä evästeitä eikä seurantaa. Kirjautumisen tunniste
tallennetaan selaimen välilehtikohtaiseen muistiin (`sessionStorage`),
josta se poistuu, kun välilehti suljetaan.
