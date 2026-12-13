#!/bin/sh
set -e
cd "$(dirname "$0")"
.venv/bin/ruff check . --exclude .venv
.venv/bin/pytest -q
