"""Étape 5 : masquer_donnees (src/interface/surete.py, agent dev-interface).

Ordre du plan : clé d'API (envoyer_b2brouter._masquer_cle), puis FR + 11 chiffres, e-mail, 9 chiffres ou plus.
"""
import pytest

from tests.interface.conftest import CLE_FACTICE


def _masquer(texte):
    from interface.surete import masquer_donnees

    return masquer_donnees(texte)


def test_exemple_du_plan():
    assert _masquer("SIREN 732829320 TVA FR11123456782 a@b.fr total 120,00") == "SIREN ••• TVA ••• ••• total 120,00"


@pytest.mark.parametrize("texte, absent", [
    ("TVA FR69993346949 refusée", "FR69993346949"),
    ("écrire à contact@exemple.invalid svp", "contact@exemple.invalid"),
    ("SIREN 993346949", "993346949"),
    ("long 12345678901234", "12345678901234"),
])
def test_masque_tva_email_et_longs_nombres(texte, absent):
    assert absent not in _masquer(texte)
    assert "•••" in _masquer(texte)


@pytest.mark.parametrize("texte", ["total 120,00", "facture F2026-041", "8 chiffres 12345678", "HTTP 422 refusé", ""])
def test_ne_touche_pas_au_reste(texte):
    assert _masquer(texte) == texte


def test_masque_la_cle_d_api(cle_test):
    resultat = _masquer(f"échec avec la clé {CLE_FACTICE} sur le compte")
    assert CLE_FACTICE not in resultat
    assert "sur le compte" in resultat


def test_masque_la_cle_a_chaque_occurrence_et_avant_les_chiffres(monkeypatch):
    import envoyer_b2brouter as api

    monkeypatch.setattr(api, "CLE", "test_123456789012345")
    resultat = _masquer("a test_123456789012345 b test_123456789012345 c")
    assert "test_" not in resultat and "123456789012345" not in resultat
    assert resultat.startswith("a ") and resultat.endswith(" c")


def test_cle_absente_ne_plante_pas(monkeypatch):
    import envoyer_b2brouter as api

    monkeypatch.setattr(api, "CLE", "")
    assert _masquer("texte simple") == "texte simple"


def test_accepte_un_texte_non_str():
    assert _masquer(422) == "422"


# --- Retours de relecture (21/10/2026) ----------------------------------------------------------------------------

@pytest.mark.parametrize("tva", ["FRAB993346949", "FR0A993346949", "FRK7399859412", "FR12993346949"])
def test_cle_de_tva_alphanumerique_est_masquee(tva):
    resultat = _masquer(f"TVA {tva} refusée")
    assert tva not in resultat and "993346949" not in resultat and "399859412" not in resultat
    assert resultat == "TVA ••• refusée"


@pytest.mark.parametrize("siren", ["993 346 949", "993\u00a0346\u00a0949", "993\u202f346\u202f949"])
def test_siren_ecrit_avec_des_espaces_est_masque(siren):
    assert _masquer(f"SIREN {siren} fin") == "SIREN ••• fin"


@pytest.mark.parametrize("texte", ["total 1 200,00", "du 15 10 2026", "HTTP 422", "facture F2026-041 : 120,00"])
def test_les_espaces_ne_masquent_pas_les_petits_nombres(texte):
    assert _masquer(texte) == texte


def test_cle_factice_masquee_meme_si_la_cle_configuree_est_autre(monkeypatch):
    """Choix du testeur : toute clé de la forme test_… ou stag_… (8 caractères ou plus après le préfixe) est masquée,
    même si ce n'est pas la clé configurée."""
    import envoyer_b2brouter as api

    monkeypatch.setattr(api, "CLE", "test_autre_cle_999")
    resultat = _masquer(f"reçu {CLE_FACTICE} et stag_abcdef123456 et test_autre_cle_999")
    for cle in (CLE_FACTICE, "stag_abcdef123456", "test_autre_cle_999"):
        assert cle not in resultat
