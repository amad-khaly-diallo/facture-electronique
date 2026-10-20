"""Tests unitaires de la lecture du tableur (module existant)."""
from decimal import Decimal

import pytest

from tests.conftest import FRANCHISE, NUMEROS, montant


def _luhn(nombre: str) -> bool:
    total = 0
    for i, c in enumerate(reversed(nombre)):
        d = int(c)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def test_lit_les_quatre_factures_dans_l_ordre(factures):
    assert [f["numero_facture"] for f in factures] == NUMEROS + FRANCHISE


@pytest.mark.parametrize("numero, nb_lignes", [("F2026-041", 1), ("F2026-042", 3), ("F2026-043", 2), ("F2026-044", 2)])
def test_chaque_facture_a_ses_lignes(facture_par_numero, numero, nb_lignes):
    assert len(facture_par_numero(numero)["lignes"]) == nb_lignes


@pytest.mark.parametrize("numero", NUMEROS)
def test_total_ht_egal_somme_des_lignes(facture_par_numero, numero):
    f = facture_par_numero(numero)
    somme = sum(montant(l["montant_ht"]) for l in f["lignes"])
    assert somme == montant(f["total_ht"])


@pytest.mark.parametrize("numero", NUMEROS)
def test_montant_ligne_egal_quantite_fois_prix_moins_remise(facture_par_numero, numero):
    for l in facture_par_numero(numero)["lignes"]:
        attendu = (Decimal(str(l["quantite"])) * Decimal(str(l["prix_unitaire_ht"])) * (1 - Decimal(str(l["remise_pct"])))).quantize(Decimal("0.01"))
        assert montant(l["montant_ht"]) == attendu


@pytest.mark.parametrize("numero", NUMEROS)
def test_ttc_egal_ht_plus_tva(facture_par_numero, numero):
    f = facture_par_numero(numero)
    assert montant(f["total_ttc"]) == montant(f["total_ht"]) + montant(f["total_tva"])
    assert montant(f["montant_a_payer"]) == montant(f["total_ttc"])


@pytest.mark.parametrize("numero, ht, tva, ttc", [
    ("F2026-041", "1000.00", "200.00", "1200.00"),
    ("F2026-042", "3017.50", "603.50", "3621.00"),
    ("F2026-043", "769.80", "153.96", "923.76"),
    ("F2026-044", "120.00", "24.00", "144.00"),
])
def test_totaux_connus(facture_par_numero, numero, ht, tva, ttc):
    f = facture_par_numero(numero)
    assert (montant(f["total_ht"]), montant(f["total_tva"]), montant(f["total_ttc"])) == (Decimal(ht), Decimal(tva), Decimal(ttc))


@pytest.mark.parametrize("numero", NUMEROS)
def test_siren_presents_valides(facture_par_numero, numero):
    f = facture_par_numero(numero)
    for champ in ("vendeur_siren", "acheteur_siren"):
        siren = f[champ]
        if siren:
            assert len(str(siren)) == 9 and str(siren).isdigit() and _luhn(str(siren)), f"{champ} invalide : {siren}"


def test_cas_043_sans_siren_client(facture_par_numero):
    assert not facture_par_numero("F2026-043")["acheteur_siren"]


def test_cas_044_sans_tva_client_sous_le_seuil(facture_par_numero):
    f = facture_par_numero("F2026-044")
    assert not f["acheteur_tva"]
    assert montant(f["total_ht"]) <= Decimal("150")


# --- F2026-045 : franchise en base de TVA, vendeur EI sans numéro de TVA (plan 2026-10-20, section 4.1) ---

@pytest.mark.parametrize("numero", FRANCHISE)
def test_franchise_a_deux_lignes(facture_par_numero, numero):
    assert len(facture_par_numero(numero)["lignes"]) == 2


@pytest.mark.parametrize("numero", FRANCHISE)
def test_franchise_totaux_ht_tva_ttc(facture_par_numero, numero):
    f = facture_par_numero(numero)
    assert (montant(f["total_ht"]), montant(f["total_tva"]), montant(f["total_ttc"])) == (
        Decimal("1080.00"), Decimal("0.00"), Decimal("1080.00"))
    assert montant(f["montant_a_payer"]) == Decimal("1080.00")


@pytest.mark.parametrize("numero", FRANCHISE)
def test_franchise_ttc_egal_ht_plus_tva(facture_par_numero, numero):
    f = facture_par_numero(numero)
    assert montant(f["total_ttc"]) == montant(f["total_ht"]) + montant(f["total_tva"])


@pytest.mark.parametrize("numero", FRANCHISE)
def test_franchise_total_ht_egal_somme_des_lignes(facture_par_numero, numero):
    f = facture_par_numero(numero)
    assert sum(montant(l["montant_ht"]) for l in f["lignes"]) == montant(f["total_ht"])


@pytest.mark.parametrize("numero", FRANCHISE)
def test_franchise_montant_ligne_egal_quantite_fois_prix(facture_par_numero, numero):
    for l in facture_par_numero(numero)["lignes"]:
        attendu = (Decimal(str(l["quantite"])) * Decimal(str(l["prix_unitaire_ht"]))
                   * (1 - Decimal(str(l["remise_pct"])))).quantize(Decimal("0.01"))
        assert montant(l["montant_ht"]) == attendu


@pytest.mark.parametrize("numero", FRANCHISE)
def test_franchise_vendeur_sans_numero_de_tva_avec_siren_valide(facture_par_numero, numero):
    from controles_fr import siren_valide

    f = facture_par_numero(numero)
    assert not f["vendeur_tva"]
    assert str(f["vendeur_siren"]) == "123456782"
    assert siren_valide(f["vendeur_siren"])
    assert f["vendeur_raison_sociale"] == "Julie Morel EI"
    assert f["vendeur_forme_juridique"] == "EI"


@pytest.mark.parametrize("numero", FRANCHISE)
def test_franchise_toutes_les_lignes_en_e_taux_zero_avec_le_code_vatex(facture_par_numero, numero):
    for l in facture_par_numero(numero)["lignes"]:
        assert l["code_categorie_tva"] == "E"
        assert Decimal(str(l["taux_tva"])) == 0
        assert l["motif_exoneration"] == "TVA non applicable, art. 293 B du CGI"
        assert l["motif_exoneration_code"] == "VATEX-FR-FRANCHISE"


@pytest.mark.parametrize("numero", NUMEROS)
def test_motif_exoneration_code_vide_sur_les_factures_avec_tva(facture_par_numero, numero):
    for l in facture_par_numero(numero)["lignes"]:
        assert "motif_exoneration_code" in l, "la colonne doit exister dans l'onglet Lignes"
        assert l["motif_exoneration_code"] in (None, "")
