#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

echo "======================================================================"
echo "  Starting Windows 11 Remote File & Media Access Platform"
echo "======================================================================"
echo

if ! command -v python3 >/dev/null 2>&1; then
  echo "[ERROR] python3 was not found. Please install Python 3.10+."
  exit 1
fi

echo "Checking dependencies..."
python3 -m pip install -q -r requirements.txt

echo "Launching server..."
exec python3 run.py "$@"
