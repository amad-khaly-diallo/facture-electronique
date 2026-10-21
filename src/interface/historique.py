"""Historique des imports faits depuis l'interface : output/interface/historique.json.

Une entrée : numero, date (ISO), format, vendeur_prive, id, state, et state_relu_le après une relecture du statut.
Jamais de nom, d'adresse, de SIREN ni de message d'erreur. Écriture atomique (fichier temporaire puis os.replace).
Le dossier de sortie est lu à chaque appel (generer_xml.SORTIE).
"""
import json
import os
import tempfile
import threading
from datetime import datetime
from pathlib import Path

import generer_xml

CLES_ENTREE = ("numero", "date", "format", "vendeur_prive", "id", "state", "state_relu_le")
VERROU = threading.Lock()  # lecture puis écriture : une seule à la fois
MESSAGE_ILLISIBLE = "L'historique des imports est illisible : il sera recréé au prochain import."


def chemin_historique() -> Path:
    return Path(generer_xml.SORTIE) / "interface" / "historique.json"


def _entree_valide(entree) -> bool:
    return (isinstance(entree, dict) and isinstance(entree.get("numero"), str)
            and isinstance(entree.get("date"), str) and isinstance(entree.get("state"), str)
            and isinstance(entree.get("vendeur_prive"), bool)
            and isinstance(entree.get("id"), (int, str)) and not isinstance(entree.get("id"), bool))


def lire_historique():
    """(entrées, message). Fichier absent : ([], None). Illisible ou mal formé : ([], message)."""
    chemin = chemin_historique()
    if not chemin.is_file():
        return [], None
    try:
        contenu = json.loads(chemin.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return [], MESSAGE_ILLISIBLE
    if not isinstance(contenu, list) or not all(_entree_valide(e) for e in contenu):
        return [], MESSAGE_ILLISIBLE
    return [{cle: e[cle] for cle in CLES_ENTREE if cle in e} for e in contenu], None


def _ecrire(entrees: list) -> None:
    chemin = chemin_historique()
    chemin.parent.mkdir(parents=True, exist_ok=True)
    descripteur, temporaire = tempfile.mkstemp(dir=chemin.parent, prefix=".historique-", suffix=".tmp")
    try:
        with os.fdopen(descripteur, "w", encoding="utf-8") as fichier:
            json.dump(entrees, fichier, ensure_ascii=False, indent=2)
        os.replace(temporaire, chemin)
    except BaseException:
        if os.path.exists(temporaire):
            os.unlink(temporaire)
        raise


def _maintenant() -> str:
    return datetime.now().isoformat(timespec="seconds")


def ajouter_import(numero: str, vendeur_prive: bool, identifiant, state: str) -> None:
    with VERROU:
        entrees, _ = lire_historique()  # historique illisible : on repart d'un historique neuf
        entrees.append({"numero": numero, "date": _maintenant(), "format": "pdf",
                        "vendeur_prive": bool(vendeur_prive), "id": identifiant, "state": str(state)})
        _ecrire(entrees)


def mettre_a_jour_statut(identifiant, state: str) -> bool:
    """Met à jour les entrées de cet identifiant. Identifiant inconnu : rien n'est créé (rend False)."""
    with VERROU:
        entrees, _ = lire_historique()
        touche = False
        for entree in entrees:
            if str(entree["id"]) == str(identifiant):
                entree["state"], entree["state_relu_le"] = str(state), _maintenant()
                touche = True
        if touche:
            _ecrire(entrees)
        return touche


def dernier_import_reussi(numero: str, vendeur_prive: bool):
    """Dernière entrée de ce numéro dans ce mode dont l'état n'est pas « error », sinon None."""
    entrees, _ = lire_historique()
    for entree in reversed(entrees):
        if entree["numero"] == numero and entree["vendeur_prive"] == bool(vendeur_prive) and entree["state"] != "error":
            return entree
    return None


def derniere_entree(numero: str, vendeur_prive: bool):
    entrees, _ = lire_historique()
    trouvees = [e for e in entrees if e["numero"] == numero and e["vendeur_prive"] == bool(vendeur_prive)]
    return trouvees[-1] if trouvees else None
