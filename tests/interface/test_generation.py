"""Étape 3 : génération du XML et du PDF Factur-X, aperçu et téléchargement (dev-interface ; ecrire_facture : dev-xml)."""
import re

import pytest

import generer_xml
from lire_tableur import lire_factures
from tests.conftest import FRANCHISE, NUMEROS
from tests.interface.conftest import generer_fichiers, normaliser, poster

URL = "/api/factures/{}/generer"


def _facture(numero):
    return next(f for f in lire_factures() if f["numero_facture"] == numero)


def test_generer_041_ecrit_xml_et_pdf_dans_la_sortie_de_test(client, sortie):
    reponse = poster(client, URL.format("F2026-041"), json={"vendeur_prive": False})
    donnees = reponse.get_json()
    assert reponse.status_code == 200
    assert donnees["ok"] is True
    assert donnees["xml"] == "F2026-041.xml"
    assert donnees["pdf"] == "F2026-041.pdf"
    assert re.fullmatch(r"\d{2}/\d{2}/\d{4} \d{2}:\d{2}", donnees["genere_le"])
    assert (sortie / "F2026-041.xml").read_bytes() == generer_xml.generer_xml(_facture("F2026-041"))
    assert (sortie / "F2026-041.pdf").read_bytes().startswith(b"%PDF")
    assert sorted(p.name for p in sortie.iterdir()) == ["F2026-041.pdf", "F2026-041.xml"]


@pytest.mark.parametrize("numero", ["F2026-042", "F2026-044"] + FRANCHISE)
def test_generer_les_autres_factures_conformes(client, sortie, numero):
    reponse = poster(client, URL.format(numero), json={"vendeur_prive": False})
    assert reponse.status_code == 200
    assert reponse.get_json()["ok"] is True
    assert sorted(p.name for p in sortie.iterdir()) == [f"{numero}.pdf", f"{numero}.xml"]


def test_generer_043_est_refusee_en_422_avec_les_anomalies_traduites(client, sortie):
    reponse = poster(client, URL.format("F2026-043"), json={"vendeur_prive": False})
    donnees = reponse.get_json()
    assert reponse.status_code == 422
    assert donnees["ok"] is False
    assert isinstance(donnees["message"], str) and donnees["message"]
    codes = [a["code"] for a in donnees["anomalies"]]
    assert "acheteur_siren" in codes
    assert any(a["texte"] == "SIREN du client : manquant" for a in donnees["anomalies"])
    assert list(sortie.glob("F2026-043.*")) == []


def test_generer_sans_jeton_csrf_donne_400_et_n_ecrit_rien(client, sortie):
    reponse = poster(client, URL.format("F2026-041"), json={"vendeur_prive": False}, avec_jeton=False)
    assert reponse.status_code == 400
    assert list(sortie.iterdir()) == []


def test_generer_en_get_donne_405_et_n_ecrit_rien(client, sortie):
    assert client.get(URL.format("F2026-041")).status_code == 405
    assert list(sortie.iterdir()) == []


def test_generer_utilise_la_sortie_lue_a_l_appel(client, sortie, tmp_path, monkeypatch):
    """Les chemins ne sont pas figés à l'import : on repointe SORTIE après la création de l'application."""
    client.get("/")
    autre = tmp_path / "autre"
    autre.mkdir()
    monkeypatch.setattr(generer_xml, "SORTIE", autre)
    import creer_facturx
    monkeypatch.setattr(creer_facturx, "SORTIE", autre)
    assert poster(client, URL.format("F2026-041"), json={"vendeur_prive": False}).status_code == 200
    assert sorted(p.name for p in autre.iterdir()) == ["F2026-041.pdf", "F2026-041.xml"]
    assert list(sortie.iterdir()) == []


# --- Fichiers : aperçu et téléchargement ---------------------------------------------------------------------------------

def _generer_041(client, sortie):
    assert poster(client, URL.format("F2026-041"), json={"vendeur_prive": False}).status_code == 200
    return sortie


def test_pdf_en_ligne_apres_generation(client, sortie):
    genere = _generer_041(client, sortie)
    reponse = client.get("/factures/F2026-041/pdf")
    assert reponse.status_code == 200
    assert reponse.mimetype == "application/pdf"
    assert reponse.headers["Content-Disposition"].startswith("inline")
    assert reponse.get_data() == (genere / "F2026-041.pdf").read_bytes()


