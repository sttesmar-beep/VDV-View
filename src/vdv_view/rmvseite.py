"""Seite „RMV-Probleme“: die drei RMV-Seiten ohne Mitschnitt, je Zeile mit Quelle (Ende der ID)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from functools import cached_property

from vdv_view.rtaenderungen import RtAenderung, RtAenderungen
from vdv_view.rtprobleme import ProblemAbgleich, RtProbleme, gleiche_probleme_ab
from vdv_view.rtstatistik import RtFahrt, RtStatistik, quelle_aus_id


@dataclass(frozen=True)
class VerspaetungZeile:
    fahrt: RtFahrt
    quelle: str


@dataclass(frozen=True)
class AenderungZeile:
    aenderung: RtAenderung
    quellen: tuple[str, ...]


@dataclass
class RmvSeite:
    """Letzter Stand der drei Seiten; `fehler` sammelt, was beim Holen scheiterte."""

    statistik: RtStatistik | None = None
    probleme: RtProbleme | None = None
    aenderungen: RtAenderungen | None = None
    fehler: list[str] = field(default_factory=list)
    geholt: datetime | None = None

    @property
    def leer(self) -> bool:
        return self.statistik is None and self.probleme is None and self.aenderungen is None

    @cached_property
    def problem_abgleich(self) -> ProblemAbgleich | None:
        return gleiche_probleme_ab(self.probleme, [], []) if self.probleme else None

    @cached_property
    def verspaetungen(self) -> list[VerspaetungZeile]:
        """Größte aktuelle Verspätung zuerst."""
        fahrten = self.statistik.fahrten if self.statistik else []
        zeilen = [VerspaetungZeile(f, quelle_aus_id(f.rest)) for f in fahrten]
        zeilen.sort(key=lambda z: (-z.fahrt.aktuell, -z.fahrt.maximal, z.fahrt.kennung))
        return zeilen

    @property
    def verspaetung_quellen(self) -> list[tuple[str, str]]:
        return _auswahl((z.quelle, z.fahrt.provider) for z in self.verspaetungen)

    @cached_property
    def aenderungen_zeilen(self) -> list[AenderungZeile]:
        """Ausfälle, dann neue Fahrten (Umleitung, Zusatzfahrt, …) in der Reihenfolge der Seite."""
        if self.aenderungen is None:
            return []
        return [
            AenderungZeile(a, tuple(sorted({quelle_aus_id(rest) for _, rest in a.kennungen})))
            for a in self.aenderungen.ausfaelle + self.aenderungen.neu
        ]

    @property
    def aenderung_quellen(self) -> list[tuple[str, str]]:
        return _auswahl(
            (q, z.aenderung.provider) for z in self.aenderungen_zeilen for q in z.quellen
        )


def _auswahl(paare: Iterable[tuple[str, str]]) -> list[tuple[str, str]]:
    """(Quelle, Anzeigename) je Quelle, nach Name; Name = RMV-Name und Quelle."""
    namen: dict[str, str] = {}
    for quelle, name in paare:
        if quelle and (quelle not in namen or not namen[quelle]):
            namen[quelle] = name
    return sorted(
        ((q, f"{n} – {q}" if n else q) for q, n in namen.items()),
        key=lambda e: (e[1].casefold(), e[0]),
    )
