"""Fixtures de l'interface web locale (plan 2026-10-21-interface-web, section 4).

Aucun réseau, aucun Java, jamais data/prive/ (la fixture autouse de tests/conftest.py redirige VENDEUR_PRIVE
vers un chemin inexistant ; elle s'applique à tout le dossier tests/, donc aussi ici).
Les fixtures n'importent pas l'application avant l'usage : tant que src/interface/ n'existe pas, chaque test
ÉCHOUE dans son corps (ModuleNotFoundError) au lieu de casser la collecte.
"""
import os
import re
import shutil
import subprocess
import time
from types import SimpleNamespace
from html import unescape
from pathlib import Path

import pytest
import requests
from lxml import html as lxml_html

import creer_facturx
import generer_xml
import valider

RAPPORTS = Path(__file__).resolve().parent / "rapports"
URL_CSRF = re.compile(r'<meta\s+name="csrf-token"\s+content="([^"]+)"')


class ClientParesseux:
    """Client de test créé au premier usage : `creer_app({"TESTING": True})`, CSRF actif (choix 16)."""

    def __init__(self, config=None):
        self._config = {"TESTING": True, **(config or {})}
        self._app = None
        self._client = None

    @property
    def app(self):
        self._creer()
        return self._app

    def _creer(self):
        if self._client is None:
            from interface.app import creer_app

            self._app = creer_app(self._config)
            self._client = self._app.test_client()

    def __getattr__(self, nom):
        if nom.startswith("_"):
            raise AttributeError(nom)
        self._creer()
        return getattr(self._client, nom)


@pytest.fixture
def client():
    return ClientParesseux()


def jeton(client) -> str:
    """Jeton CSRF lu dans <meta name="csrf-token"> de la page d'accueil."""
    reponse = client.get("/")
    assert reponse.status_code == 200
    trouve = URL_CSRF.search(reponse.get_data(as_text=True))
    assert trouve, "la page d'accueil doit contenir <meta name=\"csrf-token\" content=\"...\">"
    return trouve.group(1)


def poster(client, url, json=None, avec_jeton=True, **kwargs):
    """POST avec le jeton dans X-CSRFToken (sauf avec_jeton=False)."""
    entetes = dict(kwargs.pop("headers", {}))
    if avec_jeton:
        entetes["X-CSRFToken"] = jeton(client)
    return client.post(url, json={} if json is None else json, headers=entetes, **kwargs)


def texte_page(reponse) -> str:
    """Texte visible d'une page HTML, espaces (dont insécables) normalisés."""
    brut = reponse.get_data(as_text=True)
    texte = lxml_html.fromstring(brut).text_content() if brut.strip() else ""
    return " ".join(unescape(texte).replace("\xa0", " ").replace(" ", " ").split())


def normaliser(texte: str) -> str:
    return " ".join(unescape(str(texte)).replace("\xa0", " ").replace(" ", " ").split())


def page(reponse):
    return lxml_html.fromstring(reponse.get_data(as_text=True))


def lire_rapport(nom: str) -> str:
    return (RAPPORTS / nom).read_text(encoding="utf-8")


@pytest.fixture(autouse=True)
def reseau_interdit(monkeypatch):
    def _interdit(*args, **kwargs):
        raise AssertionError("appel réseau")

    monkeypatch.setattr(requests, "get", _interdit)
    monkeypatch.setattr(requests, "post", _interdit)
    monkeypatch.setattr(requests.Session, "request", _interdit)


@pytest.fixture(autouse=True)
def mustang_interdit(monkeypatch):
    def _interdit(*args, **kwargs):
        raise AssertionError("appel de Mustang (subprocess.run)")

    monkeypatch.setattr(valider.subprocess, "run", _interdit)


@pytest.fixture
def sortie(monkeypatch, tmp_path):
    """Les DEUX constantes SORTIE (generer_xml et creer_facturx) vers tmp_path/output."""
    dossier = tmp_path / "output"
    dossier.mkdir()
    monkeypatch.setattr(generer_xml, "SORTIE", dossier)
    monkeypatch.setattr(creer_facturx, "SORTIE", dossier)
    return dossier


class _Resultat:
    def __init__(self, stdout="", stderr="", returncode=0):
        self.stdout, self.stderr, self.returncode = stdout, stderr, returncode


@pytest.fixture
def faux_mustang(monkeypatch, tmp_path):
    """Mustang factice : OUTILS -> tmp_path/outils (jar vide), subprocess.run -> rapport imposé.

    Usage : appels = faux_mustang(rapport_texte) ; ou faux_mustang(exception=TimeoutExpired(...)).
    """
    outils = tmp_path / "outils"
    outils.mkdir()
    (outils / "Mustang-CLI-2.26.0.jar").write_bytes(b"")
    monkeypatch.setattr(valider, "OUTILS", outils)
    appels = []

    def _regler(rapport="", exception=None):
        def _faux_run(commande, *args, **kwargs):
            appels.append(commande)
            if exception is not None:
                raise exception
            return _Resultat(stdout=rapport)

        monkeypatch.setattr(valider.subprocess, "run", _faux_run)
        return appels

    return _regler


def generer_fichiers(numero: str, sortie_dir: Path, factures) -> None:
    """Écrit XML et PDF Factur-X d'une facture fictive dans `sortie_dir` (sans passer par l'interface)."""
    facture = next(f for f in factures if f["numero_facture"] == numero)
    (sortie_dir / f"{numero}.xml").write_bytes(generer_xml.generer_xml(facture))
    (sortie_dir / f"{numero}.pdf").write_bytes(creer_facturx.creer_facturx(facture))


