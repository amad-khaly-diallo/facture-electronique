"""Corrections de la relecture des étapes 5 à 7 (21/10/2026) — src/interface/, agent dev-interface.

Désaccord de mode, bombes zip, requêtes simultanées, droits du dossier privé, message « le XML reste »,
messages B2Brouter en français clair.
"""
import os
import threading
import time
import zipfile
from datetime import datetime
from io import BytesIO

import pytest

import creer_facturx
import lire_tableur
from tests.aide_vendeur_prive import NOM_SENTINELLE, SENTINELLES, faux_vendeur
from tests.interface.conftest import (CLE_FACTICE, ID_PRECEDENT, FausseReponse, historique_de, isoler_vendeur,
                                      jeton, normaliser, poser_pdf, poster)
from tests.interface.test_vendeur_reel import (CORPS_REEL, URL_GENERER, URL_IMPORTER, _generer_reel, _mode_reel,
                                               _reel_pret)

URL_FICTIF = "/api/factures/F2026-041/{}"
CORPS_FICTIF = {"vendeur_prive": False, "confirmer_doublon": False}


# --- 1. Désaccord de mode ----------------------------------------------------------------------------------------------

def test_generer_en_mode_reel_avec_un_corps_fictif_explicite_donne_409_sans_rien_ecrire(client, monkeypatch, tmp_path, sortie):
    _mode_reel(client, monkeypatch, tmp_path)
    reponse = poster(client, URL_GENERER, json={"vendeur_prive": False})
    assert reponse.status_code == 409
    assert "Le mode a changé" in normaliser(reponse.get_json()["message"])
    assert "rechargez la page" in normaliser(reponse.get_json()["message"]).lower()
    assert list(sortie.rglob("*")) == []


def test_importer_en_mode_reel_avec_un_corps_fictif_explicite_donne_409_sans_appel(client, monkeypatch, tmp_path,
                                                                                   sortie, tableur_copie, faux_b2b):
    reel_pret = _reel_pret(client, monkeypatch, tmp_path, sortie, tableur_copie, faux_b2b)
    journal = reel_pret.faux(post=FausseReponse(201, {"invoice": {"id": 12, "state": "new"}}))
    reponse = poster(client, URL_IMPORTER, json={"vendeur_prive": False, "confirmer_doublon": False})
    assert reponse.status_code == 409
    assert "Le mode a changé" in normaliser(reponse.get_json()["message"])
    assert journal == []
    assert historique_de(sortie) == []


def test_corps_sans_la_cle_vendeur_prive_suit_la_session_en_mode_reel(client, monkeypatch, tmp_path, sortie):
    """Garde : seul un désaccord EXPLICITE est refusé ; sans la clé, la session décide."""
    _mode_reel(client, monkeypatch, tmp_path)
    assert poster(client, URL_GENERER, json={}).status_code == 200
    assert (sortie / "prive" / "F2026-045.pdf").exists()


def test_generer_en_mode_fictif_avec_un_corps_fictif_reste_normal(client, sortie):
    """Garde : pas de désaccord, pas de 409."""
    assert poster(client, URL_FICTIF.format("generer"), json={"vendeur_prive": False}).status_code == 200


def test_corps_reel_sans_session_active_reste_403(client, monkeypatch, tmp_path, sortie):
    isoler_vendeur(monkeypatch, tmp_path, ecrire=True)
    assert poster(client, URL_GENERER, json={"vendeur_prive": True}).status_code == 403
    assert list(sortie.rglob("*")) == []


# --- 2. Bombes zip au dépôt de tableur ------------------------------------------------------------------------------------

