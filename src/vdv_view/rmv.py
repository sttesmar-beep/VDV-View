"""Abgleich einer Fahrt mit der RMV-Fahrgastinformation (HAFAS-Schnittstelle des RMV).

Zeigt je Halt, was Fahrgäste in der RMV-Auskunft sehen (Soll, Echtzeit, Steig, Ausfall), neben
den Werten aus dem VDV-Mitschnitt. Ablauf: Starthalt per DHID suchen → Abfahrten zur Soll-Zeit →
passende Linie → Fahrtverlauf (journeyDetail) → Halte über die DHID der Haltestelle zuordnen.

Der Zugangsschlüssel kommt nur aus der Umgebungsvariable VDV_VIEW_RMV_ZUGANG oder aus der Datei
%LOCALAPPDATA%\\VDV-View\\rmv-zugang.txt. Er steht nie im Code, in Protokollen oder Fehlertexten.
Nur https, nur Standardbibliothek. Echtzeit liefert der RMV nur für Fahrten des laufenden Tages.
"""

from __future__ import annotations

import json
import logging
import os
import ssl
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from vdv_view.perlenschnur import Halt, Perlenschnur

log = logging.getLogger(__name__)

BASIS = "https://www.rmv.de/hapi"
UMGEBUNG_ZUGANG = "VDV_VIEW_RMV_ZUGANG"
UMGEBUNG_DATEI = "VDV_VIEW_RMV_DATEI"  # anderer Ort der Schlüsseldatei (z. B. für Tests)
ZEITLIMIT_SEKUNDEN = 15
# Größte Abweichung zwischen Soll-Abfahrt im Mitschnitt und beim RMV, um die Fahrt zu erkennen
SUCHFENSTER = timedelta(minutes=2)

# Abruf: (Methode, Parameter ohne Schlüssel) → JSON-Antwort
Abruf = Callable[[str, dict[str, str]], dict[str, Any]]


class RmvFehler(Exception):
    """Verständliche Fehlermeldung für die Oberfläche (enthält nie den Schlüssel)."""


def zugangsdatei(umgebung: dict[str, str] | None = None) -> Path:
    werte = dict(os.environ) if umgebung is None else umgebung
    if werte.get(UMGEBUNG_DATEI):
        return Path(werte[UMGEBUNG_DATEI])
    basis = werte.get("LOCALAPPDATA") or str(Path.home() / ".config")
    return Path(basis) / "VDV-View" / "rmv-zugang.txt"


def lies_zugang(umgebung: dict[str, str] | None = None) -> str | None:
    """Schlüssel aus der Umgebung, sonst aus der Datei; None, wenn keiner hinterlegt ist."""
    werte = dict(os.environ) if umgebung is None else umgebung
    schluessel = werte.get(UMGEBUNG_ZUGANG, "").strip()
    if schluessel:
        return schluessel
    datei = zugangsdatei(werte)
    try:
        schluessel = datei.read_text(encoding="utf-8-sig").strip()
    except FileNotFoundError:
        return None
    except OSError as fehler:
        raise RmvFehler(f"Schlüsseldatei {datei} ist nicht lesbar: {fehler.strerror}") from None
    return schluessel or None


