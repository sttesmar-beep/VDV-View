"""DFI: Abfahrten je Anzeiger, Übersicht und Regeln E1–E4 – Verstoß, Grenzfall, Gegenprobe."""

from __future__ import annotations

from pathlib import Path
from xml.sax.saxutils import escape

from fastapi.testclient import TestClient

from vdv_view.analyse import Analyse, analysiere, zusammenfassung
from vdv_view.app import erstelle_app
from vdv_view.dfi import E4_HINWEIS, E4_WARNUNG
from vdv_view.konfiguration import lade_konfiguration
from vdv_view.pruefung import FEHLER, HINWEIS, WARNUNG
from vdv_view.schemas import SchemaVerzeichnis

TAG = "2026-01-15"
NS = 'xmlns="http://www.vdv.de/ns/vdv453"'


def zeit(uhr: str | None) -> str | None:
    return f"{TAG}T{uhr}:00+01:00" if uhr else None


def lage(
    azb: str = "11",
    fahrt: str = "1#L1",
    status: str = "Ist",
    an: tuple[str | None, str | None] = ("10:00", "10:01"),
    ab: tuple[str | None, str | None] = ("10:00", "10:01"),
    ziel: str = "Groß-Gerau \"Süd\" 50% & Co; 'x'",
    zst: str = "10:00",
    verfall: str | None = None,
    extra: str = "",
    linie: str = "L1",
) -> str:
    """Eine AZBFahrplanlage; an/ab = (Plan, Prognose), None = Element fehlt.

    zst/verfall in Ortszeit (+01:00); extra wird vor HaltID eingefügt (z. B. AbfahrtFaelltAus).
    """
    teile = [
        f"<AZBID>{azb}</AZBID>",
        f"<FahrtID><FahrtBezeichner>{fahrt}</FahrtBezeichner><Betriebstag>{TAG}</Betriebstag></FahrtID>",
        f"<HstSeqZaehler>3</HstSeqZaehler><LinienID>{linie}</LinienID><LinienText>{linie}</LinienText>",
        f"<RichtungsID>1</RichtungsID><RichtungsText>{escape(ziel)}</RichtungsText>",
        f"<FahrtStatus>{status}</FahrtStatus>",
    ]
    for name, (plan, prognose) in (("Ankunftszeit", an), ("Abfahrtszeit", ab)):
        if plan:
            teile.append(f"<{name}AZBPlan>{zeit(plan)}</{name}AZBPlan>")
        if prognose:
            teile.append(f"<{name}AZBPrognose>{zeit(prognose)}</{name}AZBPrognose>")
    teile.append(f"{extra}<HaltID>H1</HaltID><HaltepositionsText>2</HaltepositionsText>")
    attribute = f'Zst="{zeit(zst)}"' + (f' VerfallZst="{zeit(verfall)}"' if verfall else "")
    return f"<AZBFahrplanlage {attribute}>{''.join(teile)}</AZBFahrplanlage>"


def antwort(*lagen: str) -> str:
    return (
        f'<DatenAbrufenAntwort {NS}><Bestaetigung Zst="{TAG}T09:00:00Z" Ergebnis="ok" '
        f'Fehlernummer="0"/><AZBNachricht Zst="{TAG}T09:00:00Z">{"".join(lagen)}'
        "</AZBNachricht></DatenAbrufenAntwort>"
    )


def abo(*anzeiger: str) -> str:
    abos = "".join(
        f'<AboAZB AboID="{i}" VerfallZst="{TAG}T23:00:00Z"><AZBID>{a}</AZBID>'
        "<Hysterese>60</Hysterese><Vorschauzeit>60</Vorschauzeit></AboAZB>"
        for i, a in enumerate(anzeiger, 1)
    )
    return f'<AboAnfrage {NS} Sender="S" Zst="{TAG}T08:00:00Z">{abos}</AboAnfrage>'


def pruefe(*dokumente: str) -> Analyse:
    text = "\n".join(dokumente)
    return analysiere([("dfi.xml", text.encode("utf-8"))], SchemaVerzeichnis(Path("/nicht/da")))


def e_befunde(analyse: Analyse) -> list[tuple[str, str]]:
    return [(b.regel, b.schwere) for b in analyse.befunde if b.regel.startswith("E")]


def test_gegenprobe_saubere_abfahrten() -> None:
    analyse = pruefe(
        abo("11", "12"),
        antwort(lage(), lage(fahrt="2#L1", status="Soll", an=("10:10", None), ab=("10:11", None))),
        antwort(lage(an=("10:00", "10:03"), ab=("10:00", "10:03"))),
    )
    assert e_befunde(analyse) == []
    assert len(analyse.abfahrten) == 2
    erste = analyse.abfahrten[0]
    assert (erste.azb_id, erste.fahrt, erste.steig, len(erste.meldungen)) == ("11", "1#L1", "2", 2)
    assert erste.ziel == "Groß-Gerau \"Süd\" 50% & Co; 'x'"


def test_uebersicht_je_anzeiger_mit_stummen_und_ohne_abo() -> None:
    analyse = pruefe(
        abo("11", "99"),
        antwort(lage(), lage(azb="22", status="Soll", an=(None, None), ab=("10:05", None))),
    )
    anzeiger = {a.azb_id: a for a in analyse.anzeiger}
    assert list(anzeiger) == ["11", "22", "99"]
    assert (anzeiger["11"].abo, anzeiger["11"].abfahrten, anzeiger["11"].ist) == (True, 1, 1)
    assert (anzeiger["22"].abo, anzeiger["22"].soll, anzeiger["22"].ist_anteil) == (False, 1, 0.0)
    assert (anzeiger["99"].abo, anzeiger["99"].abfahrten, anzeiger["99"].meldungen) == (True, 0, 0)
    assert "Anzeiger: 99 | Abo ja | 0 Abfahrten | 0 Meldungen" in zusammenfassung(analyse)


