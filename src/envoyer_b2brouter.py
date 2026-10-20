"""Étape 5 : parler à l'API B2Brouter (bac à sable uniquement).

Commande disponible dès maintenant :
    python src/envoyer_b2brouter.py ping     -> vérifie que la clé fonctionne (GET /accounts)

À écrire ensuite :
    importer une facture XML, puis lire son statut (GET /invoices/{id}).
"""
import os
import sys

import requests
from dotenv import load_dotenv

load_dotenv()

CLE = os.getenv("B2B_API_KEY", "")
VERSION = os.getenv("B2B_API_VERSION", "")
BASE = os.getenv("B2B_BASE_URL", "https://api.b2brouter.net").rstrip("/")
ACCOUNT_ID = os.getenv("B2B_ACCOUNT_ID", "")
TIMEOUT = 30


def _verifier_config():
    if not CLE:
        sys.exit("B2B_API_KEY manquante : copie .env.example en .env et remplis-le.")
    if not (CLE.startswith("test_") or CLE.startswith("stag_")):
        sys.exit("Sécurité : la clé ne commence ni par test_ ni par stag_. On ne touche pas à la production.")


def _entetes():
    entetes = {"X-B2B-API-Key": CLE, "Accept": "application/json"}
    if VERSION:  # sans en-tête, B2Brouter utilise la version par défaut du groupe
        entetes["X-B2B-API-Version"] = VERSION
    return entetes


def ping():
    _verifier_config()
    reponse = requests.get(f"{BASE}/accounts", params={"offset": 0, "limit": 25}, headers=_entetes(), timeout=TIMEOUT)
    print(f"{BASE} -> HTTP {reponse.status_code}")
    if reponse.ok:
        for compte in reponse.json().get("accounts", []):
            print(f"Compte : {compte.get('name')}  identifier (B2B_ACCOUNT_ID) = {compte.get('id')}")
    print(reponse.text[:1500])


def importer_facture(chemin_fichier: str, envoyer: bool = False) -> dict:
    """Importe un fichier de facture (XML CII ou PDF Factur-X) dans le compte du bac à sable.

    Appel attendu : POST {BASE}/accounts/{ACCOUNT_ID}/invoices/import
    avec le paramètre send_after_import = envoyer, les en-têtes de _entetes() et un timeout.
    Retourne la facture renvoyée par l'API (dict). Lève RuntimeError avec le code HTTP en cas d'échec.
    Le mode d'envoi du fichier (multipart ou corps brut) est à confirmer : voir notes/b2brouter.md.
    """
    raise NotImplementedError("À écrire : voir docs/05-palier-0-feuille-de-route.md, étape 11.")


def lire_statut(id_facture) -> str:
    """Retourne l'état d'une facture : GET {BASE}/invoices/{id_facture}."""
    raise NotImplementedError("À écrire après le premier import.")


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "ping":
        ping()
    else:
        sys.exit("Usage : python src/envoyer_b2brouter.py ping")
