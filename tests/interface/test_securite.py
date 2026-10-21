"""Étapes 1 à 4 : socle de sécurité de l'interface locale (src/interface/app.py, dev-interface).

Écoute sur 127.0.0.1 seulement, contrôle de Host, CSP, pas de debug, page 500 sans trace, CSRF sur tout ce qui
écrit, aucune ressource externe, les sys.exit des modules ne coupent pas une requête.
"""
import errno
import re

import flask
import pytest

import lire_tableur
from tests.aide_vendeur_prive import DEPOT, VRAI_DOSSIER_PRIVE, ecrire_faux, faux_vendeur, pointer_vers, \
    surveiller_ouvertures
from tests.conftest import VENDEUR_PRIVE_ORIGINAL
from tests.interface.conftest import page

DOSSIER_INTERFACE = DEPOT / "src" / "interface"


# --- Host (contre le DNS rebinding) ---------------------------------------------------------------------

@pytest.mark.parametrize("base", ["http://evil.example", "http://evil.example:8765", "http://127.0.0.1:9999",
                                  "http://localhost.evil.example:8765", "http://127.0.0.1.evil.example:8765"])
def test_host_inconnu_refuse_en_400(client, base):
    assert client.get("/", base_url=base).status_code == 400


@pytest.mark.parametrize("base", ["http://127.0.0.1:8765", "http://localhost:8765", "http://localhost"])
def test_host_admis_repond_200(client, base):
    assert client.get("/", base_url=base).status_code == 200


def test_host_est_controle_aussi_sur_les_autres_routes(client):
    assert client.get("/factures/F2026-041", base_url="http://evil.example").status_code == 400


# --- En-têtes ----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("url", ["/", "/factures/F2026-041", "/factures/F2026-999"])
def test_en_tetes_de_securite(client, url):
    entetes = client.get(url).headers
    csp = entetes["Content-Security-Policy"]
    for directive in ("default-src 'self'", "frame-ancestors 'self'", "base-uri 'none'", "form-action 'self'"):
        assert directive in csp
    assert entetes["X-Content-Type-Options"] == "nosniff"
    assert entetes["Referrer-Policy"] == "no-referrer"
    assert "no-store" in entetes["Cache-Control"]


def test_la_page_contient_le_jeton_csrf(client):
    meta = page(client.get("/")).xpath('//meta[@name="csrf-token"]')
    assert len(meta) == 1
    assert len(meta[0].get("content")) > 20


# --- Pas de debug, clé secrète, lancement -------------------------------------------------------------------

def test_pas_de_debug_meme_avec_flask_debug(monkeypatch):
    monkeypatch.setenv("FLASK_DEBUG", "1")
    from interface.app import creer_app

    assert creer_app({"TESTING": True}).debug is False


def test_cle_secrete_tiree_a_chaque_creation(monkeypatch):
    from interface.app import creer_app

    a, b = creer_app({"TESTING": True}), creer_app({"TESTING": True})
    assert len(a.config["SECRET_KEY"]) >= 32
    assert a.config["SECRET_KEY"] != b.config["SECRET_KEY"]


def test_creer_app_sans_argument_et_csrf_actif():
    from interface.app import creer_app

    app = creer_app()
    assert isinstance(app, flask.Flask)
    assert app.config.get("WTF_CSRF_ENABLED", True) is not False


def test_lancer_ecoute_sur_127_0_0_1_sans_debug(monkeypatch):
    monkeypatch.setenv("FLASK_DEBUG", "1")
    appels = []

    def espion(self, *args, **kwargs):
        appels.append((args, kwargs))

    monkeypatch.setattr(flask.Flask, "run", espion)
    from interface.app import lancer

    lancer(ouvrir_navigateur=False)
    assert len(appels) == 1
    args, kwargs = appels[0]
    assert kwargs.get("host") == "127.0.0.1"
    assert kwargs.get("port") == 8765
    assert kwargs.get("debug") is False
    assert kwargs.get("use_reloader") is False


