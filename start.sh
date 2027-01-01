#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

PY="${PYTHON:-python3}"
if ! command -v "$PY" >/dev/null 2>&1; then
  PY="python"
fi

echo "Checking Python dependencies..."
"$PY" -c "import numpy, scipy, PIL, docx" 2>/dev/null || "$PY" -m pip install -r requirements.txt

echo ""
echo "Launching Urdu Line Segmenter & RTL Annotator..."
if [ "$#" -gt 0 ]; then
  exec "$PY" tools/annotator_server.py "$@"
else
  exec "$PY" tools/annotator_server.py
fi
