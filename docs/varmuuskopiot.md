# Varmuuskopiot ja palautus

Varmuuskopio on salattu tiedosto, josta tietokannan saa takaisin, jos data
katoaa tai menee rikki. Kopio, jota ei ole kokeiltu palauttaa, ei ole vielä
varmuuskopio. Siksi jokainen kopio palautetaan heti kokeeksi.

## Ota kopio

1. Käynnistä Ajuri tavalliseen tapaan (Docker Desktop ja tietokanta päällä).
2. Tuplaklikkaa **`Varmuuskopioi AJURI.cmd`**.
3. Anna kopion salasana kahdesti (vähintään 14 merkkiä).

Lopussa pitää lukea `OK: ... Sisältö vastaa alkuperäistä.` Kopio on
kansiossa `C:\Users\<sinä>\AjuriVarmuuskopiot`.

> **Tallenna salasana salasananhallintaan.** Ilman sitä kopiota ei saa auki
> kukaan, et edes sinä.

Komennoilla (venv aktiivisena):

```
python scripts/varmuuskopio.py ota                    # kopio ja palautuskoe
python scripts/varmuuskopio.py koe                    # uusimman kopion palautuskoe
```

Skripti kopioi kannan, joka pyörii tämän koneen Docker Composessa
(`db`-kontti).

## Milloin

| Tilanne | Mitä |
|---|---|
| Oikea tuotanto käynnissä | `ota` joka työpäivän lopuksi |
| Ennen päivitystä, jossa on uusi migraatio | `ota` |
| Kerran kuussa | `koe` ja kopio myös toiseen paikkaan (esim. ulkoinen levy) |

Kopiointi **ei käynnisty itsestään**. Voit menettää enintään sen, mitä on
tehty viimeisen kopion jälkeen. Jos kopio on vain samalla koneella kuin
kanta, levyrikko vie molemmat.

## Palauta oikeasti

```
python scripts/varmuuskopio.py palauta <tiedosto> --kanta ajuri_palautettu
```

Komento luo **uuden** kannan eikä koske vanhaan. Näin väärä kopio ei tuhoa
mitään. Komento tulostaa lopuksi vaiheet, joilla Ajuri otetaan käyttöön
uudella kannalla:

1. Vaihda `.env`:iin `POSTGRES_DB` ja `DATABASE_URL`:n lopussa oleva kannan nimi.
2. `docker compose up -d --wait db`
3. `python -m alembic upgrade head`
4. `python -m app.anonymisoi --erääntyneet --vahvista`
5. Anonymisoi uudelleen ne, jotka pyysivät poistoa kopion ottamisen
   jälkeen, ja tarkista, että suljetut tunnukset ovat yhä kiinni. Vanha
   kopio tuo ne takaisin.

Vaiheet 4 ja 5 tehdään ennen kuin muut pääsevät sovellukseen. Pidä siksi
poistopyynnöistä listaa, jossa on päivä ja id mutta ei nimeä.

## Henkilötiedot ja säilytys

- Kopiossa on kaikki kannan henkilötiedot. Se salataan (AES-256, gpg), eikä
  salaamatonta versiota kirjoiteta levylle.
- Skripti kieltäytyy tallentamasta git-repon sisään, koska repo on julkinen.
  Älä lataa kopioita GitHubiin edes salattuina.
- **Kopiot säilyvät 14 päivää.** Onnistunut `ota` poistaa vanhemmat
  kopiot. Jos uusia ei oteta, vanhat jäävät, joten poista ne itse
  tuotannon päätyttyä. Sama koskee muualle siirrettyjä kopioita.
- Anonymisointi ei ulotu kopioihin. Anonymisoitu tieto katoaa niistä
  viimeistään, kun kopio vanhenee. Kirjaa 14 päivää
  [tietosuojaselosteen](tietosuojaseloste-pohja.md) kohtaan 8.
