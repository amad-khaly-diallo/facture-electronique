"""Étape 5 : connexion, import, statut et historique du bac à sable B2Brouter (src/interface/, agent dev-interface).

B2Brouter est remplacé par un faux (fixture faux_b2b) : aucun réseau. Contrat des routes choisi par le testeur
(le plan fixe les URL, les corps et les codes ; le reste est écrit ici) :
- JSON d'erreur : {"ok": false, "message": ...} ; anomalies traduites dans "anomalies" ;
- historique : fichier SORTIE/interface/historique.json, liste JSON d'entrées ;
- accueil : lignes de l'historique <tr data-historique data-id="<id>"> avec bouton « Rafraîchir le statut ».
"""
import json
import os
import time
from datetime import datetime

import pytest
import requests

import generer_xml
import lire_tableur
from tests.interface.conftest import (CLE_FACTICE, EMAIL_SENTINELLE, ID_PRECEDENT, PDF_FACTICE, URL_IMPORT,
                                      FausseReponse, historique_de, normaliser, page, poster, poser_pdf,
                                      reponse_comptes, texte_page)

PING = "/api/b2brouter/ping"
STATUT = "/api/b2brouter/statut"
IMPORTER = "/api/factures/{}/importer"
CORPS = {"vendeur_prive": False, "confirmer_doublon": False}
INTERDITS_PARTOUT = (CLE_FACTICE,)


def _sans_cle(reponse):
    corps = reponse.get_data(as_text=True)
    assert CLE_FACTICE not in corps
    return corps


def _reponse_import(identifiant=1, state="new", error_message=None):
    invoice = {"id": identifiant, "state": state}
    if error_message is not None:
        invoice["error_message"] = error_message
    return FausseReponse(201, {"invoice": invoice})


@pytest.fixture
def pret(client, sortie, tableur_copie, faux_b2b):
    """Contexte d'import : sortie de test, tableur copié (ancien), faux B2Brouter. Rend un petit objet."""
    class Contexte:
        pass

    c = Contexte()
    c.client, c.sortie, c.tableur, c.faux = client, sortie, tableur_copie, faux_b2b
    return c


def _importer(contexte, numero="F2026-041", corps=None):
    return poster(contexte.client, IMPORTER.format(numero), json=CORPS if corps is None else corps)


# --- Connexion -----------------------------------------------------------------------------------------------------

def test_ping_compte_trouve(client, faux_b2b):
    journal = faux_b2b(get=reponse_comptes((274804,)))
    reponse = poster(client, PING)
    donnees = reponse.get_json()
    assert reponse.status_code == 200
    assert donnees["ok"] is True
    assert "OK" in donnees["message"] and "compte trouvé" in donnees["message"]
    assert len(journal) == 1 and journal[0]["url"].endswith("/accounts")
    corps = _sans_cle(reponse)
    for interdit in (EMAIL_SENTINELLE, "ADRESSE_SENTINELLE_42", '"name"', "Nom Sentinelle"):
        assert interdit not in corps


def test_ping_compte_non_trouve(client, faux_b2b):
    faux_b2b(get=reponse_comptes((1,)))
    donnees = poster(client, PING).get_json()
    assert donnees.get("compte_trouve") is False
    assert "compte" in donnees["message"]


def test_ping_refuse_401_avec_le_code_http(client, faux_b2b):
    faux_b2b(get=FausseReponse(401, {}, texte=CLE_FACTICE))
    reponse = poster(client, PING)
    donnees = reponse.get_json()
    assert donnees["ok"] is False
    assert "Refusée" in donnees["message"] and "401" in donnees["message"]
    _sans_cle(reponse)


def test_ping_avec_une_cle_de_production_ne_fait_aucun_appel_et_le_serveur_reste_debout(client, faux_b2b, monkeypatch):
    import envoyer_b2brouter as api

    journal = faux_b2b(get=reponse_comptes((274804,)))
    monkeypatch.setattr(api, "CLE", "prod_abc")
    reponse = poster(client, PING)
    donnees = reponse.get_json()
    assert reponse.status_code == 200
    assert donnees["ok"] is False
    assert "production" in donnees["message"]
    assert journal == []
    assert client.get("/").status_code == 200


def test_ping_erreur_reseau_message_sans_la_cle(client, faux_b2b):
    faux_b2b(get=requests.Timeout("délai " + CLE_FACTICE))
    reponse = poster(client, PING)
    assert reponse.status_code in (200, 502, 503)
    assert reponse.get_json()["ok"] is False
    _sans_cle(reponse)


