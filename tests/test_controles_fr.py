"""Spécification de src/controles_fr.py : contrôles des mentions obligatoires françaises.

Ces tests décrivent le comportement attendu du module, désormais implémenté (plan
2026-10-20-controles-fr, étape 7). Ils servent de contrat : toute évolution de la spécification
doit être validée par Amad avant de les modifier.
"""
import copy
from decimal import Decimal

import pytest

from controles_fr import controler_mentions, siren_valide

CHAMPS_OBLIGATOIRES = [
    "numero_facture", "date_emission", "date_livraison_prestation",
    "vendeur_raison_sociale", "vendeur_siren", "vendeur_adresse",
    "acheteur_raison_sociale", "acheteur_siren", "acheteur_adresse",
    "nature_operation", "penalites_retard", "indemnite_recouvrement",
    # ajoutés le 20/10/2026 (étape 7b, « tout ce qui est obligatoire ») :
    "type_document", "escompte",
    "vendeur_cp", "vendeur_ville", "vendeur_pays",
    "acheteur_cp", "acheteur_ville", "acheteur_pays",
]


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


# ---------------------------------------------------------------------------
# Cas complémentaires (plan 2026-10-20-controles-fr + décisions d'Amad)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("siren", [
    "99334694A",        # lettre parmi les chiffres
    "99334694.",        # caractère non numérique
    "   ",              # espaces seuls
    "9933469490",       # 10 chiffres
])
def test_siren_non_numerique_ou_de_mauvaise_longueur_est_invalide(siren):
    assert siren_valide(siren) is False


def test_siren_entier_valide():
    assert siren_valide(993346949) is True


def test_siren_entier_a_huit_chiffres_est_invalide():
    assert siren_valide(12345678) is False


def test_siren_entier_sans_completion_par_des_zeros():
    # 8 chiffres : pas de zéro ajouté devant, donc invalide, même si "0" + 8 chiffres passerait Luhn
    assert siren_valide(12345674) is False


@pytest.mark.parametrize("siren", [
    "993 346 949",          # espaces normaux
    "993\u00a0346\u00a0949",  # espaces insécables
    "993\u202f346\u202f949",  # espaces insécables fines
    " 993346949 ",          # espaces autour
])
def test_siren_avec_espaces_est_nettoye_puis_valide(siren):
    assert siren_valide(siren) is True


def test_siren_avec_espaces_mais_mauvaise_cle_reste_invalide():
    assert siren_valide("123 456 789") is False


def test_siren_retourne_un_vrai_booleen():
    assert type(siren_valide("993346949")) is bool
    assert type(siren_valide("123456789")) is bool


def test_controler_mentions_accepte_un_siren_client_entier(facture_par_numero):
    f = facture_par_numero("F2026-041")
    f["acheteur_siren"] = 993346949
    assert controler_mentions(f) == []


def test_controler_mentions_accepte_un_siren_vendeur_entier(facture_par_numero):
    f = facture_par_numero("F2026-041")
    f["vendeur_siren"] = 812345676
    assert controler_mentions(f) == []


@pytest.mark.parametrize("siren", ["993 346 949", "993\u00a0346\u00a0949", "993\u202f346\u202f949"])
def test_controler_mentions_accepte_un_siren_client_avec_espaces(facture_par_numero, siren):
    f = facture_par_numero("F2026-041")
    f["acheteur_siren"] = siren
    assert controler_mentions(f) == []


def test_siren_client_entier_a_huit_chiffres_est_invalide(facture_par_numero):
    f = facture_par_numero("F2026-041")
    f["acheteur_siren"] = 12345678
    assert "acheteur_siren:invalide" in controler_mentions(f)


def test_siren_vendeur_avec_mauvaise_cle_est_invalide(facture_par_numero):
    f = facture_par_numero("F2026-041")
    f["vendeur_siren"] = "123456789"
    assert "vendeur_siren:invalide" in controler_mentions(f)


def test_siren_client_absent_ne_donne_pas_aussi_invalide(facture_par_numero):
    f = facture_par_numero("F2026-041")
    f["acheteur_siren"] = None
    resultat = controler_mentions(f)
    assert "acheteur_siren" in resultat
    assert "acheteur_siren:invalide" not in resultat


