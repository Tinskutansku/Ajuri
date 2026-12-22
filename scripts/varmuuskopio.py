"""Tietokannan salattu varmuuskopio ja palautuskoe (docs/varmuuskopiot.md).

    python scripts/varmuuskopio.py ota                  # paikallinen kanta
    python scripts/varmuuskopio.py ota --lahde render   # kysyy External Database URL:n
    python scripts/varmuuskopio.py koe                  # uusimman kopion palautuskoe
    python scripts/varmuuskopio.py palauta TIEDOSTO --kanta ajuri_palautettu

Työkalut (pg_dump, pg_restore, gpg) ajetaan docker composen db-kontissa,
joten koneelle ei asenneta mitään. Salaamaton kopio kulkee vain putkessa
kontin sisällä: levylle kirjoitetaan ainoastaan salattu tiedosto.

`ota` palauttaa jokaisen kopion heti väliaikaiseen kantaan ja vertaa
sisältöä alkuperäiseen. Vasta onnistuneen kokeen jälkeen poistetaan vanhat
kopiot. `palauta` luo aina uuden kannan eikä koskaan korvaa olemassa olevaa.
"""

from __future__ import annotations

import argparse
import getpass
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import unquote, urlsplit

from dotenv import dotenv_values

JUURI = Path(__file__).resolve().parent.parent
OLETUSKANSIO = Path.home() / "AjuriVarmuuskopiot"
# Anonymisointi ei ulotu kopioihin, joten kopio saa elää vain lyhyen ajan.
SAILYTYS_PV = 14
SALASANA_MIN_PITUUS = 14
SALASANA_MUUTTUJA = "AJURI_KOPIO_SALASANA"

AIKAMUOTO = "%Y-%m-%d_%H%M%S"
TIEDOSTONIMI = re.compile(
    r"^ajuri-(paikallinen|render)-(\d{4}-\d{2}-\d{2}_\d{6})\.dump\.gpg$"
)
KANNAN_NIMI = re.compile(r"^[a-z][a-z0-9_]{0,50}$")

# Salasanat annetaan kontille vakiosyötteen ensimmäisinä riveinä, jotta ne
# eivät näy komentoriveillä, prosessilistassa eivätkä kontin asetuksissa.
_ALKU = """
set -euo pipefail
umask 077
yhteys() {
  IFS= read -r PGHOST; IFS= read -r PGPORT; IFS= read -r PGUSER
  IFS= read -r PGPASSWORD; IFS= read -r PGDATABASE
  if [ -n "$PGHOST" ]; then
    export PGHOST PGPORT PGUSER PGPASSWORD PGDATABASE PGSSLMODE=require PGCONNECT_TIMEOUT=20
  else
    unset PGHOST PGPORT PGPASSWORD
    export PGUSER="$POSTGRES_USER" PGDATABASE="${PGDATABASE:-$POSTGRES_DB}"
  fi
}
gpg_valmis() {
  export GNUPGHOME="$(mktemp -d)"
  trap 'gpgconf --kill all >/dev/null 2>&1 || true; rm -rf "$GNUPGHOME"' EXIT
}
GPG="gpg --batch --yes --quiet --no-symkey-cache --pinentry-mode loopback --passphrase-fd 3"
"""

_KOPIOI = _ALKU + """
IFS= read -r SALA
yhteys
gpg_valmis
pg_dump -Fc --no-owner --no-acl </dev/null \
  | $GPG --symmetric --cipher-algo AES256 3< <(printf '%s\\n' "$SALA")
"""

_PALAUTA = _ALKU + """
IFS= read -r SALA
yhteys
gpg_valmis
$GPG --decrypt 3< <(printf '%s\\n' "$SALA") \
  | pg_restore --exit-on-error --single-transaction --no-owner --no-acl -d "$PGDATABASE"
"""

_LUO_KANTA = _ALKU + 'yhteys\ncreatedb --maintenance-db=postgres -T template0 "$PGDATABASE"\n'
_POISTA_KANTA = _ALKU + (
    'yhteys\ndropdb --maintenance-db=postgres --if-exists --force "$PGDATABASE"\n'
)

