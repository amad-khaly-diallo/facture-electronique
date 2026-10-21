"""Tests unitaires de l'intégration B2Brouter. Aucun accès réseau : requests est remplacé par des faux."""
import builtins
import copy
from pathlib import Path

import pytest

import envoyer_b2brouter as api


class FausseReponse:
    def __init__(self, status=200, donnees=None, texte="{}"):
        self.status_code = status
        self.ok = 200 <= status < 300
        self._donnees = donnees or {}
        self.text = texte

    def json(self):
        return self._donnees


@pytest.fixture
def config_test(monkeypatch):
    monkeypatch.setattr(api, "CLE", "test_cle_factice")
    monkeypatch.setattr(api, "VERSION", "2026-06-26")
    monkeypatch.setattr(api, "BASE", "https://api-staging.b2brouter.net")
    monkeypatch.setattr(api, "ACCOUNT_ID", "274804")


@pytest.fixture
def appels(monkeypatch):
    """Intercepte requests.get et requests.post et enregistre chaque appel."""
    journal = []

    def faux(methode):
        def _appel(url, **kwargs):
            journal.append({"methode": methode, "url": url, **kwargs})
            return FausseReponse(201 if methode == "post" else 200, {"accounts": [{"id": 274804, "name": "Amad Diallo EI"}], "invoice": {"id": 1, "state": "new"}})
        return _appel

    monkeypatch.setattr(api.requests, "get", faux("get"))
    monkeypatch.setattr(api.requests, "post", faux("post"))
    return journal


@pytest.mark.parametrize("cle", ["", "prod_abc", "abc123", "live_xyz"])
def test_refuse_cle_absente_ou_de_production(monkeypatch, cle):
    monkeypatch.setattr(api, "CLE", cle)
    with pytest.raises(SystemExit):
        api._verifier_config()


@pytest.mark.parametrize("cle", ["test_abc", "stag_abc"])
def test_accepte_cle_de_test(monkeypatch, cle):
    monkeypatch.setattr(api, "CLE", cle)
    api._verifier_config()


def test_entetes_avec_version(config_test):
    entetes = api._entetes()
    assert entetes["X-B2B-API-Key"] == "test_cle_factice"
    assert entetes["X-B2B-API-Version"] == "2026-06-26"


def test_entetes_sans_version(config_test, monkeypatch):
    monkeypatch.setattr(api, "VERSION", "")
    assert "X-B2B-API-Version" not in api._entetes()


def test_ping_appelle_accounts_avec_timeout(config_test, appels, capsys):
    api.ping()
    assert len(appels) == 1
    appel = appels[0]
    assert appel["methode"] == "get"
    assert appel["url"] == "https://api-staging.b2brouter.net/accounts"
    assert appel["headers"]["X-B2B-API-Key"] == "test_cle_factice"
    assert appel["timeout"]
    assert "274804" in capsys.readouterr().out


def test_ping_n_affiche_jamais_la_cle(config_test, appels, capsys):
    api.ping()
    assert "test_cle_factice" not in capsys.readouterr().out


def test_ping_refuse_une_cle_de_production(config_test, appels, monkeypatch):
    monkeypatch.setattr(api, "CLE", "prod_abc")
    with pytest.raises(SystemExit):
        api.ping()
    assert appels == [], "aucun appel réseau ne doit partir avec une clé de production"


def test_import_appelle_la_bonne_url(config_test, appels, tmp_path):
    fichier = tmp_path / "F2026-041.xml"
    fichier.write_bytes(b"<xml/>")
    api.importer_facture(str(fichier), envoyer=False)
    appel = appels[0]
    assert appel["methode"] == "post"
    assert appel["url"] == "https://api-staging.b2brouter.net/accounts/274804/invoices/import"
    assert appel["headers"]["X-B2B-API-Key"] == "test_cle_factice"
    assert appel["timeout"]


def test_import_transmet_send_after_import(config_test, appels, tmp_path):
    fichier = tmp_path / "F2026-041.xml"
    fichier.write_bytes(b"<xml/>")
    api.importer_facture(str(fichier), envoyer=True)
    params = appels[0].get("params") or {}
    assert str(params.get("send_after_import")).lower() == "true"


def test_import_refuse_une_cle_de_production(config_test, appels, monkeypatch, tmp_path):
    monkeypatch.setattr(api, "CLE", "prod_abc")
    fichier = tmp_path / "F2026-041.xml"
    fichier.write_bytes(b"<xml/>")
    with pytest.raises(SystemExit):
        api.importer_facture(str(fichier))
    assert appels == []


def test_lire_statut(config_test, appels):
    api.lire_statut(1)
    assert appels[0]["url"] == "https://api-staging.b2brouter.net/invoices/1"


# ---------------------------------------------------------------------------
# Étape 11 : spécification complète de l'import, du statut, du blocage et de la ligne de commande.
# Plan : docs/plans/2026-10-20-import-b2brouter.md (décisions du 20/10/2026).
# ---------------------------------------------------------------------------

URL_IMPORT = "https://api-staging.b2brouter.net/accounts/274804/invoices/import"
URL_STATUT_1 = "https://api-staging.b2brouter.net/invoices/1"
CLE_FACTICE = "test_cle_factice"
PDF_FACTICE = b"%PDF-1.7 factice"
XML_FACTICE = b"<xml/>"


@pytest.fixture(autouse=True)
def _reseau_neutralise(monkeypatch):
    """Filet de sécurité : toute autre voie vers le réseau que requests.get/post (faux) échoue."""
    import requests.adapters

    def _interdit(*args, **kwargs):
        raise AssertionError("accès réseau interdit dans les tests unitaires")

    for nom in ("put", "delete", "patch", "head", "request"):
        monkeypatch.setattr(api.requests, nom, _interdit)
    monkeypatch.setattr(api.requests.Session, "request", _interdit)
    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", _interdit)