def test_siren_vendeur_absent_ne_donne_pas_aussi_invalide(facture_par_numero):
    f = facture_par_numero("F2026-041")
    f["vendeur_siren"] = ""
    resultat = controler_mentions(f)
    assert "vendeur_siren" in resultat
    assert "vendeur_siren:invalide" not in resultat


@pytest.mark.parametrize("champ", CHAMPS_OBLIGATOIRES)
def test_champ_obligatoire_a_none_est_signale(facture_par_numero, champ):
    f = facture_par_numero("F2026-041")
    f[champ] = None
    assert champ in controler_mentions(f)


@pytest.mark.parametrize("champ", CHAMPS_OBLIGATOIRES)
def test_champ_obligatoire_vide_est_signale(facture_par_numero, champ):
    f = facture_par_numero("F2026-041")
    f[champ] = ""
    assert champ in controler_mentions(f)


def test_penalites_de_retard_avec_espaces_seuls_sont_signalees(facture_par_numero):
    f = facture_par_numero("F2026-041")
    f["penalites_retard"] = "   "
    assert "penalites_retard" in controler_mentions(f)


_CLE_ABSENTE = object()

# --- Échéance : date_echeance OU conditions_paiement (décision d'Amad du 20/10/2026) ---

ANOMALIES_ECHEANCE = {"conditions_paiement", "date_echeance", "date_echeance_ou_conditions_paiement"}


def test_date_echeance_seule_remplie_suffit(facture_par_numero):
    f = facture_par_numero("F2026-041")  # date_echeance et conditions_paiement remplies dans le tableur
    assert str(f["date_echeance"] or "").strip() != ""
    f["conditions_paiement"] = None
    assert not ANOMALIES_ECHEANCE & set(controler_mentions(f))


def test_conditions_paiement_seules_remplies_suffisent(facture_par_numero):
    f = facture_par_numero("F2026-041")
    assert str(f["conditions_paiement"] or "").strip() != ""
    f["date_echeance"] = None
    assert not ANOMALIES_ECHEANCE & set(controler_mentions(f))


@pytest.mark.parametrize("vide", [None, "", "   ", _CLE_ABSENTE], ids=["none", "vide", "espaces", "cle_supprimee"])
def test_echeance_et_conditions_vides_signalent_l_anomalie_combinee(facture_par_numero, vide):
    f = facture_par_numero("F2026-041")
    for champ in ("date_echeance", "conditions_paiement"):
        if vide is _CLE_ABSENTE:
            del f[champ]
        else:
            f[champ] = vide
    resultat = controler_mentions(f)
    assert "date_echeance_ou_conditions_paiement" in resultat
    assert "conditions_paiement" not in resultat
    assert "date_echeance" not in resultat


def test_echeance_et_conditions_vides_donnent_exactement_l_anomalie_combinee(facture_par_numero):
    f = facture_par_numero("F2026-041")
    f["date_echeance"] = None
    f["conditions_paiement"] = None
    assert controler_mentions(f) == ["date_echeance_ou_conditions_paiement"]


def test_facture_sans_cle_lignes_est_signalee(facture_par_numero):
    f = facture_par_numero("F2026-041")
    del f["lignes"]
    assert "lignes" in controler_mentions(f)


def test_controler_mentions_ne_modifie_pas_la_facture(facture_par_numero):
    f = facture_par_numero("F2026-041")
    f["nature_operation"] = " services "
    f["acheteur_siren"] = "993 346 949"
    avant = copy.deepcopy(f)
    controler_mentions(f)
    assert f == avant


def test_controler_mentions_ne_modifie_pas_une_facture_en_anomalie(facture_par_numero):
    f = facture_par_numero("F2026-043")
    f["penalites_retard"] = "   "
    f["nature_operation"] = "AUTRE"
    avant = copy.deepcopy(f)
    controler_mentions(f)
    assert f == avant


def test_controler_mentions_est_deterministe(facture_par_numero):
    f = facture_par_numero("F2026-043")
    f["penalites_retard"] = None
    f["livraison_adresse"] = "1 rue du Port"
    f["livraison_cp"] = None
    assert controler_mentions(f) == controler_mentions(copy.deepcopy(f))


