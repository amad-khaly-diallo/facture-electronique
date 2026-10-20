"""Spécification des mentions obligatoires ajoutées le 20/10/2026 (étape 7b, décision d'Amad :
« ajoute tout ce qui est obligatoire »).

Sources : economie.gouv.fr, « Mentions obligatoires d'une facture » (25/02/2026) ; article L441-9 du code
de commerce (conditions d'escompte) ; schematron BR-FR V1.3.0 livré dans Mustang 2.26.0 (BR-FR-01, 02,
05, 16) ; règles EN 16931 (BR-09, BR-11, BR-21 à BR-26 : pays, champs de ligne).
"""
from decimal import Decimal

import pytest

from controles_fr import controler_mentions
from tests.conftest import VALIDES


def _f(facture_par_numero, numero="F2026-041"):
    return facture_par_numero(numero)


@pytest.mark.parametrize("numero", VALIDES)
def test_factures_valides_toujours_sans_anomalie(facture_par_numero, numero):
    assert controler_mentions(facture_par_numero(numero)) == []


# --- Nouveaux champs toujours obligatoires ----------------------------------

NOUVEAUX = [
    "type_document", "escompte", "vendeur_forme_juridique",
    "vendeur_cp", "vendeur_ville", "vendeur_pays",
    "acheteur_cp", "acheteur_ville", "acheteur_pays",
]


@pytest.mark.parametrize("vide", [None, "", "   "])
@pytest.mark.parametrize("champ", NOUVEAUX)
def test_nouveau_champ_obligatoire_vide_est_signale_seul(facture_par_numero, champ, vide):
    facture = _f(facture_par_numero)
    facture[champ] = vide
    assert controler_mentions(facture) == [champ]


@pytest.mark.parametrize("champ", NOUVEAUX)
def test_nouveau_champ_obligatoire_absent_est_signale(facture_par_numero, champ):
    facture = _f(facture_par_numero)
    del facture[champ]
    assert controler_mentions(facture) == [champ]


@pytest.mark.parametrize("prefixe", ["vendeur", "acheteur"])
@pytest.mark.parametrize("pays", ["France", "F", "fr1", "123"])
def test_pays_hors_code_a_deux_lettres_est_invalide(facture_par_numero, prefixe, pays):
    facture = _f(facture_par_numero)
    facture[f"{prefixe}_pays"] = pays
    assert controler_mentions(facture) == [f"{prefixe}_pays:invalide"]


@pytest.mark.parametrize("pays", ["FR", "fr", " FR "])
def test_pays_code_a_deux_lettres_accepte(facture_par_numero, pays):
    facture = _f(facture_par_numero)
    facture["acheteur_pays"] = pays
    assert controler_mentions(facture) == []


# --- Numéro de facture (BR-FR-01, BR-FR-02) ---------------------------------

@pytest.mark.parametrize("numero", ["F 2026 041", "F2026.041", "Facture#41", "A" * 36])
def test_numero_facture_hors_format_est_invalide(facture_par_numero, numero):
    facture = _f(facture_par_numero)
    facture["numero_facture"] = numero
    assert controler_mentions(facture) == ["numero_facture:invalide"]


@pytest.mark.parametrize("numero", ["F2026-041", "2026/041", "FAC_41+B", "A" * 35])
def test_numero_facture_au_format_accepte(facture_par_numero, numero):
    facture = _f(facture_par_numero)
    facture["numero_facture"] = numero
    assert controler_mentions(facture) == []


# --- Totaux TVA, TTC, net à payer --------------------------------------------

@pytest.mark.parametrize("champ", ["total_tva", "total_ttc", "montant_a_payer"])
@pytest.mark.parametrize("valeur", [None, "", "abc", "1 200,00", float("nan"), "Infinity"])
def test_total_absent_ou_illisible_est_invalide(facture_par_numero, champ, valeur):
    facture = _f(facture_par_numero)
    facture[champ] = valeur
    assert controler_mentions(facture) == [f"{champ}:invalide"]


@pytest.mark.parametrize("champ", ["total_tva", "total_ttc", "montant_a_payer"])
@pytest.mark.parametrize("valeur", [0, 1200, 1200.0, "1200.00", Decimal("1200")])
def test_total_lisible_accepte(facture_par_numero, champ, valeur):
    """Présence et lisibilité seulement : la cohérence des montants est contrôlée par generer_xml."""
    facture = _f(facture_par_numero)
    facture[champ] = valeur
    assert controler_mentions(facture) == []


# --- Lignes ------------------------------------------------------------------

CHAMPS_LIGNE = ["designation", "quantite", "unite_code", "prix_unitaire_ht",
                "taux_tva", "code_categorie_tva", "montant_ht"]


@pytest.mark.parametrize("vide", [None, "", "  "])
@pytest.mark.parametrize("champ", CHAMPS_LIGNE)
def test_champ_de_ligne_manquant_est_signale_avec_la_position(facture_par_numero, champ, vide):
    facture = _f(facture_par_numero, "F2026-042")
    facture["lignes"][1][champ] = vide
    assert controler_mentions(facture) == [f"ligne_2:{champ}"]