def test_lancer_ouvre_le_navigateur_sur_l_adresse_locale(monkeypatch):
    import threading
    import webbrowser

    minuteurs = []

    class FauxMinuteur:
        def __init__(self, intervalle, fonction, args=None, kwargs=None):
            self.intervalle, self.fonction, self.args = intervalle, fonction, list(args or [])
            self.demarre = False
            minuteurs.append(self)

        def start(self):
            self.demarre = True

    ouvertures = []
    monkeypatch.setattr(threading, "Timer", FauxMinuteur)
    monkeypatch.setattr(webbrowser, "open", lambda url, *a, **k: ouvertures.append(url))
    monkeypatch.setattr(flask.Flask, "run", lambda self, *a, **k: None)
    from interface.app import lancer

    lancer(ouvrir_navigateur=True)
    assert len(minuteurs) == 1 and minuteurs[0].demarre
    assert "http://127.0.0.1:8765/" in minuteurs[0].args
    # Si le minuteur déclenche sa fonction, c'est bien webbrowser.open avec cette adresse.
    minuteurs[0].fonction(*minuteurs[0].args)
    assert ouvertures == ["http://127.0.0.1:8765/"]


def test_lancer_sans_navigateur_ne_cree_aucun_minuteur(monkeypatch):
    import threading

    monkeypatch.setattr(threading, "Timer", lambda *a, **k: pytest.fail("minuteur créé"))
    monkeypatch.setattr(flask.Flask, "run", lambda self, *a, **k: None)
    from interface.app import lancer

    lancer(ouvrir_navigateur=False)


def test_port_deja_pris_donne_un_message_clair_et_le_code_1(monkeypatch, capsys):
    def occupe(self, *args, **kwargs):
        raise OSError(errno.EADDRINUSE, "Address already in use")

    monkeypatch.setattr(flask.Flask, "run", occupe)
    from interface.app import lancer

    try:
        code = lancer(ouvrir_navigateur=False)
    except SystemExit as sortie:
        code = sortie.code
    assert code == 1
    capture = capsys.readouterr()
    assert "8765" in capture.out + capture.err
    assert "Traceback" not in capture.out + capture.err


# --- Page 500 ------------------------------------------------------------------------------------------------

def test_erreur_500_page_francaise_sans_trace_ni_texte_d_exception():
    from interface.app import creer_app

    app = creer_app({"TESTING": False, "PROPAGATE_EXCEPTIONS": False})

    @app.route("/_boom_test")
    def boom():
        raise RuntimeError("TEXTE_SECRET_DE_L_EXCEPTION")

    reponse = app.test_client().get("/_boom_test")
    texte = reponse.get_data(as_text=True)
    assert reponse.status_code == 500
    assert "Traceback" not in texte
    assert "TEXTE_SECRET_DE_L_EXCEPTION" not in texte
    assert "RuntimeError" not in texte
    assert "erreur" in texte.lower()
    assert "Content-Security-Policy" in reponse.headers


def test_page_404_sans_trace(client):
    reponse = client.get("/n_existe_pas")
    assert reponse.status_code == 404
    assert "Traceback" not in reponse.get_data(as_text=True)


# --- Aucune ressource externe ----------------------------------------------------------------------------------

def _fichiers_front():
    fichiers = [p for d in ("templates", "static") for p in (DOSSIER_INTERFACE / d).rglob("*") if p.is_file()]
    assert fichiers, "src/interface/templates et src/interface/static doivent contenir des fichiers"
    return fichiers


def test_aucune_url_externe_dans_les_gabarits_et_les_fichiers_statiques():
    for fichier in _fichiers_front():
        contenu = fichier.read_text(encoding="utf-8")
        assert "http://" not in contenu and "https://" not in contenu, fichier.name
        assert "//cdn" not in contenu, fichier.name


def test_scripts_et_feuilles_de_style_viennent_de_static():
    assert list((DOSSIER_INTERFACE / "templates").rglob("*.html")), "gabarits attendus dans src/interface/templates"
    motif = re.compile(r"<(?:script[^>]*\ssrc|link[^>]*\shref)=[\"']([^\"']+)[\"']")
    for fichier in (DOSSIER_INTERFACE / "templates").rglob("*.html"):
        for valeur in motif.findall(fichier.read_text(encoding="utf-8")):
            assert valeur.startswith("/static/") or valeur.startswith("{{ url_for('static'") \
                or valeur.startswith('{{ url_for("static"'), (fichier.name, valeur)


@pytest.mark.parametrize("url", ["/", "/factures/F2026-041", "/factures/F2026-043"])
def test_pages_rendues_sans_ressource_externe(client, url):
    reponse = client.get(url)
    texte = reponse.get_data(as_text=True)
    assert "http://" not in texte and "https://" not in texte
    document = page(reponse)
    for balise, attribut in (("script", "src"), ("link", "href"), ("img", "src"), ("iframe", "src")):
        for valeur in document.xpath(f"//{balise}/@{attribut}"):
            assert valeur.startswith("/"), (balise, valeur)


