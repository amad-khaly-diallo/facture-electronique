"""Étape 7 : dépôt d'un tableur .xlsx, contrôle seul (src/interface/app.py, dev-interface).

Contrat choisi par le testeur : POST /tableur/controler en multipart, champ de fichier « tableur », jeton CSRF en
en-tête X-CSRFToken (ou champ csrf_token) ; formulaire de dépôt sur la page d'accueil.
"""
import tempfile
from io import BytesIO

import pytest
from openpyxl import Workbook

import lire_tableur
from controles_fr import controler_mentions
from lire_tableur import lire_factures
from tests.aide_vendeur_prive import DEPOT
from tests.conftest import FRANCHISE, NUMEROS
from tests.interface.conftest import jeton, normaliser, page, texte_page

URL = "/tableur/controler"
TOUS = NUMEROS + FRANCHISE


def _tableur_reel() -> bytes:
    return lire_tableur.TABLEUR.read_bytes()


def _deposer(client, contenu, nom="mes_factures.xlsx", avec_jeton=True, champ="tableur"):
    entetes = {"X-CSRFToken": jeton(client)} if avec_jeton else {}
    return client.post(URL, data={champ: (BytesIO(contenu), nom)}, content_type="multipart/form-data",
                       headers=entetes)


def _sans_onglets() -> bytes:
    classeur = Workbook()
    classeur.active.title = "Autre"
    tampon = BytesIO()
    classeur.save(tampon)
    return tampon.getvalue()


def test_la_page_d_accueil_propose_le_depot(client):
    formulaires = page(client.get("/")).xpath(f'//form[@action="{URL}"]')
    assert len(formulaires) == 1
    assert "multipart/form-data" in formulaires[0].get("enctype", "")
    assert formulaires[0].xpath('.//input[@type="file"]')


def test_un_tableur_valide_est_controle_comme_l_accueil(client):
    reponse = _deposer(client, _tableur_reel())
    assert reponse.status_code == 200
    elements = {e.get("data-numero"): e for e in page(reponse).xpath("//*[@data-numero][@data-etat]")}
    assert list(elements) == TOUS
    for facture in lire_factures():
        attendu = controler_mentions(facture)
        codes = [c.get("data-code") for c in elements[facture["numero_facture"]].xpath(".//*[@data-code]")]
        assert codes == attendu
    assert elements["F2026-043"].get("data-etat") == "anomalies"
    assert "acheteur_siren" in [c.get("data-code") for c in elements["F2026-043"].xpath(".//*[@data-code]")]


def test_le_resultat_porte_le_nom_du_fichier_et_aucun_bouton_d_action(client):
    reponse = _deposer(client, _tableur_reel(), nom="mes_factures.xlsx")
    texte = texte_page(reponse)
    assert "Tableur déposé : mes_factures.xlsx" in texte
    boutons = [normaliser(b.text_content()) for b in page(reponse).xpath("//button")]
    assert not [b for b in boutons if "Générer" in b or "Importer" in b]
    assert page(reponse).xpath('//a[contains(@href, "/api/")]') == []


def test_le_nom_est_nettoye(client):
    reponse = _deposer(client, _tableur_reel(), nom="../../<b>evil</b>\"x.xlsx")
    corps = reponse.get_data(as_text=True)
    assert reponse.status_code == 200
    assert "<b>evil</b>" not in corps and "../" not in texte_page(reponse)


@pytest.mark.parametrize("nom", ["facture.txt", "facture.xls", "facture.xlsx.exe", "facture", ""])
def test_un_autre_type_de_fichier_est_refuse(client, nom):
    reponse = _deposer(client, b"contenu quelconque", nom=nom)
    assert reponse.status_code in (400, 415, 422)
    assert "un fichier .xlsx est attendu" in normaliser(reponse.get_data(as_text=True))


def test_aucun_fichier_envoye_est_refuse(client):
    reponse = client.post(URL, data={}, headers={"X-CSRFToken": jeton(client)})
    assert reponse.status_code in (400, 415, 422)
    assert "Traceback" not in reponse.get_data(as_text=True)


@pytest.mark.parametrize("contenu", [b"pas un tableur", b"", b"PK\x03\x04 zip casse"])
def test_un_xlsx_illisible_donne_un_message_clair_sans_500(client, contenu):
    reponse = _deposer(client, contenu)
    assert reponse.status_code in (200, 400, 422)
    corps = reponse.get_data(as_text=True)
    assert "Traceback" not in corps and "BadZipFile" not in corps
    assert "tableur" in normaliser(corps).lower()
    assert page(reponse).xpath("//*[@data-numero][@data-etat]") == []


def test_un_xlsx_sans_les_onglets_factures_et_lignes_donne_un_message_clair(client):
    reponse = _deposer(client, _sans_onglets())
    assert reponse.status_code in (200, 400, 422)
    corps = normaliser(reponse.get_data(as_text=True))
    assert "Traceback" not in corps and "KeyError" not in corps
    assert "Factures" in corps and "Lignes" in corps
    assert page(reponse).xpath("//*[@data-numero][@data-etat]") == []


def test_plus_de_5_mo_donne_413(client):
    assert client.app.config["MAX_CONTENT_LENGTH"] == 5 * 1024 * 1024
    reponse = _deposer(client, b"x" * (5 * 1024 * 1024 + 1))
    assert reponse.status_code == 413


def test_sans_jeton_donne_400(client):
    assert _deposer(client, _tableur_reel(), avec_jeton=False).status_code == 400


def test_en_get_donne_405(client):
    assert client.get(URL).status_code == 405


def test_rien_ne_reste_apres_la_requete(client, monkeypatch, tmp_path):
    temporaires = tmp_path / "temporaires"
    temporaires.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temporaires))
    avant = sorted(p.name for p in (DEPOT / "data").iterdir())
    for contenu in (_tableur_reel(), b"pas un tableur", _sans_onglets()):
        assert _deposer(client, contenu).status_code in (200, 400, 422), "la route de dépôt doit exister"
    assert list(temporaires.rglob("*")) == [], "le fichier déposé doit être supprimé"
    assert sorted(p.name for p in (DEPOT / "data").iterdir()) == avant


def test_le_depot_ne_change_pas_le_tableur_de_l_application(client, tableur_copie):
    avant = tableur_copie.read_bytes()
    assert _deposer(client, _sans_onglets()).status_code in (200, 400, 422), "la route de dépôt doit exister"
    assert tableur_copie.read_bytes() == avant
    assert lire_tableur.TABLEUR == tableur_copie
    assert [e.get("data-numero") for e in page(client.get("/")).xpath("//*[@data-numero][@data-etat]")] == TOUS
