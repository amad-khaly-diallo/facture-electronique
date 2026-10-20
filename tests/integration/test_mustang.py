"""Intégration avec le validateur Mustang. Lancer avec : pytest -m integration tests/integration/test_mustang.py"""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

import valider
from tests.conftest import FRANCHISE, VALIDES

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


# --- F2026-045 : franchise en base de TVA (plan 2026-10-20, section 4.6). Sans réseau : Mustang tourne en local. ---

def _valider_octets(contenu: bytes, dossier, nom: str) -> str:
    fichier = dossier / nom
    fichier.write_bytes(contenu)
    resultat = subprocess.run(
        ["java", "-jar", str(JARS[-1]), "--action", "validate", "--source", str(fichier), "--disable-file-logging"],
        capture_output=True, text=True, timeout=180,
    )
    return resultat.stdout + resultat.stderr


def _xml_modifie(facture, retirer, ns) -> bytes:
    """XML de la facture dont on retire les éléments trouvés par les chemins XPath `retirer` (contre-épreuve)."""
    from lxml import etree

    from generer_xml import generer_xml

    racine = etree.fromstring(generer_xml(facture))
    trouves = 0
    for chemin in retirer:
        for noeud in racine.xpath(chemin, namespaces=ns):
            noeud.getparent().remove(noeud)
            trouves += 1
    assert trouves, f"rien à retirer, le XML ne contient pas : {retirer}"
    return etree.tostring(racine, xml_declaration=True, encoding="UTF-8")


@besoin_mustang
@pytest.mark.parametrize("numero", FRANCHISE)
def test_mustang_valide_le_xml_de_franchise(facture_par_numero, tmp_path, numero):
    sortie = _rapport_mustang(facture_par_numero(numero), tmp_path, numero)
    assert valider.statut_global(sortie) == "valid", sortie[-2000:]
    assert sorted(set(REGLE_FR.findall(sortie))) == [], sortie[-2000:]
    assert "BR-E-02" not in sortie and "BR-E-10" not in sortie, sortie[-2000:]


@besoin_mustang
@pytest.mark.parametrize("numero", FRANCHISE)
def test_mustang_valide_le_pdf_factur_x_de_franchise(facture_par_numero, tmp_path, numero):
    from creer_facturx import creer_facturx

    sortie = _valider_octets(creer_facturx(facture_par_numero(numero)), tmp_path, f"{numero}.pdf")
    assert valider.statut_global(sortie) == "valid", sortie[-2000:]
    assert "<error" not in sortie, sortie[-2000:]
    assert sorted(set(REGLE_FR.findall(sortie))) == [], sortie[-2000:]


@besoin_mustang
def test_mustang_valide_la_franchise_avec_un_numero_de_tva_vendeur(facture_par_numero, tmp_path):
    f = facture_par_numero("F2026-045")
    f["vendeur_tva"] = "FR11123456782"
    sortie = _rapport_mustang(f, tmp_path, "F2026-045")
    assert valider.statut_global(sortie) == "valid", sortie[-2000:]


@besoin_mustang
def test_mustang_cite_br_e_02_sans_le_bt32_fc(facture_par_numero, tmp_path, ns):
    """Contre-épreuve : sans SpecifiedTaxRegistration FC, le vendeur n'a ni BT-31 ni BT-32 (BR-E-02)."""
    contenu = _xml_modifie(facture_par_numero("F2026-045"),
                           ["//ram:SellerTradeParty/ram:SpecifiedTaxRegistration[ram:ID/@schemeID='FC']"], ns)
    sortie = _valider_octets(contenu, tmp_path, "sans_fc.xml")
    assert "BR-E-02" in sortie, sortie[-2000:]


@besoin_mustang
def test_mustang_cite_br_e_10_sans_motif_dans_la_ventilation(facture_par_numero, tmp_path, ns):
    """Contre-épreuve : une ventilation E sans BT-120 ni BT-121 (BR-E-10)."""
    ventilation = "//ram:ApplicableHeaderTradeSettlement/ram:ApplicableTradeTax"
    contenu = _xml_modifie(facture_par_numero("F2026-045"),
                           [f"{ventilation}/ram:ExemptionReason", f"{ventilation}/ram:ExemptionReasonCode"], ns)
    sortie = _valider_octets(contenu, tmp_path, "sans_motif.xml")
    assert "BR-E-10" in sortie, sortie[-2000:]
