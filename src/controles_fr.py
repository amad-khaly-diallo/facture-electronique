"""Contrôles des mentions obligatoires françaises, avant de générer le XML.

Pourquoi ce module : un validateur EN 16931 contrôle la norme européenne, pas toutes les règles
françaises (SIREN du client, nature de l'opération...). Le programme doit donc les vérifier lui-même.
Source des règles : docs/04-reforme-facture-electronique.md.

Contrat (décrit par tests/test_controles_fr.py) :
    controler_mentions(facture) -> list[str]
    - liste vide si la facture est complète ;
    - nom de la colonne pour une mention manquante, par exemple "acheteur_siren" ;
    - "<colonne>:invalide" pour une valeur présente mais incorrecte, par exemple "acheteur_siren:invalide" ;
    - "total_ht:invalide" si total_ht est absent ou illisible ;
    - "date_echeance_ou_conditions_paiement" si date_echeance ET conditions_paiement sont tous deux vides ;
    - "lignes" si la facture n'a aucune ligne.

Règles à appliquer :
    - toujours obligatoires : numero_facture, date_emission, date_livraison_prestation,
      vendeur_raison_sociale, vendeur_siren, vendeur_adresse, acheteur_raison_sociale,
      acheteur_siren, acheteur_adresse, nature_operation, penalites_retard, indemnite_recouvrement ;
    - il faut une date d'échéance ou des conditions de paiement : date_echeance OU conditions_paiement,
      au moins l'un des deux (sinon "date_echeance_ou_conditions_paiement") ;
    - vendeur_tva et acheteur_tva obligatoires si total_ht est strictement > 150 € HT ;
      total_ht absent ou illisible (non convertible en Decimal fini : "abc", "1 000,00", NaN,
      Infinity...) : "total_ht:invalide" et aucune exigence de TVA ; total_ht n'est pas un champ obligatoire ;
    - un SIREN présent doit avoir 9 chiffres et passer la clé de Luhn ; un SIREN entier (tableur) est
      accepté via str(), sans zéros ajoutés, et les espaces (y compris insécables) sont nettoyés ;
    - nature_operation vaut BIENS, SERVICES ou MIXTE, comparée après strip().upper() ;
    - si l'un des champs livraison_adresse, livraison_cp, livraison_ville est rempli, les trois le sont.
"""

from decimal import Decimal, InvalidOperation

CHAMPS_OBLIGATOIRES = [
    "numero_facture", "date_emission", "date_livraison_prestation",
    "vendeur_raison_sociale", "vendeur_siren", "vendeur_adresse",
    "acheteur_raison_sociale", "acheteur_siren", "acheteur_adresse",
    "nature_operation", "penalites_retard", "indemnite_recouvrement",
]
CHAMPS_SIREN = ("vendeur_siren", "acheteur_siren")
CHAMPS_LIVRAISON = ("livraison_adresse", "livraison_cp", "livraison_ville")
NATURES_OPERATION = ("BIENS", "SERVICES", "MIXTE")

# Seuil au-delà duquel les numéros de TVA du vendeur et du client sont obligatoires (strictement supérieur).
# Source : economie.gouv.fr, page « Mentions obligatoires d'une facture » (25/02/2026) et
# BOI-TVA-DECLA-30-20-20-20 § 20 (art. 242 nonies A, II, annexe II CGI).
# À VÉRIFIER : le BOFiP ne dispense explicitement que le numéro du vendeur ; l'obligation pour le client
# est conservée par prudence. Pas de contrôle « client professionnel » : le projet ne traite que le B2B.
SEUIL_TVA_HT = Decimal("150")


def _est_vide(valeur) -> bool:
    """Vrai pour None, une chaîne vide ou des espaces seuls (les nombres et dates ne sont jamais vides)."""
    return valeur is None or str(valeur).strip() == ""


def _nettoyer_siren(siren) -> str:
    """Convertit en texte (un entier du tableur est accepté, sans zéros ajoutés) et retire tous les
    espaces, y compris insécables (U+00A0, U+202F) : str.split() les traite comme des espaces."""
    return "".join(str(siren).split())


