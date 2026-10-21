"""Étape 6 : mode vendeur réel (case en session, bandeau, génération, validation, import) — src/interface/, dev-interface.

Fichiers privés FICTIFS dans tmp_path (aide_vendeur_prive : sentinelles) ; le vrai data/prive/ n'est jamais ouvert
(garde installée par isoler_vendeur). Contrat choisi par le testeur :
- bascule : POST /api/mode-vendeur {"actif": bool} -> {"ok", "actif", "message", "lien"?} ; état dans la session ;
- case : <input type="checkbox" data-case-vendeur-reel> (cochée si actif) avec le texte « Utiliser mon vendeur réel » ;
- bandeau : élément [data-bandeau-reel] contenant « Mode vendeur réel », sur toutes les pages, tant que c'est actif ;
- le mode actif est celui de la SESSION : un corps {"vendeur_prive": true} sans mode actif est refusé (4xx).
"""
import pytest

import generer_xml
from controles_fr import controler_mentions
from lire_tableur import appliquer_vendeur_prive, lire_factures, lire_vendeur_prive
from tests.aide_vendeur_prive import (ADRESSE_SENTINELLE, NOM_SENTINELLE, SENTINELLES, SIREN_SENTINELLE,
                                      faux_vendeur, surveiller_ouvertures)
from tests.conftest import FRANCHISE, NUMEROS
from tests.interface.conftest import (CLE_FACTICE, ClientParesseux, FausseReponse, activer_mode_reel,
                                      historique_de, isoler_vendeur, normaliser, page, poser_pdf, poster,
                                      texte_page)

TOUS = NUMEROS + FRANCHISE
MODE = "/api/mode-vendeur"
RAPPORT_AVEC_SENTINELLE = (
    '<?xml version="1.0"?><validation><xml><messages>'
    f'<warning type="4">[BR-FR-11] Adresse {ADRESSE_SENTINELLE} de {NOM_SENTINELLE}</warning>'
    f'<notice type="27">[BR-DE-1] ville {SIREN_SENTINELLE}</notice>'
    '</messages><summary status="valid"/></xml><summary status="valid"/></validation>')


def _sans_sentinelle(reponse):
    corps = reponse.get_data(as_text=True)
    for sentinelle in SENTINELLES + (CLE_FACTICE,):
        assert sentinelle not in corps, sentinelle
    return corps


def _mode_reel(client, monkeypatch, tmp_path, contenu=None):
    vendeur = isoler_vendeur(monkeypatch, tmp_path, ecrire=True, contenu=contenu)
    reponse = activer_mode_reel(client)
    assert reponse.status_code == 200 and reponse.get_json()["actif"] is True
    return vendeur


def _facture(numero):
    return next(f for f in lire_factures() if f["numero_facture"] == numero)


def _bandeau(reponse):
    return page(reponse).xpath("//*[@data-bandeau-reel]")


def _case(reponse):
    return page(reponse).xpath('//input[@type="checkbox"][@data-case-vendeur-reel]')


# --- Case, session et bandeau ---------------------------------------------------------------------------------------------

def test_par_defaut_mode_inactif_case_decochee_et_pas_de_bandeau(client):
    reponse = client.get("/")
    assert len(_case(reponse)) == 1 and _case(reponse)[0].get("checked") is None
    assert _bandeau(reponse) == []
    assert "Utiliser mon vendeur réel" in texte_page(reponse)


def test_fichier_absent_le_mode_reste_inactif_avec_message_et_lien(client, monkeypatch, tmp_path):
    isoler_vendeur(monkeypatch, tmp_path, ecrire=False)
    reponse = activer_mode_reel(client)
    donnees = reponse.get_json()
    assert donnees["ok"] is False and donnees["actif"] is False
    assert "Votre fichier vendeur n'existe pas encore" in normaliser(donnees["message"])
    assert donnees["lien"] == "/vendeur"
    assert _bandeau(client.get("/")) == []