def test_ping_sans_jeton_donne_400_sans_appel(client, faux_b2b):
    journal = faux_b2b(get=reponse_comptes())
    assert poster(client, PING, avec_jeton=False).status_code == 400
    assert journal == []


def test_ping_en_get_donne_405_sans_appel(client, faux_b2b):
    journal = faux_b2b(get=reponse_comptes())
    assert client.get(PING).status_code == 405
    assert journal == []


# --- Import ------------------------------------------------------------------------------------------------------------

def test_import_041_envoie_le_pdf_de_la_sortie_et_jamais_l_envoi_reel(pret):
    poser_pdf(pret.sortie / "F2026-041.pdf", pret.tableur)
    journal = pret.faux(post=_reponse_import())
    reponse = _importer(pret)
    donnees = reponse.get_json()
    assert reponse.status_code == 200
    assert donnees["id"] == 1 and donnees["state"] == "new" and donnees["error_message"] is None
    assert len(journal) == 1
    assert journal[0]["methode"] == "post" and journal[0]["url"] == URL_IMPORT
    assert journal[0]["params"] == {"send_after_import": "false", "issued": "true"}
    assert journal[0]["data"] == PDF_FACTICE
    _sans_cle(reponse)


@pytest.mark.parametrize("corps", [
    {"envoyer": True, "send_after_import": "true", "vendeur_prive": False},
    {"issue_after_import": True, "issued": "false", "params": {"send_after_import": "true"}},
    {"vendeur_prive": False, "confirmer_doublon": False, "format": "xml", "send_after_import": True},
])
def test_aucun_champ_du_corps_n_est_relaye_vers_les_parametres(pret, corps):
    poser_pdf(pret.sortie / "F2026-041.pdf", pret.tableur)
    journal = pret.faux(post=_reponse_import())
    assert _importer(pret, corps=corps).status_code == 200
    assert journal[0]["params"] == {"send_after_import": "false", "issued": "true"}
    assert journal[0]["data"] == PDF_FACTICE


def test_import_043_est_refuse_en_422_sans_appel(pret):
    poser_pdf(pret.sortie / "F2026-043.pdf", pret.tableur)
    journal = pret.faux(post=_reponse_import())
    reponse = _importer(pret, "F2026-043")
    assert reponse.status_code == 422
    assert "acheteur_siren" in [a["code"] for a in reponse.get_json()["anomalies"]]
    assert journal == []


def test_import_sans_pdf_donne_409_generez_d_abord(pret):
    journal = pret.faux(post=_reponse_import())
    reponse = _importer(pret)
    assert reponse.status_code == 409
    assert "Générez d'abord" in normaliser(reponse.get_json()["message"])
    assert journal == []


def test_import_d_un_pdf_plus_ancien_que_le_tableur_donne_409(pret):
    poser_pdf(pret.sortie / "F2026-041.pdf", pret.tableur, plus_recent=False)
    journal = pret.faux(post=_reponse_import())
    reponse = _importer(pret)
    assert reponse.status_code == 409
    assert "plus ancien que le tableur" in normaliser(reponse.get_json()["message"])
    assert "Générer" in reponse.get_json()["message"]
    assert journal == []


def test_import_utilise_le_dossier_de_sortie_de_l_interface_pas_celui_de_la_ligne_de_commande(pret):
    """Le plan ne lit que generer_xml.SORTIE : envoyer_b2brouter.SORTIE (output/ réel) n'est pas repointé ici."""
    import envoyer_b2brouter as api

    assert api.SORTIE != pret.sortie
    poser_pdf(pret.sortie / "F2026-042.pdf", pret.tableur, contenu=b"%PDF-1.7 de la sortie de test")
    journal = pret.faux(post=_reponse_import())
    assert _importer(pret, "F2026-042").status_code == 200
    assert journal[0]["data"] == b"%PDF-1.7 de la sortie de test"


def test_import_sans_jeton_donne_400_sans_appel(pret):
    poser_pdf(pret.sortie / "F2026-041.pdf", pret.tableur)
    journal = pret.faux(post=_reponse_import())
    assert poster(pret.client, IMPORTER.format("F2026-041"), json=CORPS, avec_jeton=False).status_code == 400
    assert journal == []


def test_import_en_get_donne_405(pret):
    journal = pret.faux(post=_reponse_import())
    assert pret.client.get(IMPORTER.format("F2026-041")).status_code == 405
    assert journal == []


def test_import_numero_invalide_donne_404(pret):
    poser_pdf(pret.sortie / "F2026-041.pdf", pret.tableur)
    journal = pret.faux(post=_reponse_import())
    assert _importer(pret, "F2026-041").status_code == 200, "la route existe pour un numéro valide"
    assert len(journal) == 1
    assert _importer(pret, "F2026-999").status_code == 404
    assert poster(pret.client, "/api/factures/F2026%2F041/importer", json=CORPS).status_code == 404
    assert len(journal) == 1


