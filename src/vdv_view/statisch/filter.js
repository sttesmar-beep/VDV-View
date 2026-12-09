// Filter der Fahrtenliste: Suche (Linie, Richtung, Fahrt) und Auswahl; nur Anzeige, nichts wird
// neu berechnet. Die Einstellung bleibt je Prüfergebnis für die Sitzung erhalten (Zurück-Knopf).
"use strict";
(() => {
  const form = document.getElementById("fahrtenfilter");
  const tabelle = document.getElementById("fahrtentabelle");
  if (!form || !tabelle) return;
  const zahl = document.getElementById("fahrtenzahl");
  const keine = document.getElementById("keine-fahrt");
  const schluessel = "vdv-view-filter-" + form.dataset.kennung;
  const passt = {
    alle: () => true,
    fehler: (d) => Number(d.fehler) > 0,
    auffaellig: (d) => Number(d.fehler) + Number(d.warnung) > 0,
    "ohne-echtzeit": (d) => Number(d.echtzeit) === 0,
    "faellt-aus": (d) => d.faelltAus === "1",
    "rmv-auffaellig": (d) => (d.rmv || "").split(" ").includes("auffaellig"),
    "rmv-nicht-zugeordnet": (d) => (d.rmv || "").split(" ").includes("nicht-zugeordnet"),
    "rmv-ausfall-umleitung": (d) => (d.rmv || "").split(" ").includes("ausfall-umleitung"),
  };
  const anwenden = () => {
    const woerter = form.suche.value.toLowerCase().split(/\s+/).filter(Boolean);
    const regel = passt[form.auswahl.value] || passt.alle;
    const zeilen = Array.from(tabelle.tBodies[0].rows);
    let sichtbar = 0;
    zeilen.forEach((zeile) => {
      const d = zeile.dataset;
      const treffer = regel(d) && woerter.every((w) => d.suche.includes(w));
      zeile.hidden = !treffer;
      if (treffer) sichtbar += 1;
    });
    zahl.textContent = `${sichtbar} von ${zeilen.length} Fahrten`;
    keine.hidden = sichtbar > 0;
    sessionStorage.setItem(schluessel, JSON.stringify({ suche: form.suche.value, auswahl: form.auswahl.value }));
  };
  try {
    const gespeichert = JSON.parse(sessionStorage.getItem(schluessel) || "null");
    if (gespeichert) {
      form.suche.value = gespeichert.suche || "";
      if (gespeichert.auswahl in passt) form.auswahl.value = gespeichert.auswahl;
    }
  } catch (fehler) {
    console.warn("Filter-Einstellung nicht lesbar", fehler);
  }
  form.addEventListener("input", anwenden);
  form.addEventListener("reset", () => setTimeout(anwenden, 0));
  anwenden();
})();
