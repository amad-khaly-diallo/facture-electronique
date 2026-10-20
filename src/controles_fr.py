"""Contrôles des mentions obligatoires françaises, avant de générer le XML.

Pourquoi ce module : un validateur EN 16931 contrôle la norme européenne, pas toutes les règles
françaises (SIREN du client, nature de l'opération...). Le programme doit donc les vérifier lui-même.
Source des règles : docs/04-reforme-facture-electronique.md.

Contrat (décrit par tests/test_controles_fr.py) :
    controler_mentions(facture) -> list[str]
    - liste vide si la facture est complète ;
    - nom de la colonne pour une mention manquante, par exemple "acheteur_siren" ;
    - "<colonne>:invalide" pour une valeur présente mais incorrecte, par exemple "acheteur_siren:invalide" ;
    - "lignes" si la facture n'a aucune ligne.

Règles à appliquer :
    - toujours obligatoires : numero_facture, date_emission, date_livraison_prestation,
      vendeur_raison_sociale, vendeur_siren, vendeur_adresse, acheteur_raison_sociale,
      acheteur_siren, acheteur_adresse, nature_operation, conditions_paiement,
      penalites_retard, indemnite_recouvrement ;
    - vendeur_tva et acheteur_tva obligatoires si total_ht > 150 ;
    - un SIREN présent doit avoir 9 chiffres et passer la clé de Luhn ;
    - nature_operation vaut BIENS, SERVICES ou MIXTE ;
    - si l'un des champs livraison_adresse, livraison_cp, livraison_ville est rempli, les trois le sont.
"""


def siren_valide(siren) -> bool:
    """Vrai si le SIREN a 9 chiffres et passe la clé de Luhn."""
    raise NotImplementedError("À écrire : étape 7 de la feuille de route.")


def controler_mentions(facture: dict) -> list:
    """Retourne la liste des mentions manquantes ou invalides (vide si tout va bien)."""
    raise NotImplementedError("À écrire : étape 7 de la feuille de route.")