def test_activation_affiche_le_bandeau_sur_toutes_les_pages(client, monkeypatch, tmp_path, sortie):
    _mode_reel(client, monkeypatch, tmp_path)
    for url in ("/", "/factures/F2026-045", "/factures/F2026-043", "/vendeur"):
        reponse = client.get(url)
        assert reponse.status_code == 200, url
        assert len(_bandeau(reponse)) == 1, url
        assert "Mode vendeur réel" in normaliser(_bandeau(reponse)[0].text_content())
    assert _case(client.get("/"))[0].get("checked") is not None


def test_desactivation_retire_le_bandeau(client, monkeypatch, tmp_path):
    _mode_reel(client, monkeypatch, tmp_path)
    donnees = activer_mode_reel(client, actif=False).get_json()
    assert donnees["ok"] is True and donnees["actif"] is False
    assert _bandeau(client.get("/")) == []


def test_nouveau_lancement_mode_desactive_par_defaut(client, monkeypatch, tmp_path):
    _mode_reel(client, monkeypatch, tmp_path)
    autre = ClientParesseux()
    assert _bandeau(autre.get("/")) == []
    assert _case(autre.get("/"))[0].get("checked") is None


def test_bascule_sans_jeton_donne_400_et_en_get_405(client, monkeypatch, tmp_path):
    isoler_vendeur(monkeypatch, tmp_path, ecrire=True)
    assert poster(client, MODE, json={"actif": True}, avec_jeton=False).status_code == 400
    assert client.get(MODE).status_code == 405
    assert _bandeau(client.get("/")) == []


# --- Liste et détail --------------------------------------------------------------------------------------------------------

def test_liste_en_mode_reel_controle_le_vendeur_du_fichier_prive(client, monkeypatch, tmp_path):
    _mode_reel(client, monkeypatch, tmp_path)
    vendeur = lire_vendeur_prive()
    reponse = client.get("/")
    corps = _sans_sentinelle(reponse)
    assert "Julie Morel" not in corps
    elements = {e.get("data-numero"): e for e in page(reponse).xpath("//*[@data-numero][@data-etat]")}
    assert list(elements) == TOUS
    for numero in TOUS:
        attendu = controler_mentions(appliquer_vendeur_prive(_facture(numero), vendeur))
        assert [c.get("data-code") for c in elements[numero].xpath(".//*[@data-code]")] == attendu, numero
        assert elements[numero].get("data-etat") == ("anomalies" if attendu else "conforme"), numero


def test_liste_en_mode_reel_differe_du_mode_fictif_pour_041(client, monkeypatch, tmp_path):
    """Contre-épreuve : 041 (SARL, TVA) est conforme avec son vendeur fictif, pas avec un vendeur EI sans TVA."""
    isoler_vendeur(monkeypatch, tmp_path, ecrire=True)
    avant = {e.get("data-numero"): e.get("data-etat") for e in page(client.get("/")).xpath("//*[@data-numero][@data-etat]")}
    assert avant["F2026-041"] == "conforme"
    activer_mode_reel(client)
    apres = {e.get("data-numero"): e.get("data-etat") for e in page(client.get("/")).xpath("//*[@data-numero][@data-etat]")}
    assert apres["F2026-041"] == "anomalies"


def test_detail_en_mode_reel_masque_le_bloc_vendeur(client, monkeypatch, tmp_path, sortie):
    _mode_reel(client, monkeypatch, tmp_path)
    reponse = client.get("/factures/F2026-045")
    corps = _sans_sentinelle(reponse)
    texte = texte_page(reponse)
    assert "Vendeur réel (fichier privé)" in texte
    assert "Julie Morel" not in corps and "123456782" not in corps and "Meaux" not in corps
    attendu = controler_mentions(appliquer_vendeur_prive(_facture("F2026-045"), lire_vendeur_prive()))
    assert page(reponse).xpath("//*[@data-code]/@data-code") == attendu


def test_detail_en_mode_reel_avec_vendeur_invalide_montre_l_anomalie_sans_la_valeur(client, monkeypatch, tmp_path, sortie):
    _mode_reel(client, monkeypatch, tmp_path, {**faux_vendeur(), "vendeur_siren": "123456789"})
    reponse = client.get("/factures/F2026-045")
    _sans_sentinelle(reponse)
    assert "vendeur_siren:invalide" in page(reponse).xpath("//*[@data-code]/@data-code")
    assert "SIREN du vendeur : invalide" in texte_page(reponse)
    assert "123456789" not in reponse.get_data(as_text=True)


