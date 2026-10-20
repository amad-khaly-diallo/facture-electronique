"""Étape 3 : passer un XML au validateur Mustang et afficher les erreurs.

Prérequis : télécharger la version « CLI » de Mustang (fichier .jar) et la poser dans outils/.
Lancement : python src/valider.py output/F2026-041.xml
"""
import subprocess
import sys
from pathlib import Path

OUTILS = Path(__file__).resolve().parent.parent / "outils"


def trouver_mustang() -> Path:
    jars = sorted(OUTILS.glob("Mustang-CLI*.jar"))
    if not jars:
        sys.exit("Mustang introuvable : télécharge le .jar CLI et place-le dans outils/.")
    return jars[-1]


def valider(fichier: str) -> int:
    # Commande vérifiée avec Mustang-CLI 2.26.0 (java -jar ... --help)
    commande = ["java", "-jar", str(trouver_mustang()), "--action", "validate", "--source", fichier]
    resultat = subprocess.run(commande, capture_output=True, text=True)
    print(resultat.stdout or resultat.stderr)
    return resultat.returncode


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage : python src/valider.py <fichier.xml ou .pdf>")
    sys.exit(valider(sys.argv[1]))
