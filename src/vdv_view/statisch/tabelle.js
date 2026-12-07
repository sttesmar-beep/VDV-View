// Tabellen mit class="sortierbar": Klick auf eine Spaltenüberschrift sortiert die Zeilen.
// Zahlen werden als Zahlen verglichen, leere Zellen zählen als 0; zweiter Klick kehrt um.
"use strict";
document.querySelectorAll("table.sortierbar").forEach((tabelle) => {
  const kopf = tabelle.tHead.rows[tabelle.tHead.rows.length - 1];
  Array.from(kopf.cells).forEach((zelle, spalte) => {
    zelle.classList.add("sortierkopf");
    zelle.tabIndex = 0;
    const sortiere = () => {
      const absteigend = zelle.getAttribute("aria-sort") === "ascending";
      Array.from(kopf.cells).forEach((z) => z.removeAttribute("aria-sort"));
      zelle.setAttribute("aria-sort", absteigend ? "descending" : "ascending");
      const zahl = zelle.classList.contains("zahl");
      const wert = (zeile) => {
        const z = zeile.cells[spalte];
        const text = (z.dataset.wert ?? z.textContent).trim();
        return zahl ? Number(text || 0) : text;
      };
      const koerper = tabelle.tBodies[0];
      const zeilen = Array.from(koerper.rows).map((zeile, i) => [wert(zeile), i, zeile]);
      zeilen.sort((a, b) => {
        const v = zahl ? a[0] - b[0] : String(a[0]).localeCompare(String(b[0]), "de", { numeric: true });
        return (absteigend ? -v : v) || a[1] - b[1];
      });
      zeilen.forEach(([, , zeile]) => koerper.appendChild(zeile));
    };
    zelle.addEventListener("click", sortiere);
    zelle.addEventListener("keydown", (e) => { if (e.key === "Enter") sortiere(); });
  });
});