@pytest.fixture
def faux_reseau(monkeypatch):
    """Fabrique : faux_reseau(post=..., get=...) où chaque valeur est une FausseReponse ou une exception.

    Retourne le journal des appels. Sans argument, GET et POST répondent comme la fixture `appels`.
    """
    journal = []

    def installer(post=None, get=None):
        reponses = {
            "post": post or FausseReponse(201, {"invoice": {"id": 1, "state": "new"}}),
            "get": get or FausseReponse(200, {"invoice": {"id": 1, "state": "new"}}),
        }

        def faux(methode):
            def _appel(url, **kwargs):
                journal.append({"methode": methode, "url": url, **kwargs})
                reponse = reponses[methode]
                if isinstance(reponse, BaseException):
                    raise reponse
                return reponse
            return _appel

        monkeypatch.setattr(api.requests, "get", faux("get"))
        monkeypatch.setattr(api.requests, "post", faux("post"))
        return journal

    return installer


class ReponseNonJson(FausseReponse):
    def json(self):
        raise ValueError("pas du JSON")


def _fichier(dossier, nom, contenu):
    chemin = dossier / nom
    chemin.write_bytes(contenu)
    return chemin


# --- Étape 1 : la requête et les refus avant l'appel -------------------------

@pytest.mark.parametrize("cle", ["", "live_xyz", "abc123"])
def test_import_refuse_une_cle_absente_ou_hors_test(config_test, appels, monkeypatch, tmp_path, cle):
    monkeypatch.setattr(api, "CLE", cle)
    fichier = _fichier(tmp_path, "F2026-041.xml", XML_FACTICE)
    with pytest.raises(SystemExit):
        api.importer_facture(str(fichier))
    assert appels == []


def test_import_envoyer_vrai_donne_le_texte_true_exact(config_test, appels, tmp_path):
    fichier = _fichier(tmp_path, "F2026-041.xml", XML_FACTICE)
    api.importer_facture(str(fichier), envoyer=True)
    assert appels[0]["params"]["send_after_import"] == "true"


def test_import_envoyer_faux_par_defaut_donne_le_texte_false_exact(config_test, appels, tmp_path):
    fichier = _fichier(tmp_path, "F2026-041.xml", XML_FACTICE)
    api.importer_facture(str(fichier))
    assert appels[0]["params"]["send_after_import"] == "false"


def test_import_transmet_issued_true_en_texte(config_test, appels, tmp_path):
    fichier = _fichier(tmp_path, "F2026-041.xml", XML_FACTICE)
    api.importer_facture(str(fichier))
    assert appels[0]["params"]["issued"] == "true"


def test_import_ne_transmet_que_send_after_import_et_issued(config_test, appels, tmp_path):
    fichier = _fichier(tmp_path, "F2026-041.xml", XML_FACTICE)
    api.importer_facture(str(fichier))
    assert set(appels[0]["params"]) == {"send_after_import", "issued"}
    assert "issue_after_import" not in appels[0]["params"]


def test_import_envoie_les_octets_du_fichier_en_corps_brut(config_test, appels, tmp_path):
    fichier = _fichier(tmp_path, "F2026-041.pdf", PDF_FACTICE)
    api.importer_facture(str(fichier))
    appel = appels[0]
    assert appel["data"] == PDF_FACTICE
    assert "files" not in appel
    assert "json" not in appel


def test_import_declare_octet_stream_et_la_version_d_api(config_test, appels, tmp_path):
    fichier = _fichier(tmp_path, "F2026-041.pdf", PDF_FACTICE)
    api.importer_facture(str(fichier))
    entetes = appels[0]["headers"]
    assert entetes["Content-Type"] == "application/octet-stream"
    assert entetes["X-B2B-API-Version"] == "2026-06-26"
    assert entetes["X-B2B-API-Key"] == CLE_FACTICE


def test_import_n_ajoute_pas_content_type_aux_entetes_communes(config_test, appels, tmp_path):
    fichier = _fichier(tmp_path, "F2026-041.pdf", PDF_FACTICE)
    api.importer_facture(str(fichier))
    assert "Content-Type" not in api._entetes()


def test_import_ecrit_l_url_sans_parametres_a_la_main(config_test, appels, tmp_path):
    fichier = _fichier(tmp_path, "F2026-041.pdf", PDF_FACTICE)
    api.importer_facture(str(fichier))
    assert appels[0]["url"] == URL_IMPORT
    assert "?" not in appels[0]["url"]


def test_import_fichier_absent_leve_file_not_found_sans_appel(config_test, appels, tmp_path):
    absent = tmp_path / "absent.pdf"
    with pytest.raises(FileNotFoundError) as erreur:
        api.importer_facture(str(absent))
    assert "absent.pdf" in str(erreur.value)
    assert appels == []


def test_import_fichier_vide_leve_value_error_sans_appel(config_test, appels, tmp_path):
    vide = _fichier(tmp_path, "vide.pdf", b"")
    with pytest.raises(ValueError) as erreur:
        api.importer_facture(str(vide))
    assert "vide.pdf" in str(erreur.value)
    assert appels == []


# --- Étape 2 : la lecture de la réponse ---------------------------------------

def test_import_retourne_le_dict_invoice(config_test, appels, tmp_path):
    fichier = _fichier(tmp_path, "F2026-041.pdf", PDF_FACTICE)
    assert api.importer_facture(str(fichier)) == {"id": 1, "state": "new"}


def test_import_retourne_la_facture_meme_si_state_vaut_error(config_test, faux_reseau, tmp_path):
    facture = {"id": 2, "state": "error", "error_message": "format inconnu"}
    faux_reseau(post=FausseReponse(201, {"invoice": facture}))
    fichier = _fichier(tmp_path, "F2026-041.pdf", PDF_FACTICE)
    assert api.importer_facture(str(fichier)) == facture


