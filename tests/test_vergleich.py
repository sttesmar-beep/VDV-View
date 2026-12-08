"""Vergleich zweier Prüfungen: je Regel und je Befundmuster weg / neu / geblieben."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.test_dfi import antwort, lage
from tests.test_kommunikation import mitschnitt
from vdv_view.analyse import Ablage
from vdv_view.app import erstelle_app
from vdv_view.konfiguration import lade_konfiguration
from vdv_view.vergleich import muster, vergleiche


def test_muster_blendet_zeiten_aus_kennungen_bleiben() -> None:
    a = "Doppelt am Anzeiger 11: Plan 15:40:00+01:00 als 9#X#800677, um 2026-12-07T13:49:46Z"
    b = "Doppelt am Anzeiger 11: Plan 16:10:00+01:00 als 9#X#800677, um 2026-12-08T08:00:00Z"
    assert muster(a) == muster(b)
    assert muster("Antwort nach 5,2 s um 09:06:40") == muster("Antwort nach 12,0 s um 10:00:00")
    assert muster("Anzeiger 11") != muster("Anzeiger 12")


def _e4(fahrt: str, azb: str = "11") -> list[tuple[float, str]]:
    """Zwei Meldungen mit Prognose-Rücksprung (E4) für eine Fahrt."""
    return [
        (60, antwort(lage(azb=azb, fahrt=fahrt, zst="09:01", ab=("10:00", "10:10")))),
        (120, antwort(lage(azb=azb, fahrt=fahrt, zst="09:02", ab=("10:00", "10:04")))),
    ]


def test_vergleich_je_regel_und_muster() -> None:
    alt = mitschnitt(*_e4("1#L1"), *_e4("2#L2", azb="12"), dienst="DFI")
    neu = mitschnitt(*_e4("1#L1"), dienst="DFI")
    v = vergleiche(alt, neu)
    (regel,) = v.regeln
    assert (regel.regel, regel.vorher, regel.nachher, regel.zustand) == ("E4", 2, 1, "weniger")
    zustaende = sorted((m.zustand, m.vorher, m.nachher) for m in v.muster)
    assert zustaende == [("geblieben", 1, 1), ("weg", 1, 0)]
    umgekehrt = vergleiche(neu, alt)
    assert umgekehrt.regeln[0].zustand == "mehr"
    assert [m.zustand for m in umgekehrt.muster if m.zustand != "geblieben"] == ["neu"]
    assert vergleiche(alt, alt).regeln[0].zustand == "gleich"


def test_ablage_liste_neueste_zuerst() -> None:
    ablage = Ablage(groesse=2)
    a, b, c = (mitschnitt(*_e4(f"{i}#L")) for i in range(3))
    for x in (a, b, c):
        ablage.lege_ab(x)
    assert [x.kennung for x in ablage.alle()] == [c.kennung, b.kennung]


def test_vergleichsseite() -> None:
    client = TestClient(erstelle_app(lade_konfiguration()))
    orte = []
    for xml in ("\n".join(x for _, x in _e4("1#L1") + _e4("2#L2", "12")), _e4("1#L1")[0][1]):
        orte.append(
            client.post("/pruefen", data={"text": xml}, follow_redirects=False).headers["location"]
        )
    alt, neu = (o.rsplit("/", 1)[1] for o in orte)
    seite = client.get(orte[1]).text
    assert 'id="vergleichsform"' in seite and f'value="{alt}"' in seite
    v = client.get(f"/vergleich?vorher={alt}&nachher={neu}")
    assert v.status_code == 200 and "Vergleich" in v.text and "weg" in v.text
    assert client.get(f"/vergleich?vorher={alt}&nachher=unbekannt").status_code == 404
