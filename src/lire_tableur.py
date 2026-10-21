"""Étape 1 : lire les factures du tableur, comme si on lisait l'outil maison d'un client.

Sortie : une liste de factures (dict), chacune avec sa clé "lignes".
Lancement : python src/lire_tableur.py
"""
import copy
import json
from pathlib import Path
from pprint import pprint

from openpyxl import load_workbook

TABLEUR = Path(__file__).resolve().parent.parent / "data" / "factures_fictives.xlsx"
# Fichier privé (hors dépôt, ignoré par git) : le bloc vendeur réel. Jamais lu sans l'option --vendeur-prive.
VENDEUR_PRIVE = Path(__file__).resolve().parent.parent / "data" / "prive" / "vendeur.json"
CLES_VENDEUR_EXIGEES = ("vendeur_raison_sociale", "vendeur_forme_juridique", "vendeur_siren", "vendeur_adresse",
                        "vendeur_cp", "vendeur_ville", "vendeur_pays")
CLES_VENDEUR_FACULTATIVES = ("vendeur_tva", "vendeur_adresse_electronique", "vendeur_capital", "vendeur_rcs")


def _lire_onglet(wb, nom):
    ws = wb[nom]
    lignes = list(ws.iter_rows(values_only=True))
    entetes = lignes[0]
    return [dict(zip(entetes, valeurs)) for valeurs in lignes[1:] if any(valeurs)]


def lire_factures(chemin=None):
    chemin = TABLEUR if chemin is None else chemin  # résolu à l'appel : un TABLEUR repointé est respecté
    # data_only=True : on lit les valeurs calculées des totaux, pas les formules
    wb = load_workbook(chemin, data_only=True)
    factures = _lire_onglet(wb, "Factures")
    lignes = _lire_onglet(wb, "Lignes")
    for facture in factures:
        facture["lignes"] = [l for l in lignes if l["numero_facture"] == facture["numero_facture"]]
    return factures


def lire_vendeur_prive(chemin=None) -> dict:
    """Lit le bloc vendeur du fichier privé (JSON). `chemin=None` : VENDEUR_PRIVE, résolu à l'appel.

    Les messages d'erreur ne contiennent jamais une valeur du fichier, seulement des noms de clés :
    - fichier absent : FileNotFoundError avec le chemin ;
    - JSON illisible ou qui n'est pas un objet : ValueError « fichier vendeur privé illisible » (sans cause) ;
    - clé hors de la liste admise, ou clé exigée absente : ValueError qui nomme la clé.
    """
    chemin = Path(VENDEUR_PRIVE if chemin is None else chemin)
    if not chemin.is_file():
        raise FileNotFoundError(f"fichier vendeur privé absent : {chemin}")
    contenu = None
    try:
        contenu = json.loads(chemin.read_text(encoding="utf-8"))
    except (ValueError, OSError):  # JSON cassé ou texte non UTF-8 : on ne chaîne pas l'exception (contenu)
        pass
    if not isinstance(contenu, dict):  # l'erreur est levée hors du bloc except : ni __cause__ ni __context__
        raise ValueError("fichier vendeur privé illisible (un objet JSON est attendu)")
    admises = CLES_VENDEUR_EXIGEES + CLES_VENDEUR_FACULTATIVES
    for cle in contenu:
        if cle not in admises:
            raise ValueError(f"fichier vendeur privé : clé non admise : {cle}")
    for cle in CLES_VENDEUR_EXIGEES:
        if cle not in contenu:
            raise ValueError(f"fichier vendeur privé : clé exigée absente : {cle}")
    return contenu


def appliquer_vendeur_prive(facture: dict, vendeur: dict) -> dict:
    """Copie de la facture dont tout le bloc vendeur_* vient du fichier privé.

    Toutes les clés vendeur_* sont d'abord vidées (None), puis remplies : une clé absente du fichier
    (vendeur_tva, par exemple) vaut None, jamais la valeur fictive. La facture d'origine est inchangée.
    """
    resultat = copy.deepcopy(facture)
    for cle in list(resultat):
        if cle.startswith("vendeur_"):
            resultat[cle] = None
    resultat.update(copy.deepcopy(vendeur))
    return resultat


if __name__ == "__main__":
    for f in lire_factures():
        print(f"\n=== {f['numero_facture']} : {f['cas_de_test']}")
        pprint({k: v for k, v in f.items() if k != "cas_de_test"}, sort_dicts=False)
