// Befundliste: Filter (Suche, Regel, Schwere, Quittierte) und aufgeklappte Regeln merken; nur Anzeige,
// nichts wird neu berechnet. Ohne JavaScript bleibt die Filterleiste verborgen, die Liste vollständig.
"use strict";
(() => {
  const form = document.getElementById("befundfilter");
  const liste = document.getElementById("befundliste");
  if (!form || !liste) return;
  form.hidden = false;
  const zahl = document.getElementById("befundzahl");
  const keine = document.getElementById("kein-befund");
  const bloecke = Array.from(liste.querySelectorAll("details.regelblock"));
  const schluessel = "vdv-view-befunde-" + form.dataset.kennung;
  const speichern = () => {
    const offen = bloecke.filter((b) => b.open).map((b) => b.dataset.regel);
    const schweren = Array.from(form.schwere).filter((c) => c.checked).map((c) => c.value);
    sessionStorage.setItem(schluessel, JSON.stringify({
      suche: form.suche.value, regel: form.regel.value, schweren,
      ohneQuittierte: form.ohne_quittierte.checked, offen,
    }));
  };
  const anwenden = () => {
    const woerter = form.suche.value.toLowerCase().split(/\s+/).filter(Boolean);
    const schweren = new Set(Array.from(form.schwere).filter((c) => c.checked).map((c) => c.value));
    let sichtbar = 0;
    let gesamt = 0;
    bloecke.forEach((block) => {
      let imBlock = 0;
      block.querySelectorAll("tr.befundgruppe").forEach((zeile) => {
        gesamt += 1;
        const d = zeile.dataset;
        const treffer = (!form.regel.value || form.regel.value === block.dataset.regel)
          && schweren.has(d.schwere)
          && !(form.ohne_quittierte.checked && zeile.classList.contains("quittiert"))
          && woerter.every((w) => d.suche.includes(w));
        zeile.hidden = !treffer;
        if (treffer) imBlock += 1;
      });
      block.hidden = imBlock === 0;
      sichtbar += imBlock;
      if (imBlock && (woerter.length || form.regel.value)) block.open = true;
    });
    zahl.textContent = `${sichtbar} von ${gesamt} Gruppen`;
    keine.hidden = sichtbar > 0;
    speichern();
  };
  try {
    const g = JSON.parse(sessionStorage.getItem(schluessel) || "null");
    if (g) {
      form.suche.value = g.suche || "";
      form.regel.value = g.regel || "";
      if (Array.isArray(g.schweren)) Array.from(form.schwere).forEach((c) => { c.checked = g.schweren.includes(c.value); });
      form.ohne_quittierte.checked = Boolean(g.ohneQuittierte);
      bloecke.forEach((b) => { b.open = (g.offen || []).includes(b.dataset.regel); });
    }
  } catch (fehler) {
    console.warn("Befund-Filter nicht lesbar", fehler);
  }
  form.addEventListener("input", anwenden);
  form.addEventListener("reset", () => setTimeout(() => { bloecke.forEach((b) => { b.open = false; }); anwenden(); }, 0));
  bloecke.forEach((b) => b.addEventListener("toggle", speichern));
  anwenden();
})();
