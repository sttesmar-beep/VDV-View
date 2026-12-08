"""E5: Abfahrt verschwindet vor ihrer Zeit – VerfallZst davor, keine neuere Meldung."""

from __future__ import annotations

from tests.test_dfi import antwort, lage
from tests.test_kommunikation import mitschnitt, ortszeit_berlin, status_anfrage, status_antwort
from vdv_view.pruefung import HINWEIS

__all__ = ["ortszeit_berlin"]


def e5(*meldungen: tuple[float, str], ende: float = 3600) -> list[tuple[str, str, int]]:
    """Meldungen (Sekunden ab 09:00 Ortszeit, AZBFahrplanlage); Mitschnitt läuft bis `ende`."""
    zeilen = [(s, antwort(xml)) for s, xml in meldungen]
    zeilen += [(ende, status_anfrage()), (ende + 0.1, status_antwort())]
    analyse = mitschnitt(*sorted(zeilen), dienst="DFI")
    return [(b.schwere, b.text, b.telegramm) for b in analyse.befunde if b.regel == "E5"]


def test_e5_verfall_vor_der_abfahrt() -> None:
    xml = lage(zst="09:01", ab=("10:00", "10:05"), verfall="09:50")
    assert e5((60, xml)) == [
        (
            HINWEIS,
            "Abfahrt verschwindet 15 min vor ihrer Zeit: VerfallZst 09:50:00+01:00 liegt vor der "
            "Abfahrt 10:05:00+01:00 (L1 → Groß-Gerau \"Süd\" 50% & Co; 'x'), bis dahin keine "
            "neuere Meldung",
            1,
        )
    ]


def test_e5_grenzfaelle() -> None:
    gleich = lage(zst="09:01", ab=("10:00", "10:05"), verfall="10:05")
    assert e5((60, gleich)) == []  # Verfall genau zur Abfahrt: in Ordnung
    frueh = lage(zst="09:01", ab=("10:00", "10:05"), verfall="09:50")
    neu = lage(zst="09:40", ab=("10:00", "10:06"), verfall="10:06")
    assert e5((60, frueh), (2400, neu)) == []  # neuere Meldung vor dem Verfall: ersetzt
    assert e5((60, frueh), ende=1800) == []  # Mitschnitt endet vor dem Verfall: nicht beurteilbar
    ausfall = lage(
        zst="09:01",
        ab=("10:00", "10:05"),
        verfall="09:58",
        extra="<AbfahrtFaelltAus>true</AbfahrtFaelltAus>",
    )
    assert [t[0] for t in e5((60, ausfall))] == [HINWEIS]  # Ausfall steht bis zur Planzeit