def test_e1_abfahrt_vor_ankunft_plan_und_prognose() -> None:
    analyse = pruefe(antwort(lage(an=("10:05", "10:07"), ab=("10:00", "10:06"))))
    assert e_befunde(analyse) == [("E1", FEHLER), ("E1", FEHLER)]
    texte = [b.text for b in analyse.befunde if b.regel == "E1"]
    assert texte[0].startswith("Plan: Abfahrt vor Ankunft – Linie L1 → Groß-Gerau")
    assert texte[0].endswith("am Anzeiger 11: an 10:05:00+01:00, ab 10:00:00+01:00")
    assert texte[1].startswith("Prognose: Abfahrt vor Ankunft")
    # Grenzfall: gleiche Zeit ist erlaubt
    assert e_befunde(pruefe(antwort(lage(an=("10:00", "10:01"), ab=("10:00", "10:01"))))) == []


def test_e2_planzeit_geaendert() -> None:
    analyse = pruefe(antwort(lage()), antwort(lage(ab=("10:02", "10:02"))))
    assert e_befunde(analyse) == [("E2", WARNUNG)]
    befund = next(b for b in analyse.befunde if b.regel == "E2")
    assert befund.text.startswith("Planzeit geändert: Abfahrt 10:00:00+01:00 → 10:02:00+01:00")
    assert befund.telegramm == 2 and befund.zeile > 0


def test_e3_status_ist_ohne_prognose() -> None:
    analyse = pruefe(antwort(lage(an=("10:00", None), ab=("10:00", None))))
    assert e_befunde(analyse) == [("E3", WARNUNG)]
    # Gegenprobe: Soll ohne Prognose ist in Ordnung, eine Prognose (nur Ankunft) genügt
    soll = lage(status="Soll", an=("10:00", None), ab=("10:00", None))
    assert e_befunde(pruefe(antwort(soll))) == []
    assert e_befunde(pruefe(antwort(lage(ab=("10:00", None))))) == []


def test_e4_prognose_springt_zurueck_mit_grenzen() -> None:
    assert E4_HINWEIS.total_seconds() == 300 and E4_WARNUNG.total_seconds() == 900

    def sprung(vorher: str, nachher: str) -> list[tuple[str, str]]:
        return e_befunde(
            pruefe(
                antwort(lage(an=("10:00", vorher), ab=("10:00", vorher))),
                antwort(lage(an=("10:00", nachher), ab=("10:00", nachher))),
            )
        )

    assert sprung("10:20", "10:16") == []  # 4 min
    assert sprung("10:20", "10:15") == [("E4", HINWEIS)]  # genau 5 min
    assert sprung("10:20", "10:06") == [("E4", HINWEIS)]  # 14 min
    assert sprung("10:20", "10:05") == [("E4", WARNUNG)]  # genau 15 min
    assert sprung("10:05", "10:30") == []  # nach vorn: Verspätung wächst, erlaubt
    befund = pruefe(
        antwort(lage(an=("10:00", "10:20"), ab=("10:00", "10:20"))),
        antwort(lage(an=("10:00", "10:05"), ab=("10:00", "10:05"))),
    ).befunde
    assert [b.text for b in befund if b.regel == "E4"] == [
        "Prognose springt zurück: 10:20:00+01:00 → 10:05:00+01:00 (−15 min) – "
        "Linie L1 → Groß-Gerau \"Süd\" 50% & Co; 'x' am Anzeiger 11"
    ]


def test_zeiten_ohne_zeitzone_brechen_nicht_ab() -> None:
    gemischt = lage().replace(
        f"{TAG}T10:00:00+01:00</AbfahrtszeitAZBPlan>", f"{TAG}T09:00:00</AbfahrtszeitAZBPlan>"
    )
    assert e_befunde(pruefe(antwort(gemischt))) == []


def test_ohne_dfi_keine_anzeiger() -> None:
    analyse = pruefe(f'<StatusAnfrage {NS} Sender="S" Zst="{TAG}T08:00:00Z"/>')
    assert analyse.abfahrten == [] and analyse.anzeiger == []
    assert "Anzeiger:" not in zusammenfassung(analyse)


def test_oberflaeche_zeigt_anzeigertabelle() -> None:
    client = TestClient(erstelle_app(lade_konfiguration()))
    text = "\n".join([abo("11", "99"), antwort(lage(an=("10:05", "10:07"), ab=("10:00", "10:06")))])
    antwort_seite = client.post("/pruefen", data={"text": text}, follow_redirects=False)
    assert antwort_seite.status_code == 303
    seite = client.get(antwort_seite.headers["location"]).text
    assert 'id="anzeigertabelle"' in seite
    tabelle = seite.split('id="anzeigertabelle"', 1)[1].split("</table>", 1)[0]
    assert tabelle.count("<tr>") == 3  # Kopf + 2 Anzeiger
    assert ">99</a></td>" in tabelle and '<td class="zahl fehlerzahl">0</td>' in tabelle
    assert '<td class="zahl fehlerzahl">2</td>' in tabelle  # 2 Fehler E1 bei Anzeiger 11
