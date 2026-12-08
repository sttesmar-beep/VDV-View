"""Zeitleiste: Telegramme je Dienst und Zeitabschnitt, Befunde und Neustarts auf einer Zeitachse.

Für das Prüfergebnis (alle Dienste) und den Test-Anzeiger (Meldungen eines Anzeigers je Minute).
Nur Telegramme mit Empfangszeit zählen; ohne Zeiten gibt es keine Zeitleiste.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from vdv_view.dfi import DfiAbfahrt, befunde_je_meldung
from vdv_view.pruefung import SCHWEREN, Befund

ABSCHNITTE_MAX = 240  # so viele Säulen höchstens
SCHRITTE = [timedelta(minutes=m) for m in (1, 2, 5, 10, 15, 30, 60, 120, 240, 720, 1440)]


@dataclass(frozen=True)
class Ereignis:
    """Etwas, das zu einer Zeit in einer Spur gezählt wird (Telegramm, Meldung)."""

    zeit: datetime
    spur: str
    telegramm: int


@dataclass
class Spur:
    name: str
    anzahl: list[int]  # je Abschnitt
    erstes: list[int]  # erstes Telegramm je Abschnitt (0 = keins)

    @property
    def maximum(self) -> int:
        return max(self.anzahl, default=0)


@dataclass
class BefundSaeule:
    schwere: str  # schwerste im Abschnitt
    anzahl: int
    telegramm: int  # erster Befund im Abschnitt
    text: str


@dataclass
class WerkzeugSaeule:
    anzahl: int
    fehler: bool  # mindestens ein …_ERROR/…_FAILURE im Abschnitt
    text: str  # Arten mit Anzahl, z. B. „SYSTEM_LOG 2, SUBSCRIPTION_FAILURE 1“


@dataclass
class Zeitleiste:
    beginn: datetime
    schritt: timedelta
    abschnitte: int
    spuren: list[Spur]
    befunde: list[BefundSaeule | None]
    neustarts: list[tuple[int, str]] = field(default_factory=list)  # (Abschnitt, Text)
    # Ereignisse des Überwachungswerkzeugs je Abschnitt; leer, wenn es keine gibt
    werkzeug: list[WerkzeugSaeule | None] = field(default_factory=list)

    def zeit(self, abschnitt: int) -> datetime:
        return self.beginn + self.schritt * abschnitt

    @property
    def minuten(self) -> int:
        return int(self.schritt.total_seconds() // 60)

    def achse(self, marken: int = 8) -> list[int]:
        """Abschnitte für die Beschriftung der Zeitachse (gleichmäßig, höchstens `marken`)."""
        abstand = max(1, -(-self.abschnitte // marken))
        return list(range(0, self.abschnitte, abstand))


def _schritt(dauer: timedelta, schritt: timedelta | None) -> timedelta:
    if schritt is not None:
        return schritt
    return next((s for s in SCHRITTE if dauer / s < ABSCHNITTE_MAX), SCHRITTE[-1])


def baue_zeitleiste(
    ereignisse: list[Ereignis],
    befunde: list[tuple[datetime, Befund]],
    neustarts: list[tuple[datetime, str]] | None = None,
    schritt: timedelta | None = None,
    beginn: datetime | None = None,
    werkzeug: list[tuple[datetime, str, bool]] | None = None,
) -> Zeitleiste | None:
    """Säulen je Spur und Abschnitt; Beginn auf den Schritt abgerundet (Ortszeit-Minuten).

    `werkzeug`: (Zeit, Art, ist Fehler) je Ereignis des Überwachungswerkzeugs – eigene Zeile.
    """
    werkzeug = [w for w in werkzeug or [] if w[0].tzinfo is not None]
    zeiten = [e.zeit for e in ereignisse] + [z for z, _ in befunde] + [w[0] for w in werkzeug]
    if not zeiten or any(z.tzinfo is None for z in zeiten):
        return None
    erste, letzte = min(zeiten), max(zeiten)
    schritt = _schritt(letzte - erste, schritt)
    if beginn is None:
        sekunden = int(schritt.total_seconds())
        beginn = datetime.fromtimestamp(int(erste.timestamp()) // sekunden * sekunden, erste.tzinfo)
    anzahl_abschnitte = int((letzte - beginn) / schritt) + 1

    def abschnitt(zeit: datetime) -> int:
        return min(max(int((zeit - beginn) / schritt), 0), anzahl_abschnitte - 1)

    spuren: dict[str, Spur] = {}
    for e in sorted(ereignisse, key=lambda e: (e.zeit, e.telegramm)):
        spur = spuren.setdefault(
            e.spur, Spur(e.spur, [0] * anzahl_abschnitte, [0] * anzahl_abschnitte)
        )
        i = abschnitt(e.zeit)
        spur.anzahl[i] += 1
        spur.erstes[i] = spur.erstes[i] or e.telegramm
    saeulen: list[BefundSaeule | None] = [None] * anzahl_abschnitte
    for zeit, b in sorted(befunde, key=lambda e: (e[0], e[1].telegramm)):
        i = abschnitt(zeit)
        bisher = saeulen[i]
        if bisher is None:
            saeulen[i] = BefundSaeule(b.schwere, 1, b.telegramm, f"{b.regel}: {b.text}")
            continue
        bisher.anzahl += 1
        if SCHWEREN.index(b.schwere) < SCHWEREN.index(bisher.schwere):
            bisher.schwere = b.schwere
    arten: list[dict[str, int]] = [{} for _ in range(anzahl_abschnitte)] if werkzeug else []
    fehler = [False] * len(arten)
    for zeit, art, ist_fehler in werkzeug:
        i = abschnitt(zeit)
        arten[i][art] = arten[i].get(art, 0) + 1
        fehler[i] = fehler[i] or ist_fehler
    werkzeug_saeulen = [
        WerkzeugSaeule(
            sum(je_art.values()),
            fehler[i],
            ", ".join(f"{a} {n}" for a, n in sorted(je_art.items())),
        )
        if je_art
        else None
        for i, je_art in enumerate(arten)
    ]
    return Zeitleiste(
        beginn=beginn,
        schritt=schritt,
        abschnitte=anzahl_abschnitte,
        spuren=[spuren[n] for n in sorted(spuren)],
        befunde=saeulen,
        neustarts=[(abschnitt(z), text) for z, text in neustarts or [] if z.tzinfo is not None],
        werkzeug=werkzeug_saeulen,
    )


def anzeiger_zeitleiste(
    abfahrten: list[DfiAbfahrt], azb_id: str, befunde: list[Befund], beginn: datetime
) -> Zeitleiste | None:
    """Meldungen und Befunde eines Anzeigers je Minute ab `beginn` (Anfang des Zeitreglers)."""
    je_meldung = befunde_je_meldung(befunde)
    ereignisse = []
    gefunden = []
    for a in abfahrten:
        if a.azb_id != azb_id:
            continue
        for m in a.meldungen:
            if m.gueltig_ab is None:
                continue
            ereignisse.append(Ereignis(m.gueltig_ab, "Meldungen", m.telegramm))
            gefunden += [(m.gueltig_ab, b) for b in je_meldung.get((m.telegramm, m.zeile), [])]
    return baue_zeitleiste(ereignisse, gefunden, schritt=SCHRITTE[0], beginn=beginn)
