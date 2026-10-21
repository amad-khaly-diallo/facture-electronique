"""Interface web locale du projet : factures, génération XML et PDF, validation Mustang, bac à sable B2Brouter,
vendeur réel (fichier privé) et contrôle d'un tableur déposé.

Lancement : python src/interface/app.py (ou double-clic sur src/interface/lancer.command).
L'interface n'écoute que sur 127.0.0.1 et ne contient aucune règle métier : elle appelle les fonctions de src/.
"""
import errno
import re
import secrets
import sys
import tempfile
import threading
import webbrowser
import zipfile
from datetime import datetime
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent
if str(SRC) not in sys.path:  # lancement par « python src/interface/app.py »
    sys.path.insert(0, str(SRC))

from flask import Flask, Response, jsonify, render_template, request, send_file, session, url_for  # noqa: E402
from flask_wtf.csrf import CSRFProtect  # noqa: E402
from werkzeug.exceptions import HTTPException, NotFound  # noqa: E402
from werkzeug.utils import secure_filename  # noqa: E402

import controles_fr  # noqa: E402
import creer_facturx  # noqa: E402
import envoyer_b2brouter  # noqa: E402
import generer_xml  # noqa: E402
import lire_tableur  # noqa: E402
import valider  # noqa: E402
from interface import formats, historique, libelles, vendeur  # noqa: E402
from interface.surete import masquer_donnees  # noqa: E402

ADRESSE = "127.0.0.1"
PORT = 8765
URL_ACCUEIL = f"http://{ADRESSE}:{PORT}/"
HOTES_ADMIS = {f"{ADRESSE}:{PORT}", f"localhost:{PORT}", "localhost"}  # contre le « DNS rebinding »
FORMAT_NUMERO = re.compile(r"[A-Za-z0-9+_-]{1,35}")
TAILLE_MAX_TABLEUR = 5 * 1024 * 1024
SIGNATURE_ZIP = b"PK\x03\x04"
ZIP_TAILLE_MAX = 50 * 1024 * 1024  # octets décompressés, au total (contre les « bombes zip »)
ZIP_ENTREES_MAX = 1000
VERROU_IMPORT = threading.Lock()  # contrôle du doublon, import et historique ne se font qu'un à la fois
CSP = "default-src 'self'; frame-ancestors 'self'; base-uri 'none'; form-action 'self'"

MESSAGES_HTTP = {
    400: ("Requête refusée", "La demande n'a pas été acceptée. Rechargez la page et recommencez."),
    403: ("Action refusée", "Cette action n'est pas permise pour le moment."),
    404: ("Page introuvable", "Cette page n'existe pas."),
    405: ("Action impossible", "Cette action n'est pas permise ici."),
    409: ("Action impossible pour le moment", "L'état actuel ne permet pas cette action."),
    413: ("Fichier trop gros", "Le fichier envoyé dépasse 5 Mo."),
    500: ("Une erreur est survenue", "Une erreur interne s'est produite. Rien n'a été envoyé. "
                                      "Rechargez la page ou relancez l'interface."),
}
MESSAGE_GENERER_D_ABORD = "Générez d'abord la facture."
MESSAGE_VENDEUR_INDISPONIBLE = ("Votre fichier vendeur est absent ou incomplet. "
                                "Corrigez-le sur la page « Mon vendeur », ou décochez le mode vendeur réel.")
EXPLICATIONS_B2BROUTER = (
    ("Number has already been taken", "Ce numéro de facture a déjà été importé dans B2Brouter."),
    ("do not belong to your companies",
     "Le vendeur ou le client de cette facture n'est pas l'entreprise de votre compte B2Brouter."),
)
MESSAGE_ERREUR_GENERIQUE = "B2Brouter signale une erreur sur cette facture (détail non affiché en mode vendeur réel)."
MESSAGE_XLSX = "Fichier refusé : un fichier .xlsx est attendu (un tableur Excel)."


class ArretEvite(RuntimeError):
    """Un sys.exit d'un module du projet (clé refusée, Mustang absent...) transformé en message."""


