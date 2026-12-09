// Reiter der Ergebnisseite: zeigt einen Bereich (section.reiter) und blendet die anderen aus.
// Der Bereich steht in der Adresse (#fahrten); ein Anker in einem Bereich (#rtprobleme) öffnet
// dessen Bereich. Ohne JavaScript stehen alle Bereiche untereinander, die Leiste springt dorthin.
"use strict";
document.documentElement.classList.add("js");
document.addEventListener("DOMContentLoaded", () => {
  const leiste = document.querySelector(".reiterleiste");
  if (!leiste) return;
  const bereiche = Array.from(document.querySelectorAll("section.reiter"));
  const links = Array.from(leiste.querySelectorAll("a[data-reiter]"));
  const standard = leiste.dataset.standard || bereiche[0].id;
  const zeigen = (name) => {
    bereiche.forEach((b) => b.classList.toggle("aktiv", b.id === name));
    links.forEach((a) => {
      const aktiv = a.dataset.reiter === name;
      a.classList.toggle("aktiv", aktiv);
      if (aktiv) a.setAttribute("aria-current", "page");
      else a.removeAttribute("aria-current");
    });
  };
  const ausAdresse = () => {
    let ziel = null;
    try {
      ziel = location.hash ? document.getElementById(decodeURIComponent(location.hash.slice(1))) : null;
    } catch (fehler) {
      console.warn("Anker nicht lesbar", fehler);
    }
    const bereich = ziel && ziel.closest("section.reiter");
    zeigen(bereich ? bereich.id : standard);
    if (ziel && bereich && ziel !== bereich) ziel.scrollIntoView();
    else if (bereich) leiste.scrollIntoView({ block: "start" });
  };
  window.addEventListener("hashchange", ausAdresse);
  ausAdresse();
});
