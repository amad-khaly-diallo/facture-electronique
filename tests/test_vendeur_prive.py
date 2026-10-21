"""Spécification du vendeur privé (plan 2026-10-20, section 3 étape 5 et section 4.5).

Principe : les données réelles du vendeur (Amad Diallo EI) restent dans data/prive/vendeur.json, hors dépôt,
et ne sont lues que si l'option --vendeur-prive est tapée. Ici, TOUS les fichiers privés sont de faux fichiers
écrits dans tmp_path, avec des valeurs sentinelles fictives. Aucun test n'ouvre data/prive/ (la surveillance
de tests/aide_vendeur_prive.py l'interdit). Modules testés : src/lire_tableur.py (lecture et fusion),
src/creer_facturx.py et src/generer_xml.py (commandes main). Agent : dev-xml.
Les cas de src/envoyer_b2brouter.py (agent dev-api) sont dans tests/test_envoyer_b2brouter.py.
"""
import copy
import json
from io import BytesIO

import facturx
import pytest
from lxml import etree
from pypdf import PdfReader

import creer_facturx
import generer_xml
import lire_tableur
from tests.aide_vendeur_prive import (ADRESSE_SENTINELLE, CLES_EXIGEES, DEPOT, NOM_SENTINELLE, SENTINELLES,
                                      SIREN_SENTINELLE, VALEURS_TABLEUR_045, VRAI_DOSSIER_PRIVE, ecrire_faux, faux_vendeur,
                                      pointer_vers, surveiller_ouvertures)
from tests.conftest import FRANCHISE, NUMEROS, VENDEUR_PRIVE_ORIGINAL


def _lire(chemin):
    # Appel via le module : l'absence de la fonction fait échouer chaque test (AttributeError).
    return lire_tableur.lire_vendeur_prive(chemin)


def _appliquer(facture, vendeur):
    return lire_tableur.appliquer_vendeur_prive(facture, vendeur)


def _texte_pdf(contenu: bytes) -> str:
    texte = "\n".join(page.extract_text() for page in PdfReader(BytesIO(contenu)).pages)
    return " ".join(texte.replace(" ", " ").split())


def _sans_sentinelle(capsys):
    capture = capsys.readouterr()
    for sentinelle in SENTINELLES:
        assert sentinelle not in capture.out, f"{sentinelle} dans la sortie standard"
        assert sentinelle not in capture.err, f"{sentinelle} dans la sortie d'erreur"
    return capture


# --- Où est le fichier privé ----------------------------------------------------------

def test_le_fichier_prive_est_data_prive_vendeur_json():
    # La fixture autouse de conftest redirige la constante ; on compare à la valeur d'origine.
    assert VENDEUR_PRIVE_ORIGINAL == DEPOT / "data" / "prive" / "vendeur.json"


def test_la_fixture_autouse_protege_le_vrai_dossier_prive():
    """Garde : sans aucun réglage dans le test, VENDEUR_PRIVE ne désigne pas data/prive/."""
    chemin = lire_tableur.VENDEUR_PRIVE
    assert chemin != VENDEUR_PRIVE_ORIGINAL
    assert VRAI_DOSSIER_PRIVE not in [chemin, *chemin.parents]
    assert not chemin.exists()
    with pytest.raises(FileNotFoundError):
        lire_tableur.lire_vendeur_prive()


def test_data_prive_est_ignore_par_git():
    lignes = [l.strip() for l in (DEPOT / ".gitignore").read_text(encoding="utf-8").splitlines()]
    assert "data/prive/" in lignes


# --- lire_vendeur_prive ------------------------------------------------------------------

def test_lit_un_faux_fichier_complet(tmp_path, monkeypatch):
    chemin = ecrire_faux(tmp_path)
    with surveiller_ouvertures(monkeypatch):
        vendeur = _lire(chemin)
    assert isinstance(vendeur, dict)
    assert set(CLES_EXIGEES) <= set(vendeur)
    assert vendeur == faux_vendeur()


def test_lit_aussi_les_cles_facultatives(tmp_path):
    contenu = {**faux_vendeur(), "vendeur_tva": "FR11732829320", "vendeur_capital": 1000,
               "vendeur_rcs": "RCS Fictif 732 829 320", "vendeur_adresse_electronique": "732829320_FACTURES"}
    assert _lire(ecrire_faux(tmp_path, contenu)) == contenu


