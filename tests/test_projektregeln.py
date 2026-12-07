"""Projektregeln als Test (siehe CLAUDE.md), damit sie nicht vergessen werden."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent


def _dateien_im_repository() -> list[Path]:
    ausgabe = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],  # noqa: S607
        cwd=WURZEL,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return [WURZEL / zeile for zeile in ausgabe.splitlines() if (WURZEL / zeile).is_file()]


def test_keine_vdv_quellen_oder_mitschnitte_im_repository() -> None:
    verboten = re.compile(r"\.(pdf|xsd|zip)$|eventList", re.IGNORECASE)
    treffer = [p.relative_to(WURZEL) for p in _dateien_im_repository() if verboten.search(p.name)]
    assert treffer == [], f"Gehört nicht ins Repository: {treffer}"


def test_keine_echten_systemdaten_in_dateien() -> None:
    # Interne Adressen und Kennungen echter Partner haben im Repository nichts zu suchen.
    verboten = re.compile(r"192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+|Einzelplatzlizenz")
    treffer = []
    for datei in _dateien_im_repository():
        if datei.suffix in {".png", ".lock"} or datei.name == "test_projektregeln.py":
            continue
        if verboten.search(datei.read_text(encoding="utf-8", errors="replace")):
            treffer.append(datei.relative_to(WURZEL))
    assert treffer == []


def test_kein_print_im_programmcode() -> None:
    for datei in (WURZEL / "src").rglob("*.py"):
        assert not re.search(r"^\s*print\(", datei.read_text(encoding="utf-8"), re.M), datei


def test_externe_adressen_nur_https() -> None:
    for datei in (WURZEL / "src").rglob("*.py"):
        assert "http://www" not in datei.read_text(encoding="utf-8"), datei


def test_oberflaeche_nur_lokal() -> None:
    start = (WURZEL / "src" / "vdv_view" / "start.py").read_text(encoding="utf-8")
    assert "0.0.0.0" not in start  # noqa: S104
