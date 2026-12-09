"""RMV „Ausfälle/Zusatzfahrten“ (HAFAS Realtime Statistik, staType=canrt) lesen und abgleichen.

Die Seite hat zwei Tabellen: „Neue Fahrten“ (Typ als Code: 1 Zusatzfahrt, 2 Umleitung, 4 und 5 ohne
Bezeichnung) und „Ausfälle“. Jede Zeile nennt eine oder mehrere RMV-Fahrt-IDs (mit | getrennt).

- R5: Ausfall weicht ab – RMV meldet Ausfall, laut Mitschnitt fällt die Fahrt nicht aus, oder
  umgekehrt (Stand: letzte Angabe `FaelltAus` bis zum Stand der Seite).
- R6: Zusatzfahrt weicht ab – RMV führt die Fahrt als Zusatzfahrt, im Mitschnitt ist sie keine,
  oder umgekehrt.
- Kennzeichen je Fahrt (Umleitung, Ausfall, Zusatzfahrt …) für Fahrtenliste und Fahrtseite.

Bewertet wird nur, wenn der Stand der Seite im Mitschnitt liegt. Abruf wie die Verspätungsseite;
Adresse über VDV_VIEW_RTAENDERUNGEN.
"""

from __future__ import annotations

import html
import os
import re
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime

from vdv_view.einlesen import Telegramm
from vdv_view.fahrten import Fahrt
from vdv_view.pruefung import HINWEIS, WARNUNG, Befund
from vdv_view.rtstatistik import (
    _STAND,
    RtFehler,
    _anzahl,
    _ortszeit,
    eigene_quellen,
    gehoert_zu,
    hole_seite,
    ordne_kennungen,
    ort_fahrt,
    stand_im_mitschnitt,
    tag_mmtt,
)

UMGEBUNG_AENDERUNGEN = "VDV_VIEW_RTAENDERUNGEN"
AENDERUNGEN_ADRESSE = (
    "https://www.rmv.de/auskunft/bin/jp/help.exe/dn?L=vs_rtstat&tpl=rtstatistic_main&staType=canrt"
)
AUSFALL = "Ausfall"
ZUSATZFAHRT = "Zusatzfahrt"
UMLEITUNG = "Umleitung"
_TYPEN = {"1": ZUSATZFAHRT, "2": UMLEITUNG}
_REIHENFOLGE = {UMLEITUNG: 0, ZUSATZFAHRT: 1}  # in der Zusammenfassung, danach die übrigen

_ABSCHNITT = re.compile(r'<div id="(new|canceled)"[^>]*>(.*?)</table>', re.S)
_ZEILE = re.compile(r'<tr class="color\d">(.*?)</tr>', re.S)
_ZELLE = re.compile(r"<td([^>]*)>(.*?)</td>", re.S)
_KENNUNG = re.compile(r"^(\d{4})-(.+)$")
_MELDUNGEN = re.compile(r"Anzahl der Meldungen \(gesamt\):\s*(\d+)")
_UNGEMATCHT = re.compile(r"Anzahl der ungematchten Meldungen:\s*(\d+)")


