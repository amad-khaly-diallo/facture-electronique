"""Étape 11 : parler à l'API B2Brouter (bac à sable uniquement).

Commandes (toujours tapées par Amad, jamais par un agent) :
    python src/envoyer_b2brouter.py ping                                  -> vérifie la clé (GET /accounts) ; code 0 sur un 2xx, 1 sinon
    python src/envoyer_b2brouter.py importer F2026-041 [--format pdf|xml|ubl] [--vendeur-prive]
        -> contrôle les mentions du tableur, puis importe le fichier de output/ (POST .../invoices/import,
           corps brut application/octet-stream). Pas d'option d'envoi : send_after_import reste "false".
    python src/envoyer_b2brouter.py statut <id>                           -> état de la facture (GET /invoices/{id})

Code de sortie : 0 si tout va bien, 1 en cas d'erreur ou de state "error", 2 si la commande est mal tapée.
La clé API n'est jamais affichée.
"""
import argparse
import os
import re
import sys
from pathlib import Path

import requests
from dotenv import load_dotenv

from controles_fr import controler_mentions
from generer_xml import SORTIE, nom_de_fichier
import lire_tableur  # le module entier, pour lire lire_tableur.VENDEUR_PRIVE au moment de l'appel (pas figé à l'import)
from lire_tableur import appliquer_vendeur_prive, lire_factures, lire_vendeur_prive

load_dotenv()

CLE = os.getenv("B2B_API_KEY", "")
VERSION = os.getenv("B2B_API_VERSION", "")
BASE = os.getenv("B2B_BASE_URL", "https://api.b2brouter.net").rstrip("/")
ACCOUNT_ID = os.getenv("B2B_ACCOUNT_ID", "")
TIMEOUT = 30
EXTENSIONS = {"pdf": ".pdf", "xml": ".xml", "ubl": ".ubl.xml"}
EXTRAIT_MAX = 300


def _verifier_config():
    if not CLE:
        sys.exit("B2B_API_KEY manquante : copie .env.example en .env et remplis-le.")
    if not (CLE.startswith("test_") or CLE.startswith("stag_")):
        sys.exit("Sécurité : la clé ne commence ni par test_ ni par stag_. On ne touche pas à la production.")


def _verifier_compte():
    if not re.fullmatch(r"[0-9]+", ACCOUNT_ID or ""):
        sys.exit("B2B_ACCOUNT_ID absent ou non numérique : on ne construit pas l'URL d'import.")


def _entetes():
    entetes = {"X-B2B-API-Key": CLE, "Accept": "application/json"}
    if VERSION:  # sans en-tête, B2Brouter utilise la version par défaut du groupe
        entetes["X-B2B-API-Version"] = VERSION
    return entetes


def _masquer_cle(texte: str) -> str:
    return texte.replace(CLE, "***") if CLE else texte


def _erreur_http(reponse, action: str) -> RuntimeError:
    """Message clair : action, code HTTP, extrait du corps (300 caractères, clé masquée)."""
    extrait = _masquer_cle(str(reponse.text))[:EXTRAIT_MAX]
    return RuntimeError(f"{action} : HTTP {reponse.status_code} {extrait}")


def _sans_reponse(action: str) -> RuntimeError:
    # Message fixe : on n'ajoute pas le texte de l'exception, il pourrait contenir des en-têtes.
    return RuntimeError(f"{action} : pas de réponse de B2Brouter (délai dépassé ou connexion impossible).")


def _reponse_inattendue(reponse, action: str) -> RuntimeError:
    return RuntimeError(f"{action} : réponse inattendue (HTTP {reponse.status_code}).")


def _lire_json(reponse, action: str, cle_racine: str) -> dict:
    """Retourne reponse.json()[cle_racine] (un dict) ou lève « réponse inattendue »."""
    try:
        contenu = reponse.json()[cle_racine]
    except (ValueError, KeyError, TypeError):
        contenu = None
    if not isinstance(contenu, dict):
        raise _reponse_inattendue(reponse, action)
    return contenu


def _appeler(methode: str, url: str, action: str, **kwargs):
    """Fait l'appel HTTP. Erreur réseau : RuntimeError levée hors du bloc except, donc sans __cause__ ni
    __context__ (l'exception d'origine peut porter les en-têtes, donc la clé)."""
    reponse = None
    try:
        reponse = getattr(requests, methode)(url, timeout=TIMEOUT, **kwargs)
    except requests.RequestException:
        pass
    if reponse is None:
        raise _sans_reponse(action)
    return reponse