@pytest.mark.parametrize("code,texte,attendu", [
    (401, "Invalid API key test_cle_factice", None),
    (403, "Forbidden", "Forbidden"),
    (406, '{"errors":["Unsupported format"]}', "Unsupported format"),
    (500, "x" * 2000, None),
])
def test_import_erreur_http_donne_runtime_error_avec_code_et_extrait(config_test, faux_reseau, tmp_path, code, texte, attendu):
    faux_reseau(post=FausseReponse(code, texte=texte))
    fichier = _fichier(tmp_path, "F2026-041.pdf", PDF_FACTICE)
    with pytest.raises(RuntimeError) as erreur:
        api.importer_facture(str(fichier))
    message = str(erreur.value)
    assert str(code) in message
    if attendu:
        assert attendu in message
    assert CLE_FACTICE not in message


def test_import_erreur_http_tronque_le_corps_a_300_caracteres(config_test, faux_reseau, tmp_path):
    faux_reseau(post=FausseReponse(500, texte="x" * 2000))
    fichier = _fichier(tmp_path, "F2026-041.pdf", PDF_FACTICE)
    with pytest.raises(RuntimeError) as erreur:
        api.importer_facture(str(fichier))
    assert "500" in str(erreur.value)
    assert len(str(erreur.value)) < 400


def test_import_reponse_201_sans_cle_invoice_est_inattendue(config_test, faux_reseau, tmp_path):
    faux_reseau(post=FausseReponse(201, {"autre": 1}))
    fichier = _fichier(tmp_path, "F2026-041.pdf", PDF_FACTICE)
    with pytest.raises(RuntimeError) as erreur:
        api.importer_facture(str(fichier))
    assert "201" in str(erreur.value)


def test_import_reponse_201_non_json_est_inattendue(config_test, faux_reseau, tmp_path):
    faux_reseau(post=ReponseNonJson(201, texte="<html>"))
    fichier = _fichier(tmp_path, "F2026-041.pdf", PDF_FACTICE)
    with pytest.raises(RuntimeError) as erreur:
        api.importer_facture(str(fichier))
    assert "201" in str(erreur.value)


@pytest.mark.parametrize("exception", [api.requests.Timeout("delai test_cle_factice"), api.requests.ConnectionError("coupure test_cle_factice")])
def test_import_erreur_reseau_donne_runtime_error_sans_cle(config_test, faux_reseau, tmp_path, exception):
    faux_reseau(post=exception)
    fichier = _fichier(tmp_path, "F2026-041.pdf", PDF_FACTICE)
    with pytest.raises(RuntimeError) as erreur:
        api.importer_facture(str(fichier))
    assert not isinstance(erreur.value, NotImplementedError)
    assert "pas de réponse" in str(erreur.value).lower()
    assert CLE_FACTICE not in str(erreur.value)


# --- Étape 3 : lire_statut ----------------------------------------------------

def test_lire_statut_retourne_le_state_avec_cle_et_timeout(config_test, appels):
    assert api.lire_statut(1) == "new"
    appel = appels[0]
    assert appel["methode"] == "get"
    assert appel["url"] == URL_STATUT_1
    assert appel["headers"]["X-B2B-API-Key"] == CLE_FACTICE
    assert appel["timeout"]


def test_lire_statut_accepte_un_identifiant_en_texte(config_test, appels):
    api.lire_statut("1")
    assert appels[0]["url"] == URL_STATUT_1


def test_lire_statut_refuse_une_cle_de_production(config_test, appels, monkeypatch):
    monkeypatch.setattr(api, "CLE", "prod_abc")
    with pytest.raises(SystemExit):
        api.lire_statut(1)
    assert appels == []


@pytest.mark.parametrize("identifiant", ["1/../accounts", "", -1, None])
def test_lire_statut_refuse_un_identifiant_invalide_sans_appel(config_test, appels, identifiant):
    with pytest.raises(ValueError):
        api.lire_statut(identifiant)
    assert appels == []


def test_lire_statut_404_donne_runtime_error_avec_le_code(config_test, faux_reseau):
    faux_reseau(get=FausseReponse(404, texte="Not found"))
    with pytest.raises(RuntimeError) as erreur:
        api.lire_statut(1)
    assert "404" in str(erreur.value)
    assert CLE_FACTICE not in str(erreur.value)


def test_lire_statut_401_masque_la_cle_du_corps(config_test, faux_reseau):
    faux_reseau(get=FausseReponse(401, texte="Invalid API key test_cle_factice"))
    with pytest.raises(RuntimeError) as erreur:
        api.lire_statut(1)
    assert "401" in str(erreur.value)
    assert CLE_FACTICE not in str(erreur.value)


def test_lire_statut_sans_state_est_une_reponse_inattendue(config_test, faux_reseau):
    faux_reseau(get=FausseReponse(200, {"invoice": {"id": 1}}))
    with pytest.raises(RuntimeError) as erreur:
        api.lire_statut(1)
    assert not isinstance(erreur.value, NotImplementedError)
    assert "inattendue" in str(erreur.value).lower()


def test_lire_statut_erreur_reseau_donne_runtime_error_sans_cle(config_test, faux_reseau):
    faux_reseau(get=api.requests.Timeout("delai test_cle_factice"))
    with pytest.raises(RuntimeError) as erreur:
        api.lire_statut(1)
    assert not isinstance(erreur.value, NotImplementedError)
    assert "pas de réponse" in str(erreur.value).lower()
    assert CLE_FACTICE not in str(erreur.value)


# --- Étape 4 : le blocage avant envoi ----------------------------------------

def _dossier_avec(tmp_path, *noms):
    for nom in noms:
        _fichier(tmp_path, nom, PDF_FACTICE if nom.endswith(".pdf") else XML_FACTICE)
    return tmp_path


@pytest.mark.parametrize("envoyer", [False, True])
def test_043_est_refusee_sans_appel_reseau(config_test, appels, factures, tmp_path, envoyer):
    dossier = _dossier_avec(tmp_path, "F2026-043.xml", "F2026-043.pdf")
    with pytest.raises(ValueError) as erreur:
        api.importer_depuis_tableur("F2026-043", "xml", envoyer=envoyer, factures=factures, dossier=dossier)
    assert "F2026-043" in str(erreur.value)
    assert "acheteur_siren" in str(erreur.value)
    assert appels == []


