"""Étape 3 : passer un XML au validateur Mustang et afficher les erreurs.

Prérequis : télécharger la version « CLI » de Mustang (fichier .jar) et la poser dans outils/.
Lancement : python src/valider.py output/F2026-041.xml
"""
import re
import subprocess
import sys
from pathlib import Path

from lxml import etree

OUTILS = Path(__file__).resolve().parent.parent / "outils"
DELAI_SECONDES = 180


def trouver_mustang() -> Path:
    jars = sorted(OUTILS.glob("Mustang-CLI*.jar"))
    if not jars:
        sys.exit("Mustang introuvable : télécharge le .jar CLI et place-le dans outils/.")
    return jars[-1]


def statut_global(rapport: str) -> str:
    """Statut du résumé global du rapport : <summary> enfant direct de <validation>.

    Le rapport contient aussi un <summary> dans la section <xml> : on ne le lit pas.
    Lève ValueError si le rapport n'a pas de résumé global (pas de <validation>,
    XML illisible, ou pas de <summary> de premier niveau).
    """
    debut = rapport.find("<validation")
    fin = rapport.rfind("</validation>")
    if debut == -1 or fin == -1:
        raise ValueError("rapport sans élément <validation>")
    try:
        racine = etree.fromstring(rapport[debut:fin + len("</validation>")].encode("utf-8"))
    except etree.XMLSyntaxError as erreur:
        raise ValueError(f"rapport XML illisible : {erreur}") from erreur
    for enfant in racine:
        if isinstance(enfant.tag, str) and etree.QName(enfant).localname == "summary":
            return enfant.get("status")
    raise ValueError("rapport sans résumé global (<summary> de premier niveau)")


def _commande(fichier: str) -> list:
    """Commande Mustang partagée par valider() et executer_mustang() (vérifiée avec Mustang-CLI 2.26.0)."""
    return ["java", "-jar", str(trouver_mustang()), "--action", "validate",
            "--disable-file-logging", "--source", fichier]


def executer_mustang(fichier: str) -> str:
    """Lance Mustang et rend le rapport brut (stdout + saut de ligne + stderr), sans l'interpréter.

    RuntimeError si le délai est dépassé ou si Java est introuvable. Mustang absent : trouver_mustang()
    lève SystemExit, laissé tel quel (géré par l'appelant)."""
    commande = _commande(fichier)
    try:
        resultat = subprocess.run(commande, capture_output=True, text=True, timeout=DELAI_SECONDES)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"Mustang n'a pas répondu en {DELAI_SECONDES} secondes") from None
    except FileNotFoundError:
        raise RuntimeError("Java introuvable : installez Java pour lancer Mustang") from None
    return f"{resultat.stdout or ''}\n{resultat.stderr or ''}"


def _regle(message: str) -> str:
    """Identifiant de la règle : « [ID BR-FR-12_BT-49] » donne « BR-FR-12 » ; à défaut le « [BR-CO-15] » du
    début du message ; sinon chaîne vide."""
    trouve = re.search(r"\[ID ([^\]\s]+)\]", message) or re.match(r"\s*\[([A-Za-z][^\]\s]*)\]", message)
    return trouve.group(1).split("_")[0] if trouve else ""


def resumer_rapport(rapport: str) -> dict:
    """Résumé lisible d'un rapport Mustang : statut du résumé global (comme statut_global), puis erreurs,
    avertissements et notices lus dans tout le rapport (sections xml et pdf).

    Chaque élément : {"regle": "BR-FR-11" ou "", "message": texte nettoyé}. ValueError sans résumé global."""
    statut = statut_global(rapport)
    debut = rapport.find("<validation")
    fin = rapport.rfind("</validation>")
    racine = etree.fromstring(rapport[debut:fin + len("</validation>")].encode("utf-8"))
    resume = {"statut": statut, "erreurs": [], "avertissements": [], "notices": []}
    cles = {"error": "erreurs", "warning": "avertissements", "notice": "notices"}
    for noeud in racine.iter():
        if isinstance(noeud.tag, str) and etree.QName(noeud).localname in cles:
            message = " ".join("".join(noeud.itertext()).split())
            resume[cles[etree.QName(noeud).localname]].append({"regle": _regle(message), "message": message})
    return resume


def valider(fichier: str) -> bool:
    """Lance Mustang et retourne True si le statut du résumé global du rapport est « valid ».

    On lit le statut dans le rapport (stdout et stderr) et on ignore le code retour.
    Délai dépassé : message sur stderr et False.
    """
    # Commande vérifiée avec Mustang-CLI 2.26.0 (java -jar ... --help)
    commande = _commande(fichier)
    try:
        resultat = subprocess.run(commande, capture_output=True, text=True, timeout=DELAI_SECONDES)
    except subprocess.TimeoutExpired:
        print(f"Mustang n'a pas répondu en {DELAI_SECONDES} secondes : validation abandonnée.",
              file=sys.stderr)
        return False
    print(resultat.stdout or resultat.stderr)
    sortie = f"{resultat.stdout or ''}\n{resultat.stderr or ''}"
    try:
        return statut_global(sortie) == "valid"
    except ValueError as erreur:
        print(f"Rapport Mustang inexploitable : {erreur}", file=sys.stderr)
        return False


def code_de_sortie(est_valide: bool) -> int:
    return 0 if est_valide else 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage : python src/valider.py <fichier.xml ou .pdf>")
    sys.exit(code_de_sortie(valider(sys.argv[1])))
