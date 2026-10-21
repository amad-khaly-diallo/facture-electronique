"""Écriture sûre du fichier vendeur privé (data/prive/vendeur.json) depuis le formulaire /vendeur.

Seule page qui montre ces valeurs. Les constantes GITIGNORE et DOSSIER_PRIVE sont lues à chaque appel.
Aucun message d'erreur ne cite une valeur : seulement des libellés.
"""
import json
import os
import tempfile
from pathlib import Path

import lire_tableur
from interface import libelles

RACINE = Path(__file__).resolve().parent.parent.parent
GITIGNORE = RACINE / ".gitignore"
DOSSIER_PRIVE = RACINE / "data" / "prive"
LIGNES_IGNORANT_DATA_PRIVE = ("data/prive/", "/data/prive/", "data/prive", "/data/prive")


class RefusVendeur(Exception):
    """Écriture refusée : le message est en français et ne contient aucune valeur du formulaire."""


def cles_formulaire() -> tuple:
    return tuple(lire_tableur.CLES_VENDEUR_EXIGEES) + tuple(lire_tableur.CLES_VENDEUR_FACULTATIVES)


def libelle_cle(cle: str) -> str:
    return libelles.CHAMPS.get(cle, cle)


def valeurs_nettoyees(formulaire) -> dict:
    """Seules les clés admises, valeurs strip(), champs facultatifs vides omis."""
    valeurs = {}
    for cle in cles_formulaire():
        valeur = str(formulaire.get(cle, "") or "").strip()
        if valeur or cle in lire_tableur.CLES_VENDEUR_EXIGEES:
            valeurs[cle] = valeur
    return valeurs


def _gitignore_protege() -> bool:
    try:
        lignes = [l.strip() for l in Path(GITIGNORE).read_text(encoding="utf-8").splitlines()]
    except OSError:
        return False
    return any(ligne in LIGNES_IGNORANT_DATA_PRIVE for ligne in lignes)


def _chemin_autorise() -> Path:
    chemin = Path(lire_tableur.VENDEUR_PRIVE)
    dossier = Path(DOSSIER_PRIVE).resolve()
    resolu = chemin.resolve()
    if resolu.parent != dossier:
        raise RefusVendeur("Écriture refusée : l'emplacement du fichier vendeur n'est pas le dossier privé prévu.")
    return chemin


def enregistrer_vendeur(formulaire, remplacer: bool) -> Path:
    """Écrit le fichier privé (0o600, atomique) ou lève RefusVendeur. Rend le chemin écrit."""
    chemin = _chemin_autorise()
    if not _gitignore_protege():
        raise RefusVendeur("Écriture refusée : le fichier .gitignore du dépôt n'ignore pas data/prive/ "
                           "(ou est introuvable). Vos données pourraient être publiées par erreur.")
    valeurs = valeurs_nettoyees(formulaire)
    manquants = [libelle_cle(c) for c in lire_tableur.CLES_VENDEUR_EXIGEES if not valeurs.get(c)]
    if manquants:
        raise RefusVendeur("Champs obligatoires manquants : " + ", ".join(manquants) + ".")
    if chemin.exists() and not remplacer:
        raise RefusVendeur("Un fichier vendeur existe déjà. Cochez « Remplacer mon fichier actuel » pour le modifier.")
    dossier_neuf = not chemin.parent.exists()
    chemin.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if dossier_neuf:
        os.chmod(chemin.parent, 0o700)  # le masque de création (umask) ne doit pas ouvrir le dossier
    descripteur, temporaire = tempfile.mkstemp(dir=chemin.parent, prefix=".vendeur-", suffix=".tmp")
    try:
        os.fchmod(descripteur, 0o600)
        with os.fdopen(descripteur, "w", encoding="utf-8") as fichier:
            json.dump(valeurs, fichier, ensure_ascii=False, indent=2)
        os.replace(temporaire, chemin)
    except BaseException:
        if os.path.exists(temporaire):
            os.unlink(temporaire)
        raise
    try:
        lire_tableur.lire_vendeur_prive(chemin)  # contrôle des clés existant
    except ValueError:
        raise RefusVendeur("Le fichier a été écrit mais sa relecture a échoué : vérifiez les champs.") from None
    return chemin