def test_043_est_refusee_avant_de_chercher_le_fichier(config_test, appels, factures, tmp_path):
    with pytest.raises(ValueError) as erreur:  # et non FileNotFoundError : dossier vide
        api.importer_depuis_tableur("F2026-043", "pdf", factures=factures, dossier=tmp_path)
    assert "acheteur_siren" in str(erreur.value)
    assert appels == []


def test_043_refusee_n_ouvre_aucun_fichier_043(config_test, appels, factures, tmp_path, monkeypatch):
    dossier = _dossier_avec(tmp_path, "F2026-043.xml", "F2026-043.pdf")
    ouverts = []
    open_reel = builtins.open
    lire_reel = Path.read_bytes

    def open_espion(fichier, *args, **kwargs):
        ouverts.append(str(fichier))
        return open_reel(fichier, *args, **kwargs)

    def lire_espion(self, *args, **kwargs):
        ouverts.append(str(self))
        return lire_reel(self, *args, **kwargs)

    with monkeypatch.context() as m:
        m.setattr(builtins, "open", open_espion)
        m.setattr(Path, "read_bytes", lire_espion)
        with pytest.raises(ValueError):
            api.importer_depuis_tableur("F2026-043", "xml", factures=factures, dossier=dossier)
    assert [chemin for chemin in ouverts if "F2026-043" in chemin] == []
    assert appels == []


def test_043_avec_cle_de_production_ne_fait_aucun_appel(config_test, appels, factures, monkeypatch, tmp_path):
    monkeypatch.setattr(api, "CLE", "prod_abc")
    dossier = _dossier_avec(tmp_path, "F2026-043.xml")
    with pytest.raises((ValueError, SystemExit)):
        api.importer_depuis_tableur("F2026-043", "xml", factures=factures, dossier=dossier)
    assert appels == []


def test_041_pdf_est_importee_avec_les_octets_du_fichier(config_test, appels, factures, tmp_path):
    dossier = _dossier_avec(tmp_path, "F2026-041.pdf")
    resultat = api.importer_depuis_tableur("F2026-041", "pdf", factures=factures, dossier=dossier)
    assert len(appels) == 1
    assert appels[0]["methode"] == "post"
    assert appels[0]["data"] == PDF_FACTICE
    assert resultat == {"id": 1, "state": "new"}


def test_042_xml_est_importee(config_test, appels, factures, tmp_path):
    dossier = _dossier_avec(tmp_path, "F2026-042.xml")
    api.importer_depuis_tableur("F2026-042", "xml", factures=factures, dossier=dossier)
    assert len(appels) == 1
    assert appels[0]["data"] == XML_FACTICE


def test_044_sans_tva_client_sous_le_seuil_est_importee(config_test, appels, factures, tmp_path):
    dossier = _dossier_avec(tmp_path, "F2026-044.pdf")
    api.importer_depuis_tableur("F2026-044", "pdf", factures=factures, dossier=dossier)
    assert len(appels) == 1


def test_numero_avec_espaces_donne_le_meme_resultat(config_test, appels, factures, tmp_path):
    dossier = _dossier_avec(tmp_path, "F2026-041.pdf")
    api.importer_depuis_tableur(" F2026-041 ", "pdf", factures=factures, dossier=dossier)
    assert len(appels) == 1
    assert appels[0]["data"] == PDF_FACTICE


def test_vendeur_siren_vide_est_refuse_sans_appel(config_test, appels, facture_par_numero, tmp_path):
    facture = facture_par_numero("F2026-041")
    facture["vendeur_siren"] = ""
    dossier = _dossier_avec(tmp_path, "F2026-041.pdf")
    with pytest.raises(ValueError) as erreur:
        api.importer_depuis_tableur("F2026-041", "pdf", factures=[facture], dossier=dossier)
    assert "vendeur_siren" in str(erreur.value)
    assert appels == []


def test_numero_introuvable_leve_value_error_sans_appel(config_test, appels, factures, tmp_path):
    with pytest.raises(ValueError) as erreur:
        api.importer_depuis_tableur("F2026-999", "pdf", factures=factures, dossier=tmp_path)
    assert "introuvable" in str(erreur.value)
    assert appels == []


def test_numero_en_double_leve_value_error_sans_appel(config_test, appels, facture_par_numero, tmp_path):
    facture = facture_par_numero("F2026-041")
    dossier = _dossier_avec(tmp_path, "F2026-041.pdf")
    with pytest.raises(ValueError):
        api.importer_depuis_tableur("F2026-041", "pdf", factures=[facture, copy.deepcopy(facture)], dossier=dossier)
    assert appels == []


def test_format_inconnu_leve_value_error_sans_appel(config_test, appels, factures, tmp_path):
    dossier = _dossier_avec(tmp_path, "F2026-041.pdf")
    with pytest.raises(ValueError):
        api.importer_depuis_tableur("F2026-041", "docx", factures=factures, dossier=dossier)
    assert appels == []


def test_fichier_absent_apres_controle_leve_file_not_found_sans_appel(config_test, appels, factures, tmp_path):
    with pytest.raises(FileNotFoundError):
        api.importer_depuis_tableur("F2026-041", "pdf", factures=factures, dossier=tmp_path)
    assert appels == []


def test_trouver_facture_retourne_la_bonne_facture(factures):
    assert api.trouver_facture(" F2026-042 ", factures)["numero_facture"].strip() == "F2026-042"


def test_verifier_avant_envoi_accepte_une_facture_valide(factures):
    facture = next(f for f in factures if f["numero_facture"].strip() == "F2026-041")
    assert api.verifier_avant_envoi(facture) is None


def test_verifier_avant_envoi_refuse_043_avec_le_numero_et_l_anomalie(factures):
    facture = next(f for f in factures if f["numero_facture"].strip() == "F2026-043")
    with pytest.raises(ValueError) as erreur:
        api.verifier_avant_envoi(facture)
    assert "F2026-043" in str(erreur.value)
    assert "acheteur_siren" in str(erreur.value)