def ping() -> int:
    """GET /accounts. Affiche le code HTTP et un extrait (clé masquée). Retourne 0 sur un 2xx, 1 sinon."""
    _verifier_config()
    try:
        reponse = _appeler("get", f"{BASE}/accounts", "Ping", params={"offset": 0, "limit": 25}, headers=_entetes())
    except RuntimeError as erreur:
        print(erreur, file=sys.stderr)
        return 1
    print(f"{BASE} -> HTTP {reponse.status_code}")
    if reponse.ok:
        try:
            comptes = reponse.json().get("accounts", [])
        except (ValueError, AttributeError):
            comptes = []
        for compte in comptes:
            print(_masquer_cle(f"Compte : {compte.get('name')}  identifier (B2B_ACCOUNT_ID) = {compte.get('id')}"))
    print(_masquer_cle(str(reponse.text))[:1500])
    return 0 if reponse.ok else 1


def _compte_present(reponse) -> bool:
    """Vrai si B2B_ACCOUNT_ID figure parmi les comptes de la réponse. Corps inattendu : faux, sans lever."""
    try:
        comptes = reponse.json()["accounts"]
        return bool(ACCOUNT_ID) and any(str(c["id"]) == str(ACCOUNT_ID) for c in comptes if isinstance(c, dict) and "id" in c)
    except (ValueError, KeyError, TypeError, AttributeError):
        return False


def tester_connexion() -> dict:
    """GET /accounts pour l'interface web. Rend exactement {ok, code_http, compte_trouve}, rien du compte.
    Clé hors test : SystemExit sans appel. Erreur réseau : RuntimeError sans clé ni cause."""
    _verifier_config()
    reponse = _appeler("get", f"{BASE}/accounts", "Test de connexion",
                       params={"offset": 0, "limit": 25}, headers=_entetes())
    ok = 200 <= reponse.status_code < 300
    return {"ok": ok, "code_http": reponse.status_code, "compte_trouve": ok and _compte_present(reponse)}


def _texte_booleen(valeur: bool) -> str:
    return "true" if valeur else "false"


def importer_facture(chemin_fichier: str, envoyer: bool = False) -> dict:
    """Importe un fichier de facture dans le compte du bac à sable.

    POST {BASE}/accounts/{ACCOUNT_ID}/invoices/import, corps brut (application/octet-stream),
    paramètres send_after_import et issued en texte "true"/"false".
    Retourne le dict `invoice` de la réponse (même si son state vaut error).
    Ne contrôle PAS les mentions obligatoires : tout envoi d'une facture du tableur passe par
    importer_depuis_tableur.
    Lève RuntimeError (code HTTP, extrait, réponse inattendue, pas de réponse), FileNotFoundError, ValueError.
    """
    _verifier_config()
    _verifier_compte()
    chemin = Path(chemin_fichier)
    if not chemin.is_file():
        raise FileNotFoundError(f"Fichier introuvable : {chemin}")
    with open(chemin, "rb") as f:
        contenu = f.read()
    if not contenu:
        raise ValueError(f"Fichier vide : {chemin}")
    entetes = {**_entetes(), "Content-Type": "application/octet-stream"}
    params = {"send_after_import": _texte_booleen(envoyer), "issued": "true"}
    reponse = _appeler("post", f"{BASE}/accounts/{ACCOUNT_ID}/invoices/import", "Import",
                       params=params, data=contenu, headers=entetes)
    if not (200 <= reponse.status_code < 300):
        raise _erreur_http(reponse, "Import")
    return _lire_json(reponse, "Import", "invoice")


def _identifiant_valide(id_facture) -> str:
    if isinstance(id_facture, bool):
        raise ValueError("Identifiant de facture invalide.")
    if isinstance(id_facture, int):
        texte = str(id_facture)
    elif isinstance(id_facture, str):
        texte = id_facture
    else:
        raise ValueError("Identifiant de facture invalide.")
    if not re.fullmatch(r"[0-9]+", texte) or int(texte) <= 0:
        raise ValueError("Identifiant de facture invalide : un entier positif est attendu.")
    return str(int(texte))


def lire_statut(id_facture) -> str:
    """Retourne l'état d'une facture : GET {BASE}/invoices/{id_facture}."""
    _verifier_config()
    identifiant = _identifiant_valide(id_facture)
    reponse = _appeler("get", f"{BASE}/invoices/{identifiant}", "Lecture du statut", headers=_entetes())
    if not (200 <= reponse.status_code < 300):
        raise _erreur_http(reponse, "Lecture du statut")
    facture = _lire_json(reponse, "Lecture du statut", "invoice")
    if "state" not in facture:
        raise _reponse_inattendue(reponse, "Lecture du statut")
    return facture["state"]


