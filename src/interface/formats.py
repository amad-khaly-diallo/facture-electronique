"""Formats d'affichage de l'interface (dates, taux, nombres). Affichage seulement : aucun calcul de montant."""
from decimal import Decimal

import generer_xml

TIRET = "—"


def _vide(valeur) -> bool:
    return valeur is None or (isinstance(valeur, str) and not valeur.strip())


def texte_ou_tiret(valeur) -> str:
    """Texte à afficher pour une cellule du tableur ; un tiret si elle est vide."""
    return TIRET if _vide(valeur) else str(valeur).strip()


def _decimal_en_francais(valeur: Decimal) -> str:
    texte = format(valeur.normalize(), "f")
    if "." in texte:
        texte = texte.rstrip("0").rstrip(".")
    return texte.replace(".", ",")


def formater_taux(fraction) -> str:
    """Fraction du tableur en pourcentage : 0.2 donne « 20 % », 0.055 donne « 5,5 % »."""
    if _vide(fraction):
        return TIRET
    try:
        pourcentage = Decimal(str(fraction)) * 100
        if not pourcentage.is_finite():
            return TIRET
    except Exception:
        return TIRET
    return _decimal_en_francais(pourcentage) + " %"


def formater_nombre(valeur) -> str:
    """Quantité sans zéros inutiles : 2.0 donne « 2 », 1.5 donne « 1,5 »."""
    if _vide(valeur):
        return TIRET
    try:
        nombre = Decimal(str(valeur))
        if not nombre.is_finite():
            return str(valeur)
    except Exception:
        return str(valeur)
    return _decimal_en_francais(nombre)


def formater_date(valeur) -> str:
    """Date au format JJ/MM/AAAA ; un tiret si la cellule est vide."""
    if _vide(valeur):
        return TIRET
    if hasattr(valeur, "strftime"):
        return valeur.strftime("%d/%m/%Y")
    return str(valeur).strip()


def formater_montant(valeur) -> str:
    """Montant au format de generer_xml.montant_fr ; un tiret s'il est absent ou illisible."""
    if _vide(valeur):
        return TIRET
    try:
        return generer_xml.montant_fr(valeur)
    except Exception:
        return TIRET
