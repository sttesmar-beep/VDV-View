"""Schemafehler des XML-Prüfers (libxml2, englisch) in verständliches Deutsch übersetzen.

Unbekannte Meldungen bleiben unverändert (ohne Namensräume). Das Original wird im Befund
zusätzlich aufbewahrt und in der Oberfläche als Tooltip angezeigt.
"""

from __future__ import annotations

import re
from collections.abc import Callable

# Lesbare Beschreibung der wichtigsten XSD-Grundtypen
TYPEN = {
    "dateTime": "Datum und Uhrzeit nach ISO 8601, z. B. 2026-12-07T09:46:21+01:00",
    "date": "Datum JJJJ-MM-TT",
    "time": "Uhrzeit hh:mm:ss",
    "duration": "Dauer nach ISO 8601, z. B. PT30S",
    "boolean": "true oder false",
    "integer": "ganze Zahl",
    "int": "ganze Zahl",
    "long": "ganze Zahl",
    "short": "ganze Zahl",
    "nonNegativeInteger": "ganze Zahl ab 0",
    "positiveInteger": "ganze Zahl ab 1",
    "unsignedInt": "ganze Zahl ab 0",
    "decimal": "Zahl",
    "double": "Zahl",
    "float": "Zahl",
    "NMTOKEN": "Wort ohne Leerzeichen",
}

# Namensraum in geschweiften Klammern (Adresse oder urn:…) – nicht Wertelisten wie {'a', 'b'}
_NAMENSRAUM = re.compile(r"\{[A-Za-z][A-Za-z0-9+.-]*:[^}']*\}")
_KOPF = re.compile(
    r"^Element '(?P<e>[^']+)'(?:, attribute '(?P<a>[^']+)')?: (?P<rest>.*?)\s*$", re.S
)


def _liste(text: str) -> str:
    """'( A, B, ##other{...}* )' → 'A, B'."""
    teile = [t.strip() for t in text.split(",")]
    return ", ".join(t for t in teile if t and not t.startswith("##"))


def _typ(name: str) -> str:
    kurz = name.split(":")[-1]
    return TYPEN.get(kurz, kurz)


def _ohne_namensraum(text: str) -> str:
    return _NAMENSRAUM.sub("", text)