class ZipTropGros(Exception):
    """Le fichier déposé annonce trop d'entrées ou trop d'octets décompressés."""


class VendeurIndisponible(Exception):
    """Mode vendeur réel actif, mais le fichier privé est absent ou invalide."""


def _sans_arret(fonction, *args, **kwargs):
    """Appelle `fonction`; un sys.exit devient une ArretEvite (RuntimeError) qui porte son message."""
    try:
        return fonction(*args, **kwargs)
    except SystemExit as arret:
        raise ArretEvite(str(arret.code) if isinstance(arret.code, str) and arret.code
                         else "Opération impossible.") from None


def _refus(code: int, message: str):
    """Arrête la requête avec une page (ou un JSON pour /api/) qui porte ce message français."""
    erreur = NotFound() if code == 404 else HTTPException()
    erreur.code = code
    erreur.message_fr = message
    raise erreur


def _corps_json() -> dict:
    """Corps JSON de la requête : un objet, ou {} s'il n'y a pas de corps. Tout autre JSON donne 400."""
    corps = request.get_json(silent=True)
    if corps is None:
        return {}
    if not isinstance(corps, dict):
        _refus(400, "Le corps de la requête doit être un objet JSON.")
    return corps


def valider_numero(numero: str) -> str:
    """Numéro de facture admis (BR-FR-01 sans la barre oblique), sinon 404. À appeler avant tout chemin."""
    if not isinstance(numero, str) or not FORMAT_NUMERO.fullmatch(numero):
        _refus(404, "Cette facture n'existe pas.")
    return numero


def _charger_factures():
    """(factures, None) ou (None, message clair). Le chemin du tableur est lu à l'appel."""
    try:
        return lire_tableur.lire_factures(lire_tableur.TABLEUR), None
    except FileNotFoundError:
        return None, "Tableur introuvable : le fichier des factures n'existe pas à l'endroit prévu."
    except Exception:
        return None, ("Le tableur n'a pas pu être lu. Enregistrez-le dans Excel, fermez-le, "
                      "puis rechargez la page.")


def _trouver_facture(numero: str):
    """(facture, toutes les factures) du tableur ; 404 si le numéro est invalide ou absent."""
    valider_numero(numero)
    factures, message = _charger_factures()
    if factures is None:
        _refus(404, message)
    try:
        return envoyer_b2brouter.trouver_facture(numero, factures), factures
    except ValueError:
        _refus(404, "Cette facture n'existe pas dans le tableur.")


# --- Mode vendeur réel (session) ---------------------------------------------------------------------------------

def _mode_reel() -> bool:
    return bool(session.get("mode_reel"))


def _lire_vendeur_reel() -> dict:
    try:
        return lire_tableur.lire_vendeur_prive()
    except (FileNotFoundError, ValueError):
        raise VendeurIndisponible from None


def _vendeur_si_mode_reel():
    """Le vendeur du fichier privé si le mode est actif, sinon None (le fichier n'est alors jamais ouvert)."""
    return _lire_vendeur_reel() if _mode_reel() else None


def _facture_controlee(facture: dict, vendeur_reel) -> dict:
    return lire_tableur.appliquer_vendeur_prive(facture, vendeur_reel) if vendeur_reel is not None else facture


def _reel_pour_action(corps: dict) -> bool:
    """Le mode qui compte est celui de la session (sans la clé dans le corps, elle décide seule). Un corps qui
    demande le mode réel sans qu'il soit actif est refusé (403), et un corps qui demande explicitement le mode
    fictif alors que la session est en mode réel aussi (409) : avant toute lecture ou écriture."""
    if corps.get("vendeur_prive") is True and not _mode_reel():
        _refus(403, "Le mode vendeur réel n'est pas activé : cochez d'abord « Utiliser mon vendeur réel ».")
    if corps.get("vendeur_prive") is False and _mode_reel():  # la page affichée n'est plus à jour
        _refus(409, "Le mode a changé : rechargez la page, puis recommencez.")
    return _mode_reel()


def _dossier_sortie(reel: bool) -> Path:
    sortie = Path(generer_xml.SORTIE)
    return sortie / "prive" if reel else sortie


