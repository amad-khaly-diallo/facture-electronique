"""Spécification des contrôles de la franchise en base de TVA (plan 2026-10-20, section 3 étape 2 et 4.2).

Facture de référence : F2026-045, vendeur EI sans numéro de TVA, deux lignes en catégorie E avec le code
VATEX-FR-FRANCHISE (BT-121) et le motif « TVA non applicable, art. 293 B du CGI » (BT-120).
Module testé : src/controles_fr.py (agent dev-xml).
"""
import copy

import pytest

import controles_fr
from controles_fr import controler_mentions
from tests.conftest import FRANCHISE, VALIDES

MOTIF = "TVA non applicable, art. 293 B du CGI"
CODE = "VATEX-FR-FRANCHISE"


def _est_en_franchise(facture):
    # Appel via le module : l'absence de la fonction fait échouer chaque test (AttributeError), pas la collecte.
    return controles_fr.est_en_franchise(facture)


# --- est_en_franchise ---------------------------------------------------------

@pytest.mark.parametrize("numero", ["F2026-041", "F2026-042", "F2026-043", "F2026-044"])
def test_une_facture_avec_tva_n_est_pas_en_franchise(facture_par_numero, numero):
    assert _est_en_franchise(facture_par_numero(numero)) is False


def test_f2026_045_est_en_franchise(facture_par_numero):
    assert _est_en_franchise(facture_par_numero("F2026-045")) is True


def test_code_en_franchise_compare_apres_strip_et_majuscules(facture_par_numero):
    f = facture_par_numero("F2026-045")
    for ligne in f["lignes"]:
        ligne["code_categorie_tva"] = " e "
        ligne["motif_exoneration_code"] = " vatex-fr-franchise "
    assert _est_en_franchise(f) is True


def test_sans_lignes_n_est_pas_en_franchise(facture_par_numero):
    f = facture_par_numero("F2026-045")
    f["lignes"] = []
    assert _est_en_franchise(f) is False


def test_sans_cle_lignes_n_est_pas_en_franchise(facture_par_numero):
    f = facture_par_numero("F2026-045")
    del f["lignes"]
    assert _est_en_franchise(f) is False


def test_une_seule_ligne_sans_code_suffit_pour_ne_plus_etre_en_franchise(facture_par_numero):
    f = facture_par_numero("F2026-045")
    f["lignes"][1]["motif_exoneration_code"] = None
    assert _est_en_franchise(f) is False


def test_une_ligne_en_s_empeche_la_franchise(facture_par_numero):
    f = facture_par_numero("F2026-045")
    f["lignes"][1]["code_categorie_tva"] = "S"
    assert _est_en_franchise(f) is False


def test_un_autre_code_vatex_n_est_pas_la_franchise(facture_par_numero):
    f = facture_par_numero("F2026-045")
    for ligne in f["lignes"]:
        ligne["motif_exoneration_code"] = "VATEX-EU-132"
    assert _est_en_franchise(f) is False


# --- La facture de franchise est complète ---------------------------------------

@pytest.mark.parametrize("numero", FRANCHISE)
def test_franchise_sans_anomalie(facture_par_numero, numero):
    assert controler_mentions(facture_par_numero(numero)) == []


@pytest.mark.parametrize("numero", ["F2026-041", "F2026-042", "F2026-044"])
def test_factures_avec_tva_toujours_sans_anomalie(facture_par_numero, numero):
    assert controler_mentions(facture_par_numero(numero)) == []


def test_franchise_avec_un_numero_de_tva_vendeur_reste_acceptee(facture_par_numero):
    f = facture_par_numero("F2026-045")
    f["vendeur_tva"] = "FR11123456782"
    assert controler_mentions(f) == []


def test_franchise_ne_modifie_pas_la_facture_controlee(facture_par_numero):
    f = facture_par_numero("F2026-045")
    avant = copy.deepcopy(f)
    controler_mentions(f)
    assert f == avant


# --- Le vendeur en franchise : SIREN exigé, numéro de TVA non exigé ----------------

def test_franchise_sans_siren_vendeur_donne_seulement_vendeur_siren(facture_par_numero):
    f = facture_par_numero("F2026-045")
    f["vendeur_siren"] = None
    assert controler_mentions(f) == ["vendeur_siren"]


def test_franchise_siren_vendeur_invalide(facture_par_numero):
    f = facture_par_numero("F2026-045")
    f["vendeur_siren"] = "123456789"  # ne passe pas la clé de Luhn
    assert controler_mentions(f) == ["vendeur_siren:invalide"]


def test_franchise_au_dessus_de_150_euros_exige_toujours_la_tva_de_l_acheteur(facture_par_numero):
    f = facture_par_numero("F2026-045")
    f["acheteur_tva"] = None
    assert controler_mentions(f) == ["acheteur_tva"]