def test_controler_mentions_retourne_une_liste_de_chaines(facture_par_numero):
    f = facture_par_numero("F2026-043")
    resultat = controler_mentions(f)
    assert isinstance(resultat, list)
    assert all(isinstance(a, str) for a in resultat)


# --- Seuil de 150 EUR HT ---

def test_tva_vendeur_exigee_au_dessus_de_150_ht(facture_par_numero):
    f = facture_par_numero("F2026-041")  # 1000 EUR HT
    f["vendeur_tva"] = None
    assert "vendeur_tva" in controler_mentions(f)


def test_tva_vendeur_avec_espaces_seuls_est_signalee_au_dessus_du_seuil(facture_par_numero):
    f = facture_par_numero("F2026-041")
    f["vendeur_tva"] = "  "
    assert "vendeur_tva" in controler_mentions(f)


def test_tva_client_exigee_a_150_01_ht(facture_par_numero):
    f = facture_par_numero("F2026-044")
    f["total_ht"] = 150.01
    assert "acheteur_tva" in controler_mentions(f)


def test_tva_vendeur_exigee_a_150_01_ht(facture_par_numero):
    f = facture_par_numero("F2026-044")
    f["total_ht"] = 150.01
    f["vendeur_tva"] = None
    assert "vendeur_tva" in controler_mentions(f)


@pytest.mark.parametrize("total", [150, 150.0, Decimal("150.00"), "150.00"])
def test_tva_client_facultative_et_tva_vendeur_exigee_a_150_00_ht_pile(facture_par_numero, total):
    f = facture_par_numero("F2026-044")
    f["total_ht"] = total
    f["vendeur_tva"] = None
    f["acheteur_tva"] = None
    resultat = controler_mentions(f)
    assert "vendeur_tva" in resultat  # 20/10/2026 : exigée dès qu'une ligne est en catégorie S (BR-S-02)
    assert "acheteur_tva" not in resultat


def test_tva_client_facultative_et_tva_vendeur_exigee_sous_le_seuil(facture_par_numero):
    f = facture_par_numero("F2026-044")  # 120 EUR HT
    f["vendeur_tva"] = None
    f["acheteur_tva"] = None
    resultat = controler_mentions(f)
    assert "vendeur_tva" in resultat  # 20/10/2026 : exigée dès qu'une ligne est en catégorie S (BR-S-02)
    assert "acheteur_tva" not in resultat


def test_043_a_ses_deux_numeros_de_tva(facture_par_numero):
    f = facture_par_numero("F2026-043")
    assert str(f["vendeur_tva"] or "").strip() != ""
    assert str(f["acheteur_tva"] or "").strip() != ""


# --- Nature de l'opération ---

@pytest.mark.parametrize("nature", ["BIENS", "SERVICES", "MIXTE"])
def test_nature_operation_valide(facture_par_numero, nature):
    f = facture_par_numero("F2026-041")
    f["nature_operation"] = nature
    assert controler_mentions(f) == []


@pytest.mark.parametrize("nature", ["services", " Services ", "biens", "\tMixte\n"])
def test_nature_operation_est_acceptee_apres_strip_et_majuscules(facture_par_numero, nature):
    f = facture_par_numero("F2026-041")
    f["nature_operation"] = nature
    assert controler_mentions(f) == []


def test_nature_operation_manquante_n_est_pas_aussi_invalide(facture_par_numero):
    f = facture_par_numero("F2026-041")
    f["nature_operation"] = None
    resultat = controler_mentions(f)
    assert "nature_operation" in resultat
    assert "nature_operation:invalide" not in resultat


def test_nature_operation_espaces_seuls_est_manquante(facture_par_numero):
    f = facture_par_numero("F2026-041")
    f["nature_operation"] = "   "
    resultat = controler_mentions(f)
    assert "nature_operation" in resultat
    assert "nature_operation:invalide" not in resultat


def test_nature_operation_inconnue_n_est_pas_signalee_comme_manquante(facture_par_numero):
    f = facture_par_numero("F2026-041")
    f["nature_operation"] = "AUTRE"
    assert "nature_operation" not in controler_mentions(f)


# --- Adresse de livraison ---