def test_les_fichiers_statiques_sont_servis(client):
    for chemin in ("/static/app.css", "/static/app.js"):
        reponse = client.get(chemin)
        assert reponse.status_code == 200, chemin


def test_app_js_envoie_le_jeton_csrf(client):
    js = client.get("/static/app.js").get_data(as_text=True)
    assert "X-CSRFToken" in js
    assert "csrf-token" in js


# --- CSRF et méthodes -------------------------------------------------------------------------------------------

def _routes_post(app):
    for regle in app.url_map.iter_rules():
        if "POST" in regle.methods and regle.endpoint != "static":
            yield regle


def test_toute_route_post_exige_le_jeton_csrf(client, sortie, faux_mustang):
    appels = faux_mustang("<validation><summary status=\"valid\"/></validation>")
    routes = list(_routes_post(client.app))
    assert routes, "l'interface doit exposer au moins une route POST (génération, validation)"
    for regle in routes:
        url = re.sub(r"<[^>]*numero>", "F2026-041", regle.rule)
        reponse = client.post(url, json={})
        assert reponse.status_code == 400, (regle.rule, reponse.status_code)
    assert appels == [], "Mustang a été appelé sans jeton CSRF"
    assert list(sortie.iterdir()) == [], "un fichier a été écrit sans jeton CSRF"


def test_un_mauvais_jeton_csrf_est_refuse(client, sortie):
    reponse = client.post("/api/factures/F2026-041/generer", json={}, headers={"X-CSRFToken": "mauvais"})
    assert reponse.status_code == 400
    assert list(sortie.iterdir()) == []


@pytest.mark.parametrize("url", ["/api/factures/F2026-041/generer", "/api/factures/F2026-041/valider"])
def test_une_action_en_get_est_refusee_en_405(client, sortie, url):
    assert client.get(url).status_code == 405
    assert list(sortie.iterdir()) == []


# --- sys.exit des modules existants ---------------------------------------------------------------------------------

def test_sans_arret_laisse_passer_une_valeur_normale():
    from interface.app import _sans_arret

    assert _sans_arret(lambda a, b: a + b, 1, 2) == 3


def test_sans_arret_transforme_systemexit_en_runtimeerror_avec_le_message():
    """Choix du testeur (le plan dit « message affiché ») : SystemExit("texte") devient RuntimeError("texte")."""
    from interface.app import _sans_arret

    def quitte():
        raise SystemExit("Mustang introuvable : exemple")

    with pytest.raises(RuntimeError) as erreur:
        _sans_arret(quitte)
    assert "Mustang introuvable" in str(erreur.value)


# --- La protection de data/prive/ couvre aussi tests/interface/ ----------------------------------------------------------

def test_la_fixture_autouse_protege_aussi_ce_dossier():
    chemin = lire_tableur.VENDEUR_PRIVE
    assert chemin != VENDEUR_PRIVE_ORIGINAL
    assert VRAI_DOSSIER_PRIVE not in [chemin, *chemin.parents]
    assert not chemin.exists()


def test_les_pages_n_ouvrent_jamais_data_prive_ni_le_fichier_vendeur(client, monkeypatch, tmp_path, sortie):
    faux = ecrire_faux(tmp_path / "entree", {**faux_vendeur()})
    pointer_vers(monkeypatch, faux)
    with surveiller_ouvertures(monkeypatch) as ouverts:
        for url in ("/", "/factures/F2026-041", "/factures/F2026-045", "/factures/F2026-043"):
            assert client.get(url).status_code == 200
    assert [p for p in ouverts if "vendeur.json" in p] == []


# --- /favicon.ico (retour du 21/10/2026) -------------------------------------------------------------------------------

def test_favicon_ne_donne_pas_de_404(client):
    """Le navigateur demande /favicon.ico : 404 produit une erreur dans sa console. 204, ou une icône locale."""
    reponse = client.get("/favicon.ico")
    assert reponse.status_code in (200, 204)
    if reponse.status_code == 200:
        assert reponse.mimetype.startswith("image/")
        assert reponse.get_data()
    else:
        assert reponse.get_data() == b""
    assert "default-src 'self'" in reponse.headers["Content-Security-Policy"]


def test_favicon_repond_aussi_a_l_hote_controle(client):
    assert client.get("/favicon.ico", base_url="http://evil.example").status_code == 400