# Jokaisesta taulusta rivimäärä ja sisällön tiiviste. Yksi SQL-lause näkee
# kannan yhdestä hetkestä. Tulos on vain muistissa, sitä ei tallenneta.
_TIIVISTE_SQL = """
SET TIME ZONE 'UTC';
SELECT t.table_name,
       (xpath('/row/n/text()', x.tulos))[1]::text,
       (xpath('/row/h/text()', x.tulos))[1]::text
FROM information_schema.tables t
CROSS JOIN LATERAL (SELECT query_to_xml(format(
  'SELECT count(*) AS n, md5(coalesce(string_agg(md5(r::text), '''' '
  'ORDER BY md5(r::text)), '''')) AS h FROM %I.%I r',
  t.table_schema, t.table_name), false, true, '') AS tulos) x
WHERE t.table_schema = 'public' AND t.table_type = 'BASE TABLE'
ORDER BY 1;
"""
_TIIVISTE = _ALKU + (
    "yhteys\npsql -X -q -A -t -F '|' -v ON_ERROR_STOP=1 <<'SQL'\n" + _TIIVISTE_SQL + "SQL\n"
)


class KopioVirhe(Exception):
    """Virhe, jonka viesti näytetään käyttäjälle sellaisenaan."""


@dataclass(frozen=True)
class Yhteys:
    """Tyhjä host = db-kontin oma kanta, tyhjä kanta = kontin POSTGRES_DB."""

    host: str = ""
    portti: str = ""
    kayttaja: str = ""
    salasana: str = ""
    kanta: str = ""

    def rivit(self) -> bytes:
        kentat = (self.host, self.portti, self.kayttaja, self.salasana, self.kanta)
        if any("\n" in k or "\r" in k for k in kentat):
            raise KopioVirhe("Yhteysosoitteessa on rivinvaihto.")
        return ("\n".join(kentat) + "\n").encode()


def lue_url(url: str) -> Yhteys:
    osat = urlsplit(url.strip())
    if osat.scheme not in ("postgres", "postgresql", "postgresql+asyncpg"):
        raise KopioVirhe("Osoitteen pitää alkaa postgresql://")
    kanta = unquote(osat.path.lstrip("/"))
    if not (osat.hostname and osat.username and osat.password and kanta):
        raise KopioVirhe("Osoitteesta puuttuu palvelin, käyttäjä, salasana tai kannan nimi.")
    return Yhteys(
        osat.hostname, str(osat.port or 5432),
        unquote(osat.username), unquote(osat.password), kanta,
    )


# --- Kontti ---

def _aja(skripti: str, syote: bytes, *, tiedosto: Path | None = None, ulos=subprocess.PIPE) -> bytes:
    """Ajaa skriptin db-kontissa. Vakiosyötteeseen menee `syote` ja sen
    perään tiedoston sisältö. Virheestä nostetaan KopioVirhe."""
    with tempfile.TemporaryFile() as virheet:
        prosessi = subprocess.Popen(
            ["docker", "compose", "exec", "-T", "db", "bash", "-c", skripti],
            cwd=JUURI, stdin=subprocess.PIPE, stdout=ulos, stderr=virheet,
        )
        try:
            prosessi.stdin.write(syote)
            if tiedosto is not None:
                with tiedosto.open("rb") as f:
                    shutil.copyfileobj(f, prosessi.stdin)
            prosessi.stdin.close()
        except OSError:
            # Kontin prosessi lopetti kesken (esim. väärä salasana). Syy
            # selviää paluukoodista ja virhetulosteesta.
            pass
        tulos = prosessi.stdout.read() if prosessi.stdout else b""
        koodi = prosessi.wait()
        virheet.seek(0)
        teksti = virheet.read().decode("utf-8", "replace").strip()
    if koodi != 0:
        if "Bad session key" in teksti or "bad passphrase" in teksti.lower():
            raise KopioVirhe("Kopion avaaminen epäonnistui: väärä salasana.")
        if tiedosto is not None and "gpg: " in teksti:
            raise KopioVirhe(f"Kopio on vioittunut tai kesken, sitä ei voi palauttaa.\n{teksti}")
        raise KopioVirhe(teksti or f"Komento epäonnistui (koodi {koodi}).")
    return tulos


