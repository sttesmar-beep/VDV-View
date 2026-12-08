"""Test-Anzeiger: was steht zur Zeit T auf der Tafel – Regeln, Grenzfälle, Seite."""

from __future__ import annotations

import time
from collections.abc import Iterator
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from tests.test_dfi import NS, TAG, abo, antwort, e_befunde, lage, pruefe
from vdv_view.app import erstelle_app
from vdv_view.dfi import COUNTDOWN, Tafel, tafel
from vdv_view.konfiguration import lade_konfiguration


@pytest.fixture(autouse=True)
def ortszeit_berlin(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Die Tafel zeigt Ortszeit; Tests laufen unabhängig von der Zone des Rechners."""
    if not hasattr(time, "tzset"):
        pytest.skip("Zeitzone lässt sich auf diesem System nicht umstellen")
    monkeypatch.setenv("TZ", "Europe/Berlin")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def um(uhr: str) -> datetime:
    return datetime.fromisoformat(f"{TAG}T{uhr}:00+01:00")


def zeige(*dokumente: str, uhr: str, zeilen: int = 8) -> Tafel:
    analyse = pruefe(*dokumente)
    return tafel(analyse.abfahrten, "11", um(uhr), zeilen)


def kurz(t: Tafel) -> list[tuple[str, str, str]]:
    return [(z.linie, z.anzeige, z.verspaetung) for z in t.zeilen]


def test_grundfall_sortiert_mit_countdown_uhrzeit_und_verspaetung() -> None:
    t = zeige(
        antwort(
            lage(
                fahrt="2#L2",
                linie="L2",
                status="Soll",
                an=(None, None),
                ab=("10:30", None),
                zst="09:50",
            ),
            lage(zst="09:50", an=(None, None), ab=("10:00", "10:03")),
            lage(azb="22", fahrt="3#L3", linie="L3"),  # anderer Anzeiger
        ),
        uhr="09:55",
    )
    assert kurz(t) == [("L1", "8 min", "+3"), ("L2", "10:30", "")]
    erste = t.zeilen[0]
    assert (erste.ziel, erste.steig, erste.prognose, erste.faellt_aus) == (
        "Groß-Gerau \"Süd\" 50% & Co; 'x'",
        "2",
        True,
        False,
    )
    assert t.zeilen[1].prognose is False
    assert t.weitere == 0 and t.uhrzeit == "09:55"


def test_nur_bis_t_empfangene_meldungen_zaehlen_letzte_gilt() -> None:
    dokumente = (
        antwort(lage(zst="09:40", an=(None, None), ab=("10:00", "10:01"))),
        antwort(lage(zst="09:50", an=(None, None), ab=("10:00", "10:04"))),
    )
    assert kurz(zeige(*dokumente, uhr="09:39")) == []
    assert kurz(zeige(*dokumente, uhr="09:40")) == [("L1", "10:01", "+1")]
    assert kurz(zeige(*dokumente, uhr="09:49")) == [("L1", "12 min", "+1")]
    assert kurz(zeige(*dokumente, uhr="09:50")) == [("L1", "14 min", "+4")]


def test_countdown_grenze_und_sofort_und_vorbei() -> None:
    assert COUNTDOWN.total_seconds() == 15 * 60
    dokument = antwort(lage(zst="09:00", an=(None, None), ab=("10:00", "10:00")))
    assert kurz(zeige(dokument, uhr="09:44")) == [("L1", "10:00", "")]  # 16 min
    assert kurz(zeige(dokument, uhr="09:45")) == [("L1", "15 min", "")]  # genau 15 min
    assert kurz(zeige(dokument, uhr="10:00")) == [("L1", "sofort", "")]
    assert kurz(zeige(dokument, uhr="10:01")) == []  # Abfahrt vorbei


def test_verfall_nimmt_abfahrt_vom_anzeiger() -> None:
    dokument = antwort(lage(zst="09:00", verfall="09:50", ab=("10:00", "10:01")))
    assert kurz(zeige(dokument, uhr="09:49")) == [("L1", "12 min", "+1")]
    assert kurz(zeige(dokument, uhr="09:50")) == []


def test_loeschen_und_bereich_verlassen() -> None:
    loeschen = (
        f'<DatenAbrufenAntwort {NS}><AZBNachricht Zst="{TAG}T09:00:00Z">'
        f'<AZBFahrtLoeschen Zst="{TAG}T09:30:00+01:00"><AZBID>11</AZBID><FahrtID>'
        f"<FahrtBezeichner>1#L1</FahrtBezeichner><Betriebstag>{TAG}</Betriebstag></FahrtID>"
        "<HstSeqZaehler>3</HstSeqZaehler><LinienID>L1</LinienID><LinienText>L1</LinienText>"
        "<RichtungsID>1</RichtungsID><RichtungsText>Z</RichtungsText></AZBFahrtLoeschen>"
        "</AZBNachricht></DatenAbrufenAntwort>"
    )
    erst = antwort(lage(zst="09:00"))
    assert kurz(zeige(erst, loeschen, uhr="09:29")) != []
    assert kurz(zeige(erst, loeschen, uhr="09:30")) == []
    # Löschmeldungen lösen keine Regeln E1–E4 aus
    assert e_befunde(pruefe(erst, loeschen, antwort(lage(zst="09:40")))) == []
    verlassen = antwort(
        lage(zst="09:40", extra="<AZBMeldungsart>BereichVerlassen</AZBMeldungsart>")
    )
    assert kurz(zeige(erst, verlassen, uhr="09:40")) == []


def test_ausfall_bleibt_bis_zur_planzeit_sichtbar() -> None:
    faellt = antwort(
        lage(zst="09:00", ab=("10:00", "10:05"), extra="<AbfahrtFaelltAus>true</AbfahrtFaelltAus>")
    )
    t = zeige(faellt, uhr="09:50")
    assert kurz(t) == [("L1", "fällt aus", "")] and t.zeilen[0].faellt_aus
    assert kurz(zeige(faellt, uhr="10:01")) == []
    ausfall = antwort(lage(zst="09:00", extra="<AZBMeldungsart>Ausfall</AZBMeldungsart>"))
    assert kurz(zeige(ausfall, uhr="09:50")) == [("L1", "fällt aus", "")]


def test_endende_fahrt_nur_mit_ankunft() -> None:
    t = zeige(antwort(lage(zst="09:00", an=("10:00", "10:02"), ab=(None, None))), uhr="09:50")
    assert kurz(t) == [("L1", "12 min", "+2")] and t.zeilen[0].ankunft


def test_zeilenzahl_und_weitere() -> None:
    lagen = [
        lage(fahrt=f"{i}#L1", ab=(f"10:{i:02d}", None), status="Soll", zst="08:00")
        for i in range(10, 15)
    ]
    t = zeige(antwort(*lagen), uhr="09:00", zeilen=3)
    assert [z.anzeige for z in t.zeilen] == ["10:10", "10:11", "10:12"] and t.weitere == 2


def test_ohne_zeitzone_und_leerer_anzeiger() -> None:
    ohne_zone = lage().replace(f'Zst="{TAG}T10:00:00+01:00"', f'Zst="{TAG}T10:00:00"')
    assert kurz(zeige(antwort(ohne_zone), uhr="10:00")) == []  # nicht vergleichbar: nicht zeigen
    assert tafel([], "11", um("10:00")).zeilen == []


@pytest.fixture
def client() -> TestClient:
    return TestClient(erstelle_app(lade_konfiguration()))


def _hochladen(client: TestClient, *dokumente: str) -> str:
    antwort_seite = client.post(
        "/pruefen", data={"text": "\n".join(dokumente)}, follow_redirects=False
    )
    assert antwort_seite.status_code == 303
    return str(antwort_seite.headers["location"])


def test_seite_mit_tafel_regler_und_teilansicht(client: TestClient) -> None:
    ort = _hochladen(
        client,
        abo("11", "de:06534:11088"),
        antwort(lage(zst="09:40", ab=("10:00", "10:03"))),
        antwort(
            lage(zst="09:50", fahrt="2#L2", linie="L2&lt;b&gt;", ab=("10:20", None), status="Soll")
        ),
    )
    uebersicht = client.get(ort).text
    assert f'href="{ort}/anzeiger/11"' in uebersicht
    assert f'href="{ort}/anzeiger/de%3A06534%3A11088"' in uebersicht

    seite = client.get(f"{ort}/anzeiger/11").text
    assert 'id="tafel"' in seite and 'type="range"' in seite and 'id="abspielen"' in seite
    start, ende = int(um("09:40").timestamp()), int(um("09:50").timestamp())
    assert f'min="{start}"' in seite and f'max="{ende}"' in seite

    zeitpunkt = int(um("09:55").timestamp())
    teil = client.get(f"{ort}/anzeiger/11/tafel", params={"zeit": zeitpunkt, "zeilen": 1})
    assert teil.status_code == 200 and "<html" not in teil.text
    assert "8 min" in teil.text and "+3" in teil.text and "1 weitere" in teil.text
    alles = client.get(f"{ort}/anzeiger/11", params={"zeit": zeitpunkt}).text
    assert "L2&lt;b&gt;" in alles and "L2<b>" not in alles  # Linientext wird maskiert

    assert client.get(f"{ort}/anzeiger/de:06534:11088").status_code == 200  # stumm, leere Tafel
    assert client.get(f"{ort}/anzeiger/unbekannt").status_code == 404
    assert client.get(f"{ort}/anzeiger/11/tafel", params={"zeit": "x"}).status_code == 422
    assert (
        client.get(f"{ort}/anzeiger/11/tafel", params={"zeit": zeitpunkt, "zeilen": 0}).status_code
        == 422
    )


# --- E6: dieselbe Abfahrt doppelt am Anzeiger (zwei Fahrtkennungen) ---------------------------


def doppelt(*, verfall_alt: str | None = None, loeschen_um: str | None = None) -> list[str]:
    """Alte Kennung um 09:00, neue um 09:30 – gleiche Linie, Ziel und Planzeit 10:00."""
    dokumente = [
        antwort(lage(zst="09:00", fahrt="9#X#800666", ab=("10:00", "10:01"), verfall=verfall_alt))
    ]
    if loeschen_um:
        dokumente.append(
            f'<DatenAbrufenAntwort {NS}><AZBNachricht Zst="{TAG}T09:00:00Z">'
            f'<AZBFahrtLoeschen Zst="{TAG}T{loeschen_um}:00+01:00"><AZBID>11</AZBID><FahrtID>'
            f"<FahrtBezeichner>9#X#800666</FahrtBezeichner><Betriebstag>{TAG}</Betriebstag>"
            "</FahrtID><HstSeqZaehler>3</HstSeqZaehler><LinienID>L1</LinienID>"
            "<LinienText>L1</LinienText><RichtungsID>1</RichtungsID><RichtungsText>Z"
            "</RichtungsText></AZBFahrtLoeschen></AZBNachricht></DatenAbrufenAntwort>"
        )
    dokumente.append(antwort(lage(zst="09:30", fahrt="9#X#800677", ab=("10:00", "10:02"))))
    analyse = pruefe(*dokumente)
    return [b.text for b in analyse.befunde if b.regel == "E6"]


def test_e6_abfahrt_doppelt_mit_zwei_kennungen() -> None:
    texte = doppelt()
    assert texte == [
        "Abfahrt doppelt am Anzeiger 11: Linie L1 → Groß-Gerau \"Süd\" 50% & Co; 'x' "
        "Plan 10:00:00+01:00 als 9#X#800677, zugleich noch 9#X#800666 – alte Kennung nicht "
        "gelöscht?"
    ]
    analyse = pruefe(
        antwort(lage(zst="09:00", fahrt="9#X#800666", ab=("10:00", "10:01"))),
        antwort(lage(zst="09:30", fahrt="9#X#800677", ab=("10:00", "10:02"))),
    )
    befund = next(b for b in analyse.befunde if b.regel == "E6")
    assert (befund.schwere, befund.telegramm) == ("Warnung", 2)
    assert analyse.anzeiger[0].befunde["Warnung"] == 1


def test_e6_gegenproben_geloescht_verfallen_andere_zeit() -> None:
    assert doppelt(loeschen_um="09:20") == []  # alte Kennung vorher gelöscht
    assert doppelt(verfall_alt="09:30") == []  # alte Kennung genau beim Eintreffen verfallen
    assert len(doppelt(verfall_alt="09:31")) == 1  # Grenzfall: eine Minute Überschneidung
    andere_zeit = pruefe(
        antwort(lage(zst="09:00", fahrt="9#X#800666", ab=("10:00", "10:01"))),
        antwort(lage(zst="09:30", fahrt="10#X#800677", ab=("10:20", None))),
    )
    assert e_befunde(andere_zeit) == []  # Takt: gleiche Linie, andere Planzeit
    gleiche_kennung = pruefe(
        antwort(lage(zst="09:00", ab=("10:00", "10:01"))),
        antwort(lage(zst="09:30", ab=("10:00", "10:02"))),
    )
    assert e_befunde(gleiche_kennung) == []


def test_tafel_markiert_doppelte_zeilen() -> None:
    dokumente = (
        antwort(lage(zst="09:00", fahrt="9#X#800666", ab=("10:00", "10:01"))),
        antwort(lage(zst="09:30", fahrt="9#X#800677", ab=("10:00", "10:02"))),
        antwort(lage(zst="09:30", fahrt="7#Y", linie="L7", ab=("10:05", None), status="Soll")),
    )
    t = zeige(*dokumente, uhr="09:45")
    assert [(z.linie, z.doppelt) for z in t.zeilen] == [("L1", True), ("L1", True), ("L7", False)]
    assert [z.doppelt for z in zeige(*dokumente, uhr="09:15").zeilen] == [False]


def test_tafelseite_zeigt_doppelt(client: TestClient) -> None:
    ort = _hochladen(
        client,
        antwort(lage(zst="09:00", fahrt="9#X#800666", ab=("10:00", "10:01"))),
        antwort(lage(zst="09:30", fahrt="9#X#800677", ab=("10:00", "10:02"))),
    )
    zeitpunkt = int(um("09:45").timestamp())
    teil = client.get(f"{ort}/anzeiger/11/tafel", params={"zeit": zeitpunkt}).text
    assert teil.count(' doppelt"') == 2  # beide Tafelzeilen markiert
    assert teil.count(">doppelt<") == 4  # Tafel und Kopf der Meldung


# --- Meldungen unter der Tafel: Ausschnitt, Verlauf, Befunde -----------------------------------


def test_ausschnitte_je_tafelzeile_mit_verlauf_und_befunden() -> None:
    from vdv_view.dfi import ausschnitte

    analyse = pruefe(
        antwort(lage(zst="09:00", fahrt="9#X#800666", ab=("10:00", "10:01"), verfall="10:30")),
        antwort(lage(zst="09:20", fahrt="9#X#800666", ab=("10:00", "10:03"))),
        antwort(lage(zst="09:30", fahrt="9#X#800677", ab=("10:00", "10:05"))),
        antwort(lage(zst="09:50", fahrt="9#X#800666", ab=("10:00", "10:04"))),  # nach T
    )
    t = tafel(analyse.abfahrten, "11", um("09:45"))
    liste = ausschnitte(t, analyse.telegramme, analyse.befunde)
    assert [(a.fahrt, a.telegramm) for a in liste] == [("9#X#800666", 2), ("9#X#800677", 3)]
    assert [a.nummer for a in liste] == [z.nummer for z in t.zeilen]

    alt, neu = liste
    # Ausschnitt = genau das AZBFahrplanlage-Element mit Zeilennummern wie im Telegramm
    assert alt.zeilen[0].text.lstrip().startswith("<AZBFahrplanlage")
    assert alt.zeilen[-1].text.rstrip().endswith("</AZBFahrplanlage>")
    telegramm = analyse.telegramm(2)
    assert telegramm is not None
    assert all(telegramm.xml.splitlines()[z.nr - 1] == z.text for z in alt.zeilen)
    wichtig = [z.text.strip() for z in alt.zeilen if z.wichtig]
    assert any("<AbfahrtszeitAZBPrognose>" in w for w in wichtig)
    assert any("<FahrtStatus>" in w for w in wichtig)
    assert not any("<LinienText>" in w for w in wichtig)

    # Verlauf: frühere Meldungen derselben Abfahrt bis T, neueste zuerst; spätere fehlen
    assert [v.telegramm for v in alt.verlauf] == [1]
    assert neu.verlauf == []
    # Befunde an der Meldung: E6 an der neuen Kennung
    assert [b.regel for b in neu.befunde] == ["E6"] and alt.befunde == []


def test_ausschnitt_markiert_verfall_und_ausfall() -> None:
    from vdv_view.dfi import ausschnitte

    xml = lage(
        zst="09:00",
        verfall="10:30",
        ab=("10:00", "10:05"),
        extra="<AbfahrtFaelltAus>true</AbfahrtFaelltAus>",
    )
    analyse = pruefe(antwort(xml))
    (a,) = ausschnitte(
        tafel(analyse.abfahrten, "11", um("09:30")), analyse.telegramme, analyse.befunde
    )
    wichtig = " ".join(z.text for z in a.zeilen if z.wichtig)
    assert "VerfallZst=" in wichtig and "<AbfahrtFaelltAus>" in wichtig


def test_tafelseite_zeigt_meldungen_unter_der_tafel(client: TestClient) -> None:
    ort = _hochladen(
        client,
        antwort(lage(zst="09:00", fahrt="9#X#800666", ab=("10:00", "10:01"), ziel="<Süd> & 'x'")),
        antwort(lage(zst="09:30", fahrt="9#X#800677", ab=("10:00", "10:02"), ziel="<Süd> & 'x'")),
    )
    teil = client.get(
        f"{ort}/anzeiger/11/tafel", params={"zeit": int(um("09:45").timestamp())}
    ).text
    assert teil.count('<details class="tafelmeldung') == 2
    assert teil.count("data-abfahrt=") == 4  # je Abfahrt Tafelzeile + Meldung
    assert f'href="{ort}/telegramm/2#z' in teil
    assert "&lt;Süd&gt; &amp; &#39;x&#39;" in teil  # Tafelzeile: Text maskiert
    assert "&amp;lt;Süd&amp;gt; &amp;amp;" in teil  # Ausschnitt: XML-Quelltext maskiert
    assert "<Süd>" not in teil
    assert 'class="marke-schwere warnung"' in teil and "E6" in teil


def test_befund_einer_frueheren_meldung_steht_an_der_abfahrt() -> None:
    from vdv_view.dfi import ausschnitte

    analyse = pruefe(
        antwort(lage(zst="09:00", fahrt="9#X#800666", ab=("10:00", "10:01"))),
        antwort(lage(zst="09:30", fahrt="9#X#800677", ab=("10:00", "10:02"))),  # E6 hier
        antwort(lage(zst="09:40", fahrt="9#X#800677", ab=("10:00", "10:03"))),
    )
    liste = ausschnitte(
        tafel(analyse.abfahrten, "11", um("09:45")), analyse.telegramme, analyse.befunde
    )
    neu = next(a for a in liste if a.fahrt == "9#X#800677")
    assert neu.befunde == [] and [b.regel for b in neu.alle_befunde] == ["E6"]


# --- Zuordnung Tafelzeile ↔ Meldung: Nummer, Farbe, Kopf in Tafel-Optik ------------------------


def test_tafelzeilen_tragen_position_und_farbe_im_kreis() -> None:
    from vdv_view.dfi import TAFEL_FARBEN

    dokumente = [
        antwort(lage(zst="09:00", fahrt=f"{i}#L{i}", linie=f"L{i:02d}", ab=(f"10:{i:02d}", None)))
        for i in range(TAFEL_FARBEN + 2)
    ]
    t = zeige(*dokumente, uhr="09:30", zeilen=TAFEL_FARBEN + 2)
    assert [z.position for z in t.zeilen] == list(range(1, TAFEL_FARBEN + 3))
    farben = [z.farbe for z in t.zeilen]
    assert farben[:TAFEL_FARBEN] == list(range(TAFEL_FARBEN))  # Nachbarn nie gleich
    assert farben[TAFEL_FARBEN:] == [0, 1]  # danach wiederholt; die Nummer bleibt eindeutig


def test_ausschnitt_kennt_seine_tafelzeile() -> None:
    from vdv_view.dfi import ausschnitte

    analyse = pruefe(
        antwort(lage(zst="09:00", fahrt="2#L2", linie="L2", ab=("10:20", None))),
        antwort(lage(zst="09:00", fahrt="1#L1", linie="L1", ab=("10:00", "10:03"))),
    )
    t = tafel(analyse.abfahrten, "11", um("09:30"))
    liste = ausschnitte(t, analyse.telegramme, analyse.befunde)
    assert [(a.position, a.zeile.linie, a.farbe) for a in liste] == [(1, "L1", 0), (2, "L2", 1)]
    assert [a.zeile for a in liste] == t.zeilen


def test_tafelseite_ordnet_zeile_und_meldung_sichtbar_zu(client: TestClient) -> None:
    ort = _hochladen(
        client,
        antwort(lage(zst="09:00", fahrt="1#L1", linie="L1", ab=("10:00", "10:03"))),
        antwort(lage(zst="09:00", fahrt="2#L2", linie="L2", ab=("10:20", None), ziel="Süd")),
    )
    teil = client.get(
        f"{ort}/anzeiger/11/tafel", params={"zeit": int(um("09:50").timestamp())}
    ).text
    # Tafel und Meldungen nebeneinander in einem gemeinsamen Bereich
    assert teil.lstrip().startswith('<div class="tafelbereich">')
    # Nummer im farbigen Kreis an Tafelzeile und Meldung, gleiche Farbe
    assert teil.count('<span class="tafel-nummer farbe-0">1</span>') == 2
    assert teil.count('<span class="tafel-nummer farbe-1">2</span>') == 2
    assert teil.count('class="farbe-0"') == 1 and 'class="tafelmeldung farbe-0"' in teil
    # Meldungen zugeklappt; Kopf zeigt die Tafelzeile so, wie sie auf der Tafel steht
    assert teil.count('<details class="tafelmeldung') == 2 and " open" not in teil
    kopf = teil.split('<details class="tafelmeldung farbe-0"')[1].split("</summary>")[0]
    assert "L1" in kopf and "13 min" in kopf and "+3" in kopf and "1#L1" in kopf
    kopf = teil.split('<details class="tafelmeldung farbe-1"')[1].split("</summary>")[0]
    assert "Süd" in kopf and "10:20" in kopf
