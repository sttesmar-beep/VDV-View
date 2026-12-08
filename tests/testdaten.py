"""Generator für künstliche Mitschnitte im Format der Event-Liste.

Absichtlich gemein: Umlaute, Sonderzeichen (' " % _ ; &), leere Felder, Mitternachtsgrenze,
Zeitzonen +01:00 und Z, Prüfvermerke, ungültige StatusAntwort, Folgemeldungen mit Ist-Zeiten
und je ein Verstoß gegen B2 (Fahrt 5), B3 (Fahrt 3), B4 (Fahrt 2), B5 (Fahrt 4) und C2 (Fahrt 2).
Deterministisch über einen festen Zufallsstartwert. Enthält KEINE echten Daten.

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
HALTESTELLENNAMEN = (
    "Hauptbahnhof",
    "Ölmühle/Süd ÄÖÜ äöü ß",
    "Markt 'Alt' \"Mitte\"",
    "",  # ohne Namen – Anzeige der HaltID
    "Weg_100% ; & Co",
)


@dataclass
class Ereignis:
    """Ein Eintrag der Event-Liste."""

    zeit: datetime
    kopf: dict[str, str]
    xml: str = ""


@dataclass
class FahrtPlan:
    """Sollverlauf einer künstlichen Fahrt."""

    nummer: int
    linie: str
    bezeichner: str
    betriebstag: str
    halte: list[tuple[str, str, datetime]]  # (HaltID, Name, Sollzeit)
    verspaetung: timedelta
    richtungstext: str
    mit_z: bool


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

    def _plane_fahrt(self, nummer: int, jetzt: datetime) -> FahrtPlan:
        linie = f"L{nummer % 3 + 1}"
        # Fahrt 0 läuft über Mitternacht (Ortszeit), Betriebstag bleibt der Vortag.
        abfahrt = jetzt + timedelta(minutes=self.zufall.randint(2, 15) + nummer)
        betriebstag = (abfahrt.astimezone(MEZ) - timedelta(hours=3)).date().isoformat()
        halte = []
        zeit = abfahrt
        for halt in range(self.zufall.randint(3, 6)):
            name = HALTESTELLENNAMEN[(nummer + halt) % len(HALTESTELLENNAMEN)]
            halte.append((f"{9000000 + nummer * 100 + halt}", name, zeit))
            zeit += timedelta(minutes=self.zufall.randint(1, 4))
        return FahrtPlan(
            nummer=nummer,
            linie=linie,
            bezeichner=f"{nummer}#{linie}",
            betriebstag=betriebstag,
            halte=halte,
            verspaetung=timedelta(minutes=self.zufall.randint(0, 5)),
            richtungstext=RICHTUNGSTEXTE[nummer % len(RICHTUNGSTEXTE)],
            mit_z=nummer % 4 == 1,
        )

    def _ist_halt(self, plan: FahrtPlan, position: int, folge: bool) -> list[str]:
        """Ein IstHalt; in der Folgemeldung ist die erste Hälfte der Halte bereits erreicht."""
        halt_id, name, soll = plan.halte[position]
        letzter = position == len(plan.halte) - 1
        erreicht = folge and position < len(plan.halte) // 2
        verspaetung = plan.verspaetung + (timedelta(minutes=1) if folge else timedelta())
        status = "Real" if erreicht else "Prognose"
        zeilen = ["      <IstHalt>", f"        <HaltID>{halt_id}</HaltID>"]
        if name:
            zeilen.append(f"        <HaltestellenName>{escape(name)}</HaltestellenName>")
        if not letzter:
            zeilen.append(f"        <Abfahrtszeit>{self._zeit(soll, plan.mit_z)}</Abfahrtszeit>")
        if position > 0:
            zeilen.append(f"        <Ankunftszeit>{self._zeit(soll, plan.mit_z)}</Ankunftszeit>")
        # Gemein (C2): In der Folgemeldung von Fahrt 2 springt die Prognose am letzten Halt zurück.
        if plan.nummer == 2 and folge and letzter:
            verspaetung -= timedelta(minutes=5)
        prognose = self._zeit(soll + verspaetung, plan.mit_z)
        if not letzter:
            zeilen.append(f"        <IstAbfahrtPrognose>{prognose}</IstAbfahrtPrognose>")
        if position > 0:
            zeilen.append(f"        <IstAnkunftPrognose>{prognose}</IstAnkunftPrognose>")
        if not letzter:
            zeilen.append(f"        <IstAbfahrtPrognoseStatus>{status}</IstAbfahrtPrognoseStatus>")
        if position > 0:
            # Gemein (B3): Fahrt 3 meldet am 2. Halt „Unbekannt“ und trotzdem eine Prognose.
            an_status = "Unbekannt" if plan.nummer == 3 and position == 1 and not folge else status
            zeilen.append(
                f"        <IstAnkunftPrognoseStatus>{an_status}</IstAnkunftPrognoseStatus>"
            )
        if plan.nummer == 4 and position == 1:
            zeilen.append("        <Durchfahrt>true</Durchfahrt>")
        zeilen.append("      </IstHalt>")
        return zeilen

    def _ist_fahrt(self, plan: FahrtPlan, folge: bool = False) -> str:
        """IstFahrt als Erstmeldung (Komplettfahrt bei geraden Nummern) oder Folgemeldung."""
        start_ende = [
            "        <FahrtStartEnde>",
            f"          <StartHaltID>{plan.halte[0][0]}</StartHaltID>",
            f"          <Startzeit>{self._zeit(plan.halte[0][2], plan.mit_z)}</Startzeit>",
            f"          <EndHaltID>{plan.halte[-1][0]}</EndHaltID>",
            f"          <Endzeit>{self._zeit(plan.halte[-1][2], plan.mit_z)}</Endzeit>",
            "        </FahrtStartEnde>",
        ]
        komplett = plan.nummer % 2 == 0 and not folge
        zeilen = [
            "    <IstFahrt>",
            f"      <LinienID>{plan.linie}</LinienID>",
            f"      <RichtungsID>{'RÜCK' if plan.nummer % 2 else 'HIN'}</RichtungsID>",
            "      <FahrtRef>",
            "        <FahrtID>",
            f"          <FahrtBezeichner>{plan.bezeichner}</FahrtBezeichner>",
            f"          <Betriebstag>{plan.betriebstag}</Betriebstag>",
            "        </FahrtID>",
            # Gemein (B2): Fahrt 5 ohne FahrtStartEnde
            *(start_ende if plan.nummer != 5 else []),
            "      </FahrtRef>",
            f"      <Komplettfahrt>{'true' if komplett else 'false'}</Komplettfahrt>",
            f"      <UmlaufID>{3000 + plan.nummer}</UmlaufID>",
        ]
        for position in range(len(plan.halte)):
            zeilen += self._ist_halt(plan, position, folge)
        zeilen += [
            f"      <LinienText>{plan.linie}</LinienText>",
            "      <ProduktID>BUS</ProduktID>",
            f"      <RichtungsText>{escape(plan.richtungstext)}</RichtungsText>",
            "    </IstFahrt>",
        ]
        return "\n".join(zeilen)

    def _abruf(
        self, jetzt: datetime, plan: FahrtPlan, folge: bool
    ) -> tuple[list[Ereignis], datetime]:
        """DatenBereit → DatenAbrufen mit einer IstFahrt, dazu der Index-Block."""
        zst = self._zeit(jetzt)
        # Gemein (B5): Die DatenBereitAntwort zur Erstmeldung von Fahrt 4 ist „notok“.
        if plan.nummer == 4 and not folge:
            bestaetigung = (
                f'    <Bestaetigung Zst="{zst}" Ergebnis="notok" Fehlernummer="3">'
                '<Fehlertext>Puffer &amp; Speicher "voll" - 100%</Fehlertext></Bestaetigung>\n'
            )
        else:
            bestaetigung = f'    <Bestaetigung Zst="{zst}" Ergebnis="ok" Fehlernummer="0"/>\n'
        # Gemein (B4): Die Abrufanfrage zu Fahrt 2 trägt eine Zeit ohne Zeitzone.
        abruf_zst = jetzt.strftime("%Y-%m-%dT%H:%M:%S") if plan.nummer == 2 and not folge else zst
        liste = [
            Ereignis(
                jetzt,
                self._kopf(jetzt, "/TEST/aus/datenbereit.xml", "DatenBereit", "REQUEST"),
                '<?xml version="1.0" encoding="ISO-8859-1"?>'
                f'<DatenBereitAnfrage Sender="TEST" Zst="{zst}"/>',
            ),
            Ereignis(
                jetzt,
                self._kopf(jetzt, "/TEST/aus/datenbereit.xml", "DatenBereit", "REPLY"),
                '<?xml version="1.0" encoding="ISO-8859-1"?><DatenBereitAntwort>\n'
                + bestaetigung
                + "</DatenBereitAntwort>",
            ),
        ]
        jetzt += timedelta(milliseconds=50)
        liste.append(
            Ereignis(
                jetzt,
                self._kopf(jetzt, "/PRUEF/aus/datenabrufen.xml", "DatenAbrufen", "REQUEST"),
                '<?xml version="1.0" encoding="ISO-8859-1"?>'
                f'<DatenAbrufenAnfrage Sender="PRUEF" Zst="{abruf_zst}">\n'
                "    <DatensatzAlle>false</DatensatzAlle>\n"
                "</DatenAbrufenAnfrage>",
            )
        )
        antwort = (
            '<?xml version="1.0" encoding="ISO-8859-1"?>\r\n<DatenAbrufenAntwort>\r\n'
            f'  <Bestaetigung Zst="{zst}" Ergebnis="ok" Fehlernummer="0"></Bestaetigung>\r\n'
            "  <WeitereDaten>false</WeitereDaten>\r\n"
            '  <AUSNachricht AboID="1">\n' + self._ist_fahrt(plan, folge) + "\n  </AUSNachricht>\n"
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
        index = {
            "SUBSCRIPTION_ID": "1",
            "SUBSCRIPTION_CREATED_ON": self.start.strftime("%Y-%m-%dT%H:%M:%S.000000000Z"),
            "JOURNEYREF": f"{plan.bezeichner}-{plan.betriebstag}",
            "LINEREF": plan.linie,
            "BLOCKREF": str(3000 + plan.nummer),
            "LINE_ID": plan.linie,
            "SATELLITE_SYSTEM": SYSTEM,
            "TIME": jetzt.strftime("%Y-%m-%dT%H:%M:%S.%f001Z"),
            "ID": self._id(),
        }
        liste.append(Ereignis(jetzt, index))
        return liste, jetzt

    def ereignisse(self) -> list[Ereignis]:
        """Erzeugt alle Ereignisse in zeitlicher Reihenfolge (älteste zuerst).

        Je Fahrt eine Erstmeldung; danach für jede gerade Fahrt eine Folgemeldung, in der die
        erste Hälfte der Halte Ist-Zeiten (Real) trägt.
        """
        liste: list[Ereignis] = []
        jetzt = self.start
        plaene = []
        for nummer in range(self.anzahl_fahrten):
            jetzt += timedelta(seconds=self.zufall.randint(5, 40))
            plan = self._plane_fahrt(nummer, jetzt)
            plaene.append(plan)
            neue, jetzt = self._abruf(jetzt, plan, folge=False)
            liste += neue
        for plan in plaene[::2]:
            jetzt += timedelta(seconds=self.zufall.randint(5, 40))
            # Real-Zeiten erst melden, wenn sie vorbei sind (sonst C12): nach dem letzten
            # erreichten Halt (Sollzeit + Verspätung der Folgemeldung)
            erreicht = plan.halte[len(plan.halte) // 2 - 1][2] + plan.verspaetung
            jetzt = max(jetzt, erreicht + timedelta(minutes=1, seconds=30))
            neue, jetzt = self._abruf(jetzt, plan, folge=True)
            liste += neue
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
    """Schreibt Ereignisse wie das Überwachungswerkzeug: neueste zuerst, ISO-8859-1.

    Wie im Original stehen die Prüfvermerke (Blöcke mit "VDVVersion:") in UTF-8 – die Datei hat
    also eine Mischkodierung.
    """
    bloecke = []
    for ereignis in reversed(ereignisse):
        kopf = "\n".join(f" {schluessel}={wert}" for schluessel, wert in ereignis.kopf.items())
        block = kopf + "\n" + (ereignis.xml + "\n\n\n" if ereignis.xml else "\n")
        kodierung = "utf-8" if ereignis.xml.startswith("VDVVersion:") else "iso-8859-1"
        bloecke.append(block.encode(kodierung))
    return b"".join(bloecke)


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