@pytest.mark.parametrize("cle", CLES_EXIGEES)
def test_cle_exigee_absente_nomme_la_cle_sans_citer_une_valeur(tmp_path, cle):
    contenu = faux_vendeur()
    del contenu[cle]
    with pytest.raises(ValueError) as erreur:
        _lire(ecrire_faux(tmp_path, contenu))
    message = str(erreur.value)
    assert cle in message
    for sentinelle in SENTINELLES:
        assert sentinelle not in message


def test_cle_inconnue_refusee_en_nommant_la_cle_et_pas_la_valeur(tmp_path):
    contenu = {**faux_vendeur(), "acheteur_siren": "VALEUR_ACHETEUR_SENTINELLE"}
    with pytest.raises(ValueError) as erreur:
        _lire(ecrire_faux(tmp_path, contenu))
    assert "acheteur_siren" in str(erreur.value)
    assert "VALEUR_ACHETEUR_SENTINELLE" not in str(erreur.value)


def test_fichier_absent_leve_file_not_found_avec_le_chemin(tmp_path):
    absent = tmp_path / "absent" / "vendeur.json"
    with pytest.raises(FileNotFoundError) as erreur:
        _lire(absent)
    assert str(absent) in str(erreur.value)


def test_json_casse_leve_value_error_illisible_sans_contenu_ni_cause(tmp_path):
    chemin = ecrire_faux(tmp_path, '{"vendeur_adresse": "' + ADRESSE_SENTINELLE + '", ')
    with pytest.raises(ValueError) as erreur:
        _lire(chemin)
    assert "illisible" in str(erreur.value)
    assert ADRESSE_SENTINELLE not in str(erreur.value)
    assert erreur.value.__cause__ is None
    assert erreur.value.__context__ is None


@pytest.mark.parametrize("texte", ["[]", '["a", "b"]', '"texte"', "42", "null", ""])
def test_json_qui_n_est_pas_un_objet_leve_value_error(tmp_path, texte):
    with pytest.raises(ValueError):
        _lire(ecrire_faux(tmp_path, texte))


# --- appliquer_vendeur_prive ----------------------------------------------------------------

def test_appliquer_remplace_tout_le_bloc_vendeur(facture_par_numero):
    facture = facture_par_numero("F2026-045")
    resultat = _appliquer(facture, faux_vendeur())
    for cle, valeur in faux_vendeur().items():
        assert resultat[cle] == valeur
    assert resultat["vendeur_tva"] is None, "absent du fichier : None, jamais une valeur de la facture fictive"
    assert resultat["vendeur_capital"] is None
    assert resultat["vendeur_rcs"] is None


def test_appliquer_vide_toute_cle_vendeur_absente_du_fichier(facture_par_numero):
    facture = facture_par_numero("F2026-041")  # SARL avec numéro de TVA, capital et RCS
    resultat = _appliquer(facture, faux_vendeur())
    for cle in facture:
        if cle.startswith("vendeur_") and cle not in faux_vendeur():
            assert resultat[cle] is None, cle


def test_appliquer_garde_tout_le_reste_identique(facture_par_numero):
    facture = facture_par_numero("F2026-045")
    resultat = _appliquer(facture, faux_vendeur())
    for cle, valeur in facture.items():
        if not cle.startswith("vendeur_"):
            assert resultat[cle] == valeur, cle
    assert resultat["lignes"] == facture["lignes"]


def test_appliquer_ne_modifie_pas_la_facture_d_origine_et_rend_une_copie(facture_par_numero):
    facture = facture_par_numero("F2026-045")
    avant = copy.deepcopy(facture)
    resultat = _appliquer(facture, faux_vendeur())
    assert facture == avant
    assert resultat is not facture
    assert resultat["lignes"] is not facture["lignes"]
    resultat["lignes"][0]["designation"] = "modifiée"
    assert facture["lignes"][0]["designation"] == avant["lignes"][0]["designation"]


def test_appliquer_une_valeur_facultative_du_fichier_est_reprise(facture_par_numero):
    vendeur = {**faux_vendeur(), "vendeur_tva": "FR11732829320"}
    assert _appliquer(facture_par_numero("F2026-045"), vendeur)["vendeur_tva"] == "FR11732829320"