@pytest.mark.parametrize("champ", ["quantite", "prix_unitaire_ht", "montant_ht", "taux_tva"])
@pytest.mark.parametrize("valeur", ["abc", "1,5", float("nan")])
def test_nombre_de_ligne_illisible_est_invalide(facture_par_numero, champ, valeur):
    facture = _f(facture_par_numero)
    facture["lignes"][0][champ] = valeur
    assert controler_mentions(facture) == [f"ligne_1:{champ}:invalide"]


def test_prix_unitaire_negatif_est_invalide(facture_par_numero):
    """BR-27 de l'EN 16931 : le prix net d'un article ne peut pas être négatif."""
    facture = _f(facture_par_numero)
    facture["lignes"][0]["prix_unitaire_ht"] = -10
    assert controler_mentions(facture) == ["ligne_1:prix_unitaire_ht:invalide"]


@pytest.mark.parametrize("taux", [0.19, 0.05, 0.25, 1, 20])
def test_taux_de_tva_hors_liste_francaise_est_invalide(facture_par_numero, taux):
    """BR-FR-16 : le taux doit faire partie des taux français autorisés. 20 (au lieu de 0.2) est refusé."""
    facture = _f(facture_par_numero)
    facture["lignes"][0]["taux_tva"] = taux
    assert controler_mentions(facture) == ["ligne_1:taux_tva:invalide"]


@pytest.mark.parametrize("taux", [0.2, 0.1, 0.055, 0.021, "0.2", Decimal("0.085")])
def test_taux_de_tva_francais_accepte(facture_par_numero, taux):
    facture = _f(facture_par_numero)
    facture["lignes"][0]["taux_tva"] = taux
    assert controler_mentions(facture) == []


def test_taux_zero_accepte_en_categorie_z(facture_par_numero):
    """Taux 0 : seulement hors catégorie S (corrigé après relecture, BR-S-05)."""
    facture = _f(facture_par_numero)
    facture["lignes"][0].update(taux_tva=0, code_categorie_tva="Z")
    assert controler_mentions(facture) == []


@pytest.mark.parametrize("remise", ["abc", -0.1, 1, 1.5])
def test_remise_hors_intervalle_est_invalide(facture_par_numero, remise):
    """remise_pct est facultative ; si elle est remplie, elle va de 0 (inclus) à 1 (exclu)."""
    facture = _f(facture_par_numero)
    facture["lignes"][0]["remise_pct"] = remise
    assert controler_mentions(facture) == ["ligne_1:remise_pct:invalide"]


@pytest.mark.parametrize("remise", [None, "", 0, 0.05, 0.999])
def test_remise_vide_ou_dans_l_intervalle_acceptee(facture_par_numero, remise):
    facture = _f(facture_par_numero)
    facture["lignes"][0]["remise_pct"] = remise
    assert controler_mentions(facture) == []


def test_plusieurs_anomalies_de_lignes_dans_l_ordre(facture_par_numero):
    facture = _f(facture_par_numero, "F2026-042")
    facture["lignes"][0]["designation"] = ""
    facture["lignes"][2]["quantite"] = "x"
    assert controler_mentions(facture) == ["ligne_1:designation", "ligne_3:quantite:invalide"]


def test_controle_des_lignes_ne_modifie_pas_la_facture(facture_par_numero):
    import copy
    facture = _f(facture_par_numero, "F2026-042")
    facture["lignes"][1]["quantite"] = " 3 "
    avant = copy.deepcopy(facture)
    controler_mentions(facture)
    assert facture == avant


# --- Corrections après relecture (20/10/2026) --------------------------------

def test_societe_sans_capital_ni_rcs(facture_par_numero):
    """Article R123-237 du code de commerce : une société indique sa forme, son capital et son RCS."""
    facture = _f(facture_par_numero)
    facture["vendeur_capital"] = None
    facture["vendeur_rcs"] = " "
    assert controler_mentions(facture) == ["vendeur_capital", "vendeur_rcs"]


@pytest.mark.parametrize("capital", ["dix mille", -1])
def test_capital_illisible_ou_negatif_est_invalide(facture_par_numero, capital):
    facture = _f(facture_par_numero)
    facture["vendeur_capital"] = capital
    assert controler_mentions(facture) == ["vendeur_capital:invalide"]


def test_entrepreneur_individuel_sans_capital_ni_rcs_accepte(facture_par_numero):
    facture = _f(facture_par_numero)
    facture.update(vendeur_forme_juridique="EI", vendeur_capital=None, vendeur_rcs=None,
                   vendeur_raison_sociale="Amad Diallo EI")
    assert controler_mentions(facture) == []


@pytest.mark.parametrize("nom", ["Amad Diallo", "Amad Diallo Eirl", "AmadEI"])
def test_entrepreneur_individuel_sans_mention_ei_dans_le_nom(facture_par_numero, nom):
    """Un entrepreneur individuel ajoute « EI » à son nom sur ses factures (loi du 14/02/2022)."""
    facture = _f(facture_par_numero)
    facture.update(vendeur_forme_juridique="EI", vendeur_raison_sociale=nom)
    assert controler_mentions(facture) == ["vendeur_raison_sociale:invalide"]


