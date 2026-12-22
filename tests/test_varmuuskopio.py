"""Testit varmuuskopioskriptille (scripts/varmuuskopio.py).

Dockeria ei tarvita: kontissa ajettavat komennot korvataan. Oikea
kopiointi ja palautus kokeillaan aina skriptin omassa palautuskokeessa.
"""

from datetime import datetime

import pytest

from scripts import varmuuskopio as vk

NYT = datetime(2026, 12, 22, 12, 0, 0)
SISALTO = {"alembic_version": (1, "a"), "henkilo": (3, "b")}


def _tee(kansio, *nimet):
    for nimi in nimet:
        (kansio / nimi).write_bytes(b"x")


@pytest.fixture
def kontti(monkeypatch):
    """Korvaa kontin. `kontti.lahde` ja `kontti.palautettu` ovat kantojen
    sisällöt, `kontti.ajot` lista ajetuista skripteistä."""

    class Kontti:
        lahde = dict(SISALTO)
        palautettu = dict(SISALTO)
        palautusvirhe = False
        ajot: list = []

    k = Kontti()
    k.ajot = []

    def aja(skripti, syote, *, tiedosto=None, ulos=None):
        k.ajot.append((skripti, syote))
        if skripti == vk._KOPIOI:
            ulos.write(b"salattu")
        if skripti == vk._PALAUTA and k.palautusvirhe:
            raise vk.KopioVirhe("väärä salasana")
        return b""

    monkeypatch.setattr(vk, "_aja", aja)
    monkeypatch.setattr(
        vk, "tiivisteet",
        lambda y: k.palautettu if y.kanta.startswith("palautuskoe_") else k.lahde,
    )
    return k


def test_ota_tekee_kopion_ja_poistaa_koekannan(tmp_path, kontti):
    valmis = vk.ota(tmp_path, "paikallinen", vk.Yhteys(kanta="ajuri"), "s" * 14, NYT)
    assert valmis.name == "ajuri-paikallinen-2026-12-22_120000.dump.gpg"
    assert list(tmp_path.iterdir()) == [valmis]
    skripti, syote = kontti.ajot[-1]
    assert skripti == vk._POISTA_KANTA
    assert b"palautuskoe_" in syote


def test_eroava_sisalto_hylkaa_kopion(tmp_path, kontti):
    kontti.palautettu = {**SISALTO, "henkilo": (3, "eri")}
    with pytest.raises(vk.KopioVirhe, match="henkilo"):
        vk.ota(tmp_path, "paikallinen", vk.Yhteys(kanta="ajuri"), "s" * 14, NYT)
    assert list(tmp_path.iterdir()) == []


def test_puuttuva_taulu_hylkaa_kopion(tmp_path, kontti):
    kontti.palautettu = {"alembic_version": (1, "a")}
    with pytest.raises(vk.KopioVirhe, match="henkilo"):
        vk.ota(tmp_path, "paikallinen", vk.Yhteys(kanta="ajuri"), "s" * 14, NYT)


def test_epaonnistunut_palautus_poistaa_vain_koekannan(tmp_path, kontti):
    kontti.palautusvirhe = True
    with pytest.raises(vk.KopioVirhe):
        vk.ota(tmp_path, "paikallinen", vk.Yhteys(kanta="ajuri"), "s" * 14, NYT)
    poistot = [s for skripti, s in kontti.ajot if skripti == vk._POISTA_KANTA]
    assert poistot and all(b"palautuskoe_" in s for s in poistot)
    assert list(tmp_path.iterdir()) == []


def test_palauta_ei_poista_olemassa_olevaa_kantaa(tmp_path, monkeypatch):
    ajot = []

    def aja(skripti, syote, **_):
        ajot.append(skripti)
        raise vk.KopioVirhe("database already exists")

    monkeypatch.setattr(vk, "_aja", aja)
    with pytest.raises(vk.KopioVirhe):
        vk.palauta_kantaan(tmp_path / "x", "s", vk.Yhteys(kanta="ajuri"))
    assert ajot == [vk._LUO_KANTA]


def test_siivous_poistaa_vain_saman_lahteen_vanhat(tmp_path, capsys):
    vanha = "ajuri-paikallinen-2026-12-08_115959.dump.gpg"
    rajalla = "ajuri-paikallinen-2026-12-08_120000.dump.gpg"
    render = "ajuri-render-2026-11-01_120000.dump.gpg"
    _tee(tmp_path, vanha, rajalla, render, "muistiinpanot.txt", "ajuri-vanha.dump.gpg")
    vk.siivoa(tmp_path, "paikallinen", NYT)
    assert {p.name for p in tmp_path.iterdir()} == {
        rajalla, render, "muistiinpanot.txt", "ajuri-vanha.dump.gpg",
    }
    assert render in capsys.readouterr().out


def test_kopiot_jarjestetaan_ottoajan_mukaan(tmp_path):
    _tee(
        tmp_path,
        "ajuri-render-2026-12-01_120000.dump.gpg",
        "ajuri-paikallinen-2026-12-20_120000.dump.gpg",
    )
    assert vk.kopiot(tmp_path)[-1].name.startswith("ajuri-paikallinen")


def test_kansio_ei_saa_olla_repossa(tmp_path):
    with pytest.raises(vk.KopioVirhe, match="git"):
        vk.tarkista_kansio(vk.JUURI / "kopiot")
    (tmp_path / ".git").mkdir()
    with pytest.raises(vk.KopioVirhe, match="git"):
        vk.tarkista_kansio(tmp_path / "a" / "b")


def test_lue_url():
    y = vk.lue_url("postgresql://ajuri:s%40la@dpg-x.frankfurt-postgres.render.com/ajuri_ab?ssl=require")
    assert y == vk.Yhteys("dpg-x.frankfurt-postgres.render.com", "5432", "ajuri", "s@la", "ajuri_ab")


@pytest.mark.parametrize("url", ["https://a:b@c/d", "postgresql://c/d", "postgresql://a:b@c"])
def test_lue_url_hylkaa_puutteellisen(url):
    with pytest.raises(vk.KopioVirhe) as e:
        vk.lue_url(url)
    assert "a:b" not in str(e.value)


@pytest.mark.parametrize("url_kanta, ok", [("ajuri", True), ("toinen", False)])
def test_env_kantojen_pitaa_tasmata(tmp_path, monkeypatch, url_kanta, ok):
    (tmp_path / ".env").write_text(
        f"POSTGRES_DB=ajuri\nDATABASE_URL=postgresql+asyncpg://a:b@localhost:5433/{url_kanta}\n"
    )
    monkeypatch.setattr(vk, "JUURI", tmp_path)
    if ok:
        assert vk.paikallinen_yhteys().kanta == "ajuri"
    else:
        with pytest.raises(vk.KopioVirhe, match="toinen"):
            vk.paikallinen_yhteys()


def test_salasana_kysytaan_kahdesti_ja_pituus_tarkistetaan(monkeypatch):
    monkeypatch.delenv(vk.SALASANA_MUUTTUJA, raising=False)
    vastaukset = iter(["oikea-salasana-1", "oikea-salasana-2", "lyhyt", "lyhyt"])
    monkeypatch.setattr(vk.getpass, "getpass", lambda _: next(vastaukset))
    with pytest.raises(vk.KopioVirhe, match="täsmää"):
        vk.kysy_salasana(uusi=True)
    with pytest.raises(vk.KopioVirhe, match="vähintään"):
        vk.kysy_salasana(uusi=True)