def _chemin_fichier(numero: str, extension: str, reel: bool = False):
    """Chemin du fichier généré s'il existe et reste dans son dossier de sortie, sinon None."""
    dossier = _dossier_sortie(reel)
    chemin = dossier / f"{generer_xml.nom_de_fichier(numero)}.{extension}"
    try:
        if chemin.resolve().is_relative_to(dossier.resolve()) and chemin.is_file():
            return chemin
    except OSError:
        pass
    return None


# --- Préparation des pages ----------------------------------------------------------------------------------------

def _anomalies(facture: dict) -> list:
    return [libelles.libelle_anomalie(code) for code in controles_fr.controler_mentions(facture)]


def _resume_liste(facture: dict, vendeur_reel=None, avec_liens: bool = True) -> dict:
    anomalies = _anomalies(_facture_controlee(facture, vendeur_reel))
    return {
        "numero": formats.texte_ou_tiret(facture.get("numero_facture")),
        "client": formats.texte_ou_tiret(facture.get("acheteur_raison_sociale")),
        "date": formats.formater_date(facture.get("date_emission")),
        "total_ttc": formats.formater_montant(facture.get("total_ttc")),
        "anomalies": anomalies,
        "etat": "anomalies" if anomalies else "conforme",
        "lien": avec_liens,
    }


def _adresse(facture: dict, prefixe: str) -> str:
    rue = formats.texte_ou_tiret(facture.get(f"{prefixe}_adresse"))
    ville = " ".join(str(facture.get(f"{prefixe}_{c}") or "").strip() for c in ("cp", "ville")).strip()
    pays = str(facture.get(f"{prefixe}_pays") or "").strip()
    return ", ".join(p for p in (rue if rue != formats.TIRET else "", ville, pays) if p) or formats.TIRET


def _partie(facture: dict, prefixe: str) -> dict:
    return {
        "nom": formats.texte_ou_tiret(facture.get(f"{prefixe}_raison_sociale")),
        "forme": formats.texte_ou_tiret(facture.get(f"{prefixe}_forme_juridique")) if prefixe == "vendeur" else "",
        "siren": formats.texte_ou_tiret(facture.get(f"{prefixe}_siren")),
        "tva": formats.texte_ou_tiret(facture.get(f"{prefixe}_tva")),
        "adresse": _adresse(facture, prefixe),
    }


def _ligne(ligne: dict) -> dict:
    unite = str(ligne.get("unite_code") or "").strip()
    return {
        "designation": formats.texte_ou_tiret(ligne.get("designation")),
        "quantite": formats.formater_nombre(ligne.get("quantite")),
        "unite": libelles.UNITES.get(unite, unite or formats.TIRET),
        "prix": formats.formater_montant(ligne.get("prix_unitaire_ht")),
        "remise": formats.formater_taux(ligne.get("remise_pct")) if ligne.get("remise_pct") else formats.TIRET,
        "montant": formats.formater_montant(ligne.get("montant_ht")),
        "taux": formats.formater_taux(ligne.get("taux_tva")),
        "motif": str(ligne.get("motif_exoneration") or "").strip(),
    }


def _detail(facture: dict, reel: bool) -> dict:
    """Données du détail. En mode réel, `facture` a déjà le vendeur du fichier privé : le bloc vendeur n'est
    jamais lu, la page n'affiche que « Vendeur réel (fichier privé) »."""
    nature = str(facture.get("nature_operation") or "").strip()
    livraison = " ".join(str(facture.get(c) or "").strip() for c in controles_fr.CHAMPS_LIVRAISON).strip()
    return {
        "numero": formats.texte_ou_tiret(facture.get("numero_facture")),
        "anomalies": _anomalies(facture),
        "date_emission": formats.formater_date(facture.get("date_emission")),
        "date_livraison": formats.formater_date(facture.get("date_livraison_prestation")),
        "date_echeance": formats.formater_date(facture.get("date_echeance")),
        "nature": libelles.NATURES_OPERATION.get(nature.upper(), formats.texte_ou_tiret(nature)),
        "bon_commande": str(facture.get("numero_bon_commande") or "").strip(),
        "vendeur_reel": reel,
        "vendeur": None if reel else _partie(facture, "vendeur"),
        "client": _partie(facture, "acheteur"),
        "livraison": _adresse(facture, "livraison") if livraison else "",
        "lignes": [_ligne(l) for l in facture.get("lignes", [])],
        "totaux": [(titre, formats.formater_montant(facture.get(champ))) for titre, champ in (
            ("Total HT", "total_ht"), ("TVA", "total_tva"), ("Total TTC", "total_ttc"),
            ("Net à payer", "montant_a_payer"))],
        "paiement": [(titre, formats.texte_ou_tiret(facture.get(champ))) for titre, champ in (
            ("Conditions de paiement", "conditions_paiement"), ("Escompte", "escompte"),
            ("Pénalités de retard", "penalites_retard"), ("Indemnité de recouvrement", "indemnite_recouvrement"))],
    }


