"""Étape 4 : validation par Mustang depuis l'interface (dev-interface ; résumé et exécution : dev-xml).

Mustang est remplacé par un faux (fixture faux_mustang) ; jamais de Java ni de réseau.
"""
import subprocess

import pytest

import valider
from lire_tableur import lire_factures
from tests.interface.conftest import generer_fichiers, lire_rapport, normaliser, page, poster, texte_page

URL = "/api/factures/{}/valider"


@pytest.fixture
def factures_tableur():
    return lire_factures()


def _preparer_041(sortie, factures):
    generer_fichiers("F2026-041", sortie, factures)


def test_valider_041_rend_le_resume_sans_le_rapport_brut(client, sortie, factures_tableur, faux_mustang):
    _preparer_041(sortie, factures_tableur)
    appels = faux_mustang(lire_rapport("F2026-041_pdf.xml"))
    reponse = poster(client, URL.format("F2026-041"))
    donnees = reponse.get_json()
    assert reponse.status_code == 200
    assert set(donnees) >= {"statut", "erreurs", "avertissements", "notices", "fichier"}
    assert donnees["statut"] == "valid"
    assert donnees["erreurs"] == [] and donnees["avertissements"] == []
    assert len(donnees["notices"]) == 4
    assert donnees["fichier"] == "F2026-041.pdf"
    brut = reponse.get_data(as_text=True)
    for interdit in ("<validation", "ValidationResult", "<summary", "totalAssertions"):
        assert interdit not in brut
    assert len(appels) == 1
    assert str(sortie / "F2026-041.pdf") in appels[0], "Mustang valide le PDF Factur-X de la sortie"
    assert "--disable-file-logging" in appels[0]


def test_valider_un_rapport_invalide_rend_le_statut_et_les_erreurs(client, sortie, factures_tableur, faux_mustang):
    _preparer_041(sortie, factures_tableur)
    faux_mustang(lire_rapport("invalide_xml.xml"))
    donnees = poster(client, URL.format("F2026-041")).get_json()
    assert donnees["statut"] == "invalid"
    assert {e["regle"] for e in donnees["erreurs"]} == {"BR-E-01", "BR-E-08", "BR-E-09", "BR-E-10", "BR-S-01"}


def test_valider_sans_pdf_donne_404_json_et_n_appelle_pas_mustang(client, sortie, faux_mustang):
    appels = faux_mustang(lire_rapport("F2026-041_pdf.xml"))
    reponse = poster(client, URL.format("F2026-044"))
    assert reponse.status_code == 404
    assert "Générez d'abord la facture" in normaliser(reponse.get_json()["message"])
    assert appels == []


def test_valider_sans_jeton_donne_400_et_n_appelle_pas_mustang(client, sortie, factures_tableur, faux_mustang):
    _preparer_041(sortie, factures_tableur)
    appels = faux_mustang(lire_rapport("F2026-041_pdf.xml"))
    assert poster(client, URL.format("F2026-041"), avec_jeton=False).status_code == 400
    assert appels == []


def test_valider_en_get_donne_405(client, sortie):
    assert client.get(URL.format("F2026-041")).status_code == 405


def test_mustang_absent_ne_coupe_pas_le_serveur(client, sortie, factures_tableur, monkeypatch, tmp_path):
    """trouver_mustang appelle sys.exit : _sans_arret le transforme en message, la requête suivante répond."""
    _preparer_041(sortie, factures_tableur)
    vide = tmp_path / "outils_vides"
    vide.mkdir()
    monkeypatch.setattr(valider, "OUTILS", vide)
    reponse = poster(client, URL.format("F2026-041"))
    assert reponse.status_code == 503
    assert "Mustang" in reponse.get_json()["message"]
    assert client.get("/").status_code == 200


@pytest.mark.parametrize("exception, mot", [
    (FileNotFoundError("java"), "Java"),
    (subprocess.TimeoutExpired("java", 180), "180"),
])
def test_incident_d_execution_donne_un_message_clair_sans_500(client, sortie, factures_tableur, faux_mustang,
                                                              exception, mot):
    _preparer_041(sortie, factures_tableur)
    faux_mustang(exception=exception)
    reponse = poster(client, URL.format("F2026-041"))
    assert reponse.status_code == 503
    assert mot in reponse.get_json()["message"]
    assert client.get("/").status_code == 200


def test_rapport_sans_resume_donne_un_message_sans_500(client, sortie, factures_tableur, faux_mustang):
    _preparer_041(sortie, factures_tableur)
    faux_mustang("Mustang a planté, pas de rapport")
    reponse = poster(client, URL.format("F2026-041"))
    assert reponse.status_code == 502
    assert isinstance(reponse.get_json()["message"], str)


def test_le_detail_prepare_l_attente_de_la_validation(client, sortie):
    document = page(client.get("/factures/F2026-041"))
    boutons = [b for b in document.xpath("//button") if "Valider" in normaliser(b.text_content())]
    assert len(boutons) == 1 and boutons[0].get("data-attente") is not None
    assert "Validation en cours" in client.get("/static/app.js").get_data(as_text=True)


def test_la_note_sur_les_notices_br_de_est_dans_l_application(client, sortie, factures_tableur):
    """Choix du testeur : la note fixe (notices BR-DE = règles allemandes sans objet en France) est dans le
    gabarit ou le JavaScript, donc visible dès la page de détail ou dans app.js."""
    texte = texte_page(client.get("/factures/F2026-041")) + client.get("/static/app.js").get_data(as_text=True)
    assert "BR-DE" in texte