def test_import_state_error_donne_200_avec_le_message_et_l_historique(pret):
    poser_pdf(pret.sortie / "F2026-041.pdf", pret.tableur)
    pret.faux(post=_reponse_import(7, "error", "format inconnu"))
    reponse = _importer(pret)
    donnees = reponse.get_json()
    assert reponse.status_code == 200
    assert donnees["state"] == "error" and donnees["error_message"] == "format inconnu"
    assert [e["state"] for e in historique_de(pret.sortie)] == ["error"]
    assert "format inconnu" not in (pret.sortie / "interface" / "historique.json").read_text(encoding="utf-8")


def test_refus_422_de_b2brouter_donne_502_sans_donnee_sensible(pret):
    poser_pdf(pret.sortie / "F2026-041.pdf", pret.tableur)
    texte = (f"... do not belong to your companies (FR69993346949) {CLE_FACTICE} contact@exemple.invalid "
             "993346949")
    journal = pret.faux(post=FausseReponse(422, {}, texte=texte))
    reponse = _importer(pret)
    assert reponse.status_code == 502
    message = reponse.get_json()["message"]
    assert "422" in message
    for interdit in ("FR69993346949", "993346949", CLE_FACTICE, "contact@exemple.invalid"):
        assert interdit not in reponse.get_data(as_text=True)
    assert len(journal) == 1
    assert historique_de(pret.sortie) == [], "un import refusé n'entre pas dans l'historique"


def test_erreur_reseau_a_l_import_donne_502_sans_la_cle(pret):
    poser_pdf(pret.sortie / "F2026-041.pdf", pret.tableur)
    pret.faux(post=requests.Timeout("délai " + CLE_FACTICE))
    reponse = _importer(pret)
    assert reponse.status_code == 502
    _sans_cle(reponse)
    assert pret.client.get("/").status_code == 200


def test_cle_de_production_a_l_import_donne_un_message_sans_appel_et_le_serveur_reste_debout(pret, monkeypatch):
    import envoyer_b2brouter as api

    poser_pdf(pret.sortie / "F2026-041.pdf", pret.tableur)
    journal = pret.faux(post=_reponse_import())
    monkeypatch.setattr(api, "CLE", "prod_abc")
    reponse = _importer(pret)
    assert reponse.status_code in (200, 422, 502, 503)
    assert reponse.get_json()["ok"] is False
    assert journal == []
    assert pret.client.get("/").status_code == 200


# --- Doublon -----------------------------------------------------------------------------------------------------------

def test_second_import_du_meme_numero_demande_confirmation(pret):
    poser_pdf(pret.sortie / "F2026-041.pdf", pret.tableur)
    journal = pret.faux(post=_reponse_import(ID_PRECEDENT))
    assert _importer(pret).status_code == 200
    reponse = _importer(pret)
    assert reponse.status_code == 409
    assert str(ID_PRECEDENT) in reponse.get_json()["message"]
    assert datetime.now().strftime("%d/%m/%Y") in reponse.get_json()["message"], "la date du précédent import"
    assert len(journal) == 1


def test_second_import_confirme_part_et_s_ajoute_a_l_historique(pret):
    poser_pdf(pret.sortie / "F2026-041.pdf", pret.tableur)
    journal = pret.faux(post=[_reponse_import(ID_PRECEDENT), _reponse_import(ID_PRECEDENT + 1)])
    _importer(pret)
    reponse = _importer(pret, corps={"vendeur_prive": False, "confirmer_doublon": True})
    assert reponse.status_code == 200 and reponse.get_json()["id"] == ID_PRECEDENT + 1
    assert len(journal) == 2
    assert [str(e["id"]) for e in historique_de(pret.sortie)] == [str(ID_PRECEDENT), str(ID_PRECEDENT + 1)]


def test_un_import_en_erreur_n_est_pas_un_doublon(pret):
    poser_pdf(pret.sortie / "F2026-041.pdf", pret.tableur)
    journal = pret.faux(post=[_reponse_import(5, "error", "format inconnu"), _reponse_import(6)])
    _importer(pret)
    assert _importer(pret).status_code == 200
    assert len(journal) == 2


def test_un_autre_numero_n_est_pas_un_doublon(pret):
    poser_pdf(pret.sortie / "F2026-041.pdf", pret.tableur)
    poser_pdf(pret.sortie / "F2026-042.pdf", pret.tableur)
    journal = pret.faux(post=_reponse_import(ID_PRECEDENT))
    _importer(pret, "F2026-041")
    assert _importer(pret, "F2026-042").status_code == 200
    assert len(journal) == 2