def _zip_de_zeros(chemin, entrees: int, octets_par_entree: int):
    with zipfile.ZipFile(chemin, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for i in range(entrees):
            archive.writestr(f"xl/morceau{i}.xml", bytes(octets_par_entree))
    return chemin


def _zip_de_nombreuses_entrees(chemin, entrees: int):
    with zipfile.ZipFile(chemin, "w", zipfile.ZIP_STORED) as archive:
        for i in range(entrees):
            archive.writestr(f"xl/e{i}.xml", b"x")
    return chemin


def _deposer(client, chemin):
    return client.post("/tableur/controler", data={"tableur": (BytesIO(chemin.read_bytes()), "bombe.xlsx")},
                       content_type="multipart/form-data", headers={"X-CSRFToken": jeton(client)})


@pytest.fixture
def lecture_interdite(monkeypatch):
    """Espion : lire_factures ne doit pas lire le fichier déposé (la lecture du vrai tableur, pour les pages,
    reste permise). Rend la liste des lectures de fichiers déposés."""
    appels = []
    reel = lire_tableur.lire_factures

    def espion(chemin=None, *args, **kwargs):
        if chemin is None or chemin == lire_tableur.TABLEUR:
            return reel(*([] if chemin is None else [chemin]), *args, **kwargs)
        appels.append(chemin)
        raise AssertionError("lire_factures ne doit pas être appelé pour un zip refusé")

    monkeypatch.setattr(lire_tableur, "lire_factures", espion)
    return appels


@pytest.mark.parametrize("entrees, octets", [(1, 51 * 1024 * 1024), (6, 9 * 1024 * 1024)],
                         ids=["une_entree_de_51_Mo", "six_entrees_de_9_Mo_soit_54_Mo"])
def test_zip_dont_la_taille_decompressee_depasse_50_mo_est_refuse(client, tmp_path, lecture_interdite, entrees, octets):
    bombe = _zip_de_zeros(tmp_path / "bombe.xlsx", entrees, octets)
    assert bombe.stat().st_size < 5 * 1024 * 1024, "le zip doit passer la limite des 5 Mo compressés"
    reponse = _deposer(client, bombe)
    assert reponse.status_code in (400, 413, 422)
    corps = reponse.get_data(as_text=True)
    assert "tableur" in normaliser(corps).lower()
    assert "Traceback" not in corps
    assert lecture_interdite == []


def test_zip_de_plus_de_1000_entrees_est_refuse(client, tmp_path, lecture_interdite):
    bombe = _zip_de_nombreuses_entrees(tmp_path / "beaucoup.xlsx", 1001)
    assert bombe.stat().st_size < 5 * 1024 * 1024
    reponse = _deposer(client, bombe)
    assert reponse.status_code in (400, 413, 422)
    assert "tableur" in normaliser(reponse.get_data(as_text=True)).lower()
    assert lecture_interdite == []


def test_un_zip_raisonnable_n_est_pas_refuse_par_les_limites(client, tmp_path, monkeypatch):
    """Garde : 10 entrées de 1 Ko passent les limites ; c'est lire_factures qui décide ensuite."""
    appels = []
    reel = lire_tableur.lire_factures

    def espion(chemin=None, *args, **kwargs):
        if chemin is None or chemin == lire_tableur.TABLEUR:
            return reel(*([] if chemin is None else [chemin]), *args, **kwargs)
        appels.append(chemin)
        return []

    monkeypatch.setattr(lire_tableur, "lire_factures", espion)
    petit = _zip_de_zeros(tmp_path / "petit.xlsx", 10, 1024)
    assert _deposer(client, petit).status_code == 200
    assert len(appels) == 1


# --- 3. Requêtes simultanées --------------------------------------------------------------------------------------------------

def test_deux_imports_simultanes_du_meme_numero_un_seul_appel_b2brouter(client, sortie, tableur_copie, cle_test,
                                                                       monkeypatch):
    import requests

    poser_pdf(sortie / "F2026-041.pdf", tableur_copie)
    appels = []
    verrou = threading.Lock()

    def post_lent(url, **kwargs):
        with verrou:
            appels.append(url)
        time.sleep(0.5)  # élargit la fenêtre : le second import arrive pendant le premier
        return FausseReponse(201, {"invoice": {"id": ID_PRECEDENT, "state": "new"}})

    monkeypatch.setattr(requests, "post", post_lent)
    clients = [client.app.test_client(), client.app.test_client()]
    jetons = [jeton(c) for c in clients]
    barriere = threading.Barrier(2)
    reponses = [None, None]

    def lancer(i):
        barriere.wait()
        reponses[i] = clients[i].post("/api/factures/F2026-041/importer", json=CORPS_FICTIF,
                                      headers={"X-CSRFToken": jetons[i]})

    fils = [threading.Thread(target=lancer, args=(i,)) for i in range(2)]
    for f in fils:
        f.start()
    for f in fils:
        f.join(timeout=30)
    assert sorted(r.status_code for r in reponses) == [200, 409]
    assert len(appels) == 1, "un seul appel B2Brouter doit partir"
    perdante = next(r for r in reponses if r.status_code == 409)
    assert perdante.get_json().get("doublon") is True or str(ID_PRECEDENT) in perdante.get_json()["message"] \
        or "importé" in perdante.get_json()["message"]
    assert len(historique_de(sortie)) == 1


def test_ecritures_concurrentes_de_l_historique_ne_perdent_aucune_entree(sortie, monkeypatch):
    from interface import historique

    reel = os.replace

    def replace_lent(source, destination, *args, **kwargs):
        time.sleep(0.02)  # élargit la fenêtre entre la lecture et l'écriture
        return reel(source, destination, *args, **kwargs)

    monkeypatch.setattr(os, "replace", replace_lent)
    nombre = 16
    barriere = threading.Barrier(nombre)
    erreurs = []

    def ajouter(i):
        try:
            barriere.wait()
            historique.ajouter_import(f"F2026-{i:03d}", False, 1000 + i, "new")
        except Exception as erreur:  # pragma: no cover
            erreurs.append(erreur)

    fils = [threading.Thread(target=ajouter, args=(i,)) for i in range(nombre)]
    for f in fils:
        f.start()
    for f in fils:
        f.join(timeout=60)
    assert erreurs == []
    entrees = historique_de(sortie)
    assert sorted(str(e["id"]) for e in entrees) == sorted(str(1000 + i) for i in range(nombre))
    assert [p.name for p in (sortie / "interface").iterdir()] == ["historique.json"]


# --- 5. Droits du dossier privé -------------------------------------------------------------------------------------------------

def test_le_formulaire_cree_le_dossier_prive_en_0700(client, monkeypatch, tmp_path):
    import stat

    vendeur = isoler_vendeur(monkeypatch, tmp_path)
    assert not vendeur.dossier.exists()
    reponse = client.post("/vendeur", data={**faux_vendeur(), "csrf_token": jeton(client)})
    assert reponse.status_code == 200
    assert stat.S_IMODE(vendeur.dossier.stat().st_mode) == 0o700
    assert stat.S_IMODE(vendeur.fichier.stat().st_mode) == 0o600


# --- 6. PDF qui échoue après le XML -----------------------------------------------------------------------------------------------

def test_pdf_refuse_apres_le_xml_le_message_dit_que_le_xml_reste(client, sortie, monkeypatch):
    def echec(facture):
        raise ValueError("mise en page impossible")

    monkeypatch.setattr(creer_facturx, "creer_facturx", echec)
    reponse = poster(client, URL_FICTIF.format("generer"), json=CORPS_FICTIF)
    donnees = reponse.get_json()
    assert reponse.status_code == 422 and donnees["ok"] is False
    assert (sortie / "F2026-041.xml").exists() and not (sortie / "F2026-041.pdf").exists()
    message = normaliser(donnees["message"])
    assert "XML" in message
    assert any(mot in message for mot in ("reste", "est écrit", "conservé", "sur le disque")), message


# --- 7. Messages de B2Brouter en français clair ------------------------------------------------------------------------------------

SECRETS_B2B = "FR69993346949 993346949 contact@exemple.invalid " + CLE_FACTICE


def _importer_refuse(pret, texte):
    poser_pdf(pret.sortie / "F2026-041.pdf", pret.tableur)
    pret.faux(post=FausseReponse(422, {}, texte=texte))
    return poster(pret.client, URL_FICTIF.format("importer"), json=CORPS_FICTIF)


@pytest.fixture
def pret(client, sortie, tableur_copie, faux_b2b):
    class Contexte:
        pass

    c = Contexte()
    c.client, c.sortie, c.tableur, c.faux = client, sortie, tableur_copie, faux_b2b
    return c


@pytest.mark.parametrize("texte", [
    '{"errors":{"number":["Number has already been taken"]}} ' + SECRETS_B2B,
    "Number has already been taken",
])
def test_numero_deja_pris_est_explique_en_francais(pret, texte):
    reponse = _importer_refuse(pret, texte)
    message = reponse.get_json()["message"]
    assert "Ce numéro de facture a déjà été importé dans B2Brouter" in message
    assert "422" in message
    corps = reponse.get_data(as_text=True)
    for secret in ("FR69993346949", "993346949", "contact@exemple.invalid", CLE_FACTICE):
        assert secret not in corps


@pytest.mark.parametrize("texte", [
    "Companies FR59902118769 - FR19812345676 of the invoice do not belong to your companies (FR69993346949) "
    + SECRETS_B2B,
    "do not belong to your companies",
])
def test_societes_hors_compte_est_explique_en_francais(pret, texte):
    reponse = _importer_refuse(pret, texte)
    message = reponse.get_json()["message"]
    assert ("Le vendeur ou le client de cette facture n'est pas l'entreprise de votre compte B2Brouter"
            in message)
    assert "422" in message
    corps = reponse.get_data(as_text=True)
    for secret in ("FR69993346949", "FR59902118769", "FR19812345676", "993346949", "contact@exemple.invalid",
                   CLE_FACTICE):
        assert secret not in corps


def test_en_mode_fictif_le_detail_brut_est_present_et_masque(pret):
    reponse = _importer_refuse(pret, "Number has already been taken " + SECRETS_B2B)
    donnees = reponse.get_json()
    assert "detail" in donnees
    detail = donnees["detail"]
    assert isinstance(detail, str) and "Number has already been taken" in detail
    for secret in ("FR69993346949", "993346949", "contact@exemple.invalid", CLE_FACTICE):
        assert secret not in detail
    assert "Number has already been taken" not in donnees["message"], "le message principal est en français"


def test_en_mode_fictif_le_detail_accompagne_aussi_le_refus_des_societes(pret):
    donnees = _importer_refuse(pret, "do not belong to your companies (FR69993346949)").get_json()
    assert "do not belong to your companies" in donnees["detail"]
    assert "FR69993346949" not in donnees["detail"]


def test_un_autre_refus_garde_son_code_http(pret):
    reponse = _importer_refuse(pret, "autre cause inconnue")
    assert reponse.status_code == 502
    assert "422" in reponse.get_json()["message"]
    assert "Ce numéro de facture a déjà été importé" not in reponse.get_json()["message"]
    assert "n'est pas l'entreprise de votre compte" not in reponse.get_json()["message"]


def test_les_deux_messages_francais_valent_aussi_en_mode_reel(client, monkeypatch, tmp_path, sortie, tableur_copie,
                                                              faux_b2b):
    reel = _reel_pret(client, monkeypatch, tmp_path, sortie, tableur_copie, faux_b2b)
    reel.faux(post=FausseReponse(422, {}, texte="Number has already been taken " + NOM_SENTINELLE))
    reponse = poster(client, URL_IMPORTER, json=CORPS_REEL)
    assert "Ce numéro de facture a déjà été importé dans B2Brouter" in reponse.get_json()["message"]
    assert "detail" not in reponse.get_json(), "en mode vendeur réel, aucun texte brut de B2Brouter"
    for sentinelle in SENTINELLES:
        assert sentinelle not in reponse.get_data(as_text=True)
    assert "Number has already been taken" not in reponse.get_data(as_text=True)


# --- Suggestions de la seconde relecture : mode réel, jamais de texte brut de B2Brouter ---------------------------------

def test_mode_reel_refus_de_cause_inconnue_ne_montre_que_le_code_et_un_message_generique(
        client, monkeypatch, tmp_path, sortie, tableur_copie, faux_b2b):
    reel = _reel_pret(client, monkeypatch, tmp_path, sortie, tableur_copie, faux_b2b)
    reel.faux(post=FausseReponse(422, {}, texte=f"cause étrange pour {NOM_SENTINELLE} rue Inconnue 12"))
    reponse = poster(client, URL_IMPORTER, json=CORPS_REEL)
    donnees = reponse.get_json()
    assert reponse.status_code == 502
    assert "422" in donnees["message"]
    assert "detail" not in donnees
    corps = reponse.get_data(as_text=True)
    for brut in (NOM_SENTINELLE, "Sentinelle", "cause étrange", "rue Inconnue"):
        assert brut not in corps
    assert historique_de(sortie) == []


def test_mode_reel_state_error_n_affiche_pas_le_texte_brut_de_error_message(
        client, monkeypatch, tmp_path, sortie, tableur_copie, faux_b2b):
    reel = _reel_pret(client, monkeypatch, tmp_path, sortie, tableur_copie, faux_b2b)
    reel.faux(post=FausseReponse(201, {"invoice": {"id": 31, "state": "error",
                                                   "error_message": f"format inconnu {NOM_SENTINELLE}"}}))
    reponse = poster(client, URL_IMPORTER, json=CORPS_REEL)
    assert reponse.status_code == 200 and reponse.get_json()["state"] == "error"
    corps = reponse.get_data(as_text=True)
    assert "format inconnu" not in corps
    for sentinelle in SENTINELLES:
        assert sentinelle not in corps
    contenu = (sortie / "interface" / "historique.json").read_text(encoding="utf-8")
    assert "format inconnu" not in contenu and NOM_SENTINELLE not in contenu


def test_mode_fictif_state_error_garde_le_message_masque(pret):
    """Garde : en mode fictif, error_message reste affiché (masqué)."""
    poser_pdf(pret.sortie / "F2026-041.pdf", pret.tableur)
    pret.faux(post=FausseReponse(201, {"invoice": {"id": 7, "state": "error",
                                                   "error_message": "format inconnu FR69993346949"}}))
    donnees = poster(pret.client, URL_FICTIF.format("importer"), json=CORPS_FICTIF).get_json()
    assert "format inconnu" in donnees["error_message"] and "FR69993346949" not in donnees["error_message"]


def test_mode_reel_statut_refuse_ne_montre_pas_le_texte_brut(client, monkeypatch, tmp_path, sortie, faux_b2b):
    _mode_reel(client, monkeypatch, tmp_path)
    faux_b2b(get=FausseReponse(404, {}, texte=f"introuvable pour {NOM_SENTINELLE}"))
    reponse = poster(client, "/api/b2brouter/statut", json={"id": "1"})
    assert reponse.status_code == 502 and "404" in reponse.get_json()["message"]
    assert "Sentinelle" not in reponse.get_data(as_text=True)
    assert "detail" not in reponse.get_json()


def test_mode_fictif_statut_refuse_garde_son_texte_masque(client, faux_b2b):
    """Garde : hors mode réel, le message masqué reste disponible."""
    faux_b2b(get=FausseReponse(404, {}, texte="introuvable FR69993346949"))
    reponse = poster(client, "/api/b2brouter/statut", json={"id": "1"})
    assert "introuvable" in reponse.get_data(as_text=True)
    assert "FR69993346949" not in reponse.get_data(as_text=True)


# --- 3. Le détail s'affiche dans la page, dans un bloc repliable -----------------------------------------------------------

def _js(client):
    return client.get("/static/app.js").get_data(as_text=True)


def test_app_js_affiche_le_detail_dans_un_bloc_repliable(client):
    import re

    js = _js(client)
    assert re.search(r"\.detail\b", js), "app.js doit lire donnees.detail"
    segment = js[js.index(".detail") - 600: js.index(".detail") + 600]
    assert "details" in segment, "le détail est rendu dans un élément <details> repliable"
    assert "textContent" in js or "creer(" in js, "texte inséré sans innerHTML"
    assert "innerHTML" not in segment, "le détail venu de B2Brouter n'est jamais inséré comme HTML"


# --- 4. Valider aligné sur Générer et Importer ----------------------------------------------------------------------------------

def test_app_js_envoie_vendeur_prive_pour_valider(client):
    js = _js(client)
    debut = js.index("function validerFacture")
    fin = js.find("function ", debut + 10)
    assert "vendeur_prive" in js[debut:fin if fin != -1 else len(js)]


def _preparer_valider_fictif(sortie):
    from lire_tableur import lire_factures
    from tests.interface.conftest import generer_fichiers

    generer_fichiers("F2026-041", sortie, lire_factures())


RAPPORT_VALIDE = '<?xml version="1.0"?><validation><xml><messages></messages><summary status="valid"/></xml><summary status="valid"/></validation>'


def test_valider_en_mode_reel_avec_un_corps_fictif_donne_409_sans_appel_a_mustang(client, monkeypatch, tmp_path,
                                                                                  sortie, faux_mustang):
    _mode_reel(client, monkeypatch, tmp_path)
    assert _generer_reel(client).status_code == 200
    appels = faux_mustang(RAPPORT_VALIDE)
    reponse = poster(client, "/api/factures/F2026-045/valider", json={"vendeur_prive": False})
    assert reponse.status_code == 409
    assert "Le mode a changé" in normaliser(reponse.get_json()["message"])
    assert appels == []


def test_valider_avec_un_corps_reel_sans_session_donne_403_sans_appel(client, sortie, faux_mustang):
    _preparer_valider_fictif(sortie)
    appels = faux_mustang(RAPPORT_VALIDE)
    reponse = poster(client, "/api/factures/F2026-041/valider", json={"vendeur_prive": True})
    assert reponse.status_code == 403
    assert appels == []


def test_valider_garde_les_cas_normaux(client, monkeypatch, tmp_path, sortie, faux_mustang):
    """Garde : corps fictif en mode fictif, corps réel en mode réel, corps sans clé : 200."""
    _preparer_valider_fictif(sortie)
    faux_mustang(RAPPORT_VALIDE)
    assert poster(client, "/api/factures/F2026-041/valider", json={"vendeur_prive": False}).status_code == 200
    assert poster(client, "/api/factures/F2026-041/valider", json={}).status_code == 200
    _mode_reel(client, monkeypatch, tmp_path)
    assert _generer_reel(client).status_code == 200
    assert poster(client, "/api/factures/F2026-045/valider", json={"vendeur_prive": True}).status_code == 200
    assert poster(client, "/api/factures/F2026-045/valider", json={}).status_code == 200


# --- 5. Après une génération réussie, Importer devient actif sans recharger la page (essai d'Amad du 21/10) ---------------

def test_app_js_active_importer_apres_une_generation_reussie(client):
    js = _js(client)
    debut = js.index("function generer")
    fin = js.index("function validerFacture", debut)  # fonction suivante (la première « function » est le rappel)
    corps = js[debut:fin]
    assert '[data-action="importer"]' in corps, "generer doit retrouver le bouton Importer"
    succes = corps[corps.index("donnees.ok"):corps.index("} else {")]
    assert '[data-action="importer"]' in succes, "le bouton Importer n'est activé qu'en cas de succès"
