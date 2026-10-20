"""Spécification de src/controles_fr.py : contrôles des mentions obligatoires françaises.

Ces tests décrivent le comportement attendu avant que le module existe (xfail tant qu'il lève
NotImplementedError). Une fois le module écrit, retirer le marqueur xfail.
"""
import pytest

from controles_fr import controler_mentions, siren_valide

pytestmark = pytest.mark.xfail(raises=NotImplementedError, reason="controles_fr non implémenté", strict=False)


@pytest.mark.parametrize("siren, attendu", [
    ("993346949", True),    # Amad Diallo EI
    ("812345676", True),    # vendeur fictif du tableur
    ("123456789", False),   # mauvaise clé de Luhn
    ("12345678", False),    # 8 chiffres
    ("99334694900015", False),  # SIRET, pas SIREN
    ("", False),
    (None, False),
])
def test_siren_valide(siren, attendu):
    assert siren_valide(siren) is attendu


@pytest.mark.parametrize("numero", ["F2026-041", "F2026-042", "F2026-044"])
def test_factures_completes_sans_anomalie(facture_par_numero, numero):
    assert controler_mentions(facture_par_numero(numero)) == []


def test_043_signale_le_siren_client_manquant(facture_par_numero):
    assert controler_mentions(facture_par_numero("F2026-043")) == ["acheteur_siren"]


def test_tva_client_exigee_au_dessus_de_150_ht(facture_par_numero):
    f = facture_par_numero("F2026-044")
    f["total_ht"] = 200
    assert "acheteur_tva" in controler_mentions(f)


def test_tva_client_facultative_a_150_ht_pile(facture_par_numero):
    f = facture_par_numero("F2026-044")
    f["total_ht"] = 150
    assert "acheteur_tva" not in controler_mentions(f)


def test_siren_client_avec_mauvaise_cle_est_invalide(facture_par_numero):
    f = facture_par_numero("F2026-041")
    f["acheteur_siren"] = "123456789"
    assert "acheteur_siren:invalide" in controler_mentions(f)


def test_nature_operation_inconnue_est_invalide(facture_par_numero):
    f = facture_par_numero("F2026-041")
    f["nature_operation"] = "AUTRE"
    assert "nature_operation:invalide" in controler_mentions(f)


def test_nature_operation_manquante(facture_par_numero):
    f = facture_par_numero("F2026-041")
    f["nature_operation"] = None
    assert "nature_operation" in controler_mentions(f)


def test_adresse_de_livraison_incomplete(facture_par_numero):
    f = facture_par_numero("F2026-042")
    f["livraison_cp"] = None
    assert "livraison_cp" in controler_mentions(f)


def test_indemnite_de_recouvrement_obligatoire(facture_par_numero):
    f = facture_par_numero("F2026-041")
    f["indemnite_recouvrement"] = ""
    assert "indemnite_recouvrement" in controler_mentions(f)


def test_facture_sans_ligne(facture_par_numero):
    f = facture_par_numero("F2026-041")
    f["lignes"] = []
    assert "lignes" in controler_mentions(f)
