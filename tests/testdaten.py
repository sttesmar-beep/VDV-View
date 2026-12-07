"""Generator für künstliche Mitschnitte im Format der Event-Liste.

Absichtlich gemein: Umlaute, Sonderzeichen (' " % _ ; &), leere Felder, Mitternachtsgrenze,
Zeitzonen +01:00 und Z, Prüfvermerke, ungültige StatusAntwort. Deterministisch über einen
festen Zufallsstartwert. Enthält KEINE echten Daten.

Aufbau einer Event-Liste (neueste Einträge zuerst, ISO-8859-1):
    Kopfzeilen " SCHLUESSEL=Wert", danach optional das XML, danach Leerzeilen.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta, timezone
from xml.sax.saxutils import escape

STARTWERT = 4530454
MEZ = timezone(timedelta(hours=1))
SYSTEM = "Test Leitstelle Kuenstlich "  # Leerzeichen am Ende wie im Original

RICHTUNGSTEXTE = (
    "Neustadt, Bahnhof Bstg 1-Altdorf, Markt",
    "Ölmühle - Süd ÄÖÜ äöü ß",
    "Weg 'A' \"B\" 100% Rest_ ; & Co",
    "",
)


@dataclass
class Ereignis:
    """Ein Eintrag der Event-Liste."""

    zeit: datetime
    kopf: dict[str, str]
    xml: str = ""


@dataclass
class Generator:
    """Erzeugt eine deterministische künstliche Event-Liste."""

    startwert: int = STARTWERT
    start: datetime = datetime(2026, 1, 15, 22, 40, tzinfo=UTC)
    anzahl_fahrten: int = 6
    zufall: random.Random = field(init=False)
    _laufnummer: int = field(default=0, init=False)

    def __post_init__(self) -> None:
        self.zufall = random.Random(self.startwert)  # noqa: S311 – keine Kryptografie

    def _id(self) -> str:
        self._laufnummer += 1
        return f"{self.start:%Y%m%d}:{self._laufnummer:08x}"

    def _kopf(self, zeit: datetime, pfad: str, art: str, richtung: str) -> dict[str, str]:
        kopf = {"CONTEXT_PATH": pfad}
        if richtung == "REQUEST":
            kopf["RECEIVER_ADDRESS"] = "127.0.0.1:9099"
        kopf["MESSAGE_SUBTYPE"] = art
        if richtung == "REPLY":
            kopf["RESPONSE_TIME_MILLIS"] = str(self.zufall.randint(1, 80))
        kopf["MESSAGE_REQUEST_OR_REPLY"] = richtung
        kopf["CONTENT_TYPE"] = "text/xml; charset=ISO-8859-1"
        kopf["SATELLITE_SYSTEM"] = SYSTEM
        kopf["TIME"] = zeit.strftime("%Y-%m-%dT%H:%M:%S.%f000Z")
        kopf["ID"] = self._id()
        return kopf

    @staticmethod
    def _zeit(wert: datetime, mit_z: bool = False) -> str:
        if mit_z:
            return wert.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        return wert.astimezone(MEZ).isoformat(timespec="seconds")

    def _ist_fahrt(self, nummer: int, jetzt: datetime) -> tuple[str, dict[str, str]]:
        linie = f"L{nummer % 3 + 1}"
        bezeichner = f"{nummer}#{linie}"
        # Fahrt 0 läuft über Mitternacht (Ortszeit), Betriebstag bleibt der Vortag.
        abfahrt = jetzt + timedelta(minutes=self.zufall.randint(2, 15) + nummer)
        betriebstag = (abfahrt.astimezone(MEZ) - timedelta(hours=3)).date().isoformat()
        halte = []
        zeit = abfahrt
        for halt in range(self.zufall.randint(3, 6)):
            halte.append((f"{9000000 + nummer * 100 + halt}", zeit))
            zeit += timedelta(minutes=self.zufall.randint(1, 4))
        verspaetung = timedelta(minutes=self.zufall.randint(0, 5))
        richtungstext = RICHTUNGSTEXTE[nummer % len(RICHTUNGSTEXTE)]
        mit_z = nummer % 4 == 1
        zeilen = [
            "    <IstFahrt>",
            f"      <LinienID>{linie}</LinienID>",
            f"      <RichtungsID>{'RÜCK' if nummer % 2 else 'HIN'}</RichtungsID>",
            "      <FahrtRef>",
            "        <FahrtID>",
            f"          <FahrtBezeichner>{bezeichner}</FahrtBezeichner>",
            f"          <Betriebstag>{betriebstag}</Betriebstag>",
            "        </FahrtID>",
            "        <FahrtStartEnde>",
            f"          <StartHaltID>{halte[0][0]}</StartHaltID>",
            f"          <Startzeit>{self._zeit(halte[0][1], mit_z)}</Startzeit>",
            f"          <EndHaltID>{halte[-1][0]}</EndHaltID>",
            f"          <Endzeit>{self._zeit(halte[-1][1], mit_z)}</Endzeit>",
            "        </FahrtStartEnde>",
            "      </FahrtRef>",
            f"      <Komplettfahrt>{'true' if nummer % 2 == 0 else 'false'}</Komplettfahrt>",
            f"      <UmlaufID>{3000 + nummer}</UmlaufID>",
        ]
        for position, (halt_id, soll) in enumerate(halte):
            zeilen += ["      <IstHalt>", f"        <HaltID>{halt_id}</HaltID>"]
            if position < len(halte) - 1:
                zeilen.append(f"        <Abfahrtszeit>{self._zeit(soll, mit_z)}</Abfahrtszeit>")
            if position > 0:
                zeilen.append(f"        <Ankunftszeit>{self._zeit(soll, mit_z)}</Ankunftszeit>")
            if position < len(halte) - 1:
                zeilen += [
                    f"        <IstAbfahrtPrognose>{self._zeit(soll + verspaetung, mit_z)}"
                    "</IstAbfahrtPrognose>",
                    "        <IstAbfahrtPrognoseStatus>Prognose</IstAbfahrtPrognoseStatus>",
                ]
            zeilen.append("      </IstHalt>")
        zeilen += [
            f"      <LinienText>{linie}</LinienText>",
            "      <ProduktID>BUS</ProduktID>",
            f"      <RichtungsText>{escape(richtungstext)}</RichtungsText>",
            "    </IstFahrt>",
        ]
        index = {
            "SUBSCRIPTION_ID": "1",
            "SUBSCRIPTION_CREATED_ON": self.start.strftime("%Y-%m-%dT%H:%M:%S.000000000Z"),
            "JOURNEYREF": f"{bezeichner}-{betriebstag}",
            "LINEREF": linie,
            "BLOCKREF": str(3000 + nummer),
            "LINE_ID": linie,
        }
        return "\n".join(zeilen), index

    def ereignisse(self) -> list[Ereignis]:
        """Erzeugt alle Ereignisse in zeitlicher Reihenfolge (älteste zuerst)."""
        liste: list[Ereignis] = []
        jetzt = self.start
        for nummer in range(self.anzahl_fahrten):
            jetzt += timedelta(seconds=self.zufall.randint(5, 40))
            zst = self._zeit(jetzt)
            liste.append(
                Ereignis(
                    jetzt,
                    self._kopf(jetzt, "/TEST/aus/datenbereit.xml", "DatenBereit", "REQUEST"),
                    '<?xml version="1.0" encoding="ISO-8859-1"?>'
                    f'<DatenBereitAnfrage Sender="TEST" Zst="{zst}"/>',
                )
            )
            liste.append(
                Ereignis(
                    jetzt,
                    self._kopf(jetzt, "/TEST/aus/datenbereit.xml", "DatenBereit", "REPLY"),
                    '<?xml version="1.0" encoding="ISO-8859-1"?><DatenBereitAntwort>\n'
                    f'    <Bestaetigung Zst="{zst}" Ergebnis="ok" Fehlernummer="0"/>\n'
                    "</DatenBereitAntwort>",
                )
            )
            jetzt += timedelta(milliseconds=50)
            liste.append(
                Ereignis(
                    jetzt,
                    self._kopf(jetzt, "/PRUEF/aus/datenabrufen.xml", "DatenAbrufen", "REQUEST"),
                    '<?xml version="1.0" encoding="ISO-8859-1"?>'
                    f'<DatenAbrufenAnfrage Sender="PRUEF" Zst="{zst}">\n'
                    "    <DatensatzAlle>false</DatensatzAlle>\n"
                    "</DatenAbrufenAnfrage>",
                )
            )
            fahrt, index = self._ist_fahrt(nummer, jetzt)
            antwort = (
                '<?xml version="1.0" encoding="ISO-8859-1"?>\r\n<DatenAbrufenAntwort>\r\n'
                f'  <Bestaetigung Zst="{zst}" Ergebnis="ok" Fehlernummer="0"></Bestaetigung>\r\n'
                "  <WeitereDaten>false</WeitereDaten>\r\n"
                '  <AUSNachricht AboID="1">\n' + fahrt + "\n  </AUSNachricht>\n"
                "</DatenAbrufenAntwort>"
            )
            jetzt += timedelta(milliseconds=50)
            liste.append(
                Ereignis(
                    jetzt,
                    self._kopf(jetzt, "/PRUEF/aus/datenabrufen.xml/", "DatenAbrufen", "REPLY"),
                    antwort,
                )
            )
            index.update(
                {
                    "SATELLITE_SYSTEM": SYSTEM,
                    "TIME": jetzt.strftime("%Y-%m-%dT%H:%M:%S.%f001Z"),
                    "ID": self._id(),
                }
            )
            liste.append(Ereignis(jetzt, index))
        # Statusabfrage mit ungültiger Antwort (DatenVersionID fehlt) + Prüfvermerk
        jetzt += timedelta(seconds=10)
        status = (
            '<?xml version="1.0" encoding="ISO-8859-1"?>\n<StatusAntwort>\n'
            f'  <Status Zst="{self._zeit(jetzt)}" Ergebnis="ok"></Status>\n'
            "  <DatenBereit>false</DatenBereit>\n"
            f"  <StartDienstZst>{self._zeit(self.start)}</StartDienstZst>\n"
            "</StatusAntwort>"
        )
        liste.append(
            Ereignis(
                jetzt,
                self._kopf(jetzt, "/PRUEF/aus/status.xml", "Status", "REQUEST"),
                '<?xml version="1.0" encoding="ISO-8859-1"?>'
                f'<StatusAnfrage Sender="PRUEF" Zst="{self._zeit(jetzt)}"/>',
            )
        )
        liste.append(
            Ereignis(jetzt, self._kopf(jetzt, "/PRUEF/aus/status.xml/", "Status", "REPLY"), status)
        )
        vermerk = {
            "SATELLITE_SYSTEM": SYSTEM,
            "TIME": jetzt.strftime("%Y-%m-%dT%H:%M:%S.%f002Z"),
            "ID": self._id(),
        }
        liste.append(
            Ereignis(
                jetzt,
                vermerk,
                "VDVVersion: V2015a\n \nLine 6: cvc-complex-type.2.4.b: Content des "
                "Elements 'StatusAntwort' ist nicht vollständig. "
                "'{DatenVersionID}' wird erwartet.\n" + status,
            )
        )
        return liste


def als_event_liste(ereignisse: list[Ereignis]) -> bytes:
    """Schreibt Ereignisse wie das Überwachungswerkzeug: neueste zuerst, ISO-8859-1."""
    bloecke = []
    for ereignis in reversed(ereignisse):
        kopf = "\n".join(f" {schluessel}={wert}" for schluessel, wert in ereignis.kopf.items())
        bloecke.append(kopf + "\n" + (ereignis.xml + "\n\n\n" if ereignis.xml else "\n"))
    return "".join(bloecke).encode("iso-8859-1")


def erzeuge_event_liste(startwert: int = STARTWERT, anzahl_fahrten: int = 6) -> bytes:
    """Kurzform: komplette künstliche Event-Liste als Bytes."""
    return als_event_liste(Generator(startwert, anzahl_fahrten=anzahl_fahrten).ereignisse())


def als_csv(ereignisse: list[Ereignis]) -> bytes:
    """CSV-Export wie das Überwachungswerkzeug: neueste zuerst, UTF-8, ohne Kopfzeile.

    Spalten: Zeit, Ereignisart, System, Dienst, Richtung, Länge, Inhalt. Nach jeder
    DatenAbrufenAntwort folgt eine Zeile DATA_REPLY_MSG ohne Inhalt. Prüfvermerke gibt es nicht.
    """
    import csv
    import io

    puffer = io.StringIO()
    schreiber = csv.writer(puffer, lineterminator="\n")
    for ereignis in reversed(ereignisse):
        pfad = ereignis.kopf.get("CONTEXT_PATH")
        if pfad is None:
            continue
        dienst = pfad.strip("/").split("/")[1].upper()
        inhalt = ereignis.xml.replace("\r\n", "").replace("\n", "")
        zeit = ereignis.kopf["TIME"]
        if "DatenAbrufenAntwort>" in inhalt:
            schreiber.writerow([zeit, "DATA_REPLY_MSG", SYSTEM.strip(), dienst, "INCOMING", 0, ""])
        schreiber.writerow(
            [zeit, "EXTERNAL_MSG", SYSTEM.strip(), dienst, "INCOMING", len(inhalt), inhalt]
        )
    return puffer.getvalue().encode("utf-8")


def erzeuge_csv(startwert: int = STARTWERT, anzahl_fahrten: int = 6) -> bytes:
    """Kurzform: kompletter künstlicher CSV-Export."""
    return als_csv(Generator(startwert, anzahl_fahrten=anzahl_fahrten).ereignisse())


# Kleine Test-Schemas: "2015a" verlangt im Element <A> ein <Pflicht>, "2017b" nicht.
XSD_STRENG = """<?xml version="1.0"?>
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">
  <xs:element name="A"><xs:complexType><xs:sequence>
    <xs:element name="Pflicht" type="xs:string"/>
  </xs:sequence></xs:complexType></xs:element>
</xs:schema>
"""
XSD_LOCKER = """<?xml version="1.0"?>
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">
  <xs:element name="A"><xs:complexType><xs:sequence>
    <xs:element name="Pflicht" type="xs:string" minOccurs="0"/>
  </xs:sequence></xs:complexType></xs:element>
</xs:schema>
"""