def _lignes_historique(entrees: list) -> list:
    lignes = []
    for entree in entrees:
        try:
            date = datetime.fromisoformat(entree["date"]).strftime("%d/%m/%Y %H:%M")
        except ValueError:
            date = formats.TIRET
        lignes.append({**entree, "date_affichee": date, "mode": "Vendeur réel" if entree["vendeur_prive"] else "Fictif"})
    return lignes


# --- Fabrique d'application --------------------------------------------------------------------------------------

def creer_app(config: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=secrets.token_hex(32),  # tirée à chaque lancement, jamais lue ni écrite
        WTF_CSRF_TIME_LIMIT=None,  # le jeton vaut tant que la session dure (démo longue)
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_HTTPONLY=True,
        MAX_CONTENT_LENGTH=TAILLE_MAX_TABLEUR,
        JSON_AS_ASCII=False,
    )
    app.config.update(config or {})
    app.debug = False  # jamais de debug, même avec FLASK_DEBUG=1
    CSRFProtect(app)
    _brancher_securite(app)
    _brancher_erreurs(app)
    _brancher_pages(app)
    _brancher_vendeur(app)
    _brancher_actions(app)
    _brancher_bac_a_sable(app)
    return app


def _brancher_securite(app: Flask) -> None:
    @app.before_request
    def controler_hote():
        if request.host.lower() not in HOTES_ADMIS:
            _refus(400, "Adresse refusée : l'interface se consulte sur " + URL_ACCUEIL)

    @app.after_request
    def en_tetes(reponse):
        reponse.headers["Content-Security-Policy"] = CSP
        reponse.headers["X-Content-Type-Options"] = "nosniff"
        reponse.headers["Referrer-Policy"] = "no-referrer"
        reponse.headers["Cache-Control"] = "no-store"
        return reponse

    @app.context_processor
    def contexte_commun():
        return {"mode_reel": _mode_reel()}


def _brancher_erreurs(app: Flask) -> None:
    def repondre(code: int, message: str | None):
        titre, defaut = MESSAGES_HTTP.get(code, MESSAGES_HTTP[400] if code < 500 else MESSAGES_HTTP[500])
        message = message or defaut
        if request.path.startswith("/api/"):
            return jsonify({"ok": False, "message": message}), code
        return render_template("erreur.html", code=code, titre=titre, message=message), code

    @app.errorhandler(Exception)
    def erreur(exception):
        if isinstance(exception, VendeurIndisponible):
            return repondre(409, MESSAGE_VENDEUR_INDISPONIBLE)
        if isinstance(exception, HTTPException):
            message = getattr(exception, "message_fr", None)
            if exception.code == 400 and message is None and "CSRF" in (exception.description or ""):
                message = "Session expirée ou jeton refusé : rechargez la page puis recommencez."
            return repondre(exception.code or 500, message)
        app.logger.exception("Erreur interne")  # la trace reste dans la console du serveur
        return repondre(500, None)


