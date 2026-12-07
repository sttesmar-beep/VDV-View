"""Einheitliches Logging (statt print)."""

from __future__ import annotations

import logging

FORMAT = "%(asctime)s %(levelname)-8s %(name)s: %(message)s"


def richte_protokoll_ein(stufe: str = "INFO") -> None:
    """Richtet das Logging für das ganze Programm ein."""
    logging.basicConfig(level=stufe, format=FORMAT, force=True)