def test_fichier_prive_jamais_lu_hors_mode_reel(client, monkeypatch, tmp_path, sortie):
    vendeur = isoler_vendeur(monkeypatch, tmp_path, ecrire=True)
    with surveiller_ouvertures(monkeypatch) as ouverts:
        for url in ("/", "/factures/F2026-045"):
            client.get(url)
    assert [p for p in ouverts if p.endswith("vendeur.json")] == []
    assert vendeur.fichier.exists()


# --- Génération --------------------------------------------------------------------------------------------------------------

URL_GENERER = "/api/factures/F2026-045/generer"


def _generer_reel(client):
    return poster(client, URL_GENERER, json={"vendeur_prive": True})


def test_generation_en_mode_reel_ecrit_dans_output_prive_seulement(client, monkeypatch, tmp_path, sortie):
    _mode_reel(client, monkeypatch, tmp_path)
    reponse = _generer_reel(client)
    donnees = reponse.get_json()
    assert reponse.status_code == 200 and donnees["ok"] is True
    _sans_sentinelle(reponse)
    assert sorted(p.name for p in (sortie / "prive").iterdir()) == ["F2026-045.pdf", "F2026-045.xml"]
    assert list(sortie.glob("F2026-045.*")) == []
    xml = (sortie / "prive" / "F2026-045.xml").read_text(encoding="utf-8")
    assert SIREN_SENTINELLE in xml and "123456782" not in xml


def test_corps_vendeur_prive_sans_mode_actif_est_refuse_sans_rien_lire_ni_ecrire(client, monkeypatch, tmp_path, sortie):
    isoler_vendeur(monkeypatch, tmp_path, ecrire=True)
    with surveiller_ouvertures(monkeypatch) as ouverts:
        reponse = _generer_reel(client)
    assert reponse.status_code == 403
    assert list(sortie.rglob("*")) == []
    assert [p for p in ouverts if p.endswith("vendeur.json")] == []


def test_generation_en_mode_reel_masque_le_message_du_generateur(client, monkeypatch, tmp_path, sortie):
    _mode_reel(client, monkeypatch, tmp_path, {**faux_vendeur(), "vendeur_adresse_electronique": ADRESSE_SENTINELLE})
    reponse = _generer_reel(client)
    assert reponse.status_code == 422
    _sans_sentinelle(reponse)
    assert list(sortie.rglob("*.pdf")) == []


def test_detail_en_mode_reel_apres_generation_pas_d_iframe_mais_un_lien_prudent(client, monkeypatch, tmp_path, sortie):
    _mode_reel(client, monkeypatch, tmp_path)
    _generer_reel(client)
    reponse = client.get("/factures/F2026-045")
    document = page(reponse)
    assert document.xpath("//iframe") == []
    liens = [a for a in document.xpath("//a") if "pdf?prive=1" in (a.get("href") or "")]
    assert len(liens) == 1
    assert "contient vos données réelles" in normaliser(liens[0].text_content())
    _sans_sentinelle(reponse)


def test_routes_de_fichiers_avec_prive_lisent_output_prive(client, monkeypatch, tmp_path, sortie):
    _mode_reel(client, monkeypatch, tmp_path)
    _generer_reel(client)
    pdf = client.get("/factures/F2026-045/pdf?prive=1")
    assert pdf.status_code == 200 and pdf.mimetype == "application/pdf"
    assert pdf.get_data() == (sortie / "prive" / "F2026-045.pdf").read_bytes()
    xml = client.get("/factures/F2026-045/xml?prive=1")
    assert xml.status_code == 200 and xml.get_data() == (sortie / "prive" / "F2026-045.xml").read_bytes()
    assert client.get("/factures/F2026-045/pdf").status_code == 404, "sans prive=1 : jamais de repli sur le privé"