# --- Statut ----------------------------------------------------------------------------------------------------------------

def test_statut_lit_la_facture_et_rend_son_etat(client, faux_b2b):
    journal = faux_b2b(get=FausseReponse(200, {"invoice": {"id": 1, "state": "new"}}))
    reponse = poster(client, STATUT, json={"id": "1"})
    assert reponse.status_code == 200
    assert reponse.get_json()["id"] == "1" and reponse.get_json()["state"] == "new"
    assert len(journal) == 1 and journal[0]["methode"] == "get"
    assert journal[0]["url"] == "https://api-staging.b2brouter.net/invoices/1"
    _sans_cle(reponse)


@pytest.mark.parametrize("identifiant", ["1/../accounts", "", -1, 0, "abc", None, "1 2", "../1", 1.5, True])
def test_statut_identifiant_invalide_donne_422_sans_appel(client, faux_b2b, identifiant):
    journal = faux_b2b()
    assert poster(client, STATUT, json={"id": identifiant}).status_code == 422
    assert journal == []


def test_statut_sans_id_donne_422(client, faux_b2b):
    journal = faux_b2b()
    assert poster(client, STATUT, json={}).status_code == 422
    assert journal == []


def test_statut_refus_http_donne_502_masque(client, faux_b2b):
    faux_b2b(get=FausseReponse(404, {}, texte="introuvable FR69993346949 " + CLE_FACTICE))
    reponse = poster(client, STATUT, json={"id": "1"})
    assert reponse.status_code == 502
    assert "404" in reponse.get_json()["message"]
    assert "FR69993346949" not in reponse.get_data(as_text=True)
    _sans_cle(reponse)


def test_statut_sans_jeton_donne_400_sans_appel(client, faux_b2b):
    journal = faux_b2b()
    assert poster(client, STATUT, json={"id": "1"}, avec_jeton=False).status_code == 400
    assert journal == []


def test_statut_en_get_donne_405(client):
    assert client.get(STATUT).status_code == 405


# --- Historique ------------------------------------------------------------------------------------------------------------------

def test_historique_apres_un_import_reussi(pret):
    poser_pdf(pret.sortie / "F2026-041.pdf", pret.tableur)
    pret.faux(post=_reponse_import())
    avant = time.time()
    _importer(pret)
    fichier = pret.sortie / "interface" / "historique.json"
    assert fichier.exists()
    entrees = json.loads(fichier.read_text(encoding="utf-8"))
    assert isinstance(entrees, list) and len(entrees) == 1
    entree = entrees[0]
    assert {"numero", "date", "format", "vendeur_prive", "id", "state"} <= set(entree)
    assert set(entree) <= {"numero", "date", "format", "vendeur_prive", "id", "state", "state_relu_le"}
    assert entree["numero"] == "F2026-041" and entree["format"] == "pdf"
    assert entree["vendeur_prive"] is False and str(entree["id"]) == "1" and entree["state"] == "new"
    assert abs(datetime.fromisoformat(entree["date"]).timestamp() - avant) < 60


def test_historique_ne_contient_aucune_donnee_d_identite(pret):
    poser_pdf(pret.sortie / "F2026-042.pdf", pret.tableur)
    pret.faux(post=_reponse_import())
    _importer(pret, "F2026-042")
    contenu = (pret.sortie / "interface" / "historique.json").read_text(encoding="utf-8")
    for interdit in ("Boulangerie", "902118769", "Atelier", "812345676", "rue", CLE_FACTICE):
        assert interdit not in contenu


def test_statut_met_a_jour_l_entree_de_cet_id(pret):
    poser_pdf(pret.sortie / "F2026-041.pdf", pret.tableur)
    pret.faux(post=_reponse_import(), get=FausseReponse(200, {"invoice": {"id": 1, "state": "accepted"}}))
    _importer(pret)
    assert poster(pret.client, STATUT, json={"id": "1"}).status_code == 200
    entree = historique_de(pret.sortie)[0]
    assert entree["state"] == "accepted"
    datetime.fromisoformat(entree["state_relu_le"])


def test_statut_d_un_id_inconnu_de_l_historique_ne_cree_pas_d_entree(pret):
    pret.faux(get=FausseReponse(200, {"invoice": {"id": 99, "state": "new"}}))
    assert poster(pret.client, STATUT, json={"id": "99"}).status_code == 200
    assert historique_de(pret.sortie) == []