# (Muster für den Teil nach "Element '…':", Übersetzung mit {ort} und den Gruppen des Musters)
_REGELN: list[tuple[re.Pattern[str], Callable[[str, re.Match[str]], str]]] = [
    (
        re.compile(r"This element is not expected\. Expected is one of \( (?P<l>.*) \)\.$"),
        lambda o, m: (
            f"{o} ist an dieser Stelle nicht erlaubt. "
            f"Erwartet wird hier eines von: {_liste(m['l'])}."
        ),
    ),
    (
        re.compile(r"This element is not expected\. Expected is \( (?P<l>.*) \)\.$"),
        lambda o, m: (
            f"{o} ist an dieser Stelle nicht erlaubt. Erwartet wird hier: {_liste(m['l'])}."
        ),
    ),
    (
        re.compile(r"This element is not expected\.$"),
        lambda o, m: f"{o} ist an dieser Stelle nicht erlaubt.",
    ),
    (
        re.compile(r"Missing child element\(s\)\. Expected is one of \( (?P<l>.*) \)\.$"),
        lambda o, m: (
            f"In {o} fehlt ein Pflicht-Unterelement. Erwartet wird eines von: {_liste(m['l'])}."
        ),
    ),
    (
        re.compile(r"Missing child element\(s\)\. Expected is \( (?P<l>.*) \)\.$"),
        lambda o, m: f"In {o} fehlt das Pflicht-Unterelement {_liste(m['l'])}.",
    ),
    (
        re.compile(
            r"Character content other than whitespace is not allowed because the content "
            r"type is 'element-only'\.$"
        ),
        lambda o, m: f"{o} darf laut Schema keinen Text enthalten, nur Unterelemente.",
    ),
    (
        re.compile(
            r"Element content is not allowed, because the "
            r"(content type|type definition) is (a )?simple.*$"
        ),
        lambda o, m: f"{o} darf laut Schema nur Text enthalten, keine Unterelemente.",
    ),
    (
        re.compile(
            r"\[facet 'enumeration'\] The value '(?P<v>.*)' is not an element of the set "
            r"\{(?P<s>.*)\}\.$"
        ),
        lambda o, m: (
            f"Wert „{m['v']}“ in {o} ist nicht erlaubt. "
            f"Erlaubt sind: {m['s'].replace(chr(39), '')}."
        ),
    ),
    (
        re.compile(
            r"\[facet 'pattern'\] The value '(?P<v>.*)' is not accepted by the pattern "
            r"'(?P<p>.*)'\.$"
        ),
        lambda o, m: (
            f"Wert „{m['v']}“ in {o} hat nicht das vorgeschriebene Format (Muster {m['p']})."
        ),
    ),
    (
        re.compile(
            r"\[facet 'maxLength'\] The value has a length of '(?P<n>\d+)'; this exceeds the "
            r"allowed maximum length of '(?P<m>\d+)'\.$"
        ),
        lambda o, m: f"Wert in {o} ist zu lang: {m['n']} Zeichen, erlaubt sind höchstens {m['m']}.",
    ),
    (
        re.compile(
            r"\[facet 'minLength'\] The value has a length of '(?P<n>\d+)'; this underruns the "
            r"allowed minimum length of '(?P<m>\d+)'\.$"
        ),
        lambda o, m: f"Wert in {o} ist zu kurz: {m['n']} Zeichen, nötig sind mindestens {m['m']}.",
    ),
    (
        re.compile(
            r"\[facet '(min|max)(In|Ex)clusive'\] The value '(?P<v>.*)' is (?P<r>less|greater) "
            r"than (or equal to )?the (minimum|maximum) value allowed \('(?P<g>.*)'\)\.$"
        ),
        lambda o, m: (
            f"Wert „{m['v']}“ in {o} ist zu {'klein' if m['r'] == 'less' else 'groß'} "
            f"(Grenze {m['g']})."
        ),
    ),
    (
        re.compile(r"'(?P<v>.*)' is not a valid value of the atomic type '(?P<t>[^']+)'\.$"),
        lambda o, m: f"Wert „{m['v']}“ in {o} ist ungültig. Erwartet: {_typ(m['t'])}.",
    ),
    (
        re.compile(r"'(?P<v>.*)' is not a valid value of the (local )?(atomic|union|list) type\.$"),
        lambda o, m: f"Wert „{m['v']}“ in {o} ist ungültig.",
    ),
    (
        re.compile(r"The attribute '(?P<a>[^']+)' is not allowed\.$"),
        lambda o, m: f"Attribut „{m['a']}“ ist an {o} nicht erlaubt.",
    ),
    (
        re.compile(r"The attribute '(?P<a>[^']+)' is required but missing\.$"),
        lambda o, m: f"An {o} fehlt das Pflicht-Attribut „{m['a']}“.",
    ),
    (
        re.compile(r"No matching global declaration available for the validation root\.$"),
        lambda o, m: f"{o} ist als Telegramm in dieser VDV-Version unbekannt.",
    ),
]


def uebersetze(meldung: str) -> str:
    """Englische Schemameldung → Deutsch; Unbekanntes bleibt (ohne Namensräume) erhalten."""
    text = _ohne_namensraum(meldung).strip()
    kopf = _KOPF.match(text)
    if kopf is None:
        return text
    element, attribut, rest = kopf["e"], kopf["a"], kopf["rest"]
    # Bei Meldungen über das Attribut selbst (fehlt, nicht erlaubt) ist der Ort das Element
    ueber_attribut = rest.startswith("The attribute ")
    if attribut and not ueber_attribut:
        ort = f"Attribut „{attribut}“ von „{element}“"
    else:
        ort = f"„{element}“"
    for muster, uebersetzung in _REGELN:
        treffer = muster.match(rest)
        if treffer:
            ergebnis = uebersetzung(ort, treffer)
            return ergebnis[0].upper() + ergebnis[1:]
    return text