def siren_valide(siren) -> bool:
    """Vrai si le SIREN a 9 chiffres et passe la clé de Luhn."""
    if _est_vide(siren):
        return False
    texte = _nettoyer_siren(siren)
    if len(texte) != 9 or not (texte.isascii() and texte.isdigit()):
        return False
    # algorithme de Luhn, pratique documentée (pas de texte INSEE officiel trouvé au 20/10/2026)
    total = 0
    for rang, chiffre in enumerate(reversed(texte)):
        n = int(chiffre)
        if rang % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def _lire_total_ht(total_ht):
    """Convertit total_ht en Decimal (jamais en float). Retourne None si absent ou illisible :
    clé manquante, None, texte vide, non convertible, ou non fini (NaN, Infinity : Decimal ne lève
    pas d'exception pour ceux-là, d'où le test is_finite())."""
    if _est_vide(total_ht):
        return None
    try:
        montant = Decimal(str(total_ht))
    except InvalidOperation:
        return None
    return montant if montant.is_finite() else None


def _anomalies_champs_obligatoires(facture: dict) -> list:
    """Champs toujours obligatoires, avec la validité des SIREN et de la nature de l'opération."""
    anomalies = []
    for champ in CHAMPS_OBLIGATOIRES:
        valeur = facture.get(champ)
        if _est_vide(valeur):
            anomalies.append(champ)
        elif champ in CHAMPS_SIREN and not siren_valide(valeur):
            anomalies.append(f"{champ}:invalide")
        elif champ == "nature_operation" and str(valeur).strip().upper() not in NATURES_OPERATION:
            anomalies.append("nature_operation:invalide")
    return anomalies


def _anomalies_echeance(facture: dict) -> list:
    """Il faut au moins l'un des deux : date_echeance ou conditions_paiement ("vide" comme _est_vide :
    None, texte vide, espaces seuls ou clé absente). Sinon : "date_echeance_ou_conditions_paiement".
    Source : mention « date ou délai de paiement » (economie.gouv.fr, page « Mentions obligatoires
    d'une facture », 25/02/2026) et règle BR-CO-25 de l'EN 16931. Décision d'Amad du 20/10/2026."""
    if _est_vide(facture.get("date_echeance")) and _est_vide(facture.get("conditions_paiement")):
        return ["date_echeance_ou_conditions_paiement"]
    return []


def _anomalies_tva(facture: dict) -> list:
    """Numéros de TVA du vendeur et du client, exigés au-dessus du seuil. Si total_ht est absent ou
    illisible, le seuil ne peut pas être évalué : on signale "total_ht:invalide" et on n'exige aucune TVA."""
    total = _lire_total_ht(facture.get("total_ht"))
    if total is None:
        return ["total_ht:invalide"]
    if total <= SEUIL_TVA_HT:
        return []
    return [c for c in ("vendeur_tva", "acheteur_tva") if _est_vide(facture.get(c))]


def _anomalies_livraison(facture: dict) -> list:
    """Règle de cohérence interne (pas une règle fiscale) : les trois champs livraison_* sont remplis
    ensemble ou pas du tout."""
    if all(_est_vide(facture.get(c)) for c in CHAMPS_LIVRAISON):
        return []
    return [c for c in CHAMPS_LIVRAISON if _est_vide(facture.get(c))]


def controler_mentions(facture: dict) -> list:
    """Retourne la liste des mentions manquantes ou invalides (vide si tout va bien).

    Ordre : champs obligatoires, échéance, TVA, livraison, lignes. La facture reçue n'est pas modifiée.
    """
    anomalies = _anomalies_champs_obligatoires(facture)
    anomalies += _anomalies_echeance(facture)
    anomalies += _anomalies_tva(facture)
    anomalies += _anomalies_livraison(facture)
    if not facture.get("lignes"):
        anomalies.append("lignes")
    return anomalies
