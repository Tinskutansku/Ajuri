"""Apu testeille, jotka luovat dataa suoraan kantaan (db_session).

K2:sta lähtien käyttäjä näkee vain oman tuotantonsa datan, joten datan
pitää kuulua kirjautuneen testikäyttäjän tuotantoon. `client`-fixture
luo sen (tests/conftest.py, `tuotanto_id`); tämä hakee sen ja asettaa
annetut kentät, esim. `await hae_testituotanto(db_session, tuntihinta_eur=20.0)`.
"""

from datetime import date, time

from sqlalchemy import select

from app.models import (
    AjolistaVersio,
    Keikka,
    Kuski,
    Kuvauspaiva,
    PaivaHenkilo,
    PaivaKuski,
    SopimusTyyppi,
    Tehtava,
    TehtavaTyyppi,
    Tuotanto,
)


async def hae_testituotanto(db_session, **kentat) -> Tuotanto:
    tuotanto = (
        await db_session.execute(select(Tuotanto).order_by(Tuotanto.id).limit(1))
    ).scalar_one()
    for kentta, arvo in kentat.items():
        setattr(tuotanto, kentta, arvo)
    await db_session.flush()
    return tuotanto


async def oma_tuotanto_id(client) -> int:
    """Kirjautuneen käyttäjän tuotannon id (GET /auth/mina)."""
    vastaus = await client.get("/auth/mina")
    assert vastaus.status_code == 200, vastaus.text
    return vastaus.json()["tuotanto_id"]


async def tee_kyytilaisiksi(db_session, henkilo_idt: list[int], kuski_id: int | None = None) -> int:
    """P1b: KUSKI näkee vain omat kyytiläisensä. Luo päivän, jolla kuskilla
    on julkaistussa versiossa keikka jokaiselle annetulle henkilölle, ja
    palauttaa kuskin id:n (luo kuskin, jos sitä ei annettu). Kirjaudu
    sitten `kirjaudu(KayttajaRooli.KUSKI, kuski_id=...)`."""
    tuotanto = await hae_testituotanto(db_session)
    if kuski_id is None:
        kuski = Kuski(tuotanto_id=tuotanto.id, nimi="Kyytikuski", sopimus=SopimusTyyppi.KUUKAUSI)
        db_session.add(kuski)
        await db_session.flush()
        kuski_id = kuski.id
    paiva = Kuvauspaiva(tuotanto_id=tuotanto.id, pvm=date(2026, 8, 1), call_time=time(8, 0))
    db_session.add(paiva)
    await db_session.flush()
    pk = PaivaKuski(paiva_id=paiva.id, kuski_id=kuski_id)
    versio = AjolistaVersio(paiva_id=paiva.id, versio_nro=1, julkaistu=True)
    db_session.add_all([pk, versio])
    await db_session.flush()
    for nro, henkilo_id in enumerate(henkilo_idt, start=1):
        tehtava = Tehtava(
            paiva_id=paiva.id, tyyppi=TehtavaTyyppi.HENKILO, nimi=f"Nouto {nro}",
            henkilo_id=henkilo_id, mista_osoite="A", mihin_osoite="B",
        )
        db_session.add_all([tehtava, PaivaHenkilo(paiva_id=paiva.id, henkilo_id=henkilo_id)])
        await db_session.flush()
        db_session.add(Keikka(
            versio_id=versio.id, tehtava_id=tehtava.id, paiva_kuski_id=pk.id,
            nouto_klo=time(7, nro), jatto_klo=time(7, 30 + nro), jarjestys=nro,
        ))
    await db_session.commit()
    return kuski_id