def test_pdf_a_telecharger(client, sortie):
    genere = _generer_041(client, sortie)
    reponse = client.get("/factures/F2026-041/pdf?telecharger=1")
    assert reponse.status_code == 200
    assert reponse.headers["Content-Disposition"].startswith("attachment")
    assert "F2026-041.pdf" in reponse.headers["Content-Disposition"]
    assert reponse.get_data() == (genere / "F2026-041.pdf").read_bytes()


def test_xml_a_telecharger(client, sortie):
    genere = _generer_041(client, sortie)
    reponse = client.get("/factures/F2026-041/xml")
    assert reponse.status_code == 200
    assert reponse.headers["Content-Disposition"].startswith("attachment")
    assert "F2026-041.xml" in reponse.headers["Content-Disposition"]
    assert reponse.get_data() == (genere / "F2026-041.xml").read_bytes()


@pytest.mark.parametrize("fin", ["pdf", "xml", "pdf?telecharger=1"])
def test_fichier_absent_donne_404_sans_rien_generer(client, sortie, fin):
    reponse = client.get(f"/factures/F2026-044/{fin}")
    assert reponse.status_code == 404
    assert "Générez d'abord la facture" in normaliser(reponse.get_data(as_text=True))
    assert list(sortie.iterdir()) == []


@pytest.mark.parametrize("fin", ["pdf", "xml"])
def test_facture_inconnue_donne_404_sur_les_fichiers(client, sortie, fin):
    assert client.get(f"/factures/F2026-999/{fin}").status_code == 404


def test_un_lien_symbolique_hors_de_la_sortie_est_refuse(client, sortie, tmp_path):
    secret = tmp_path / "hors" / "secret.pdf"
    secret.parent.mkdir()
    secret.write_bytes(b"%PDF-SECRET_HORS_SORTIE")
    (sortie / "F2026-041.pdf").symlink_to(secret)
    reponse = client.get("/factures/F2026-041/pdf")
    assert reponse.status_code == 404
    assert b"SECRET_HORS_SORTIE" not in reponse.get_data()


def test_les_routes_de_fichiers_ne_generent_rien(client, sortie):
    for fin in ("pdf", "xml"):
        client.get(f"/factures/F2026-041/{fin}")
    assert list(sortie.iterdir()) == []


# --- Retours de relecture (21/10/2026) ----------------------------------------------------------------------------

@pytest.mark.parametrize("etape", ["xml", "pdf"])
def test_exception_inattendue_donne_la_500_generique_sans_son_texte(client, sortie, monkeypatch, etape):
    """Une OSError (et toute exception qui n'est pas une ValueError) ne doit jamais être recopiée dans la réponse."""
    reel = generer_xml.ecrire_facture

    def piege(numero, fabriquer, extension, *args, **kwargs):
        if extension == etape:
            raise OSError("/chemin/secret/F2026-041")
        return reel(numero, fabriquer, extension, *args, **kwargs)

    monkeypatch.setattr(generer_xml, "ecrire_facture", piege)
    reponse = poster(client, URL.format("F2026-041"), json={"vendeur_prive": False})
    corps = reponse.get_data(as_text=True)
    assert reponse.status_code == 500
    assert "/chemin/secret" not in corps and "OSError" not in corps and "Traceback" not in corps
    assert reponse.get_json()["ok"] is False
    assert client.get("/").status_code == 200


def test_une_valueerror_de_generation_reste_un_refus_422(client, sortie, monkeypatch):
    def refus(*args, **kwargs):
        raise ValueError("refus métier")

    monkeypatch.setattr(generer_xml, "ecrire_facture", refus)
    assert poster(client, URL.format("F2026-041"), json={"vendeur_prive": False}).status_code == 422


@pytest.mark.parametrize("corps", [[1], "texte", 42, [], [{"vendeur_prive": True}]])
@pytest.mark.parametrize("url", ["/api/factures/F2026-041/generer", "/api/factures/F2026-041/importer",
                                 "/api/b2brouter/statut", "/api/mode-vendeur"])
def test_corps_json_qui_n_est_pas_un_objet_donne_400_propre(client, sortie, faux_b2b, url, corps):
    journal = faux_b2b()
    reponse = poster(client, url, json=corps)
    assert reponse.status_code == 400
    assert reponse.get_json()["ok"] is False and isinstance(reponse.get_json()["message"], str)
    assert "Traceback" not in reponse.get_data(as_text=True)
    assert journal == [] and list(sortie.iterdir()) == []
