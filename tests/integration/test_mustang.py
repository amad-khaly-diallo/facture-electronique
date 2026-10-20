"""Intégration avec le validateur Mustang. Lancer avec : pytest -m integration tests/integration/test_mustang.py"""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

import valider
from tests.conftest import VALIDES

pytestmark = pytest.mark.integration

OUTILS = Path(__file__).resolve().parents[2] / "outils"
JARS = sorted(OUTILS.glob("Mustang-CLI*.jar"))

besoin_mustang = pytest.mark.skipif(not JARS or not shutil.which("java"), reason="Mustang ou Java absent")

# Identifiant d'une règle française dans le rapport : BR-FR-11, mais aussi BR-FR-CO-10, BR-FR-DEC-01, BR-FR-MV-03.
# « BR-FR-Flux2 », nom du schematron, ne compte pas.
REGLE_FR = re.compile(r"BR-FR-(?:[A-Z]+-)?\d+")


def _rapport_mustang(facture, dossier, numero) -> str:
    from generer_xml import generer_xml

    fichier = dossier / f"{numero}.xml"
    fichier.write_bytes(generer_xml(facture))
    resultat = subprocess.run(
        ["java", "-jar", str(JARS[-1]), "--action", "validate", "--source", str(fichier), "--disable-file-logging"],
        capture_output=True, text=True, timeout=180,
    )
    return resultat.stdout + resultat.stderr


@besoin_mustang
def test_mustang_s_execute():
    resultat = subprocess.run(["java", "-jar", str(JARS[-1]), "--help"], capture_output=True, text=True, timeout=120)
    assert "Mustang" in (resultat.stdout + resultat.stderr)


@besoin_mustang
@pytest.mark.parametrize("numero", VALIDES)
def test_mustang_valide_nos_xml(facture_par_numero, tmp_path, numero):
    sortie = _rapport_mustang(facture_par_numero(numero), tmp_path, numero)
    assert valider.statut_global(sortie) == "valid", sortie[-2000:]


@besoin_mustang
@pytest.mark.parametrize("numero", VALIDES)
def test_mustang_aucune_regle_francaise_signalee(facture_par_numero, tmp_path, numero):
    """Étape 8b : zéro avertissement BR-FR sur les factures valides."""
    sortie = _rapport_mustang(facture_par_numero(numero), tmp_path, numero)
    assert sorted(set(REGLE_FR.findall(sortie))) == [], sortie[-2000:]


@besoin_mustang
def test_mustang_signale_br_fr_11_sur_043(facture_par_numero, tmp_path):
    """SIREN client absent alors que la note BAR vaut B2B.

    Dans ce schematron (V1.3.0), BR-FR-11 est un avertissement : le statut global de Mustang reste « valid ».
    Le blocage de 043 est fait par src/controles_fr.py.
    """
    sortie = _rapport_mustang(facture_par_numero("F2026-043"), tmp_path, "F2026-043")
    assert "BR-FR-11" in REGLE_FR.findall(sortie)


@besoin_mustang
@pytest.mark.parametrize("numero", VALIDES)
def test_mustang_valide_le_pdf_factur_x(facture_par_numero, tmp_path, numero):
    """Étape 10 : PDF/A-3, XML embarqué et règles françaises, contrôlés ensemble par Mustang."""
    from creer_facturx import creer_facturx

    fichier = tmp_path / f"{numero}.pdf"
    fichier.write_bytes(creer_facturx(facture_par_numero(numero)))
    resultat = subprocess.run(
        ["java", "-jar", str(JARS[-1]), "--action", "validate", "--source", str(fichier), "--disable-file-logging"],
        capture_output=True, text=True, timeout=180,
    )
    sortie = resultat.stdout + resultat.stderr
    assert valider.statut_global(sortie) == "valid", sortie[-2000:]
    assert "<error" not in sortie, sortie[-2000:]
    assert sorted(set(REGLE_FR.findall(sortie))) == [], sortie[-2000:]