def trouver_facture(numero: str, factures: list) -> dict:
    """La facture du tableur dont le numéro (espaces ignorés) vaut `numero`. ValueError si absente ou en double."""
    cherche = str(numero).strip()
    trouvees = [f for f in factures if str(f.get("numero_facture", "")).strip() == cherche]
    if not trouvees:
        raise ValueError(f"{cherche} : facture introuvable dans le tableur.")
    if len(trouvees) > 1:
        raise ValueError(f"{cherche} : numéro en double dans le tableur.")
    return trouvees[0]


def verifier_avant_envoi(facture: dict) -> None:
    """Refuse (ValueError) toute facture dont les mentions obligatoires sont manquantes ou invalides."""
    anomalies = controler_mentions(facture)
    if anomalies:
        numero = str(facture.get("numero_facture", "")).strip()
        raise ValueError(f"{numero} : envoi refusé, mentions manquantes ou invalides : " + " ; ".join(map(str, anomalies)))


def chemin_fichier(numero: str, format_fichier: str, dossier: Path) -> Path:
    """Chemin du fichier à envoyer : dossier / nom_de_fichier(numero) + extension du format."""
    if format_fichier not in EXTENSIONS:
        raise ValueError(f"Format inconnu : {format_fichier} (attendu : {', '.join(EXTENSIONS)}).")
    return Path(dossier) / (nom_de_fichier(str(numero).strip()) + EXTENSIONS[format_fichier])


def _refuser_collision_de_noms(facture: dict, factures: list) -> None:
    """ValueError si une autre facture donne le même nom de fichier (casse ignorée, macOS)."""
    nom = nom_de_fichier(str(facture.get("numero_facture", "")).strip()).casefold()
    for autre in factures:
        if autre is not facture and nom_de_fichier(str(autre.get("numero_facture", "")).strip()).casefold() == nom:
            raise ValueError(f"{str(facture.get('numero_facture', '')).strip()} : une autre facture du tableur "
                             f"donne le même nom de fichier ({nom}), envoi refusé.")


def importer_depuis_tableur(numero, format_fichier="pdf", envoyer=False, factures=None, dossier=None,
                            vendeur_prive=None) -> dict:
    """Chaîne complète : trouver, contrôler les mentions, localiser le fichier, importer.
    Le contrôle passe avant toute recherche ou lecture de fichier.

    `vendeur_prive` (chemin du fichier privé ou None) : le vendeur du fichier privé remplace celui du tableur
    pour le contrôle, et le fichier envoyé est cherché dans <dossier>/prive/, sans jamais se replier sur
    <dossier>/. Sans lui, le fichier privé n'est pas ouvert."""
    if factures is None:
        factures = lire_factures()
    facture = trouver_facture(numero, factures)
    a_controler = facture
    if vendeur_prive is not None:
        a_controler = appliquer_vendeur_prive(facture, lire_vendeur_prive(vendeur_prive))
    verifier_avant_envoi(a_controler)
    _refuser_collision_de_noms(facture, factures)
    base = SORTIE if dossier is None else Path(dossier)
    if vendeur_prive is not None:
        base = base / "prive"
    chemin = chemin_fichier(numero, format_fichier, base)
    return importer_facture(str(chemin), envoyer=envoyer)


def _commande_importer(args) -> int:
    # Chemin lu au moment de l'appel dans lire_tableur ; None sans l'option (le fichier privé reste fermé).
    vendeur = lire_tableur.VENDEUR_PRIVE if args.vendeur_prive else None
    facture = importer_depuis_tableur(args.numero, args.format, vendeur_prive=vendeur)
    print(_masquer_cle(f"id : {facture.get('id')}  state : {facture.get('state')}"))
    if facture.get("state") == "error":
        print(_masquer_cle(f"error_message : {facture.get('error_message')}"), file=sys.stderr)
        return 1
    return 0


def _commande_statut(args) -> int:
    print(_masquer_cle(f"state : {lire_statut(args.id)}"))
    return 0


def _lire_arguments(argv: list):
    analyseur = argparse.ArgumentParser(prog="envoyer_b2brouter.py")
    sous = analyseur.add_subparsers(dest="commande", required=True)
    sous.add_parser("ping")
    imp = sous.add_parser("importer")
    imp.add_argument("numero")
    imp.add_argument("--format", choices=list(EXTENSIONS), default="pdf")
    imp.add_argument("--vendeur-prive", action="store_true",
                     help="vendeur du fichier privé, fichier cherché dans output/prive/ (jamais de repli)")
    sta = sous.add_parser("statut")
    sta.add_argument("id")
    return analyseur.parse_args(argv)


def main(argv: list) -> int:
    args = _lire_arguments(argv)
    try:
        if args.commande == "ping":
            return ping()
        if args.commande == "importer":
            return _commande_importer(args)
        return _commande_statut(args)
    except (ValueError, FileNotFoundError, RuntimeError) as erreur:
        print(_masquer_cle(str(erreur)), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