@pytest.mark.parametrize("numero", ["F2026-044"])
def test_tva_vendeur_exigee_meme_sous_150_si_ligne_en_categorie_s(facture_par_numero, numero):
    """BR-S-02 de l'EN 16931 : une ligne au taux normal exige le numéro de TVA du vendeur."""
    facture = _f(facture_par_numero, numero)
    facture["vendeur_tva"] = None
    assert controler_mentions(facture) == ["vendeur_tva"]


@pytest.mark.parametrize("categorie", ["X", "L", "M", "VAT"])
def test_categorie_de_tva_inconnue_est_invalide(facture_par_numero, categorie):
    """BR-FR-15 : S, E, AE, K, G, O, Z seulement (L et M ne s'appliquent pas en France)."""
    facture = _f(facture_par_numero)
    facture["lignes"][0]["code_categorie_tva"] = categorie
    assert controler_mentions(facture) == ["ligne_1:code_categorie_tva:invalide"]


def test_categorie_s_avec_taux_zero_est_invalide(facture_par_numero):
    """BR-S-05 : en catégorie S (taux normal), le taux est supérieur à zéro."""
    facture = _f(facture_par_numero)
    facture["lignes"][0]["taux_tva"] = 0
    assert controler_mentions(facture) == ["ligne_1:taux_tva:invalide"]


@pytest.mark.parametrize("categorie", ["E", "AE", "K", "G", "O", "Z"])
def test_categorie_autre_que_s_avec_taux_non_nul_est_invalide(facture_par_numero, categorie):
    facture = _f(facture_par_numero)
    facture["lignes"][0].update(code_categorie_tva=categorie, taux_tva=0.2, motif_exoneration="Motif")
    assert "ligne_1:taux_tva:invalide" in controler_mentions(facture)


@pytest.mark.parametrize("categorie", ["E", "AE", "K", "G", "O"])
def test_exoneration_sans_motif_est_signalee(facture_par_numero, categorie):
    """BT-120 : une ligne exonérée porte son motif (article 242 nonies A, annexe II du CGI)."""
    facture = _f(facture_par_numero)
    facture["lignes"][0].update(code_categorie_tva=categorie, taux_tva=0)
    assert "ligne_1:motif_exoneration" in controler_mentions(facture)


def test_exoneration_avec_motif_acceptee(facture_par_numero):
    facture = _f(facture_par_numero)
    facture["lignes"][0].update(code_categorie_tva=" e ", taux_tva=0,
                                motif_exoneration="Exonération, article 261 du CGI")
    assert controler_mentions(facture) == []


@pytest.mark.parametrize("prefixe", ["vendeur", "acheteur"])
@pytest.mark.parametrize("cp", [1000, "1000", "7718", "771866", "77 186", "ABCDE"])
def test_code_postal_francais_a_cinq_chiffres(facture_par_numero, prefixe, cp):
    facture = _f(facture_par_numero)
    facture[f"{prefixe}_cp"] = cp
    assert controler_mentions(facture) == [f"{prefixe}_cp:invalide"]


def test_code_postal_etranger_non_controle(facture_par_numero):
    facture = _f(facture_par_numero)
    facture.update(acheteur_pays="BE", acheteur_cp=1000)
    assert controler_mentions(facture) == []


def test_livraison_pays_et_cp_controles_s_ils_sont_remplis(facture_par_numero):
    facture = _f(facture_par_numero, "F2026-042")
    facture["livraison_pays"] = "France"
    facture["livraison_cp"] = 9430
    assert controler_mentions(facture) == ["livraison_pays:invalide", "livraison_cp:invalide"]


@pytest.mark.parametrize("champ", ["date_emission", "date_livraison_prestation", "date_echeance"])
@pytest.mark.parametrize("valeur", ["15/10/2026", "2026-10-15", 46310])
def test_date_qui_n_est_pas_une_date_est_invalide(facture_par_numero, champ, valeur):
    """Une date saisie en texte ou en nombre ne peut pas être écrite au format AAAAMMJJ."""
    facture = _f(facture_par_numero)
    facture[champ] = valeur
    assert controler_mentions(facture) == [f"{champ}:invalide"]


def test_date_ou_datetime_acceptees(facture_par_numero):
    from datetime import date, datetime
    facture = _f(facture_par_numero)
    facture["date_emission"] = date(2026, 10, 15)
    facture["date_livraison_prestation"] = datetime(2026, 10, 14, 0, 0)
    assert controler_mentions(facture) == []



@pytest.mark.parametrize("forme", ["Entrepreneur individuel", "micro-entreprise", "Micro-entrepreneur", " ei "])
def test_formes_d_entrepreneur_individuel_sans_capital_ni_rcs(facture_par_numero, forme):
    facture = _f(facture_par_numero)
    facture.update(vendeur_forme_juridique=forme, vendeur_capital=None, vendeur_rcs=None,
                   vendeur_raison_sociale="Amad Diallo EI")
    assert controler_mentions(facture) == []