# --- Les lignes de la franchise ---------------------------------------------------

def test_franchise_ligne_sans_motif_refusee(facture_par_numero):
    f = facture_par_numero("F2026-045")
    f["lignes"][0]["motif_exoneration"] = None
    assert "ligne_1:motif_exoneration" in controler_mentions(f)


def test_franchise_ligne_sans_motif_ni_code_refusee(facture_par_numero):
    """BR-E-10 : une ligne E sans code ni texte est refusée."""
    f = facture_par_numero("F2026-045")
    f["lignes"][0]["motif_exoneration"] = None
    f["lignes"][0]["motif_exoneration_code"] = None
    assert "ligne_1:motif_exoneration" in controler_mentions(f)


def test_franchise_ligne_avec_un_autre_code_vatex_invalide(facture_par_numero):
    f = facture_par_numero("F2026-045")
    f["lignes"][0]["motif_exoneration_code"] = "VATEX-EU-132"
    assert "ligne_1:motif_exoneration_code:invalide" in controler_mentions(f)


def test_franchise_deux_lignes_avec_un_texte_different_incoherentes(facture_par_numero):
    """BR-E-01 : une seule ventilation E, donc un seul texte pour toutes les lignes E."""
    f = facture_par_numero("F2026-045")
    f["lignes"][1]["motif_exoneration"] = "TVA non applicable"
    assert "ligne_2:motif_exoneration:incoherent" in controler_mentions(f)


def test_franchise_la_premiere_ligne_sert_de_reference_pour_la_coherence(facture_par_numero):
    f = facture_par_numero("F2026-045")
    f["lignes"][0]["motif_exoneration"] = "TVA non applicable"
    anomalies = controler_mentions(f)
    assert "ligne_2:motif_exoneration:incoherent" in anomalies
    assert "ligne_1:motif_exoneration:incoherent" not in anomalies


def test_franchise_code_absent_sur_la_seconde_ligne_incoherent_et_tva_vendeur_exigee(facture_par_numero):
    """Une ligne sans code : la facture n'est plus en franchise, et 1080 € HT dépasse 150 €."""
    f = facture_par_numero("F2026-045")
    f["lignes"][1]["motif_exoneration_code"] = None
    anomalies = controler_mentions(f)
    assert "ligne_2:motif_exoneration_code:incoherent" in anomalies
    assert "vendeur_tva" in anomalies


def test_melange_s_et_e_refuse_et_tva_vendeur_exigee(facture_par_numero):
    f = facture_par_numero("F2026-045")
    ligne = f["lignes"][1]
    ligne.update(code_categorie_tva="S", taux_tva=0.2, motif_exoneration=None, motif_exoneration_code=None)
    anomalies = controler_mentions(f)
    assert "lignes:melange_s_e" in anomalies
    assert "vendeur_tva" in anomalies


def test_code_franchise_sur_une_ligne_en_s_invalide(facture_par_numero):
    f = facture_par_numero("F2026-041")
    f["lignes"][0]["motif_exoneration_code"] = CODE
    assert controler_mentions(f) == ["ligne_1:motif_exoneration_code:invalide"]


def test_franchise_ligne_avec_un_taux_non_nul_invalide(facture_par_numero):
    """BR-E-05 : le taux d'une ligne E est nul."""
    f = facture_par_numero("F2026-045")
    f["lignes"][0]["taux_tva"] = 0.2
    assert "ligne_1:taux_tva:invalide" in controler_mentions(f)


# --- Rien ne change pour les cas existants -----------------------------------------

def test_ligne_e_avec_motif_sans_code_reste_acceptee_par_les_controles(facture_par_numero):
    """Le générateur la refuse (hors périmètre), les contrôles non : cas existant, inchangé."""
    f = facture_par_numero("F2026-041")
    ligne = f["lignes"][0]
    ligne.update(code_categorie_tva="E", taux_tva=0, motif_exoneration="Exonération, article 261 du CGI")
    assert controler_mentions(f) == []


@pytest.mark.parametrize("categorie", ["E", "AE", "K", "G", "O"])
def test_categorie_a_motif_sans_motif_toujours_refusee(facture_par_numero, categorie):
    f = facture_par_numero("F2026-041")
    f["lignes"][0].update(code_categorie_tva=categorie, taux_tva=0, motif_exoneration=None)
    assert "ligne_1:motif_exoneration" in controler_mentions(f)


@pytest.mark.parametrize("numero", ["F2026-041", "F2026-044"])
def test_categorie_s_exige_toujours_la_tva_du_vendeur(facture_par_numero, numero):
    f = facture_par_numero(numero)
    f["vendeur_tva"] = None
    assert controler_mentions(f) == ["vendeur_tva"]
