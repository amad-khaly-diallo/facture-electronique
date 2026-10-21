"""Spécification de generer_xml.ecrire_facture (plan 2026-10-21-interface-web, étape 3, agent dev-xml).

ecrire_facture(numero, fabriquer, extension, sortie, factures=None) -> Path : trouve la facture, refuse une
collision de noms de fichier, refuse si controler_mentions renvoie des anomalies, écrit
sortie/<nom_de_fichier(numero)>.<extension> et rend le chemin.
"""
import copy

import pytest

import creer_facturx
import generer_xml
from lire_tableur import lire_factures
from tests.conftest import FRANCHISE, NUMEROS


def _ecrire(*args, **kwargs):
    return generer_xml.ecrire_facture(*args, **kwargs)


def _facture(numero):
    return next(f for f in lire_factures() if f["numero_facture"] == numero)


def test_ecrit_le_xml_de_la_facture(tmp_path):
    chemin = _ecrire("F2026-041", generer_xml.generer_xml, "xml", tmp_path)
    assert chemin == tmp_path / "F2026-041.xml"
    assert chemin.read_bytes() == generer_xml.generer_xml(_facture("F2026-041"))


def test_ecrit_le_pdf_factur_x(tmp_path):
    chemin = _ecrire("F2026-041", creer_facturx.creer_facturx, "pdf", tmp_path)
    assert chemin == tmp_path / "F2026-041.pdf"
    assert chemin.read_bytes().startswith(b"%PDF")


@pytest.mark.parametrize("numero", ["F2026-042", "F2026-044", "F2026-045"])
def test_ecrit_les_autres_factures_conformes(tmp_path, numero):
    assert _ecrire(numero, generer_xml.generer_xml, "xml", tmp_path).name == f"{numero}.xml"


def test_refuse_043_en_nommant_acheteur_siren_et_n_ecrit_rien(tmp_path):
    with pytest.raises(ValueError) as erreur:
        _ecrire("F2026-043", generer_xml.generer_xml, "xml", tmp_path)
    assert "acheteur_siren" in str(erreur.value)
    assert list(tmp_path.iterdir()) == []


def test_refus_043_dans_le_generateur_xml_meme_si_generer_xml_l_accepterait(tmp_path):
    """Choix 6 du plan : une facture à anomalies n'est jamais générée, XML compris."""
    generer_xml.generer_xml(_facture("F2026-043"))  # le générateur seul l'accepte
    with pytest.raises(ValueError):
        _ecrire("F2026-043", generer_xml.generer_xml, "xml", tmp_path)


def test_refus_ne_cite_que_des_noms_de_champs(tmp_path):
    facture = _facture("F2026-041")
    facture["vendeur_siren"] = "VALEUR_SENTINELLE_123"
    with pytest.raises(ValueError) as erreur:
        _ecrire("F2026-041", generer_xml.generer_xml, "xml", tmp_path, factures=[facture])
    assert "vendeur_siren" in str(erreur.value)
    assert "VALEUR_SENTINELLE_123" not in str(erreur.value)


def test_facture_introuvable(tmp_path):
    with pytest.raises(ValueError, match="introuvable"):
        _ecrire("F2026-999", generer_xml.generer_xml, "xml", tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_collision_de_noms_de_fichier_refusee_casse_ignoree(tmp_path):
    premiere = _facture("F2026-041")
    seconde = copy.deepcopy(premiere)
    seconde["numero_facture"] = "f2026-041"
    with pytest.raises(ValueError):
        _ecrire("F2026-041", generer_xml.generer_xml, "xml", tmp_path, factures=[premiere, seconde])
    assert list(tmp_path.iterdir()) == []


def test_numero_avec_espaces_donne_le_meme_fichier(tmp_path):
    a = _ecrire(" F2026-041 ", generer_xml.generer_xml, "xml", tmp_path)
    assert a == tmp_path / "F2026-041.xml"
    assert a.read_bytes() == generer_xml.generer_xml(_facture("F2026-041"))


def test_utilise_la_liste_de_factures_fournie(tmp_path):
    autre = _facture("F2026-041")
    autre["numero_facture"] = "F2026-777"
    chemin = _ecrire("F2026-777", generer_xml.generer_xml, "xml", tmp_path, factures=[autre])
    assert chemin == tmp_path / "F2026-777.xml"


def test_ne_modifie_pas_la_facture_fournie(tmp_path):
    facture = _facture("F2026-041")
    avant = copy.deepcopy(facture)
    _ecrire("F2026-041", generer_xml.generer_xml, "xml", tmp_path, factures=[facture])
    assert facture == avant


def test_ecrire_facture_ne_change_pas_ecrire_factures(tmp_path, monkeypatch):
    monkeypatch.setattr(generer_xml, "SORTIE", tmp_path)
    generer_xml.ecrire_factures()
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(f"{n}.xml" for n in NUMEROS + FRANCHISE)