def tarkista_kontti() -> None:
    try:
        tulos = subprocess.run(
            ["docker", "compose", "ps", "--status", "running", "--services"],
            cwd=JUURI, capture_output=True, text=True,
        )
    except FileNotFoundError:
        raise KopioVirhe("Dockeria ei löydy. Käynnistä Docker Desktop.") from None
    if tulos.returncode != 0 or "db" not in tulos.stdout.split():
        raise KopioVirhe(
            "Tietokantakontti ei ole käynnissä. Käynnistä Docker Desktop ja aja: "
            "docker compose up -d --wait db"
        )


def paikallinen_yhteys() -> Yhteys:
    """Paikallinen kanta. Jos .env:n kaksi kannan nimeä eroavat, kopio
    otettaisiin huomaamatta väärästä kannasta, joten silloin pysähdytään."""
    asetukset = dotenv_values(JUURI / ".env")
    kanta = asetukset.get("POSTGRES_DB") or ""
    url = asetukset.get("DATABASE_URL")
    if url and urlsplit(url).hostname in ("localhost", "127.0.0.1"):
        sovelluksen = urlsplit(url).path.lstrip("/")
        if sovelluksen != kanta:
            raise KopioVirhe(
                f".env: POSTGRES_DB on '{kanta}', mutta DATABASE_URL käyttää kantaa "
                f"'{sovelluksen}'. Korjaa ne samaksi."
            )
    return Yhteys(kanta=kanta)


def tiivisteet(yhteys: Yhteys) -> dict[str, tuple[int, str]]:
    rivit = _aja(_TIIVISTE, yhteys.rivit()).decode().splitlines()
    tulos = {}
    for rivi in filter(None, rivit):
        taulu, maara, tiiviste = rivi.split("|")
        tulos[taulu] = (int(maara), tiiviste)
    return tulos


# --- Kansio ja säilytys ---

def tarkista_kansio(kansio: Path) -> Path:
    kansio = kansio.expanduser().resolve()
    for polku in (kansio, *kansio.parents):
        if (polku / ".git").exists():
            raise KopioVirhe(
                f"{kansio} on git-repon sisällä. Kopioissa on henkilötietoja, "
                "joten ne eivät saa päätyä julkiseen repoon. Valitse toinen kansio."
            )
    return kansio


def kopion_tiedot(tiedosto: Path) -> tuple[str, datetime] | None:
    """(lähde, ottoaika) tiedoston nimestä. Muokkausaika ei kelpaa, koska se
    muuttuu, kun tiedostoa siirretään."""
    osuma = TIEDOSTONIMI.match(tiedosto.name)
    if not osuma:
        return None
    try:
        return osuma[1], datetime.strptime(osuma[2], AIKAMUOTO)
    except ValueError:
        return None


def kopiot(kansio: Path) -> list[Path]:
    """Kansion varmuuskopiot vanhimmasta uusimpaan."""
    if not kansio.is_dir():
        return []
    loydetyt = [(t[1], p) for p in kansio.iterdir() if (t := kopion_tiedot(p))]
    return [p for _, p in sorted(loydetyt)]


def vanhentuneet(kansio: Path, nyt: datetime, sailytys_pv: int = SAILYTYS_PV) -> list[Path]:
    raja = nyt - timedelta(days=sailytys_pv)
    return [p for p in kopiot(kansio) if kopion_tiedot(p)[1] < raja]


# --- Toiminnot ---

def palautuskoe(tiedosto: Path, salasana: str) -> dict[str, tuple[int, str]]:
    """Palauttaa kopion väliaikaiseen kantaan, lukee tiivisteet ja poistaa
    väliaikaisen kannan aina lopuksi."""
    koe = Yhteys(kanta=f"palautuskoe_{secrets.token_hex(6)}")
    try:
        palauta_kantaan(tiedosto, salasana, koe)
        tulos = tiivisteet(koe)
    finally:
        _aja(_POISTA_KANTA, koe.rivit())
    if tulos.get("alembic_version", (0, ""))[0] != 1:
        raise KopioVirhe("Palautuskoe epäonnistui: kopio ei ole ehjä Ajurin kanta.")
    return tulos


