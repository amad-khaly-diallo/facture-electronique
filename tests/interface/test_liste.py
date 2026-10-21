"""Étape 1 : GET / liste des factures du tableur avec leurs contrôles (src/interface/app.py, dev-interface).

Contrat des pages : chaque facture porte data-numero et data-etat (conforme ou anomalies) ; chaque anomalie
porte data-code (nom brut renvoyé par controler_mentions). Les listes d'anomalies attendues sont calculées
par controler_mentions dans le test, jamais recopiées, sauf acheteur_siren pour 043 (docs/08).
"""
import pytest

import lire_tableur
from controles_fr import controler_mentions
from generer_xml import montant_fr
from lire_tableur import lire_factures
from tests.conftest import FRANCHISE, NUMEROS
from tests.interface.conftest import normaliser, page, texte_page

TOUS = NUMEROS + FRANCHISE
CONFORMES = ["F2026-041", "F2026-042", "F2026-044", "F2026-045"]


def _elements(reponse):
    return page(reponse).xpath("//*[@data-numero][@data-etat]")


def _par_numero(reponse):
    return {e.get("data-numero"): e for e in _elements(reponse)}


def test_accueil_repond_200_en_html(client):
    reponse = client.get("/")
    assert reponse.status_code == 200
    assert reponse.mimetype == "text/html"


def test_accueil_liste_les_cinq_factures_du_tableur_dans_l_ordre(client):
    numeros = [e.get("data-numero") for e in _elements(client.get("/"))]
    assert numeros == [f["numero_facture"] for f in lire_factures()] == TOUS


@pytest.mark.parametrize("numero", CONFORMES)
def test_facture_conforme_est_verte_avec_le_mot_conforme(client, numero):
    element = _par_numero(client.get("/"))[numero]
    assert element.get("data-etat") == "conforme"
    assert element.xpath(".//*[@data-code]") == []
    assert "Conforme" in normaliser(element.text_content())


def test_043_est_en_anomalies_avec_le_siren_du_client_manquant(client):
    element = _par_numero(client.get("/"))["F2026-043"]
    assert element.get("data-etat") == "anomalies"
    codes = [e.get("data-code") for e in element.xpath(".//*[@data-code]")]
    assert "acheteur_siren" in codes
    assert "SIREN du client : manquant" in normaliser(element.text_content())
    assert "Conforme" not in normaliser(element.text_content())


@pytest.mark.parametrize("numero", TOUS)
def test_les_data_code_sont_exactement_ceux_de_controler_mentions(client, numero):
    facture = next(f for f in lire_factures() if f["numero_facture"] == numero)
    element = _par_numero(client.get("/"))[numero]
    assert [e.get("data-code") for e in element.xpath(".//*[@data-code]")] == controler_mentions(facture)


def test_une_facture_a_anomalies_affiche_leur_nombre(client):
    facture = next(f for f in lire_factures() if f["numero_facture"] == "F2026-043")
    element = _par_numero(client.get("/"))["F2026-043"]
    assert str(len(controler_mentions(facture))) in normaliser(element.text_content())


def test_total_ttc_de_041_au_format_montant_fr(client):
    facture = next(f for f in lire_factures() if f["numero_facture"] == "F2026-041")
    element = _par_numero(client.get("/"))["F2026-041"]
    assert normaliser(montant_fr(facture["total_ttc"])) in normaliser(element.text_content())


@pytest.mark.parametrize("numero", TOUS)
def test_chaque_facture_affiche_client_et_date_d_emission(client, numero):
    facture = next(f for f in lire_factures() if f["numero_facture"] == numero)
    texte = normaliser(_par_numero(client.get("/"))[numero].text_content())
    assert facture["acheteur_raison_sociale"] in texte
    assert facture["date_emission"].strftime("%d/%m/%Y") in texte


def test_total_illisible_affiche_un_tiret_sans_erreur(client, monkeypatch):
    factures = lire_factures()
    factures[0]["total_ttc"] = "abc"
    monkeypatch.setattr(lire_tableur, "lire_factures", lambda *a, **k: factures)
    reponse = client.get("/")
    assert reponse.status_code == 200
    assert "—" in normaliser(_par_numero(reponse)["F2026-041"].text_content())


def test_tableur_absent_donne_un_message_clair_sans_trace(client, monkeypatch, tmp_path):
    monkeypatch.setattr(lire_tableur, "TABLEUR", tmp_path / "absent.xlsx")
    reponse = client.get("/")
    assert reponse.status_code == 200
    texte = reponse.get_data(as_text=True)
    assert "tableur introuvable" in normaliser(texte).lower()
    assert "Traceback" not in texte
    assert "FileNotFoundError" not in texte
    assert str(tmp_path) not in texte


def test_tableur_illisible_donne_un_message_clair_sans_trace(client, monkeypatch, tmp_path):
    faux = tmp_path / "casse.xlsx"
    faux.write_bytes(b"pas un tableur")
    monkeypatch.setattr(lire_tableur, "TABLEUR", faux)
    reponse = client.get("/")
    assert reponse.status_code == 200
    assert "Traceback" not in reponse.get_data(as_text=True)
    assert _elements(reponse) == []


def test_la_page_d_accueil_ne_montre_aucun_nom_de_colonne_brut(client):
    """Les codes bruts ne vivent que dans les attributs data-code, jamais dans le texte visible."""
    texte = texte_page(client.get("/"))
    for brut in ("acheteur_siren", "vendeur_tva", "date_echeance_ou_conditions_paiement"):
        assert brut not in texte