def test_livraison_ville_et_adresse_manquantes_sont_signalees(facture_par_numero):
    f = facture_par_numero("F2026-042")
    f["livraison_ville"] = None
    f["livraison_adresse"] = None
    resultat = controler_mentions(f)
    assert "livraison_ville" in resultat
    assert "livraison_adresse" in resultat
    assert "livraison_cp" not in resultat


def test_livraison_adresse_seule_remplie_signale_cp_et_ville(facture_par_numero):
    f = facture_par_numero("F2026-041")
    f["livraison_adresse"] = "12 quai des Chartrons"
    f["livraison_cp"] = None
    f["livraison_ville"] = None
    resultat = controler_mentions(f)
    assert "livraison_cp" in resultat
    assert "livraison_ville" in resultat
    assert "livraison_adresse" not in resultat


def test_livraison_absente_ne_declenche_aucune_anomalie(facture_par_numero):
    f = facture_par_numero("F2026-041")
    f["livraison_adresse"] = None
    f["livraison_cp"] = None
    f["livraison_ville"] = None
    assert not [a for a in controler_mentions(f) if a.startswith("livraison_")]


def test_livraison_avec_espaces_seuls_compte_comme_absente(facture_par_numero):
    f = facture_par_numero("F2026-041")
    f["livraison_adresse"] = "  "
    f["livraison_cp"] = ""
    f["livraison_ville"] = None
    assert not [a for a in controler_mentions(f) if a.startswith("livraison_")]


# --- total_ht illisible (décision d'Amad : on signale, on n'exige pas les TVA) ---

@pytest.mark.parametrize("total", ["1 000,00", "150,01", "abc", "NaN", "Infinity", "-Infinity"])
def test_total_ht_illisible_est_signale_invalide(facture_par_numero, total):
    f = facture_par_numero("F2026-044")
    f["total_ht"] = total
    assert "total_ht:invalide" in controler_mentions(f)


@pytest.mark.parametrize("total", ["1 000,00", "150,01", "abc", "NaN", "Infinity"])
def test_total_ht_illisible_n_ajoute_pas_d_exigence_de_tva(facture_par_numero, total):
    f = facture_par_numero("F2026-044")
    f["total_ht"] = total
    f["vendeur_tva"] = None
    f["acheteur_tva"] = None
    resultat = controler_mentions(f)
    assert "total_ht:invalide" in resultat
    assert "vendeur_tva" in resultat  # 20/10/2026 : exigée par les lignes en catégorie S (BR-S-02), pas par le seuil
    assert "acheteur_tva" not in resultat


@pytest.mark.parametrize("total", [None, "", "   ", _CLE_ABSENTE], ids=["none", "vide", "espaces", "cle_supprimee"])
def test_total_ht_absent_est_signale_invalide_sans_exigence_de_tva(facture_par_numero, total):
    f = facture_par_numero("F2026-044")
    if total is _CLE_ABSENTE:
        del f["total_ht"]
    else:
        f["total_ht"] = total
    f["vendeur_tva"] = None
    f["acheteur_tva"] = None
    resultat = controler_mentions(f)
    assert "total_ht:invalide" in resultat
    assert "total_ht" not in resultat
    assert "vendeur_tva" in resultat  # 20/10/2026 : exigée par les lignes en catégorie S (BR-S-02)
    assert "acheteur_tva" not in resultat


def test_total_ht_illisible_est_la_seule_anomalie_sur_une_facture_complete(facture_par_numero):
    f = facture_par_numero("F2026-041")
    f["total_ht"] = "abc"
    assert controler_mentions(f) == ["total_ht:invalide"]


@pytest.mark.parametrize("total", [200, 150, 150.01, Decimal("150.00"), "150.01", "200"])
def test_total_ht_lisible_n_est_pas_signale_invalide(facture_par_numero, total):
    f = facture_par_numero("F2026-044")
    f["total_ht"] = total
    assert "total_ht:invalide" not in controler_mentions(f)


# --- Valeurs non textuelles (comportement fixé par Amad) ---

def test_siren_flottant_est_invalide():
    assert siren_valide(993346949.0) is False


def test_nature_operation_non_textuelle_est_invalide(facture_par_numero):
    f = facture_par_numero("F2026-041")
    f["nature_operation"] = 123
    assert "nature_operation:invalide" in controler_mentions(f)