def test_appliquer_ne_laisse_aucune_valeur_fictive_du_vendeur(facture_par_numero):
    resultat = _appliquer(facture_par_numero("F2026-045"), faux_vendeur())
    texte = json.dumps({k: v for k, v in resultat.items() if k.startswith("vendeur_")}, default=str)
    for valeur in VALEURS_TABLEUR_045:
        assert valeur not in texte


# --- Lecture explicite seulement ----------------------------------------------------------------

def test_lire_factures_n_ouvre_jamais_le_fichier_prive(tmp_path, monkeypatch):
    faux = ecrire_faux(tmp_path / "entree")
    pointer_vers(monkeypatch, faux)
    with surveiller_ouvertures(monkeypatch) as ouverts:
        factures = lire_tableur.lire_factures()
    assert [f for f in ouverts if "vendeur.json" in f] == []
    f045 = next(f for f in factures if f["numero_facture"] == "F2026-045")
    assert f045["vendeur_raison_sociale"] == "Julie Morel EI"


def test_la_fixture_factures_garde_le_vendeur_fictif(factures):
    f045 = next(f for f in factures if f["numero_facture"] == "F2026-045")
    assert f045["vendeur_raison_sociale"] == "Julie Morel EI"
    assert str(f045["vendeur_siren"]) == "123456782"


# --- creer_facturx.main --------------------------------------------------------------------------

def _preparer(monkeypatch, tmp_path, module, contenu=None):
    """SORTIE du module -> tmp_path/sortie ; fichier privé factice -> tmp_path/entree/vendeur.json."""
    sortie = tmp_path / "sortie"
    sortie.mkdir()
    monkeypatch.setattr(module, "SORTIE", sortie)
    faux = ecrire_faux(tmp_path / "entree", contenu)
    pointer_vers(monkeypatch, faux, module)
    return sortie


def test_creer_facturx_vendeur_prive_ecrit_le_pdf_dans_output_prive(monkeypatch, tmp_path, capsys):
    sortie = _preparer(monkeypatch, tmp_path, creer_facturx)
    with surveiller_ouvertures(monkeypatch):
        code = creer_facturx.main(["--vendeur-prive", "F2026-045"])
    assert code == 0
    assert [p.name for p in sortie.iterdir()] == ["prive"]
    assert [p.name for p in (sortie / "prive").iterdir()] == ["F2026-045.pdf"]
    pdf = (sortie / "prive" / "F2026-045.pdf").read_bytes()
    texte = _texte_pdf(pdf)
    assert NOM_SENTINELLE in texte
    assert f"SIREN {SIREN_SENTINELLE}" in texte
    for valeur in VALEURS_TABLEUR_045:
        assert valeur not in texte, valeur
    _sans_sentinelle(capsys)


def test_creer_facturx_vendeur_prive_met_le_siren_prive_en_bt32_dans_le_xml_joint(monkeypatch, tmp_path):
    sortie = _preparer(monkeypatch, tmp_path, creer_facturx)
    creer_facturx.main(["--vendeur-prive", "F2026-045"])
    _, xml = facturx.get_xml_from_pdf((sortie / "prive" / "F2026-045.pdf").read_bytes(), check_xsd=True)
    ns = {"ram": "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100"}
    ids = etree.fromstring(xml).xpath("//ram:SellerTradeParty/ram:SpecifiedTaxRegistration/ram:ID", namespaces=ns)
    assert [(i.get("schemeID"), i.text) for i in ids] == [("FC", SIREN_SENTINELLE)]
    assert b"123456782" not in xml


def test_creer_facturx_sans_option_ecrit_une_facture_par_ligne_du_tableur(monkeypatch, tmp_path):
    sortie = _preparer(monkeypatch, tmp_path, creer_facturx)
    with surveiller_ouvertures(monkeypatch) as ouverts:
        code = creer_facturx.main([])
    assert code == 0
    # 043 est refusée (SIREN client absent) ; 045 et 046 sont produites avec leur vendeur fictif.
    assert sorted(p.name for p in sortie.iterdir()) == ["F2026-041.pdf", "F2026-042.pdf", "F2026-044.pdf",
                                                         "F2026-045.pdf", "F2026-046.pdf"]
    assert [f for f in ouverts if "vendeur.json" in f] == []
    assert "Julie Morel EI" in _texte_pdf((sortie / "F2026-045.pdf").read_bytes())


