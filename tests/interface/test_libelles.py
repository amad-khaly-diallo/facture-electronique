"""Étape 1 : traduction des codes d'anomalie en français (src/interface/libelles.py, agent dev-interface).

Le module ne fait que traduire : aucun contrôle. Aucun nom de colonne brut ne doit arriver à l'écran.
"""
import pytest

import controles_fr


def _libelle(code):
    from interface.libelles import libelle_anomalie

    return libelle_anomalie(code)


@pytest.mark.parametrize("code, texte", [
    ("acheteur_siren", "SIREN du client : manquant"),
    ("vendeur_siren:invalide", "SIREN du vendeur : invalide"),
    ("ligne_2:designation", "Ligne 2, désignation : manquant"),
    ("ligne_1:taux_tva:invalide", "Ligne 1, taux de TVA : invalide"),
    ("ligne_3:motif_exoneration_code:incoherent",
     "Ligne 3, code du motif d'exonération : différent de la première ligne exonérée"),
    ("date_echeance_ou_conditions_paiement",
     "Date d'échéance ou conditions de paiement : manquantes toutes les deux"),
    ("lignes", "Lignes de la facture : aucune ligne"),
    ("lignes:melange_s_e", "Lignes : taux normal et franchise mélangés, non pris en charge"),
])
def test_libelle_texte_complet(code, texte):
    assert _libelle(code)["texte"] == texte


def test_libelle_rend_code_champ_probleme_et_texte():
    libelle = _libelle("acheteur_siren")
    assert libelle["code"] == "acheteur_siren"
    assert libelle["champ"] == "SIREN du client"
    assert libelle["probleme"] == "manquant"
    assert libelle["texte"] == f"{libelle['champ']} : {libelle['probleme']}"


@pytest.mark.parametrize("code, probleme", [
    ("vendeur_siren:invalide", "invalide"),
    ("ligne_1:taux_tva:invalide", "invalide"),
    ("ligne_2:designation", "manquant"),
    ("ligne_2:motif_exoneration:incoherent", "différent de la première ligne exonérée"),
])
def test_libelle_probleme_selon_la_forme_du_code(code, probleme):
    assert _libelle(code)["probleme"] == probleme


def test_code_inconnu_ne_leve_pas_d_exception_et_garde_le_code_brut():
    libelle = _libelle("colonne_inconnue:bizarre")
    assert libelle["champ"] == "colonne_inconnue:bizarre"
    assert libelle["probleme"] == "à vérifier"
    assert libelle["code"] == "colonne_inconnue:bizarre"


@pytest.mark.parametrize("code", ["", "   ", "::", "ligne_", "ligne_x:y", "ligne_1", "ligne_1:", "ligne_999999:designation",
                                  "ligne_1:colonne_inconnue", "a" * 500, "vendeur_siren:inconnu:encore"])
def test_jamais_d_exception_et_toujours_les_quatre_cles(code):
    libelle = _libelle(code)
    assert set(libelle) >= {"code", "champ", "probleme", "texte"}
    assert all(isinstance(libelle[k], str) for k in ("code", "champ", "probleme", "texte"))


CHAMPS_SANS_LIGNE = sorted(set(
    controles_fr.CHAMPS_OBLIGATOIRES + list(controles_fr.CHAMPS_TOTAUX) + list(controles_fr.CHAMPS_LIVRAISON)
    + ["vendeur_capital", "vendeur_rcs", "vendeur_tva", "acheteur_tva", "total_ht", "date_echeance",
       "livraison_pays"]))
CHAMPS_DE_LIGNE = sorted(set(controles_fr.CHAMPS_LIGNE + ("remise_pct", "motif_exoneration", "motif_exoneration_code")))


@pytest.mark.parametrize("champ", CHAMPS_SANS_LIGNE)
def test_chaque_champ_de_facture_a_un_libelle_propre(champ):
    for code in (champ, f"{champ}:invalide"):
        libelle = _libelle(code)
        assert libelle["probleme"] != "à vérifier", code
        assert libelle["champ"] != champ, f"nom de colonne brut à l'écran : {champ}"
        assert "_" not in libelle["texte"], libelle["texte"]


@pytest.mark.parametrize("champ", CHAMPS_DE_LIGNE)
def test_chaque_champ_de_ligne_a_un_libelle_propre(champ):
    for code in (f"ligne_1:{champ}", f"ligne_1:{champ}:invalide", f"ligne_2:{champ}:incoherent"):
        libelle = _libelle(code)
        assert libelle["probleme"] != "à vérifier", code
        assert libelle["champ"].startswith(f"Ligne {code.split(':')[0].split('_')[1]}, "), libelle["champ"]
        assert champ not in libelle["texte"], f"nom de colonne brut à l'écran : {champ}"


# --- Retours de relecture (21/10/2026) ----------------------------------------------------------------------------

def test_nom_du_vendeur_sans_mention_ei_dit_que_la_mention_manque():
    """controles_fr : vendeur_raison_sociale:invalide = forme EI sans « EI » dans le nom, pas une valeur invalide."""
    libelle = _libelle("vendeur_raison_sociale:invalide")
    assert "EI" in libelle["texte"]
    assert "manque" in libelle["texte"]
    assert libelle["probleme"] != "invalide"
    assert "invalide" not in libelle["texte"]


@pytest.mark.parametrize("champ", ["motif_exoneration", "motif_exoneration_code"])
def test_incoherent_se_compare_a_la_premiere_ligne_exoneree(champ):
    assert _libelle(f"ligne_2:{champ}:incoherent")["probleme"] == "différent de la première ligne exonérée"