def https_abruf(schluessel: str, basis: str = BASIS) -> Abruf:
    """Abruf über https; Fehlermeldungen und Protokoll ohne Schlüssel."""
    if not basis.startswith("https://"):
        raise ValueError("Nur https-Adressen sind erlaubt.")
    kontext = ssl.create_default_context()

    def abruf(methode: str, parameter: dict[str, str]) -> dict[str, Any]:
        abfrage = urllib.parse.urlencode({**parameter, "format": "json", "accessId": schluessel})
        adresse = f"{basis}/{methode}?{abfrage}"
        log.info("RMV-Abfrage %s %s", methode, urllib.parse.urlencode(parameter))
        try:
            with urllib.request.urlopen(  # noqa: S310 – Schema oben auf https geprüft
                adresse, timeout=ZEITLIMIT_SEKUNDEN, context=kontext
            ) as antwort:
                daten: dict[str, Any] = json.loads(antwort.read().decode("utf-8"))
        except urllib.error.HTTPError as fehler:
            if fehler.code in (401, 403):
                raise RmvFehler(
                    "Der RMV hat den Schlüssel abgelehnt (HTTP "
                    f"{fehler.code}). Bitte den Schlüssel in der Schlüsseldatei prüfen."
                ) from None
            raise RmvFehler(f"Der RMV antwortet mit HTTP {fehler.code} ({methode}).") from None
        except (urllib.error.URLError, TimeoutError, OSError) as fehler:
            grund = str(getattr(fehler, "reason", fehler)).replace(schluessel, "…")
            raise RmvFehler(f"RMV nicht erreichbar ({methode}): {grund}") from None
        except (ValueError, UnicodeDecodeError):
            raise RmvFehler(f"Antwort des RMV ist kein gültiges JSON ({methode}).") from None
        if "errorCode" in daten:
            text = str(daten.get("errorText") or daten["errorCode"]).replace(schluessel, "…")
            raise RmvFehler(f"Der RMV meldet einen Fehler ({methode}): {text}")
        return daten

    return abruf


@dataclass(frozen=True)
class RmvHalt:
    """Ein Halt im RMV-Fahrtverlauf."""

    name: str
    dhid: str  # DHID der Haltestelle, z. B. de:06434:2349
    soll_an: datetime | None
    soll_ab: datetime | None
    echt_an: datetime | None
    echt_ab: datetime | None
    art_an: str  # PROGNOSED, CORRECTED, … oder leer
    art_ab: str
    steig: str
    echt_steig: str
    faellt_aus: bool

    @property
    def echtzeit(self) -> datetime | None:
        return self.echt_ab or self.echt_an

    @property
    def wirksam_an(self) -> datetime | None:
        """Was Fahrgäste sehen: Echtzeit; mit Prognoseart aber ohne Zeit gilt das Soll."""
        return self.echt_an or (self.soll_an if self.art_an else None)

    @property
    def wirksam_ab(self) -> datetime | None:
        return self.echt_ab or (self.soll_ab if self.art_ab else None)

    @property
    def hat_echtzeit(self) -> bool:
        return bool(self.art_an or self.art_ab or self.echt_an or self.echt_ab)

    @property
    def art(self) -> str:
        return self.art_ab or self.art_an


@dataclass
class RmvFahrt:
    linie: str
    richtung: str
    betreiber: str
    halte: list[RmvHalt]
    stand: str  # Zeitpunkt der RMV-Daten, wie geliefert


@dataclass
class Abgleich:
    """Ergebnis für die Perlenschnur: je Halt (Index in perlenschnur.halte) der RMV-Halt."""

    fahrt: RmvFahrt | None = None
    fehler: str = ""
    je_halt: dict[int, RmvHalt] = field(default_factory=dict)
    nur_rmv: list[RmvHalt] = field(default_factory=list)  # beim RMV, aber nicht im Mitschnitt

    def abweichung_minuten(self, index: int, halt: Halt) -> int | None:
        """RMV-Echtzeit − letzte ITCS-Prognose (Abfahrt, sonst Ankunft), gerundet."""
        rmv = self.je_halt.get(index)
        if rmv is None:
            return None
        letzte = halt.letzte
        paare = ((rmv.wirksam_ab, letzte.prognose_ab), (rmv.wirksam_an, letzte.prognose_an))
        for rmv_zeit, itcs in paare:
            if rmv_zeit is not None and itcs is not None:
                return round((rmv_zeit - itcs).total_seconds() / 60)
        return None

    @property
    def zugeordnet(self) -> int:
        return len(self.je_halt)

    @property
    def mit_echtzeit(self) -> int:
        return sum(h.hat_echtzeit for h in self.je_halt.values())


