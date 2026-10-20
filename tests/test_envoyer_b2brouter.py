"""Tests unitaires de l'intégration B2Brouter. Aucun accès réseau : requests est remplacé par des faux."""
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


# Spécification de l'import : xfail tant que importer_facture lève NotImplementedError.

@pytest.mark.xfail(raises=NotImplementedError, reason="importer_facture non implémenté", strict=False)
def test_import_appelle_la_bonne_url(config_test, appels, tmp_path):
    fichier = tmp_path / "F2026-041.xml"
    fichier.write_bytes(b"<xml/>")
    api.importer_facture(str(fichier), envoyer=False)
    appel = appels[0]
    assert appel["methode"] == "post"
    assert appel["url"] == "https://api-staging.b2brouter.net/accounts/274804/invoices/import"
    assert appel["headers"]["X-B2B-API-Key"] == "test_cle_factice"
    assert appel["timeout"]


@pytest.mark.xfail(raises=NotImplementedError, reason="importer_facture non implémenté", strict=False)
def test_import_transmet_send_after_import(config_test, appels, tmp_path):
    fichier = tmp_path / "F2026-041.xml"
    fichier.write_bytes(b"<xml/>")
    api.importer_facture(str(fichier), envoyer=True)
    params = appels[0].get("params") or {}
    assert str(params.get("send_after_import")).lower() == "true"


@pytest.mark.xfail(raises=NotImplementedError, reason="importer_facture non implémenté", strict=False)
def test_import_refuse_une_cle_de_production(config_test, appels, monkeypatch, tmp_path):
    monkeypatch.setattr(api, "CLE", "prod_abc")
    fichier = tmp_path / "F2026-041.xml"
    fichier.write_bytes(b"<xml/>")
    with pytest.raises(SystemExit):
        api.importer_facture(str(fichier))
    assert appels == []


@pytest.mark.xfail(raises=NotImplementedError, reason="lire_statut non implémenté", strict=False)
def test_lire_statut(config_test, appels):
    api.lire_statut(1)
    assert appels[0]["url"] == "https://api-staging.b2brouter.net/invoices/1"
