#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
umask 077
if [ ! -x .venv/bin/python ]; then
  echo 'Сначала откройте SETUP.command'; exit 1
fi
exec .venv/bin/python vacancy_monitor.py
