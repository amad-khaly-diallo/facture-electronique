"""Masquage des données sensibles dans les messages venus de l'extérieur (B2Brouter, Mustang).

Ordre : la clé d'API configurée, toute clé « test_… » ou « stag_… », les numéros de TVA français (la clé de deux
caractères peut être alphanumérique), les adresses e-mail, les SIREN écrits avec des espaces (normaux, insécables
ou fins), puis toute suite de 9 chiffres ou plus.
"""
import re

import envoyer_b2brouter

MASQUE = "•••"
_CLE_TEST = re.compile(r"(?<![A-Za-z0-9_])(?:test|stag)_[A-Za-z0-9_]{8,}")
_TVA = re.compile(r"(?<![A-Za-z0-9])FR[0-9A-Z]{2}\d{9}(?!\d)")
_EMAIL = re.compile(r"[^\s@<>\"']+@[^\s@<>\"']+\.[^\s@<>\"']+")
_SIREN_ESPACES = re.compile(r"(?<!\d)\d{3}(?:[   ]\d{3}){2,}(?!\d)")
_CHIFFRES = re.compile(r"\d{9,}")


def masquer_donnees(texte: str) -> str:
    """Remplace par ••• ce qui ressemble à une clé, un numéro de TVA, un e-mail ou un SIREN."""
    texte = str(texte)
    cle = envoyer_b2brouter.CLE
    if cle:
        texte = texte.replace(cle, MASQUE)
    for motif in (_CLE_TEST, _TVA, _EMAIL, _SIREN_ESPACES, _CHIFFRES):
        texte = motif.sub(MASQUE, texte)
    return texte