def dhid_haltestelle(halt_id: str) -> str:
    """DHID auf Haltestellenebene (de:06434:2349:1:1 → de:06434:2349); sonst leer."""
    teile = halt_id.strip().split(":")
    if len(teile) >= 3 and teile[0].lower() == "de" and all(teile[:3]):
        return ":".join(teile[:3])
    return ""


def _ortszeit(datum: str | None, uhrzeit: str | None) -> datetime | None:
    """RMV-Zeiten sind Ortszeit ohne Zone; der Rechner steht in derselben Zone."""
    if not datum or not uhrzeit:
        return None
    try:
        return datetime.fromisoformat(f"{datum}T{uhrzeit}").astimezone()
    except ValueError:
        return None


def _liste(wert: Any) -> list[Any]:
    if wert is None:
        return []
    return wert if isinstance(wert, list) else [wert]


def _rmv_halt(stop: dict[str, Any]) -> RmvHalt:
    alt = [str(a) for a in _liste(stop.get("altId"))]
    dhid = next((dhid_haltestelle(a) for a in alt if dhid_haltestelle(a)), "")
    plan_an = stop.get("arrDate")
    plan_ab = stop.get("depDate")
    return RmvHalt(
        name=str(stop.get("name", "")),
        dhid=dhid,
        soll_an=_ortszeit(plan_an, stop.get("arrTime")),
        soll_ab=_ortszeit(plan_ab, stop.get("depTime")),
        echt_an=_ortszeit(stop.get("rtArrDate") or plan_an, stop.get("rtArrTime")),
        echt_ab=_ortszeit(stop.get("rtDepDate") or plan_ab, stop.get("rtDepTime")),
        art_an=str(stop.get("arrPrognosisType", "")),
        art_ab=str(stop.get("depPrognosisType", "")),
        steig=str(stop.get("depTrack") or stop.get("arrTrack") or ""),
        echt_steig=str(stop.get("rtDepTrack") or stop.get("rtArrTrack") or ""),
        faellt_aus=bool(
            stop.get("cancelled") or stop.get("depCancelled") or stop.get("arrCancelled")
        ),
    )


def lies_fahrtverlauf(daten: dict[str, Any]) -> RmvFahrt:
    """Antwort von journeyDetail lesen."""
    stops = _liste((daten.get("Stops") or {}).get("Stop"))
    if not stops:
        raise RmvFehler("Der RMV liefert zu dieser Fahrt keine Halte.")
    produkt = (_liste(daten.get("Product")) or [{}])[0]
    richtung = (_liste((daten.get("Directions") or {}).get("Direction")) or [{}])[0]
    return RmvFahrt(
        linie=str(produkt.get("line") or produkt.get("displayNumber") or ""),
        richtung=str(richtung.get("value", "")),
        betreiber=str(produkt.get("operator", "")),
        halte=[_rmv_halt(s) for s in stops],
        stand=str(daten.get("planRtTs", "")),
    )


def _linie_passt(abfahrt: dict[str, Any], linie: str) -> bool:
    produkt = abfahrt.get("ProductAtStop") or (_liste(abfahrt.get("Product")) or [{}])[0]
    namen = {str(produkt.get(k, "")).strip().casefold() for k in ("line", "displayNumber")}
    namen.add(str(abfahrt.get("name", "")).split(" ")[-1].casefold())
    return linie.strip().casefold() in namen


def _start(perlenschnur: Perlenschnur) -> tuple[Halt, str, datetime]:
    for halt in perlenschnur.halte:
        dhid = dhid_haltestelle(halt.halt_id)
        if dhid and halt.soll_ab is not None:
            return halt, dhid, halt.soll_ab
    raise RmvFehler(
        "Kein Halt mit DHID (z. B. de:06434:2349) und Soll-Abfahrt – der Mitschnitt nutzt "
        "eigene Haltnummern, die der RMV nicht kennt."
    )