def test_creer_facturx_vendeur_prive_sans_fichier_n_ecrit_rien_et_ne_se_replie_pas(monkeypatch, tmp_path):
    sortie = tmp_path / "sortie"
    sortie.mkdir()
    monkeypatch.setattr(creer_facturx, "SORTIE", sortie)
    pointer_vers(monkeypatch, tmp_path / "entree" / "absent.json", creer_facturx)
    assert creer_facturx.main(["--vendeur-prive", "F2026-045"]) == 1
    assert list(sortie.rglob("*.pdf")) == [], "jamais de repli sur le vendeur fictif"


def test_creer_facturx_vendeur_prive_refuse_un_fichier_invalide_sans_fuite(monkeypatch, tmp_path, capsys):
    contenu = {**faux_vendeur(), "vendeur_siren": "123456789"}  # ne passe pas la clé de Luhn
    sortie = _preparer(monkeypatch, tmp_path, creer_facturx, contenu)
    assert creer_facturx.main(["--vendeur-prive", "F2026-045"]) == 1
    assert list(sortie.rglob("*.pdf")) == []
    _sans_sentinelle(capsys)


# --- generer_xml.main -------------------------------------------------------------------------------

def test_generer_xml_vendeur_prive_ecrit_le_xml_dans_output_prive(monkeypatch, tmp_path, capsys):
    sortie = _preparer(monkeypatch, tmp_path, generer_xml)
    with surveiller_ouvertures(monkeypatch):
        code = generer_xml.main(["--vendeur-prive", "F2026-045"])
    assert code == 0
    assert [p.name for p in sortie.iterdir()] == ["prive"]
    assert [p.name for p in (sortie / "prive").iterdir()] == ["F2026-045.xml"]
    contenu = (sortie / "prive" / "F2026-045.xml").read_bytes()
    ns = {"ram": "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100"}
    racine = etree.fromstring(contenu)
    ids = racine.xpath("//ram:SellerTradeParty/ram:SpecifiedTaxRegistration/ram:ID", namespaces=ns)
    assert [(i.get("schemeID"), i.text) for i in ids] == [("FC", SIREN_SENTINELLE)]
    assert racine.xpath("//ram:SellerTradeParty/ram:Name", namespaces=ns)[0].text == NOM_SENTINELLE
    assert b"123456782" not in contenu and b"Julie Morel" not in contenu
    facturx.xml_check_xsd(contenu, flavor="factur-x", level="en16931")
    _sans_sentinelle(capsys)


def test_generer_xml_sans_option_ecrit_un_xml_par_ligne_du_tableur(monkeypatch, tmp_path):
    sortie = _preparer(monkeypatch, tmp_path, generer_xml)
    with surveiller_ouvertures(monkeypatch) as ouverts:
        code = generer_xml.main([])
    assert code == 0
    assert sorted(p.name for p in sortie.iterdir()) == sorted(f"{n}.xml" for n in NUMEROS + FRANCHISE)
    assert [f for f in ouverts if "vendeur.json" in f] == []


def test_generer_xml_vendeur_prive_sans_fichier_n_ecrit_rien_et_ne_se_replie_pas(monkeypatch, tmp_path):
    sortie = tmp_path / "sortie"
    sortie.mkdir()
    monkeypatch.setattr(generer_xml, "SORTIE", sortie)
    pointer_vers(monkeypatch, tmp_path / "entree" / "absent.json", generer_xml)
    assert generer_xml.main(["--vendeur-prive", "F2026-045"]) == 1
    assert list(sortie.rglob("*.xml")) == []


# --- Corrections demandées par le relecteur ---------------------------------------------------------------

def test_generer_xml_vendeur_prive_invalide_est_controle_par_generer_xml(monkeypatch, tmp_path, capsys):
    """generer_xml ne refait pas de contrôle de lui-même : c'est la commande qui doit appeler controler_mentions."""
    sortie = _preparer(monkeypatch, tmp_path, generer_xml, {**faux_vendeur(), "vendeur_siren": "123456789"})
    assert generer_xml.main(["--vendeur-prive", "F2026-045"]) == 1
    capture = _sans_sentinelle(capsys)
    assert "vendeur_siren:invalide" in capture.err
    assert list(sortie.rglob("*.xml")) == []