def test_prive_1_ne_sort_pas_du_dossier_de_sortie(client, monkeypatch, tmp_path, sortie):
    isoler_vendeur(monkeypatch, tmp_path, ecrire=True)
    secret = tmp_path / "hors" / "secret.pdf"
    secret.parent.mkdir()
    secret.write_bytes(b"%PDF-SECRET_HORS_SORTIE")
    (sortie / "prive").mkdir()
    (sortie / "prive" / "F2026-045.pdf").symlink_to(secret)
    reponse = client.get("/factures/F2026-045/pdf?prive=1")
    assert reponse.status_code == 404 and b"SECRET_HORS_SORTIE" not in reponse.get_data()


# --- Validation ----------------------------------------------------------------------------------------------------------------

def test_validation_en_mode_reel_garde_les_regles_et_vide_les_messages(client, monkeypatch, tmp_path, sortie, faux_mustang):
    _mode_reel(client, monkeypatch, tmp_path)
    _generer_reel(client)
    appels = faux_mustang(RAPPORT_AVEC_SENTINELLE)
    reponse = poster(client, "/api/factures/F2026-045/valider")
    donnees = reponse.get_json()
    assert reponse.status_code == 200
    _sans_sentinelle(reponse)
    assert donnees["fichier"] == "F2026-045.pdf"
    assert [a["regle"] for a in donnees["avertissements"]] == ["BR-FR-11"]
    assert [n["regle"] for n in donnees["notices"]] == ["BR-DE-1"]
    assert all(e["message"] == "" for e in donnees["avertissements"] + donnees["notices"] + donnees["erreurs"])
    assert str(sortie / "prive" / "F2026-045.pdf") in appels[0]


def test_validation_hors_mode_reel_garde_les_messages(client, sortie, faux_mustang, factures):
    from tests.interface.conftest import generer_fichiers

    generer_fichiers("F2026-041", sortie, factures)
    faux_mustang(RAPPORT_AVEC_SENTINELLE)
    donnees = poster(client, "/api/factures/F2026-041/valider").get_json()
    assert donnees["avertissements"][0]["message"] != ""


# --- Import ---------------------------------------------------------------------------------------------------------------------

URL_IMPORTER = "/api/factures/F2026-045/importer"
CORPS_REEL = {"vendeur_prive": True, "confirmer_doublon": False}


def _reel_pret(client, monkeypatch, tmp_path, sortie, tableur_copie, faux_b2b):
    class Contexte:
        pass

    c = Contexte()
    c.client, c.sortie, c.tableur, c.faux = client, sortie, tableur_copie, faux_b2b
    c.vendeur = _mode_reel(client, monkeypatch, tmp_path)
    # Un fichier non privé de même numéro, pour détecter tout repli.
    poser_pdf(sortie / "F2026-045.pdf", tableur_copie, contenu=b"%PDF-1.7 fictif non prive")
    _generer_reel(client)
    return c


def test_import_en_mode_reel_envoie_le_pdf_prive_et_garde_l_historique_propre(client, monkeypatch, tmp_path, sortie, tableur_copie, faux_b2b):
    reel_pret = _reel_pret(client, monkeypatch, tmp_path, sortie, tableur_copie, faux_b2b)
    journal = reel_pret.faux(post=FausseReponse(201, {"invoice": {"id": 12, "state": "new"}}))
    reponse = poster(reel_pret.client, URL_IMPORTER, json=CORPS_REEL)
    assert reponse.status_code == 200
    _sans_sentinelle(reponse)
    assert len(journal) == 1
    assert journal[0]["data"] == (reel_pret.sortie / "prive" / "F2026-045.pdf").read_bytes()
    assert journal[0]["params"] == {"send_after_import": "false", "issued": "true"}
    entree = historique_de(reel_pret.sortie)[0]
    assert entree["vendeur_prive"] is True and entree["numero"] == "F2026-045"
    contenu = (reel_pret.sortie / "interface" / "historique.json").read_text(encoding="utf-8")
    for sentinelle in SENTINELLES:
        assert sentinelle not in contenu


