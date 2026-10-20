"""Étape 2 : fabriquer le XML CII (profil EN 16931) d'une facture.

C'est le cœur de l'apprentissage du palier 0 : à écrire mardi, avec Claude Code.

Méthode conseillée :
1. Commencer par l'en-tête : numéro (BT-1), type (BT-3), date (BT-2).
2. Ajouter vendeur puis acheteur (BT-27 à BT-55).
3. Ajouter les lignes, puis les totaux (BT-106 à BT-115).
4. Après chaque bloc : écrire le fichier dans output/, le passer au validateur
   (src/valider.py), corriger, et noter la règle apprise dans notes/apprentissages.md.

La correspondance colonne -> code BT est dans l'onglet « Lisez-moi » du tableur.
"""
from pathlib import Path

from lire_tableur import lire_factures

SORTIE = Path(__file__).resolve().parent.parent / "output"


def generer_xml(facture: dict) -> bytes:
    """Retourne le XML CII de la facture, en octets UTF-8."""
    raise NotImplementedError("À écrire mardi : voir la méthode en haut du fichier.")


if __name__ == "__main__":
    SORTIE.mkdir(exist_ok=True)
    for facture in lire_factures():
        xml = generer_xml(facture)
        chemin = SORTIE / f"{facture['numero_facture']}.xml"
        chemin.write_bytes(xml)
        print(f"Écrit : {chemin}")