def suche_fahrt(abruf: Abruf, perlenschnur: Perlenschnur) -> RmvFahrt:
    """Die Fahrt beim RMV finden: Starthalt → Abfahrten → Linie und Zeit → Fahrtverlauf."""
    linie = perlenschnur.fahrt.linie
    if not linie:
        raise RmvFehler("Die Fahrt hat keine Linie – Suche beim RMV nicht möglich.")
    halt, dhid, soll = _start(perlenschnur)
    orte = abruf("location.name", {"input": dhid, "type": "S", "maxNo": "5"})
    kandidaten = [
        o["StopLocation"]
        for o in _liste(orte.get("stopLocationOrCoordLocation"))
        if isinstance(o, dict) and "StopLocation" in o
    ]
    passend = [
        k for k in kandidaten if dhid in {dhid_haltestelle(str(a)) for a in _liste(k.get("altId"))}
    ]
    ort = (passend or kandidaten or [None])[0]
    if ort is None or not ort.get("extId"):
        raise RmvFehler(f"Haltestelle {dhid} ({halt.name or halt.halt_id}) ist beim RMV unbekannt.")
    ortszeit = soll.astimezone()
    beginn = ortszeit - SUCHFENSTER
    abfahrten = abruf(
        "departureBoard",
        {
            "id": str(ort["extId"]),
            "date": beginn.strftime("%Y-%m-%d"),
            "time": beginn.strftime("%H:%M"),
            "duration": str(int(SUCHFENSTER.total_seconds() // 60) * 2 + 1),
        },
    )
    treffer = []
    for abfahrt in _liste(abfahrten.get("Departure")):
        zeit = _ortszeit(abfahrt.get("date"), abfahrt.get("time"))
        ref = (abfahrt.get("JourneyDetailRef") or {}).get("ref")
        if zeit is None or not ref or not _linie_passt(abfahrt, linie):
            continue
        abstand = abs(zeit - ortszeit)
        if abstand <= SUCHFENSTER:
            treffer.append((abstand, str(ref)))
    if not treffer:
        raise RmvFehler(
            f"Beim RMV keine Abfahrt der Linie {linie} ab {ort.get('name', dhid)} um "
            f"{ortszeit:%H:%M} (±{int(SUCHFENSTER.total_seconds() // 60)} min) gefunden."
        )
    treffer.sort()
    return lies_fahrtverlauf(abruf("journeyDetail", {"id": treffer[0][1]}))


def ordne_zu(perlenschnur: Perlenschnur, fahrt: RmvFahrt) -> Abgleich:
    """Halte über die DHID der Haltestelle zuordnen, in Fahrtreihenfolge (Ringlinien)."""
    abgleich = Abgleich(fahrt=fahrt)
    frei = list(fahrt.halte)
    for index, halt in enumerate(perlenschnur.halte):
        dhid = dhid_haltestelle(halt.halt_id)
        if not dhid:
            continue
        treffer = next((r for r in frei if r.dhid == dhid), None)
        if treffer is not None:
            abgleich.je_halt[index] = treffer
            frei.remove(treffer)
    abgleich.nur_rmv = frei
    return abgleich


def gleiche_ab(perlenschnur: Perlenschnur, abruf: Abruf | None) -> Abgleich:
    """Gesamter Ablauf; Fehler landen verständlich in Abgleich.fehler."""
    if abruf is None:
        return Abgleich(
            fehler=(
                "Kein RMV-Schlüssel hinterlegt. Den Schlüssel in die Datei "
                f"{zugangsdatei()} schreiben (nur der Schlüssel, eine Zeile) und erneut klicken."
            )
        )
    try:
        return ordne_zu(perlenschnur, suche_fahrt(abruf, perlenschnur))
    except RmvFehler as fehler:
        return Abgleich(fehler=str(fehler))
