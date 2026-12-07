#!/usr/bin/env bash
# Alle Prüfungen wie in der CI: Format, Linter, Typprüfung, Tests (inkl. Browser).
# Aufruf: tools/pruefen.sh
set -euo pipefail
cd "$(dirname "$0")/.."
uv sync --locked
uv run ruff format --check .
uv run ruff check .
uv run mypy
uv run pytest