def test_chemin_fichier_donne_les_trois_extensions(tmp_path):
    assert api.chemin_fichier("F2026-041", "pdf", tmp_path) == tmp_path / "F2026-041.pdf"
    assert api.chemin_fichier("F2026-041", "xml", tmp_path) == tmp_path / "F2026-041.xml"
    assert api.chemin_fichier("F2026-041", "ubl", tmp_path) == tmp_path / "F2026-041.ubl.xml"


def test_chemin_fichier_refuse_un_format_inconnu(tmp_path):
    with pytest.raises(ValueError):
        api.chemin_fichier("F2026-041", "docx", tmp_path)


# --- Étape 5 : la ligne de commande ------------------------------------------

@pytest.fixture
def sortie_factice(monkeypatch, tmp_path):
    """Remplace api.SORTIE par un dossier temporaire contenant les fichiers factices."""
    for nom in ("F2026-041.pdf", "F2026-041.ubl.xml", "F2026-042.xml", "F2026-043.xml", "F2026-043.pdf"):
        _fichier(tmp_path, nom, PDF_FACTICE if nom.endswith(".pdf") else XML_FACTICE)
    monkeypatch.setattr(api, "SORTIE", tmp_path)
    return tmp_path


def _sans_cle(capsys):
    capture = capsys.readouterr()
    assert CLE_FACTICE not in capture.out
    assert CLE_FACTICE not in capture.err
    return capture


def test_main_importer_041_code_0_et_affiche_id_et_state(config_test, appels, sortie_factice, capsys):
    assert api.main(["importer", "F2026-041"]) == 0
    assert len(appels) == 1
    assert appels[0]["methode"] == "post"
    assert appels[0]["params"]["send_after_import"] == "false"
    assert appels[0]["data"] == PDF_FACTICE
    sortie = _sans_cle(capsys).out
    assert "id : 1" in sortie
    assert "new" in sortie


def test_main_importer_xml_envoie_le_fichier_xml(config_test, appels, sortie_factice, capsys):
    assert api.main(["importer", "F2026-042", "--format", "xml"]) == 0
    assert appels[0]["data"] == XML_FACTICE
    _sans_cle(capsys)


def test_main_importer_ubl_lit_le_fichier_ubl(config_test, appels, sortie_factice, capsys):
    assert api.main(["importer", "F2026-041", "--format", "ubl"]) == 0
    assert appels[0]["data"] == XML_FACTICE
    _sans_cle(capsys)


def test_main_importer_043_code_1_sans_appel_reseau(config_test, appels, sortie_factice, capsys):
    assert api.main(["importer", "F2026-043", "--format", "xml"]) == 1
    assert "acheteur_siren" in _sans_cle(capsys).err
    assert appels == []


def test_main_n_expose_pas_l_option_envoyer(config_test, appels, sortie_factice):
    with pytest.raises(SystemExit) as sortie:
        api.main(["importer", "F2026-041", "--envoyer"])
    assert sortie.value.code == 2
    assert appels == []


def test_main_state_error_donne_code_1_et_affiche_le_message(config_test, faux_reseau, sortie_factice, capsys):
    facture = {"id": 2, "state": "error", "error_message": "format inconnu"}
    journal = faux_reseau(post=FausseReponse(201, {"invoice": facture}))
    assert api.main(["importer", "F2026-041"]) == 1
    assert len(journal) == 1
    capture = _sans_cle(capsys)
    assert "error" in capture.out + capture.err
    assert "format inconnu" in capture.out + capture.err


def test_main_reponse_406_donne_code_1_et_le_code_sur_stderr(config_test, faux_reseau, sortie_factice, capsys):
    faux_reseau(post=FausseReponse(406, texte="Unsupported format"))
    assert api.main(["importer", "F2026-041"]) == 1
    assert "406" in _sans_cle(capsys).err


def test_main_reponse_401_ne_laisse_pas_fuir_la_cle(config_test, faux_reseau, sortie_factice, capsys):
    faux_reseau(post=FausseReponse(401, texte="Invalid API key test_cle_factice"))
    assert api.main(["importer", "F2026-041"]) == 1
    assert "401" in _sans_cle(capsys).err


def test_main_erreur_reseau_donne_code_1_sans_cle(config_test, faux_reseau, sortie_factice, capsys):
    faux_reseau(post=api.requests.Timeout("delai test_cle_factice"))
    assert api.main(["importer", "F2026-041"]) == 1
    _sans_cle(capsys)