def test_import_en_mode_reel_pdf_plus_ancien_que_le_fichier_vendeur_donne_409(client, monkeypatch, tmp_path, sortie, tableur_copie, faux_b2b):
    reel_pret = _reel_pret(client, monkeypatch, tmp_path, sortie, tableur_copie, faux_b2b)
    import os
    import time

    futur = time.time() + 500
    os.utime(reel_pret.vendeur.fichier, (futur, futur))
    journal = reel_pret.faux(post=FausseReponse(201, {"invoice": {"id": 12, "state": "new"}}))
    reponse = poster(reel_pret.client, URL_IMPORTER, json=CORPS_REEL)
    assert reponse.status_code == 409
    assert "plus ancien" in normaliser(reponse.get_json()["message"])
    assert journal == []


def test_import_en_mode_reel_sans_pdf_prive_ne_se_replie_pas_sur_le_fichier_fictif(client, monkeypatch, tmp_path, sortie, tableur_copie, faux_b2b):
    reel_pret = _reel_pret(client, monkeypatch, tmp_path, sortie, tableur_copie, faux_b2b)
    for fichier in (reel_pret.sortie / "prive").iterdir():
        fichier.unlink()
    journal = reel_pret.faux(post=FausseReponse(201, {"invoice": {"id": 12, "state": "new"}}))
    reponse = poster(reel_pret.client, URL_IMPORTER, json=CORPS_REEL)
    assert reponse.status_code == 409
    assert "Générez d'abord" in normaliser(reponse.get_json()["message"])
    assert journal == []


def test_refus_422_cite_le_siren_prive_il_est_masque(client, monkeypatch, tmp_path, sortie, tableur_copie, faux_b2b):
    reel_pret = _reel_pret(client, monkeypatch, tmp_path, sortie, tableur_copie, faux_b2b)
    texte = f"refusé : vendeur {SIREN_SENTINELLE} inconnu"
    reel_pret.faux(post=FausseReponse(422, {}, texte=texte))
    reponse = poster(reel_pret.client, URL_IMPORTER, json=CORPS_REEL)
    assert reponse.status_code == 502 and "422" in reponse.get_json()["message"]
    assert SIREN_SENTINELLE not in reponse.get_data(as_text=True)


def test_un_import_fictif_n_est_pas_un_doublon_d_un_import_reel(client, monkeypatch, tmp_path, sortie, tableur_copie, faux_b2b):
    reel_pret = _reel_pret(client, monkeypatch, tmp_path, sortie, tableur_copie, faux_b2b)
    journal = reel_pret.faux(post=FausseReponse(201, {"invoice": {"id": 12, "state": "new"}}))
    assert poster(reel_pret.client, URL_IMPORTER, json=CORPS_REEL).status_code == 200
    assert poster(reel_pret.client, URL_IMPORTER, json=CORPS_REEL).status_code == 409
    assert len(journal) == 1
    activer_mode_reel(reel_pret.client, actif=False)
    reponse = poster(reel_pret.client, URL_IMPORTER, json={"vendeur_prive": False, "confirmer_doublon": False})
    assert reponse.status_code == 200, "même numéro mais autre mode : pas de doublon"
    assert len(journal) == 2
    assert journal[1]["data"] == b"%PDF-1.7 fictif non prive"


def test_import_avec_corps_prive_sans_mode_actif_est_refuse_sans_appel(client, monkeypatch, tmp_path, sortie, tableur_copie, faux_b2b):
    reel_pret = _reel_pret(client, monkeypatch, tmp_path, sortie, tableur_copie, faux_b2b)
    activer_mode_reel(reel_pret.client, actif=False)
    journal = reel_pret.faux(post=FausseReponse(201, {"invoice": {"id": 12, "state": "new"}}))
    reponse = poster(reel_pret.client, URL_IMPORTER, json=CORPS_REEL)
    assert reponse.status_code == 403
    assert journal == []


def test_aucune_sentinelle_dans_les_pages_apres_un_import_reel(client, monkeypatch, tmp_path, sortie, tableur_copie, faux_b2b):
    reel_pret = _reel_pret(client, monkeypatch, tmp_path, sortie, tableur_copie, faux_b2b)
    reel_pret.faux(post=FausseReponse(201, {"invoice": {"id": 12, "state": "new"}}))
    poster(reel_pret.client, URL_IMPORTER, json=CORPS_REEL)
    for url in ("/", "/factures/F2026-045"):
        _sans_sentinelle(reel_pret.client.get(url))