def palauta_kantaan(tiedosto: Path, salasana: str, kohde: Yhteys) -> None:
    _aja(_LUO_KANTA, kohde.rivit())
    try:
        _aja(
            _PALAUTA, f"{salasana}\n".encode() + kohde.rivit(),
            tiedosto=tiedosto, ulos=subprocess.DEVNULL,
        )
    except BaseException:
        # Tämän funktion juuri luoma, vajaaksi jäänyt kanta.
        _aja(_POISTA_KANTA, kohde.rivit())
        raise


def ota(kansio: Path, lahde: str, yhteys: Yhteys, salasana: str, nyt: datetime) -> Path:
    kansio.mkdir(parents=True, exist_ok=True, mode=0o700)
    valmis = kansio / f"ajuri-{lahde}-{nyt.strftime(AIKAMUOTO)}.dump.gpg"
    kesken = valmis.with_suffix(".kesken")

    print(f"Otetaan kopio ({lahde})...")
    ennen = tiivisteet(yhteys)
    try:
        with open(os.open(kesken, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
            _aja(_KOPIOI, f"{salasana}\n".encode() + yhteys.rivit(), ulos=f)
        jalkeen = tiivisteet(yhteys)

        print("Palautuskoe väliaikaiseen kantaan...")
        palautettu = palautuskoe(kesken, salasana)
        # Jos joku käytti sovellusta kopioinnin aikana, taulu saa vastata
        # kumpaa tahansa hetkeä tai jotain niiden väliltä.
        muuttui = {t for t in ennen.keys() | jalkeen.keys() if ennen.get(t) != jalkeen.get(t)}
        erot = sorted(
            t for t in (ennen.keys() | palautettu.keys()) - muuttui
            if ennen.get(t) != palautettu.get(t)
        )
        if erot:
            raise KopioVirhe(f"Palautuskoe epäonnistui, sisältö eroaa: {', '.join(erot)}")
        kesken.rename(valmis)
    except BaseException:
        kesken.unlink(missing_ok=True)
        raise

    print(f"OK: {yhteenveto(palautettu)}. Sisältö vastaa alkuperäistä.")
    if muuttui:
        print(
            "Huom: kantaa käytettiin kopioinnin aikana, joten näitä tauluja ei voitu "
            f"verrata: {', '.join(sorted(muuttui))}"
        )
    return valmis


def yhteenveto(tulos: dict[str, tuple[int, str]]) -> str:
    return f"{len(tulos)} taulua, {sum(n for n, _ in tulos.values())} riviä"


def siivoa(kansio: Path, lahde: str, nyt: datetime) -> None:
    """Poistaa saman lähteen vanhentuneet kopiot ja kertoo muista."""
    for polku in vanhentuneet(kansio, nyt):
        if kopion_tiedot(polku)[0] == lahde:
            polku.unlink()
            print(f"Poistettu yli {SAILYTYS_PV} päivää vanha kopio: {polku.name}")
        else:
            print(f"HUOM: yli {SAILYTYS_PV} päivää vanha, poista itse kun et tarvitse: {polku}")


# --- Komentorivi ---

def kysy_salasana(uusi: bool) -> str:
    salasana = os.environ.get(SALASANA_MUUTTUJA)
    if salasana is None:
        salasana = getpass.getpass("Varmuuskopion salasana (ei näy kirjoittaessa): ")
        # Kirjoitusvirhe tekisi kopiosta avaamattoman, eikä palautuskoe
        # huomaisi sitä, koska se käyttää samaa salasanaa.
        if uusi and getpass.getpass("Sama uudelleen: ") != salasana:
            raise KopioVirhe("Salasanat eivät täsmää.")
    if "\n" in salasana or "\r" in salasana:
        raise KopioVirhe("Salasanassa ei saa olla rivinvaihtoa.")
    if uusi and len(salasana) < SALASANA_MIN_PITUUS:
        raise KopioVirhe(f"Salasanassa pitää olla vähintään {SALASANA_MIN_PITUUS} merkkiä.")
    return salasana


def _komento_ota(args: argparse.Namespace) -> None:
    kansio = tarkista_kansio(args.kansio)
    tarkista_kontti()
    if args.lahde == "render":
        yhteys = lue_url(getpass.getpass("Renderin External Database URL (ei näy): "))
    else:
        yhteys = paikallinen_yhteys()
    salasana = kysy_salasana(uusi=True)
    nyt = datetime.now()
    valmis = ota(kansio, args.lahde, yhteys, salasana, nyt)
    print(f"Varmuuskopio: {valmis}")
    siivoa(kansio, args.lahde, nyt)


def _komento_koe(args: argparse.Namespace) -> None:
    tiedosto = args.tiedosto
    if tiedosto is None:
        kaikki = kopiot(args.kansio.expanduser())
        if not kaikki:
            raise KopioVirhe(f"Kansiossa {args.kansio} ei ole varmuuskopioita.")
        tiedosto = kaikki[-1]
    _vaadi_tiedosto(tiedosto)
    tarkista_kontti()
    print(f"Palautuskoe: {tiedosto.name}")
    tulos = palautuskoe(tiedosto, kysy_salasana(uusi=False))
    for taulu, (maara, _) in tulos.items():
        print(f"  {taulu}: {maara}")
    print(f"OK: kopio aukeaa ja palautuu ({yhteenveto(tulos)}).")


def _komento_palauta(args: argparse.Namespace) -> None:
    if not KANNAN_NIMI.match(args.kanta):
        raise KopioVirhe("Kannan nimessä saa olla vain a-z, 0-9 ja _, ja sen pitää alkaa kirjaimella.")
    _vaadi_tiedosto(args.tiedosto)
    tarkista_kontti()
    kohde = Yhteys(kanta=args.kanta)
    palauta_kantaan(args.tiedosto, kysy_salasana(uusi=False), kohde)
    print(f"OK: palautettu uuteen kantaan '{args.kanta}' ({yhteenveto(tiivisteet(kohde))}).")
    print(
        "Vanhaan kantaan ei koskettu. Ennen käyttöönottoa:\n"
        f"  1. .env: POSTGRES_DB={args.kanta} ja DATABASE_URL:n loppuun /{args.kanta}\n"
        "  2. docker compose up -d --wait db\n"
        "  3. python -m alembic upgrade head\n"
        "  4. python -m app.anonymisoi --erääntyneet --vahvista\n"
        "  5. Anonymisoi uudelleen ne, jotka pyysivät poistoa kopion ottamisen jälkeen,\n"
        "     ja tarkista, että suljetut tunnukset ovat yhä kiinni"
    )


def _vaadi_tiedosto(tiedosto: Path) -> None:
    if not tiedosto.is_file():
        raise KopioVirhe(f"Tiedostoa ei löydy: {tiedosto}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Tietokannan salattu varmuuskopio ja palautuskoe (docs/varmuuskopiot.md)."
    )
    komennot = parser.add_subparsers(dest="komento", required=True)

    p = komennot.add_parser("ota", help="ota kopio, testaa palautus ja poista vanhentuneet")
    p.add_argument("--lahde", choices=["paikallinen", "render"], default="paikallinen")
    p.add_argument("--kansio", type=Path, default=OLETUSKANSIO)
    p.set_defaults(aja=_komento_ota)

    p = komennot.add_parser("koe", help="palautuskoe olemassa olevalle kopiolle")
    p.add_argument("tiedosto", type=Path, nargs="?", help="oletus: kansion uusin")
    p.add_argument("--kansio", type=Path, default=OLETUSKANSIO)
    p.set_defaults(aja=_komento_koe)

    p = komennot.add_parser("palauta", help="palauta kopio uuteen paikalliseen kantaan")
    p.add_argument("tiedosto", type=Path)
    p.add_argument("--kanta", required=True, help="uuden kannan nimi, esim. ajuri_palautettu")
    p.set_defaults(aja=_komento_palauta)

    args = parser.parse_args(argv)
    try:
        args.aja(args)
    except KopioVirhe as e:
        print(f"VIRHE: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