# --- Étapes 5 à 7 : faux B2Brouter, tableur copié, vendeur privé isolé --------------------------------------------------

import envoyer_b2brouter as api  # noqa: E402
import lire_tableur  # noqa: E402
from tests.aide_vendeur_prive import faux_vendeur, installer_garde_acces_prive, pointer_vers  # noqa: E402

URL_IMPORT = "https://api-staging.b2brouter.net/accounts/274804/invoices/import"
PDF_FACTICE = b"%PDF-1.7 factice interface"
EMAIL_SENTINELLE = "sentinelle@exemple.invalid"
CLE_FACTICE = "test_cle_factice"
ID_PRECEDENT = 828891


class FausseReponse:
    def __init__(self, status=200, donnees=None, texte="{}"):
        self.status_code = status
        self.ok = 200 <= status < 300
        self._donnees = donnees if donnees is not None else {}
        self.text = texte

    def json(self):
        return self._donnees


def reponse_comptes(identifiants=(274804,)):
    """Corps factice de /accounts : contient la clé, un e-mail et une adresse (qui ne doivent jamais ressortir)."""
    return FausseReponse(200, {"accounts": [
        {"id": i, "name": "Nom Sentinelle", "email": EMAIL_SENTINELLE, "address": "ADRESSE_SENTINELLE_42",
         "api_key": CLE_FACTICE} for i in identifiants]}, texte=f"{CLE_FACTICE} {EMAIL_SENTINELLE}")


@pytest.fixture
def cle_test(monkeypatch):
    monkeypatch.setattr(api, "CLE", CLE_FACTICE)
    monkeypatch.setattr(api, "VERSION", "2026-06-26")
    monkeypatch.setattr(api, "BASE", "https://api-staging.b2brouter.net")
    monkeypatch.setattr(api, "ACCOUNT_ID", "274804")


@pytest.fixture
def faux_b2b(monkeypatch, cle_test):
    """Faux requests.get/post de B2Brouter. faux_b2b(post=..., get=...) : une FausseReponse, une exception,
    ou une liste consommée dans l'ordre (la dernière se répète). Rend le journal des appels."""
    journal = []

    def installer(post=None, get=None):
        reponses = {
            "post": post if post is not None else FausseReponse(201, {"invoice": {"id": 1, "state": "new"}}),
            "get": get if get is not None else FausseReponse(200, {"invoice": {"id": 1, "state": "new"}}),
        }

        def faux(methode):
            def _appel(url, **kwargs):
                journal.append({"methode": methode, "url": url, **kwargs})
                reponse = reponses[methode]
                if isinstance(reponse, list):
                    reponse = reponse.pop(0) if len(reponse) > 1 else reponse[0]
                if isinstance(reponse, BaseException):
                    raise reponse
                return reponse
            return _appel

        monkeypatch.setattr(requests, "get", faux("get"))
        monkeypatch.setattr(requests, "post", faux("post"))
        return journal

    return installer


@pytest.fixture
def tableur_copie(monkeypatch, tmp_path):
    """Copie du tableur fictif dans tmp_path, avec une date de modification connue (il y a 1000 s)."""
    copie = tmp_path / "tableur" / "factures_fictives.xlsx"
    copie.parent.mkdir()
    shutil.copyfile(lire_tableur.TABLEUR, copie)
    ancien = time.time() - 1000
    os.utime(copie, (ancien, ancien))
    monkeypatch.setattr(lire_tableur, "TABLEUR", copie)
    return copie


def poser_pdf(chemin, tableur, plus_recent=True, contenu=PDF_FACTICE):
    """Écrit un PDF factice, plus récent (+100 s) ou plus ancien (-100 s) que le tableur."""
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_bytes(contenu)
    reference = tableur.stat().st_mtime
    date = reference + 100 if plus_recent else reference - 100
    os.utime(chemin, (date, date))


def historique_de(sortie_dir):
    import json

    fichier = sortie_dir / "interface" / "historique.json"
    return json.loads(fichier.read_text(encoding="utf-8")) if fichier.exists() else []


def isoler_vendeur(monkeypatch, tmp_path, ecrire=False, contenu=None):
    """Vendeur privé de test : tout est dans tmp_path, jamais le vrai data/prive/.

    DOSSIER_PRIVE et GITIGNORE (interface.vendeur) et lire_tableur.VENDEUR_PRIVE sont repointés ; le dossier
    n'est PAS créé (le formulaire doit le créer). ecrire=True écrit un faux vendeur.json.
    """
    import interface.vendeur as vendeur

    installer_garde_acces_prive(monkeypatch)
    dossier = tmp_path / "prive_test"
    gitignore = tmp_path / "gitignore_test"
    gitignore.write_text("data/prive/\n.env\n", encoding="utf-8")
    monkeypatch.setattr(vendeur, "DOSSIER_PRIVE", dossier)
    monkeypatch.setattr(vendeur, "GITIGNORE", gitignore)
    fichier = dossier / "vendeur.json"
    pointer_vers(monkeypatch, fichier)
    if ecrire:
        from tests.aide_vendeur_prive import ecrire_faux

        ecrire_faux(dossier, contenu)
        os.utime(fichier, (time.time() - 1000, time.time() - 1000))
    return SimpleNamespace(dossier=dossier, fichier=fichier, gitignore=gitignore)


def activer_mode_reel(client, actif=True):
    return poster(client, "/api/mode-vendeur", json={"actif": actif})