def _brancher_pages(app: Flask) -> None:
    @app.get("/")
    def accueil():
        factures, message = _charger_factures()
        resumes = []
        if factures is not None:
            vendeur_reel = _vendeur_si_mode_reel()
            resumes = [_resume_liste(f, vendeur_reel) for f in factures]
        entrees, message_historique = historique.lire_historique()
        return render_template("liste.html", factures=resumes, message=message, depose=None,
                               historique=_lignes_historique(entrees), message_historique=message_historique)

    @app.get("/favicon.ico")
    def favicon():
        return Response(status=204)

    @app.get("/factures/<numero>")
    def detail(numero):
        facture, _ = _trouver_facture(numero)
        reel = _mode_reel()
        contexte = _detail(_facture_controlee(facture, _vendeur_si_mode_reel()), reel)
        contexte["xml_pret"] = _chemin_fichier(numero, "xml", reel) is not None
        contexte["pdf_pret"] = _chemin_fichier(numero, "pdf", reel) is not None
        derniere = historique.derniere_entree(numero, reel)
        contexte["dernier_id"] = str(derniere["id"]) if derniere else ""
        return render_template("facture.html", f=contexte)

    @app.get("/factures/<numero>/pdf")
    def fichier_pdf(numero):
        return _envoyer_fichier(numero, "pdf", "application/pdf", request.args.get("telecharger") == "1")

    @app.get("/factures/<numero>/xml")
    def fichier_xml(numero):
        return _envoyer_fichier(numero, "xml", "application/xml", True)

    @app.post("/tableur/controler")
    def controler_tableur():
        fichier = request.files.get("tableur")
        nom = (fichier.filename or "") if fichier else ""
        # Un .xlsx est un zip : on contrôle l'extension quand il y en a une, et toujours la signature du contenu.
        extension = Path(nom.replace("\\", "/")).suffix.lower()
        if fichier is None or not nom or extension not in ("", ".xlsx") or fichier.read(4) != SIGNATURE_ZIP:
            return _page_depose(None, [], MESSAGE_XLSX), 422
        fichier.seek(0)
        nom_propre = secure_filename(nom) or "tableur.xlsx"
        try:
            with tempfile.TemporaryDirectory() as dossier:  # supprimé à la sortie, même en cas d'erreur
                chemin = Path(dossier) / "depose.xlsx"
                fichier.save(chemin)
                _controler_zip(chemin)
                factures = lire_tableur.lire_factures(chemin)
                resumes = [_resume_liste(f, None, avec_liens=False) for f in factures]
        except ZipTropGros:
            return _page_depose(nom_propre, [], "Ce tableur est refusé : il est trop volumineux une fois "
                                                "décompressé (50 Mo au plus, 1000 éléments au plus)."), 422
        except KeyError:
            return _page_depose(nom_propre, [], "Ce tableur doit contenir les onglets « Factures » et « Lignes »."), 422
        except Exception:
            return _page_depose(nom_propre, [], "Ce fichier n'a pas pu être lu comme un tableur Excel (.xlsx)."), 422
        return _page_depose(nom_propre, resumes, None)


def _controler_zip(chemin: Path) -> None:
    """Refuse un zip qui annonce plus de 1000 entrées ou plus de 50 Mo décompressés, avant toute lecture."""
    with zipfile.ZipFile(chemin) as archive:
        entrees = archive.infolist()
        if len(entrees) > ZIP_ENTREES_MAX or sum(e.file_size for e in entrees) > ZIP_TAILLE_MAX:
            raise ZipTropGros


def _page_depose(nom, resumes: list, message):
    return render_template("liste.html", factures=resumes, message=message, depose=nom or "",
                           historique=[], message_historique=None)


def _envoyer_fichier(numero: str, extension: str, type_mime: str, telecharger: bool):
    _trouver_facture(numero)
    reel = request.args.get("prive") == "1"
    if reel and not _mode_reel():
        _refus(404, MESSAGE_GENERER_D_ABORD)
    chemin = _chemin_fichier(numero, extension, reel)
    if chemin is None:
        _refus(404, MESSAGE_GENERER_D_ABORD)
    return send_file(chemin, mimetype=type_mime, as_attachment=telecharger, download_name=chemin.name,
                     max_age=0)


