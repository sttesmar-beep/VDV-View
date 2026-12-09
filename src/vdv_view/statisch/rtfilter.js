// Filter über den RMV-Tabellen: Quelle (Ende der RMV-Fahrt-ID) und Suche; nur Anzeige.
// Zeilen tragen data-quelle="|Q1|Q2|", data-eigen (1 = Quelle des Mitschnitts) und data-suche.
"use strict";
(() => {
  document.querySelectorAll("form.rtfilter").forEach((form) => {
    const tabellen = form.dataset.ziel
      .split(/\s+/)
      .map((id) => document.getElementById(id))
      .filter(Boolean);
    if (!tabellen.length) return;
    const zahl = form.querySelector(".rtzahl");
    const keine = (form.closest(".rtbereich") || form.parentElement).querySelector(".rtkeine");
    const anwenden = () => {
      const wahl = form.quelle.value;
      const woerter = form.suche.value.toLowerCase().split(/\s+/).filter(Boolean);
      const passtQuelle = (d) =>
        wahl === "alle" ||
        (wahl === "eigen" && d.eigen === "1") ||
        (wahl.startsWith("q:") && (d.quelle || "").includes(`|${wahl.slice(2)}|`));
      const texte = [];
      let gesamt = 0;
      tabellen.forEach((tabelle) => {
        const zeilen = Array.from(tabelle.tBodies[0].rows);
        let sichtbar = 0;
        zeilen.forEach((zeile) => {
          const d = zeile.dataset;
          const treffer = passtQuelle(d) && woerter.every((w) => (d.suche || "").includes(w));
          zeile.hidden = !treffer;
          if (treffer) sichtbar += 1;
        });
        gesamt += sichtbar;
        texte.push(`${sichtbar} von ${zeilen.length} ${tabelle.dataset.name || "Zeilen"}`);
      });
      if (zahl) zahl.textContent = texte.join(" · ");
      if (keine) keine.hidden = gesamt > 0;
    };
    form.addEventListener("input", anwenden);
    anwenden();
  });
})();