# Un ValueError du générateur qui cite la valeur privée : adresse électronique qui ne commence pas par le SIREN
# (message avec repr de la valeur), ou caractère non affichable dans le nom (message avec le texte du nom).
def _vendeur_qui_fait_lever_le_generateur(cas):
    if cas == "adresse_electronique":
        return {**faux_vendeur(), "vendeur_adresse_electronique": ADRESSE_SENTINELLE}
    return {**faux_vendeur(), "vendeur_raison_sociale": NOM_SENTINELLE + " \u0001"}


CAS_GENERATEUR_REFUSE = [(generer_xml, "adresse_electronique"), (creer_facturx, "adresse_electronique"),
                         (creer_facturx, "caractere_non_affichable")]


@pytest.mark.parametrize("module, cas", CAS_GENERATEUR_REFUSE)
def test_main_masque_le_message_du_generateur(monkeypatch, tmp_path, capsys, module, cas):
    sortie = _preparer(monkeypatch, tmp_path, module, _vendeur_qui_fait_lever_le_generateur(cas))
    assert module.main(["--vendeur-prive", "F2026-045"]) == 1
    _sans_sentinelle(capsys)
    assert list(sortie.rglob("*.*")) == []


@pytest.mark.parametrize("module, cas", CAS_GENERATEUR_REFUSE)
def test_ecrire_facture_vendeur_prive_ne_chaine_pas_le_message_du_generateur(monkeypatch, tmp_path, module, cas):
    sortie = _preparer(monkeypatch, tmp_path, module, _vendeur_qui_fait_lever_le_generateur(cas))
    fabriquer, extension = ((generer_xml.generer_xml, "xml") if module is generer_xml
                            else (creer_facturx.creer_facturx, "pdf"))
    with pytest.raises(ValueError) as erreur:
        generer_xml.ecrire_facture_vendeur_prive("F2026-045", fabriquer, extension, sortie)
    e = erreur.value
    for sentinelle in SENTINELLES:
        assert sentinelle not in str(e)
    assert e.__cause__ is None
    assert e.__context__ is None, "l'erreur masquée doit être levée hors du bloc except (ni from None seul)"


def test_hors_franchise_aucun_fc_meme_sans_numero_de_tva(facture_par_numero, ns):
    f = facture_par_numero("F2026-041")
    f["vendeur_tva"] = None
    racine = etree.fromstring(generer_xml.generer_xml(f))
    assert racine.xpath("//ram:ID[@schemeID='FC']", namespaces=ns) == []


@pytest.mark.parametrize("module", [generer_xml, creer_facturx])
def test_tableur_absent_n_est_pas_signale_comme_vendeur_prive_absent(monkeypatch, tmp_path, capsys, module):
    sortie = _preparer(monkeypatch, tmp_path, module)  # le fichier vendeur factice, lui, existe
    absent = tmp_path / "absent" / "tableur.xlsx"
    monkeypatch.setattr(lire_tableur, "TABLEUR", absent)
    monkeypatch.setattr(generer_xml, "lire_factures", lambda: lire_tableur.lire_factures(absent))
    assert module.main(["--vendeur-prive", "F2026-045"]) == 1
    capture = _sans_sentinelle(capsys)
    assert "vendeur privé absent" not in capture.err
    assert list(sortie.rglob("*.*")) == []


def test_generateur_refuse_un_taux_non_nul_sur_une_ligne_e_de_franchise(facture_par_numero):
    """BR-E-05 dans le générateur lui-même, sans passer par controler_mentions."""
    f = facture_par_numero("F2026-045")
    f["lignes"][0]["taux_tva"] = 0.2
    with pytest.raises(ValueError, match="hors périmètre"):
        generer_xml.generer_xml(f)


def test_generateur_refuse_deux_motifs_differents_en_franchise(facture_par_numero):
    """BR-E-01 dans le générateur lui-même : une seule ventilation E, donc un seul texte."""
    f = facture_par_numero("F2026-045")
    f["lignes"][1]["motif_exoneration"] = "TVA non applicable"
    with pytest.raises(ValueError, match="hors périmètre"):
        generer_xml.generer_xml(f)