def _brancher_vendeur(app: Flask) -> None:
    def champs(valeurs: dict) -> list:
        exigees = lire_tableur.CLES_VENDEUR_EXIGEES
        return [{"cle": cle, "libelle": vendeur.libelle_cle(cle), "valeur": valeurs.get(cle, ""),
                 "obligatoire": cle in exigees} for cle in vendeur.cles_formulaire()]

    @app.get("/vendeur")
    def formulaire_vendeur():
        valeurs, existe, message = {}, Path(lire_tableur.VENDEUR_PRIVE).is_file(), None
        if existe:
            try:
                valeurs = lire_tableur.lire_vendeur_prive()
            except ValueError:
                message = "Le fichier vendeur actuel est incomplet ou illisible : remplissez le formulaire pour le refaire."
        return render_template("vendeur.html", champs=champs(valeurs), existe=existe, message=message,
                               resultat=None)

    @app.post("/vendeur")
    def enregistrer_vendeur():
        existe = Path(lire_tableur.VENDEUR_PRIVE).is_file()
        try:
            vendeur.enregistrer_vendeur(request.form, request.form.get("remplacer") is not None)
        except vendeur.RefusVendeur as refus:
            valeurs = vendeur.valeurs_nettoyees(request.form)
            return render_template("vendeur.html", champs=champs(valeurs), existe=existe, message=str(refus),
                                   resultat=None), 422
        return render_template("vendeur.html", champs=[], existe=True, message=None,
                               resultat=_controle_045()), 200


def _controle_045() -> dict:
    """Contrôle de F2026-045 avec le vendeur qui vient d'être écrit : libellés seulement, aucune valeur."""
    factures, message = _charger_factures()
    if factures is None:
        return {"numero": "F2026-045", "anomalies": [], "message": message}
    try:
        facture = envoyer_b2brouter.trouver_facture("F2026-045", factures)
        controlee = lire_tableur.appliquer_vendeur_prive(facture, lire_tableur.lire_vendeur_prive())
    except (ValueError, FileNotFoundError):
        return {"numero": "F2026-045", "anomalies": [], "message": "F2026-045 n'a pas pu être contrôlée."}
    return {"numero": "F2026-045", "anomalies": _anomalies(controlee), "message": None}


def _brancher_actions(app: Flask) -> None:
    @app.post("/api/mode-vendeur")
    def api_mode_vendeur():
        actif = _corps_json().get("actif")
        if not isinstance(actif, bool):
            _refus(400, "Le champ « actif » doit valoir vrai ou faux.")
        session["mode_reel"] = False
        if not actif:
            return jsonify({"ok": True, "actif": False, "message": "Mode vendeur réel désactivé."})
        lien = url_for("formulaire_vendeur")
        if not Path(lire_tableur.VENDEUR_PRIVE).is_file():
            return jsonify({"ok": False, "actif": False, "lien": lien,
                            "message": "Votre fichier vendeur n'existe pas encore."})
        try:
            _lire_vendeur_reel()
        except VendeurIndisponible:
            return jsonify({"ok": False, "actif": False, "lien": lien, "message": MESSAGE_VENDEUR_INDISPONIBLE})
        session["mode_reel"] = True
        return jsonify({"ok": True, "actif": True, "message": "Mode vendeur réel activé."})

    @app.post("/api/factures/<numero>/generer")
    def api_generer(numero):
        corps = _corps_json()
        facture, factures = _trouver_facture(numero)
        reel = _reel_pour_action(corps)
        anomalies = _anomalies(_facture_controlee(facture, _vendeur_si_mode_reel()))
        if anomalies:
            return jsonify({"ok": False, "anomalies": anomalies, "message": (
                "Cette facture n'est pas conforme : corrigez le tableur avant de la générer.")}), 422
        sortie = Path(generer_xml.SORTIE)
        try:
            xml = _ecrire(numero, generer_xml.generer_xml, "xml", sortie, factures, reel)
        except FileNotFoundError:  # fichier vendeur disparu en cours de route
            _refus(409, MESSAGE_VENDEUR_INDISPONIBLE)
        except ValueError as erreur:
            return jsonify({"ok": False, "anomalies": [], "message": masquer_donnees(
                f"Génération refusée : {erreur}")}), 422
        try:
            pdf = _ecrire(numero, creer_facturx.creer_facturx, "pdf", sortie, factures, reel)
        except FileNotFoundError:
            _refus(409, MESSAGE_VENDEUR_INDISPONIBLE)
        except ValueError as erreur:
            return jsonify({"ok": False, "anomalies": [], "message": masquer_donnees(
                f"Le PDF a été refusé ({erreur}). Le XML {xml.name} est écrit et reste sur le disque.")}), 422
        return jsonify({"ok": True, "xml": xml.name, "pdf": pdf.name,
                        "genere_le": datetime.now().strftime("%d/%m/%Y %H:%M")})

    @app.post("/api/factures/<numero>/valider")
    def api_valider(numero):
        corps = _corps_json()
        _trouver_facture(numero)
        reel = _reel_pour_action(corps)
        pdf = _chemin_fichier(numero, "pdf", reel)
        if pdf is None:
            _refus(404, MESSAGE_GENERER_D_ABORD)
        try:
            rapport = _sans_arret(valider.executer_mustang, str(pdf))
        except RuntimeError as erreur:
            return jsonify({"ok": False, "message": masquer_donnees(erreur)}), 503
        try:
            resume = valider.resumer_rapport(rapport)
        except ValueError:
            return jsonify({"ok": False, "message": (
                "Le rapport de Mustang n'a pas pu être lu : pas de résumé final.")}), 502
        if reel:  # un message de Mustang peut citer une valeur privée : on ne garde que l'identifiant de règle
            for cle in ("erreurs", "avertissements", "notices"):
                resume[cle] = [{"regle": e["regle"], "message": ""} for e in resume[cle]]
        return jsonify({**resume, "ok": True, "fichier": pdf.name})


