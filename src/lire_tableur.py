"""Étape 1 : lire les factures du tableur, comme si on lisait l'outil maison d'un client.

Sortie : une liste de factures (dict), chacune avec sa clé "lignes".
Lancement : python src/lire_tableur.py
"""
from pathlib import Path
from pprint import pprint

from openpyxl import load_workbook

TABLEUR = Path(__file__).resolve().parent.parent / "data" / "factures_fictives.xlsx"


def _lire_onglet(wb, nom):
    ws = wb[nom]
    lignes = list(ws.iter_rows(values_only=True))
    entetes = lignes[0]
    return [dict(zip(entetes, valeurs)) for valeurs in lignes[1:] if any(valeurs)]


def lire_factures(chemin=TABLEUR):
    # data_only=True : on lit les valeurs calculées des totaux, pas les formules
    wb = load_workbook(chemin, data_only=True)
    factures = _lire_onglet(wb, "Factures")
    lignes = _lire_onglet(wb, "Lignes")
    for facture in factures:
        facture["lignes"] = [l for l in lignes if l["numero_facture"] == facture["numero_facture"]]
    return factures


if __name__ == "__main__":
    for f in lire_factures():
        print(f"\n=== {f['numero_facture']} : {f['cas_de_test']}")
        pprint({k: v for k, v in f.items() if k != "cas_de_test"}, sort_dicts=False)