def test_ecriture_atomique_par_remplacement_et_sans_fichier_temporaire(pret, monkeypatch):
    poser_pdf(pret.sortie / "F2026-041.pdf", pret.tableur)
    pret.faux(post=_reponse_import())
    remplacements = []
    reel = os.replace

    def espion(source, destination, *args, **kwargs):
        remplacements.append(str(destination))
        return reel(source, destination, *args, **kwargs)

    monkeypatch.setattr(os, "replace", espion)
    _importer(pret)
    assert any(d.endswith("historique.json") for d in remplacements)
    assert [p.name for p in (pret.sortie / "interface").iterdir()] == ["historique.json"]


def test_accueil_affiche_l_historique_avec_un_bouton_par_ligne(pret):
    poser_pdf(pret.sortie / "F2026-041.pdf", pret.tableur)
    pret.faux(post=_reponse_import(ID_PRECEDENT))
    _importer(pret)
    reponse = pret.client.get("/")
    lignes = page(reponse).xpath("//tr[@data-historique]")
    assert len(lignes) == 1
    assert lignes[0].get("data-id") == str(ID_PRECEDENT)
    texte = normaliser(lignes[0].text_content())
    assert "F2026-041" in texte and "new" in texte
    assert "Rafraîchir le statut" in texte
    assert lignes[0].xpath(".//*[@data-etat]") == [], "une ligne d'historique n'est pas une facture de la liste"


@pytest.mark.parametrize("contenu", ["{pas du json", "", '{"a": 1}', "[1, 2]", '[{"numero": 3}]'])
def test_historique_illisible_ne_casse_pas_l_accueil(client, sortie, contenu):
    (sortie / "interface").mkdir()
    (sortie / "interface" / "historique.json").write_text(contenu, encoding="utf-8")
    reponse = client.get("/")
    assert reponse.status_code == 200
    assert "Traceback" not in reponse.get_data(as_text=True)
    assert page(reponse).xpath("//tr[@data-historique]") == []


def test_historique_illisible_affiche_un_message(client, sortie):
    (sortie / "interface").mkdir()
    (sortie / "interface" / "historique.json").write_text("{pas du json", encoding="utf-8")
    assert "illisible" in texte_page(client.get("/")).lower()


def test_historique_absent_n_est_pas_une_erreur(client, sortie):
    reponse = client.get("/")
    assert reponse.status_code == 200 and "illisible" not in texte_page(reponse).lower()


def test_import_apres_un_historique_illisible_repart_d_un_historique_neuf(pret):
    (pret.sortie / "interface").mkdir()
    (pret.sortie / "interface" / "historique.json").write_text("{pas du json", encoding="utf-8")
    poser_pdf(pret.sortie / "F2026-041.pdf", pret.tableur)
    pret.faux(post=_reponse_import())
    assert _importer(pret).status_code == 200
    assert len(historique_de(pret.sortie)) == 1


# --- Page d'accueil et code de l'interface -------------------------------------------------------------------------------------

def test_accueil_propose_de_tester_la_connexion(client):
    assert "Tester la connexion" in texte_page(client.get("/"))


def test_detail_importer_est_actif_quand_le_pdf_existe(client, sortie, factures):
    from tests.interface.conftest import generer_fichiers

    boutons = lambda r: [b for b in page(r).xpath("//button") if "Importer" in normaliser(b.text_content())]
    assert boutons(client.get("/factures/F2026-041"))[0].get("disabled") is not None
    generer_fichiers("F2026-041", sortie, factures)
    assert boutons(client.get("/factures/F2026-041"))[0].get("disabled") is None


def test_aucun_envoi_reel_dans_le_code_de_l_interface():
    from tests.aide_vendeur_prive import DEPOT

    fichiers = [p for p in (DEPOT / "src" / "interface").rglob("*") if p.is_file() and p.suffix in
                (".py", ".js", ".html", ".css", ".command")]
    assert fichiers
    for fichier in fichiers:
        contenu = fichier.read_text(encoding="utf-8")
        for interdit in ("send_after_import", "issue_after_import", "envoyer=True"):
            assert interdit not in contenu, (fichier.name, interdit)


def test_aucun_corps_de_reponse_ne_contient_la_cle(pret):
    poser_pdf(pret.sortie / "F2026-041.pdf", pret.tableur)
    pret.faux(post=_reponse_import(), get=reponse_comptes((274804,)))
    for reponse in (poster(pret.client, PING), _importer(pret), pret.client.get("/"),
                    pret.client.get("/factures/F2026-041")):
        assert reponse.status_code == 200
        assert CLE_FACTICE not in reponse.get_data(as_text=True)
