"""Aides communes aux tests du vendeur privé (plan 2026-10-20, section 4, étape 5).

Aucun test ne lit data/prive/ : les fichiers privés sont de faux fichiers écrits dans tmp_path, avec des
valeurs sentinelles fictives. `surveiller_ouvertures` enregistre chaque ouverture de fichier et LÈVE
AssertionError, sans rien ouvrir, si le code visé tente d'ouvrir un fichier du vrai dossier data/prive/.
"""
import builtins
import contextlib
import io
import json
import os
from pathlib import Path

DEPOT = Path(__file__).resolve().parent.parent
VRAI_DOSSIER_PRIVE = DEPOT / "data" / "prive"

# Valeurs sentinelles fictives : si l'une apparaît dans une sortie console, c'est une fuite.
ADRESSE_SENTINELLE = "ADRESSE_SENTINELLE_42"
NOM_SENTINELLE = "Sentinelle Privee EI"
SIREN_SENTINELLE = "732829320"  # passe la clé de Luhn
VILLE_SENTINELLE = "VilleSentinelle"
SENTINELLES = (ADRESSE_SENTINELLE, "Sentinelle Privee", SIREN_SENTINELLE, VILLE_SENTINELLE)

# Valeurs fictives de F2026-045 dans le tableur : elles doivent disparaître quand le vendeur privé s'applique.
VALEURS_TABLEUR_045 = ("Julie Morel", "123456782", "8 rue des Lilas", "Meaux")

CLES_EXIGEES = ("vendeur_raison_sociale", "vendeur_forme_juridique", "vendeur_siren", "vendeur_adresse",
                "vendeur_cp", "vendeur_ville", "vendeur_pays")


def faux_vendeur() -> dict:
    return {
        "vendeur_raison_sociale": NOM_SENTINELLE,
        "vendeur_forme_juridique": "EI",
        "vendeur_siren": SIREN_SENTINELLE,
        "vendeur_adresse": ADRESSE_SENTINELLE,
        "vendeur_cp": "75001",
        "vendeur_ville": VILLE_SENTINELLE,
        "vendeur_pays": "FR",
    }


def ecrire_faux(dossier: Path, contenu=None, nom: str = "vendeur.json") -> Path:
    """Écrit un faux fichier privé (dict en JSON, ou texte brut) dans `dossier` et rend son chemin."""
    dossier.mkdir(parents=True, exist_ok=True)
    chemin = dossier / nom
    chemin.write_text(contenu if isinstance(contenu, str) else json.dumps(contenu or faux_vendeur()),
                      encoding="utf-8")
    return chemin


def pointer_vers(monkeypatch, chemin: Path, *modules):
    """Fait pointer VENDEUR_PRIVE vers `chemin` dans lire_tableur (obligatoire) et dans les modules cités s'ils
    ont leur propre constante."""
    import lire_tableur

    monkeypatch.setattr(lire_tableur, "VENDEUR_PRIVE", chemin)
    for module in modules:
        monkeypatch.setattr(module, "VENDEUR_PRIVE", chemin, raising=False)


@contextlib.contextmanager
def surveiller_ouvertures(monkeypatch):
    """Enregistre les chemins ouverts (open, io.open, Path.open, read_text, read_bytes) ; interdit data/prive/."""
    ouverts = []
    open_reel, io_open_reel, path_open_reel = builtins.open, io.open, Path.open
    lire_texte_reel, lire_octets_reel = Path.read_text, Path.read_bytes

    def _noter(fichier):
        try:
            chemin = Path(os.fspath(fichier))
        except TypeError:  # descripteur de fichier déjà ouvert
            return
        ouverts.append(str(chemin))
        resolu = chemin.resolve()
        if resolu == VRAI_DOSSIER_PRIVE or VRAI_DOSSIER_PRIVE in resolu.parents:
            raise AssertionError("un test a tenté d'ouvrir le vrai dossier data/prive/ : " + str(chemin))

    def open_espion(fichier, *args, **kwargs):
        _noter(fichier)
        return open_reel(fichier, *args, **kwargs)

    def io_open_espion(fichier, *args, **kwargs):
        _noter(fichier)
        return io_open_reel(fichier, *args, **kwargs)

    def path_open_espion(self, *args, **kwargs):
        _noter(self)
        return path_open_reel(self, *args, **kwargs)

    def texte_espion(self, *args, **kwargs):
        _noter(self)
        return lire_texte_reel(self, *args, **kwargs)

    def octets_espion(self, *args, **kwargs):
        _noter(self)
        return lire_octets_reel(self, *args, **kwargs)

    with monkeypatch.context() as m:
        m.setattr(builtins, "open", open_espion)
        m.setattr(io, "open", io_open_espion)
        m.setattr(Path, "open", path_open_espion)
        m.setattr(Path, "read_text", texte_espion)
        m.setattr(Path, "read_bytes", octets_espion)
        yield ouverts


def installer_garde_acces_prive(monkeypatch):
    """Garde pour les tests qui ÉCRIVENT (formulaire /vendeur) : toute ouverture, création, renommage, chmod ou
    suppression sous le vrai data/prive/ lève AssertionError, jusqu'à la fin du test (monkeypatch)."""
    def _interdit_si_prive(chemin):
        if isinstance(chemin, bytes):
            chemin = os.fsdecode(chemin)
        if not isinstance(chemin, (str, os.PathLike)):
            return  # descripteur de fichier
        resolu = Path(os.fspath(chemin)).resolve()
        if resolu == VRAI_DOSSIER_PRIVE or VRAI_DOSSIER_PRIVE in resolu.parents:
            raise AssertionError("accès au vrai data/prive/ pendant un test : " + str(chemin))

    def envelopper(module, nom, positions=(0,)):
        reel = getattr(module, nom)

        def enveloppe(*args, **kwargs):
            for position in positions:
                if len(args) > position:
                    _interdit_si_prive(args[position])
            return reel(*args, **kwargs)

        monkeypatch.setattr(module, nom, enveloppe)

    for nom, positions in (("open", (0,)), ("replace", (0, 1)), ("rename", (0, 1)), ("mkdir", (0,)),
                           ("makedirs", (0,)), ("chmod", (0,)), ("remove", (0,)), ("unlink", (0,)),
                           ("rmdir", (0,))):
        envelopper(os, nom, positions)
    envelopper(builtins, "open")
    envelopper(io, "open")
