// Test-Anzeiger: Zeitregler lädt die Tafel nach, „Abspielen“ lässt die Zeit im Zeitraffer laufen
// (1 Sekunde = 1 Minute). Ohne JavaScript funktioniert das Formular mit „Anzeigen“.
(() => {
  const form = document.getElementById("tafelsteuerung");
  if (!form) return;
  const regler = form.elements.zeit;
  const zeilen = form.elements.zeilen;
  const ausgabe = document.getElementById("tafelzeit");
  const knopf = document.getElementById("abspielen");
  const tafel = document.getElementById("tafel");
  let gewaehlt = null; // Nummer der markierten Abfahrt (bleibt beim Nachladen erhalten)
  form.querySelectorAll(".ohne-js").forEach((e) => { e.hidden = true; });
  let laufend = null;
  let anfrage = 0;

  const uhr = (sekunden) =>
    new Date(sekunden * 1000).toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });

  async function aktualisiere() {
    const nummer = ++anfrage;
    ausgabe.textContent = uhr(Number(regler.value));
    const abfrage = new URLSearchParams({ zeit: regler.value, zeilen: zeilen.value });
    history.replaceState(null, "", `?${abfrage}`);
    const antwort = await fetch(`${form.dataset.tafel}?${abfrage}`);
    if (antwort.ok && nummer === anfrage) {
      tafel.innerHTML = await antwort.text();
      markiere(gewaehlt, false);
    }
  }

  // Tafelzeile und Meldung mit gleicher data-abfahrt gehören zusammen
  function markiere(abfahrt, blaettern) {
    tafel.querySelectorAll(".gewaehlt").forEach((e) => e.classList.remove("gewaehlt"));
    tafel.querySelectorAll("tr[data-abfahrt]").forEach((e) => e.setAttribute("aria-selected", "false"));
    if (abfahrt === null) return;
    const teile = tafel.querySelectorAll(`[data-abfahrt="${CSS.escape(abfahrt)}"]`);
    teile.forEach((e) => {
      e.classList.add("gewaehlt");
      if (e.tagName === "TR") e.setAttribute("aria-selected", "true");
      const verlauf = e.querySelector("details.tafelverlauf");
      if (verlauf) verlauf.open = true;
    });
    if (blaettern) {
      const meldung = tafel.querySelector(`article[data-abfahrt="${CSS.escape(abfahrt)}"]`);
      if (meldung) meldung.scrollIntoView({ block: "nearest", behavior: "smooth" });
    }
  }

  function waehle(ziel) {
    const element = ziel.closest("[data-abfahrt]");
    if (!element || ziel.closest("a, summary")) return;
    const abfahrt = element.dataset.abfahrt;
    gewaehlt = gewaehlt === abfahrt ? null : abfahrt;
    markiere(gewaehlt, element.tagName === "TR");
  }

  tafel.addEventListener("click", (ereignis) => waehle(ereignis.target));
  tafel.addEventListener("keydown", (ereignis) => {
    if ((ereignis.key === "Enter" || ereignis.key === " ") && ereignis.target.matches("tr[data-abfahrt]")) {
      ereignis.preventDefault();
      waehle(ereignis.target);
    }
  });

  function anhalten() {
    clearInterval(laufend);
    laufend = null;
    knopf.textContent = "Abspielen";
    knopf.setAttribute("aria-pressed", "false");
  }

  regler.addEventListener("input", aktualisiere);
  zeilen.addEventListener("change", aktualisiere);
  form.addEventListener("submit", (ereignis) => { ereignis.preventDefault(); aktualisiere(); });
  knopf.addEventListener("click", () => {
    if (laufend) { anhalten(); return; }
    if (Number(regler.value) >= Number(regler.max)) regler.value = regler.min;
    knopf.textContent = "Anhalten";
    knopf.setAttribute("aria-pressed", "true");
    laufend = setInterval(() => {
      const weiter = Number(regler.value) + 60;
      if (weiter > Number(regler.max)) { anhalten(); return; }
      regler.value = weiter;
      aktualisiere();
    }, 1000);
  });
})();
