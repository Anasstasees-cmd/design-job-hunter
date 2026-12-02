#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  echo 'Сначала откройте SETUP.command'; exit 1
fi
.venv/bin/python service.py install
read -r -p 'Нажмите Enter, чтобы закрыть окно…' _