def test_main_fichier_absent_donne_code_1(config_test, appels, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(api, "SORTIE", tmp_path)  # dossier vide
    assert api.main(["importer", "F2026-041"]) == 1
    assert appels == []
    assert "F2026-041" in _sans_cle(capsys).err


def test_main_statut_affiche_le_state(config_test, appels, capsys):
    assert api.main(["statut", "1"]) == 0
    assert appels[0]["methode"] == "get"
    assert appels[0]["url"] == URL_STATUT_1
    assert "new" in _sans_cle(capsys).out


def test_main_statut_identifiant_invalide_donne_code_1(config_test, appels, capsys):
    assert api.main(["statut", "1/../accounts"]) == 1
    assert appels == []
    _sans_cle(capsys)


@pytest.mark.parametrize("argv", [[], ["inconnu"]])
def test_main_usage_incorrect_donne_code_2_sans_appel(config_test, appels, argv):
    with pytest.raises(SystemExit) as sortie:
        api.main(argv)
    assert sortie.value.code == 2
    assert appels == []


def test_main_cle_de_production_remonte_system_exit(config_test, appels, monkeypatch, sortie_factice):
    monkeypatch.setattr(api, "CLE", "prod_abc")
    with pytest.raises(SystemExit):
        api.main(["importer", "F2026-041"])
    assert appels == []


# --- Corrections du relecteur (étape 11) --------------------------------------

def _capture_sans_cle(capsys):
    capture = capsys.readouterr()
    assert CLE_FACTICE not in capture.out
    assert CLE_FACTICE not in capture.err
    return capture


# 1. ping

def test_main_ping_code_0_sur_http_200(config_test, appels, capsys):
    assert api.main(["ping"]) == 0
    assert "200" in _capture_sans_cle(capsys).out


@pytest.mark.parametrize("code", [401, 500])
def test_main_ping_code_1_et_code_http_affiche_sur_erreur(config_test, faux_reseau, capsys, code):
    faux_reseau(get=FausseReponse(code, texte="erreur serveur"))
    assert api.main(["ping"]) == 1
    capture = _capture_sans_cle(capsys)
    assert str(code) in capture.out + capture.err


@pytest.mark.parametrize("exception", [api.requests.Timeout("delai test_cle_factice"), api.requests.ConnectionError("coupure test_cle_factice")])
def test_main_ping_erreur_reseau_donne_code_1_et_message_court(config_test, faux_reseau, capsys, exception):
    faux_reseau(get=exception)
    assert api.main(["ping"]) == 1
    capture = _capture_sans_cle(capsys)
    assert "pas de réponse" in (capture.out + capture.err).lower()
    assert "Traceback" not in capture.out + capture.err
    assert len(capture.out + capture.err) < 400


@pytest.mark.parametrize("code", [200, 401, 500])
def test_main_ping_masque_la_cle_presente_dans_le_corps(config_test, faux_reseau, capsys, code):
    faux_reseau(get=FausseReponse(code, {"accounts": []}, texte="corps avec test_cle_factice dedans"))
    api.main(["ping"])
    _capture_sans_cle(capsys)


# 2. collision de noms de fichier

@pytest.mark.parametrize("autre_numero", ["f2026-041", "F2026/041", "F2026 041"])
def test_collision_de_noms_de_fichier_est_refusee_sans_appel_ni_lecture(config_test, appels, facture_par_numero, tmp_path, monkeypatch, autre_numero):
    # F2026/041 et F2026 041 donnent « F2026-041 » ; « f2026-041 » ne diffère que par la casse (macOS).
    facture = facture_par_numero("F2026-041")
    autre = copy.deepcopy(facture)
    autre["numero_facture"] = autre_numero
    dossier = _dossier_avec(tmp_path, "F2026-041.pdf")
    ouverts = []
    open_reel = builtins.open

    def open_espion(fichier, *args, **kwargs):
        ouverts.append(str(fichier))
        return open_reel(fichier, *args, **kwargs)

    with monkeypatch.context() as m:
        m.setattr(builtins, "open", open_espion)
        with pytest.raises(ValueError):
            api.importer_depuis_tableur("F2026-041", "pdf", factures=[facture, autre], dossier=dossier)
    assert [chemin for chemin in ouverts if "F2026-041" in chemin] == []
    assert appels == []


# 3. exceptions réseau : la référence à l'exception d'origine est coupée

class TimeoutAvecRequete(api.requests.Timeout):
    def __init__(self):
        super().__init__("delai depasse")
        self.request = type("Requete", (), {"headers": {"X-B2B-API-Key": CLE_FACTICE}})()


def test_import_erreur_reseau_coupe_cause_et_contexte(config_test, faux_reseau, tmp_path):
    faux_reseau(post=TimeoutAvecRequete())
    fichier = _fichier(tmp_path, "F2026-041.pdf", PDF_FACTICE)
    with pytest.raises(RuntimeError) as erreur:
        api.importer_facture(str(fichier))
    assert erreur.value.__cause__ is None
    assert erreur.value.__context__ is None


def test_lire_statut_erreur_reseau_coupe_cause_et_contexte(config_test, faux_reseau):
    faux_reseau(get=TimeoutAvecRequete())
    with pytest.raises(RuntimeError) as erreur:
        api.lire_statut(1)
    assert erreur.value.__cause__ is None
    assert erreur.value.__context__ is None


# 4. texte venu du serveur masqué à l'affichage

def test_main_importer_masque_la_cle_dans_le_message_d_erreur_du_serveur(config_test, faux_reseau, sortie_factice, capsys):
    facture = {"id": 2, "state": "error", "error_message": "refus pour la cle test_cle_factice"}
    faux_reseau(post=FausseReponse(201, {"invoice": facture}))
    assert api.main(["importer", "F2026-041"]) == 1
    capture = _capture_sans_cle(capsys)
    assert "***" in capture.out + capture.err


def test_main_importer_masque_la_cle_dans_id_et_state(config_test, faux_reseau, sortie_factice, capsys):
    facture = {"id": "test_cle_factice", "state": "new test_cle_factice"}
    faux_reseau(post=FausseReponse(201, {"invoice": facture}))
    api.main(["importer", "F2026-041"])
    _capture_sans_cle(capsys)


def test_main_statut_masque_la_cle_dans_le_state(config_test, faux_reseau, capsys):
    faux_reseau(get=FausseReponse(200, {"invoice": {"id": 1, "state": "etat test_cle_factice"}}))
    api.main(["statut", "1"])
    _capture_sans_cle(capsys)


# 5. ACCOUNT_ID non numérique : SystemExit, comme _verifier_config

@pytest.mark.parametrize("compte", ["", "27/48", "abc"])
def test_import_refuse_un_account_id_non_numerique_sans_appel(config_test, appels, monkeypatch, tmp_path, compte):
    monkeypatch.setattr(api, "ACCOUNT_ID", compte)
    fichier = _fichier(tmp_path, "F2026-041.pdf", PDF_FACTICE)
    with pytest.raises(SystemExit):
        api.importer_facture(str(fichier))
    assert appels == []


# ---------------------------------------------------------------------------
# Vendeur privé : option --vendeur-prive (plan 2026-10-20, section 3 étape 5 et section 4.5).
# Les fichiers privés sont de faux fichiers dans tmp_path, avec des valeurs sentinelles fictives ; aucun test
# n'ouvre data/prive/ (surveiller_ouvertures l'interdit). Module testé : src/envoyer_b2brouter.py (dev-api).
# ---------------------------------------------------------------------------
from tests.aide_vendeur_prive import (ecrire_faux, faux_vendeur, pointer_vers, surveiller_ouvertures,  # noqa: E402
                                      SENTINELLES)

PDF_PRIVE = b"%PDF-1.7 factice prive"
XML_PRIVE = b"<xml>prive</xml>"
PDF_FICTIF_NON_PRIVE = b"%PDF-1.7 factice fictif"


def _sans_sentinelle_ni_cle(capsys):
    capture = capsys.readouterr()
    for secret in SENTINELLES + (CLE_FACTICE,):
        assert secret not in capture.out, f"{secret} dans la sortie standard"
        assert secret not in capture.err, f"{secret} dans la sortie d'erreur"
    return capture


@pytest.fixture
def sortie_privee(monkeypatch, tmp_path):
    """SORTIE -> tmp_path/sortie ; fichiers privés factices dans sortie/prive/ ; un fichier non privé de même
    numéro dans sortie/ pour détecter tout repli."""
    sortie = tmp_path / "sortie"
    (sortie / "prive").mkdir(parents=True)
    (sortie / "prive" / "F2026-045.pdf").write_bytes(PDF_PRIVE)
    (sortie / "prive" / "F2026-045.xml").write_bytes(XML_PRIVE)
    (sortie / "F2026-045.pdf").write_bytes(PDF_FICTIF_NON_PRIVE)
    (sortie / "F2026-045.xml").write_bytes(b"<xml>fictif</xml>")
    monkeypatch.setattr(api, "SORTIE", sortie)
    return sortie


def _faux_prive(monkeypatch, tmp_path, contenu=None):
    """Écrit un faux vendeur.json dans tmp_path/entree et fait pointer VENDEUR_PRIVE dessus."""
    faux = ecrire_faux(tmp_path / "entree", contenu)
    pointer_vers(monkeypatch, faux, api)
    return faux


def test_main_vendeur_prive_importe_le_pdf_du_dossier_prive(config_test, appels, sortie_privee, capsys, monkeypatch,
                                                           tmp_path):
    _faux_prive(monkeypatch, tmp_path)
    with surveiller_ouvertures(monkeypatch):
        code = api.main(["importer", "F2026-045", "--vendeur-prive"])
    assert code == 0
    assert len(appels) == 1
    assert appels[0]["methode"] == "post"
    assert appels[0]["url"] == URL_IMPORT
    assert appels[0]["data"] == PDF_PRIVE, "le fichier de output/prive/ et non celui de output/"
    assert appels[0]["params"]["send_after_import"] == "false"
    sortie = _sans_sentinelle_ni_cle(capsys).out
    assert "id : 1" in sortie


def test_main_vendeur_prive_format_xml_importe_le_xml_du_dossier_prive(config_test, appels, sortie_privee, capsys,
                                                                      monkeypatch, tmp_path):
    _faux_prive(monkeypatch, tmp_path)
    assert api.main(["importer", "F2026-045", "--vendeur-prive", "--format", "xml"]) == 0
    assert len(appels) == 1
    assert appels[0]["data"] == XML_PRIVE
    _sans_sentinelle_ni_cle(capsys)


def test_main_vendeur_prive_controle_les_mentions_de_la_facture_fusionnee(config_test, appels, monkeypatch,
                                                                         sortie_privee, tmp_path, capsys):
    _faux_prive(monkeypatch, tmp_path, {**faux_vendeur(), "vendeur_siren": "123456789"})
    assert api.main(["importer", "F2026-045", "--vendeur-prive"]) == 1
    capture = _sans_sentinelle_ni_cle(capsys)
    assert "vendeur_siren:invalide" in capture.err
    assert appels == []


def test_main_vendeur_prive_fichier_absent_code_1_sans_appel(config_test, appels, sortie_privee, monkeypatch,
                                                            tmp_path, capsys):
    pointer_vers(monkeypatch, tmp_path / "entree" / "absent.json", api)
    assert api.main(["importer", "F2026-045", "--vendeur-prive"]) == 1
    _sans_sentinelle_ni_cle(capsys)
    assert appels == []


def test_main_vendeur_prive_sans_fichier_genere_ne_se_replie_pas_sur_le_fichier_fictif(
        config_test, appels, sortie_privee, capsys, monkeypatch, tmp_path):
    """output/prive/ vide mais output/F2026-045.pdf présent : FileNotFoundError, donc code 1, aucun appel."""
    _faux_prive(monkeypatch, tmp_path)
    for fichier in (sortie_privee / "prive").iterdir():
        fichier.unlink()
    assert api.main(["importer", "F2026-045", "--vendeur-prive"]) == 1
    assert appels == []
    _sans_sentinelle_ni_cle(capsys)


def test_importer_depuis_tableur_vendeur_prive_leve_file_not_found_sans_repli(config_test, appels, sortie_privee,
                                                                             monkeypatch, tmp_path):
    faux = _faux_prive(monkeypatch, tmp_path)
    for fichier in (sortie_privee / "prive").iterdir():
        fichier.unlink()
    with pytest.raises(FileNotFoundError):
        api.importer_depuis_tableur("F2026-045", "pdf", vendeur_prive=faux)
    assert appels == []


def test_importer_depuis_tableur_accepte_le_parametre_vendeur_prive(config_test, appels, sortie_privee,
                                                                   monkeypatch, tmp_path):
    faux = _faux_prive(monkeypatch, tmp_path)
    resultat = api.importer_depuis_tableur("F2026-045", "pdf", vendeur_prive=faux)
    assert resultat == {"id": 1, "state": "new"}
    assert appels[0]["data"] == PDF_PRIVE


def test_importer_depuis_tableur_sans_vendeur_prive_envoie_le_fichier_de_output(config_test, appels, sortie_privee,
                                                                               factures):
    """Sans option, F2026-045 est contrôlée avec son vendeur fictif (franchise : pas de numéro de TVA exigé)
    et part avec le fichier de output/, jamais celui de output/prive/."""
    api.importer_depuis_tableur("F2026-045", "pdf", factures=factures, dossier=sortie_privee)
    assert len(appels) == 1
    assert appels[0]["data"] == PDF_FICTIF_NON_PRIVE


def test_main_sans_option_importe_le_fichier_de_output_et_n_ouvre_pas_le_fichier_prive(
        config_test, appels, sortie_privee, capsys, monkeypatch, tmp_path):
    _faux_prive(monkeypatch, tmp_path)
    with surveiller_ouvertures(monkeypatch) as ouverts:
        code = api.main(["importer", "F2026-045"])
    assert code == 0
    assert len(appels) == 1
    assert appels[0]["data"] == PDF_FICTIF_NON_PRIVE
    assert [chemin for chemin in ouverts if "vendeur.json" in chemin] == []
    _sans_sentinelle_ni_cle(capsys)


def test_main_vendeur_prive_043_reste_refusee_pour_l_acheteur(config_test, appels, sortie_privee, capsys,
                                                             monkeypatch, tmp_path):
    _faux_prive(monkeypatch, tmp_path)
    assert api.main(["importer", "F2026-043", "--vendeur-prive"]) == 1
    capture = _sans_sentinelle_ni_cle(capsys)
    assert "acheteur_siren" in capture.err
    assert appels == []


def test_main_vendeur_prive_n_envoie_jamais_la_facture(config_test, appels, sortie_privee, monkeypatch, tmp_path):
    _faux_prive(monkeypatch, tmp_path)
    api.main(["importer", "F2026-045", "--vendeur-prive"])
    assert len(appels) == 1, "l'import doit avoir eu lieu pour que ce test ait un sens"
    assert appels[0]["params"]["send_after_import"] == "false"


# ---------------------------------------------------------------------------
# tester_connexion() pour l'interface web (plan 2026-10-21-interface-web, étape 5, agent dev-api).
# Rend exactement {"ok": bool, "code_http": int, "compte_trouve": bool} : aucun nom, adresse, e-mail ni extrait
# du corps. ping() ne change pas (ses tests existent plus haut).
# ---------------------------------------------------------------------------
EMAIL_SENTINELLE_COMPTE = "sentinelle@exemple.invalid"


def _comptes(*identifiants):
    return FausseReponse(200, {"accounts": [{"id": i, "name": "X", "email": EMAIL_SENTINELLE_COMPTE,
                                             "address": "ADRESSE_SENTINELLE_42"} for i in identifiants]},
                         texte=f"{CLE_FACTICE} {EMAIL_SENTINELLE_COMPTE}")


def test_tester_connexion_compte_trouve(config_test, faux_reseau):
    journal = faux_reseau(get=_comptes(274804))
    assert api.tester_connexion() == {"ok": True, "code_http": 200, "compte_trouve": True}
    assert len(journal) == 1
    assert journal[0]["methode"] == "get"
    assert journal[0]["url"] == "https://api-staging.b2brouter.net/accounts"
    assert journal[0]["headers"]["X-B2B-API-Key"] == CLE_FACTICE
    assert journal[0]["timeout"]


def test_tester_connexion_ne_rend_que_trois_cles_sans_donnee_du_compte(config_test, faux_reseau):
    faux_reseau(get=_comptes(274804))
    resultat = api.tester_connexion()
    assert set(resultat) == {"ok", "code_http", "compte_trouve"}
    texte = repr(resultat)
    for interdit in (EMAIL_SENTINELLE_COMPTE, "ADRESSE_SENTINELLE_42", CLE_FACTICE, "name"):
        assert interdit not in texte


def test_tester_connexion_compte_different(config_test, faux_reseau):
    faux_reseau(get=_comptes(1))
    assert api.tester_connexion() == {"ok": True, "code_http": 200, "compte_trouve": False}


def test_tester_connexion_trouve_le_compte_parmi_plusieurs(config_test, faux_reseau):
    faux_reseau(get=_comptes(1, 274804, 2))
    assert api.tester_connexion()["compte_trouve"] is True


def test_tester_connexion_identifiant_texte_accepte(config_test, faux_reseau):
    faux_reseau(get=_comptes("274804"))
    assert api.tester_connexion()["compte_trouve"] is True


def test_tester_connexion_401(config_test, faux_reseau):
    faux_reseau(get=FausseReponse(401, {"error": CLE_FACTICE}, texte=CLE_FACTICE))
    assert api.tester_connexion() == {"ok": False, "code_http": 401, "compte_trouve": False}


@pytest.mark.parametrize("donnees", [None, "pas un objet", {"accounts": "non"}, {"accounts": [None, 3]}, {}])
def test_tester_connexion_corps_inattendu_ne_leve_pas_et_ne_trouve_pas_le_compte(config_test, faux_reseau, donnees):
    faux_reseau(get=FausseReponse(200, donnees))
    assert api.tester_connexion() == {"ok": True, "code_http": 200, "compte_trouve": False}


def test_tester_connexion_corps_non_json(config_test, faux_reseau):
    faux_reseau(get=ReponseNonJson(200))
    assert api.tester_connexion() == {"ok": True, "code_http": 200, "compte_trouve": False}


def test_tester_connexion_erreur_reseau_leve_runtimeerror_sans_la_cle(config_test, faux_reseau):
    import requests

    faux_reseau(get=requests.Timeout("délai " + CLE_FACTICE))
    with pytest.raises(RuntimeError) as erreur:
        api.tester_connexion()
    assert CLE_FACTICE not in str(erreur.value)
    assert erreur.value.__cause__ is None and erreur.value.__context__ is None


@pytest.mark.parametrize("cle", ["prod_abc", "", "live_xyz"])
def test_tester_connexion_refuse_une_cle_hors_test_sans_appel(config_test, faux_reseau, monkeypatch, cle):
    journal = faux_reseau(get=_comptes(274804))
    monkeypatch.setattr(api, "CLE", cle)
    with pytest.raises(SystemExit):
        api.tester_connexion()
    assert journal == []


def test_ping_garde_sa_sortie_en_ligne_de_commande(config_test, faux_reseau, capsys):
    """ping() ne change pas : il affiche toujours le compte (décision à part, docs/06 point 3)."""
    faux_reseau(get=FausseReponse(200, {"accounts": [{"id": 274804, "name": "Amad Diallo EI"}]}))
    api.ping()
    assert "274804" in capsys.readouterr().out
