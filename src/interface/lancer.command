#!/bin/bash
# Lance l'interface web locale (double-clic dans le Finder). Elle s'ouvre sur http://127.0.0.1:8765
cd "$(dirname "$0")/../.." || exit 1
source .venv/bin/activate
python src/interface/app.py