def _text(teil: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", " ", teil)).strip()


@dataclass(frozen=True)
class RtAenderung:
    art: str  # Ausfall, Zusatzfahrt, Umleitung, „Typ 4 (ohne Bezeichnung)“ …
    linie: str
    kennungen: tuple[tuple[str, str], ...]  # (MMTT, Rest der ID)
    provider: str = ""  # nur bei Ausfällen


@dataclass
class RtAenderungen:
    adresse: str
    stand: datetime | None
    meldungen: int | None  # Kopf der Seite: alle Meldungen
    ungematcht: int | None
    neu: list[RtAenderung]
    ausfaelle: list[RtAenderung]

    @property
    def alle(self) -> list[RtAenderung]:
        return self.neu + self.ausfaelle


def _kennungen(text: str) -> tuple[tuple[str, str], ...]:
    return tuple(
        (treffer.group(1), treffer.group(2))
        for teil in text.split("|")
        if (treffer := _KENNUNG.match(teil.strip()))
    )


def _art(attribute: str, text: str) -> str:
    code = re.search(r'title="(\d+)"', attribute)
    if text:
        return text
    if code is None:
        return "ohne Bezeichnung"
    return _TYPEN.get(code.group(1), f"Typ {code.group(1)} (ohne Bezeichnung)")


def lies_aenderungen(seite: str, adresse: str) -> RtAenderungen:
    """Tabellen „Neue Fahrten“ und „Ausfälle“ lesen. Wirft RtFehler, wenn beide fehlen."""
    neu: list[RtAenderung] = []
    ausfaelle: list[RtAenderung] = []
    abschnitte = _ABSCHNITT.findall(seite)
    if not abschnitte:
        raise RtFehler(
            "Die Seite enthält keine Ausfälle/Zusatzfahrten (Tabellen „new“ und „canceled“ fehlen)."
        )
    for name, inhalt in abschnitte:
        for zeile in _ZEILE.findall(inhalt):
            zellen = _ZELLE.findall(zeile)
            if len(zellen) < 4:
                continue
            linie, kennungen = _text(zellen[1][1]), _kennungen(_text(zellen[2][1]))
            if name == "new":
                neu.append(RtAenderung(_art(zellen[3][0], _text(zellen[3][1])), linie, kennungen))
            else:
                ausfaelle.append(RtAenderung(AUSFALL, linie, kennungen, _text(zellen[3][1])))
    text = _text(seite)
    stand = _STAND.search(text)
    meldungen = _MELDUNGEN.search(text)
    ungematcht = _UNGEMATCHT.search(text)
    return RtAenderungen(
        adresse=adresse,
        stand=_ortszeit(stand.group(2), stand.group(1)) if stand else None,
        meldungen=int(meldungen.group(1)) if meldungen else None,
        ungematcht=int(ungematcht.group(1)) if ungematcht else None,
        neu=neu,
        ausfaelle=ausfaelle,
    )


def aenderungen_adresse(umgebung: Mapping[str, str] | None = None) -> str:
    werte = dict(os.environ) if umgebung is None else umgebung
    return werte.get(UMGEBUNG_AENDERUNGEN, "").strip() or AENDERUNGEN_ADRESSE


def hole_aenderungen(adresse: str | None = None) -> RtAenderungen:
    adresse = adresse or aenderungen_adresse()
    return lies_aenderungen(hole_seite(adresse, "RMV „Ausfälle/Zusatzfahrten“"), adresse)


@dataclass
class AenderungsAbgleich:
    seite: RtAenderungen
    je_fahrt: dict[str, tuple[str, ...]] = field(default_factory=dict)  # Fahrt.schluessel → Arten
    quellen: list[str] = field(default_factory=list)
    befunde: list[Befund] = field(default_factory=list)
    info: str = ""


def faellt_aus_bis(fahrt: Fahrt, telegramme: list[Telegramm], bis: datetime | None) -> bool:
    """Letzte Angabe `FaelltAus` der Fahrt bis zum Zeitpunkt (ohne Angabe: fällt nicht aus)."""
    zeit = {t.nummer: t.zeit for t in telegramme}
    wert = False
    for nummer, element in fahrt.ist_fahrten:
        empfangen = zeit.get(nummer)
        if bis is not None and empfangen is not None and empfangen > bis:
            break
        angabe = element.find("{*}FaelltAus")
        if angabe is not None:
            wert = (angabe.text or "").strip() == "true"
    return wert


def gleiche_aenderungen_ab(
    seite: RtAenderungen,
    fahrten: list[Fahrt],
    telegramme: list[Telegramm],
    quellen: set[str] | None = None,
) -> AenderungsAbgleich:
    """Kennzeichen je Fahrt, R5 (Ausfall) und R6 (Zusatzfahrt)."""
    abgleich = AenderungsAbgleich(seite)
    eintraege = [(tag, rest, a) for a in seite.alle for tag, rest in a.kennungen]
    kandidaten = ordne_kennungen(eintraege, fahrten)
    eigene = eigene_quellen(kandidaten, quellen)
    abgleich.quellen = sorted(q for q in eigene if q)
    for fahrt in fahrten:
        arten = {a.art for a, q in kandidaten.get(fahrt.schluessel, []) if q in eigene}
        if arten:
            abgleich.je_fahrt[fahrt.schluessel] = tuple(sorted(arten))
    stand = seite.stand
    bewertbar = stand_im_mitschnitt(stand, telegramme) and bool(eigene)
    tage = {tag for a in seite.alle for tag, _ in a.kennungen}
    for fahrt in fahrten if bewertbar else []:
        if not (tag := tag_mmtt(fahrt)) or tag not in tage:
            continue
        gemeldet = abgleich.je_fahrt.get(fahrt.schluessel, ())
        regeln: list[tuple[str, str, str]] = []
        im_mitschnitt_aus = faellt_aus_bis(fahrt, telegramme, stand)
        if AUSFALL in gemeldet and not im_mitschnitt_aus:
            regeln.append(
                (
                    "R5",
                    WARNUNG,
                    "RMV meldet die Fahrt als Ausfall, im Mitschnitt fällt sie nicht aus",
                )
            )
        if im_mitschnitt_aus and AUSFALL not in gemeldet:
            regeln.append(
                ("R5", WARNUNG, "Fahrt fällt laut Mitschnitt aus, bei der RMV aber nicht")
            )
        if ZUSATZFAHRT in gemeldet and not fahrt.zusatzfahrt:
            regeln.append(
                ("R6", HINWEIS, "RMV führt die Fahrt als Zusatzfahrt, im Mitschnitt ist sie keine")
            )
        if fahrt.zusatzfahrt and ZUSATZFAHRT not in gemeldet:
            regeln.append(("R6", HINWEIS, "Zusatzfahrt laut Mitschnitt, bei der RMV aber nicht"))
        for regel, schwere, text in regeln:
            abgleich.befunde.append(
                Befund(
                    regel, schwere, f"{text}: {fahrt.fahrt}", *ort_fahrt(fahrt, telegramme, stand)
                )
            )
    abgleich.info = _info(abgleich, eigene, bewertbar or not eigene)
    return abgleich


def _arten_text(liste: list[RtAenderung]) -> str:
    zaehler = Counter(a.art for a in liste)
    mehrzahl = {UMLEITUNG: "Umleitungen", ZUSATZFAHRT: "Zusatzfahrten"}
    teile = [
        _anzahl(n, art, mehrzahl.get(art, art))
        for art, n in sorted(zaehler.items(), key=lambda e: (_REIHENFOLGE.get(e[0], 2), e[0]))
    ]
    return ", ".join(teile)


def _info(abgleich: AenderungsAbgleich, eigene: set[str], bewertbar: bool) -> str:
    seite = abgleich.seite
    stand = seite.stand.strftime("%d.%m.%Y %H:%M") if seite.stand else "unbekannt"
    text = (
        f"Stand {stand}: {_anzahl(len(seite.ausfaelle), 'Ausfall', 'Ausfälle')}, "
        f"{_anzahl(len(seite.neu), 'neue Fahrt', 'neue Fahrten')}"
    )
    if seite.neu:
        text += f" ({_arten_text(seite.neu)})"
    if not abgleich.je_fahrt:
        return text + " – keine Fahrt des Mitschnitts betroffen"

    def eigen(liste: list[RtAenderung]) -> int:
        return sum(any(gehoert_zu(rest, eigene) for _, rest in a.kennungen) for a in liste)

    text += (
        f"; Quelle{'n' if len(abgleich.quellen) > 1 else ''} {', '.join(abgleich.quellen)}: "
        f"{_anzahl(eigen(seite.ausfaelle), 'Ausfall', 'Ausfälle')}, "
        f"{_anzahl(eigen(seite.neu), 'neue Fahrt', 'neue Fahrten')}; "
        f"{_anzahl(len(abgleich.je_fahrt), 'Fahrt', 'Fahrten')} im Mitschnitt betroffen"
    )
    if not bewertbar:
        return (
            text
            + " – Stand liegt außerhalb des Mitschnitts – Ausfall und Zusatzfahrt nicht bewertet"
        )
    r5 = sum(b.regel == "R5" for b in abgleich.befunde)
    r6 = sum(b.regel == "R6" for b in abgleich.befunde)
    return (
        text
        + f" – {_anzahl(r5, 'Abweichung', 'Abweichungen')} beim Ausfall, {r6} bei Zusatzfahrten"
    )