def _ecrire(numero, fabriquer, extension, sortie, factures, reel) -> Path:
    if reel:
        return generer_xml.ecrire_facture_vendeur_prive(numero, fabriquer, extension, sortie)
    return generer_xml.ecrire_facture(numero, fabriquer, extension, sortie, factures=factures)


def _plus_recent_que(chemin: Path, reference) -> bool:
    return Path(chemin).stat().st_mtime >= Path(reference).stat().st_mtime


def _brancher_bac_a_sable(app: Flask) -> None:
    def echec(message, code: int, **extra):
        return jsonify({"ok": False, "message": masquer_donnees(message), **extra}), code

    @app.post("/api/b2brouter/ping")
    def api_ping():
        try:
            resultat = _sans_arret(envoyer_b2brouter.tester_connexion)
        except ArretEvite as erreur:  # clé absente ou de production : message clair, pas d'appel
            return echec(erreur, 200)
        except RuntimeError as erreur:
            return echec(erreur, 502)
        code = resultat["code_http"]
        if not resultat["ok"]:
            message = f"Connexion au bac à sable : Refusée (HTTP {code})"
        elif resultat["compte_trouve"]:
            message = "Connexion au bac à sable : OK, compte trouvé"
        else:
            message = "Connexion au bac à sable : OK, mais le compte attendu n'a pas été trouvé"
        return jsonify({**resultat, "message": message})

    @app.post("/api/factures/<numero>/importer")
    def api_importer(numero):
        corps = _corps_json()
        facture, factures = _trouver_facture(numero)
        reel = _reel_pour_action(corps)
        anomalies = _anomalies(_facture_controlee(facture, _vendeur_si_mode_reel()))
        if anomalies:
            return jsonify({"ok": False, "anomalies": anomalies, "message": (
                "Cette facture n'est pas conforme : elle n'est pas envoyée.")}), 422
        pdf = _chemin_fichier(numero, "pdf", reel)
        if pdf is None:
            return echec(MESSAGE_GENERER_D_ABORD, 409)
        references = [lire_tableur.TABLEUR] + ([lire_tableur.VENDEUR_PRIVE] if reel else [])
        if not all(_plus_recent_que(pdf, r) for r in references):
            return echec("Le PDF est plus ancien que le tableur : cliquez sur Générer.", 409)
        with VERROU_IMPORT:  # un second import du même numéro attend, puis voit le premier dans l'historique
            precedent = historique.dernier_import_reussi(numero, reel)
            if precedent and corps.get("confirmer_doublon") is not True:
                try:
                    date = datetime.fromisoformat(precedent["date"]).strftime("%d/%m/%Y")
                except ValueError:
                    date = "une date inconnue"
                return echec(f"Cette facture a déjà été importée le {date} (identifiant {precedent['id']}). "
                             "Confirmez pour l'importer une seconde fois.", 409, doublon=True, id=precedent["id"])
            # Aucun champ du corps n'est relayé : le mode d'envoi reste celui, prudent, de importer_depuis_tableur.
            try:
                invoice = _sans_arret(envoyer_b2brouter.importer_depuis_tableur, numero, "pdf", factures=factures,
                                      dossier=generer_xml.SORTIE,
                                      vendeur_prive=lire_tableur.VENDEUR_PRIVE if reel else None)
            except FileNotFoundError:
                return echec(MESSAGE_VENDEUR_INDISPONIBLE if reel else MESSAGE_GENERER_D_ABORD, 409)
            except ValueError as erreur:
                return echec(str(erreur), 422, anomalies=[])
            except RuntimeError as erreur:
                return _refus_b2brouter(erreur, reel)
            state = str(invoice.get("state", ""))
            historique.ajouter_import(numero, reel, invoice.get("id"), state)
        message_erreur = invoice.get("error_message")
        if message_erreur and reel:  # le texte peut citer une valeur privée : jamais affiché en mode réel
            message_erreur = MESSAGE_ERREUR_GENERIQUE
        return jsonify({"ok": True, "id": invoice.get("id"), "state": state,
                        "error_message": masquer_donnees(message_erreur) if message_erreur else None})

    def _refus_b2brouter(erreur, reel: bool, action: str = "l'import"):
        """502 avec un message français quand la cause est connue ; le texte brut masqué va dans `detail`.
        En mode vendeur réel, une cause inconnue ne montre que le code HTTP (un nom ou une adresse ne se
        masquent pas par motif) et aucun `detail` n'est rendu."""
        brut = str(erreur)
        if isinstance(erreur, ArretEvite):  # message fixe de nos modules (clé absente ou de production...)
            return echec(brut, 502)
        code = re.search(r"HTTP (\d{3})", brut)
        entete = f"B2Brouter a refusé {action} (HTTP {code.group(1)})" if code else f"B2Brouter n'a pas répondu à {action}"
        explication = next((texte for motif, texte in EXPLICATIONS_B2BROUTER if motif in brut), None)
        if reel:
            return echec(f"{entete} : {explication or 'le détail n’est pas affiché en mode vendeur réel.'}", 502)
        if explication is None:
            return echec(brut, 502)
        return echec(f"{entete} : {explication}", 502, detail=masquer_donnees(brut))

    @app.post("/api/b2brouter/statut")
    def api_statut():
        identifiant = _corps_json().get("id")
        try:
            state = _sans_arret(envoyer_b2brouter.lire_statut, identifiant)
        except ValueError:
            return echec("Identifiant de facture invalide : un entier positif est attendu.", 422)
        except RuntimeError as erreur:
            return _refus_b2brouter(erreur, _mode_reel(), "la lecture du statut")
        historique.mettre_a_jour_statut(identifiant, state)
        return jsonify({"ok": True, "id": str(identifiant), "state": state})


def lancer(ouvrir_navigateur: bool = True):
    """Démarre le serveur local. Rend 1 si le port est déjà pris."""
    app = creer_app()
    if ouvrir_navigateur:
        threading.Timer(1.0, webbrowser.open, [URL_ACCUEIL]).start()
    try:
        app.run(host=ADRESSE, port=PORT, debug=False, use_reloader=False)
    except OSError as erreur:
        if erreur.errno != errno.EADDRINUSE:
            raise
        print(f"Le port {PORT} est déjà utilisé : l'interface tourne peut-être déjà, "
              f"ouvrez {URL_ACCUEIL}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(lancer())
