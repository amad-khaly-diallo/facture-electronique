"""Spécification de src/creer_facturx.py (étape 10) : PDF lisible + XML CII embarqué = Factur-X.

Le fichier doit : contenir exactement le XML de generer_xml ; être reconnu comme Factur-X EN 16931 ;
afficher toutes les mentions obligatoires en clair ; respecter PDF/A-3 (polices incorporées,
profil de couleur). La validation PDF/A complète est faite par Mustang (tests/integration).
"""
from datetime import datetime
from decimal import Decimal
from io import BytesIO

import facturx
import pytest
from pypdf import PdfReader

from creer_facturx import creer_facturx, montant_fr
from generer_xml import generer_xml
from tests.conftest import VALIDES


@pytest.fixture(scope="module")
def pdfs(factures):
    """Un Factur-X par facture valide, construit une seule fois pour tout le module."""
    index = {f["numero_facture"]: f for f in factures}
    return {numero: creer_facturx(index[numero]) for numero in VALIDES}


def _texte_pdf(contenu: bytes) -> str:
    lecteur = PdfReader(BytesIO(contenu))
    texte = "\n".join(page.extract_text() for page in lecteur.pages)
    return " ".join(texte.replace(" ", " ").split())


def _date_fr(date) -> str:
    return date.strftime("%d/%m/%Y")


# --- Format des montants -----------------------------------------------------

@pytest.mark.parametrize("valeur, attendu", [
    (Decimal("1200"), "1 200,00 €"),
    (Decimal("3017.5"), "3 017,50 €"),
    (Decimal("0"), "0,00 €"),
    (Decimal("85"), "85,00 €"),
    (Decimal("1234567.891"), "1 234 567,89 €"),
])
def test_montant_au_format_francais(valeur, attendu):
    assert montant_fr(valeur) == attendu


# --- Le fichier Factur-X -----------------------------------------------------

@pytest.mark.parametrize("numero", VALIDES)
def test_sortie_est_un_pdf(pdfs, numero):
    assert isinstance(pdfs[numero], bytes)
    assert pdfs[numero].startswith(b"%PDF-")


@pytest.mark.parametrize("numero", VALIDES)
def test_xml_embarque_identique_a_generer_xml(pdfs, facture_par_numero, numero):
    nom, xml = facturx.get_xml_from_pdf(pdfs[numero], check_xsd=True)
    assert nom == "factur-x.xml"
    assert xml == generer_xml(facture_par_numero(numero))


@pytest.mark.parametrize("numero", VALIDES)
def test_reconnu_comme_factur_x_en16931(pdfs, numero):
    _, xml = facturx.get_xml_from_pdf(pdfs[numero])
    racine = __import__("lxml.etree", fromlist=["etree"]).fromstring(xml)
    assert facturx.get_flavor(racine) == "factur-x"
    assert facturx.get_level(racine) == "en16931"


@pytest.mark.parametrize("numero", VALIDES)
def test_profil_de_couleur_pdfa(pdfs, numero):
    racine = PdfReader(BytesIO(pdfs[numero])).trailer["/Root"]
    intentions = racine["/OutputIntents"]
    assert len(intentions) == 1
    intention = intentions[0].get_object()
    assert intention["/S"] == "/GTS_PDFA1"
    assert "/DestOutputProfile" in intention


@pytest.mark.parametrize("numero", VALIDES)
def test_polices_incorporees(pdfs, numero):
    """PDF/A interdit les polices non incorporées (Helvetica standard par exemple)."""
    lecteur = PdfReader(BytesIO(pdfs[numero]))
    for page in lecteur.pages:
        for police in page["/Resources"]["/Font"].values():
            police = police.get_object()
            descendante = police.get("/DescendantFonts")
            descripteur = (descendante[0].get_object() if descendante else police)["/FontDescriptor"]
            assert "/FontFile2" in descripteur.get_object(), police["/BaseFont"]


def test_043_refusee_avec_la_liste_des_anomalies(facture_par_numero):
    with pytest.raises(ValueError) as erreur:
        creer_facturx(facture_par_numero("F2026-043"))
    message = str(erreur.value)
    assert "F2026-043" in message
    assert "acheteur_siren" in message


# --- Mentions obligatoires visibles dans le PDF ------------------------------

@pytest.mark.parametrize("numero", VALIDES)
def test_mentions_d_identification(pdfs, facture_par_numero, numero):
    f = facture_par_numero(numero)
    texte = _texte_pdf(pdfs[numero])
    for valeur in (
        f["numero_facture"], f["vendeur_raison_sociale"], f["vendeur_adresse"], f["vendeur_cp"],
        f["vendeur_ville"], f"SIREN {f['vendeur_siren']}", f["vendeur_tva"],
        f["acheteur_raison_sociale"], f["acheteur_adresse"], f["acheteur_cp"], f["acheteur_ville"],
        f"SIREN {f['acheteur_siren']}",
    ):
        assert str(valeur) in texte, valeur
    if f.get("acheteur_tva"):
        assert f["acheteur_tva"] in texte


@pytest.mark.parametrize("numero", VALIDES)
def test_dates(pdfs, facture_par_numero, numero):
    f = facture_par_numero(numero)
    texte = _texte_pdf(pdfs[numero])
    assert _date_fr(f["date_emission"]) in texte
    assert _date_fr(f["date_livraison_prestation"]) in texte
    if f.get("date_echeance"):
        assert _date_fr(f["date_echeance"]) in texte


@pytest.mark.parametrize("numero", VALIDES)
def test_mentions_de_paiement_et_nature(pdfs, facture_par_numero, numero):
    f = facture_par_numero(numero)
    texte = _texte_pdf(pdfs[numero])
    for champ in ("escompte", "penalites_retard", "indemnite_recouvrement", "conditions_paiement"):
        if f.get(champ):
            assert " ".join(f[champ].split()) in texte, champ
    libelles = {"BIENS": "Livraisons de biens", "SERVICES": "Prestations de services",
                "MIXTE": "Livraisons de biens et prestations de services"}
    assert libelles[f["nature_operation"].strip().upper()] in texte


@pytest.mark.parametrize("numero", VALIDES)
def test_lignes_et_totaux(pdfs, facture_par_numero, numero):
    f = facture_par_numero(numero)
    texte = _texte_pdf(pdfs[numero])
    for ligne in f["lignes"]:
        assert " ".join(ligne["designation"].split()) in texte
        assert montant_fr(Decimal(str(ligne["montant_ht"]))) in texte
    for champ in ("total_ht", "total_tva", "total_ttc", "montant_a_payer"):
        assert montant_fr(Decimal(str(f[champ]))) in texte, champ
    assert "20 %" in texte


def test_042_livraison_bon_de_commande_et_remise(pdfs, facture_par_numero):
    f = facture_par_numero("F2026-042")
    texte = _texte_pdf(pdfs["F2026-042"])
    assert f["livraison_adresse"] in texte
    assert f["numero_bon_commande"] in texte
    assert "5 %" in texte  # remise de la ligne 1
    assert montant_fr(Decimal("2450")) in texte  # prix brut avant remise


def test_option_debits_affichee_si_oui(facture_par_numero):
    f = facture_par_numero("F2026-041")
    f["option_tva_debits"] = "Oui"
    assert "Option pour le paiement de la taxe d'après les débits" in _texte_pdf(creer_facturx(f))


def test_option_debits_absente_si_non(pdfs):
    assert "débits" not in _texte_pdf(pdfs["F2026-041"])


def test_creer_facturx_ne_modifie_pas_la_facture(facture_par_numero):
    import copy
    f = facture_par_numero("F2026-042")
    avant = copy.deepcopy(f)
    creer_facturx(f)
    assert f == avant


@pytest.mark.parametrize("valeur", [datetime(2026, 10, 15).date(), datetime(2026, 10, 15, 0, 0)])
def test_date_d_emission_en_datetime_ou_date(facture_par_numero, valeur):
    f = facture_par_numero("F2026-041")
    f["date_emission"] = valeur
    assert "15/10/2026" in _texte_pdf(creer_facturx(f))


# --- Corrections après relecture (20/10/2026) --------------------------------

def _facture_a_lignes(facture, nombre, quantite=1, prix=10, remise=0):
    """Facture 041 avec `nombre` lignes identiques, totaux cohérents recalculés ici."""
    modele = facture["lignes"][0]
    brut = Decimal(str(prix))
    net = brut - (brut * Decimal(str(remise))).quantize(Decimal("0.01"), rounding="ROUND_HALF_UP")
    total_ligne = (net * quantite).quantize(Decimal("0.01"))
    facture["lignes"] = [dict(modele, numero_ligne=i + 1, quantite=quantite, prix_unitaire_ht=prix,
                              remise_pct=remise, montant_ht=float(total_ligne)) for i in range(nombre)]
    ht = total_ligne * nombre
    tva = (ht * Decimal("0.2")).quantize(Decimal("0.01"), rounding="ROUND_HALF_UP")
    facture.update(total_ht=float(ht), total_tva=float(tva), total_ttc=float(ht + tva),
                   montant_a_payer=float(ht + tva))
    return facture


@pytest.mark.parametrize("numero", VALIDES)
def test_informations_legales_du_vendeur_visibles(pdfs, numero):
    assert "SARL au capital de 10 000,00 € - RCS Meaux 812 345 676" in _texte_pdf(pdfs[numero])


def test_prix_net_et_remise_unitaire_affiches(pdfs):
    """Le lecteur doit pouvoir refaire le calcul : brut 2 450,00, remise 122,50 par unité, net 2 327,50."""
    texte = _texte_pdf(pdfs["F2026-042"])
    assert "122,50 €" in texte
    assert texte.count("2 327,50 €") >= 2  # prix net unitaire et total de la ligne


def test_remise_arrondie_par_unite_coherente_a_l_ecran(facture_par_numero):
    """100 x 9,99 € à 5 % : remise unitaire 0,50 €, net 9,49 €, total 949,00 € (et non 949,05 €)."""
    f = _facture_a_lignes(facture_par_numero("F2026-041"), 1, quantite=100, prix=9.99, remise=0.05)
    texte = _texte_pdf(creer_facturx(f))
    assert "9,49 €" in texte and "0,50 €" in texte and "949,00 €" in texte


def test_numero_et_page_sur_chaque_page(facture_par_numero):
    f = _facture_a_lignes(facture_par_numero("F2026-041"), 80)
    lecteur = PdfReader(BytesIO(creer_facturx(f)))
    assert len(lecteur.pages) >= 2
    for rang, page in enumerate(lecteur.pages, start=1):
        texte = page.extract_text()
        assert "F2026-041" in texte
        assert f"page {rang}" in texte


@pytest.mark.parametrize("caractere", ["→", "✓", "中", "😀"])
def test_caractere_non_affichable_refuse(facture_par_numero, caractere):
    """PDF/A : un caractère absent de la police s'afficherait en carré vide. On refuse plutôt."""
    f = facture_par_numero("F2026-041")
    f["lignes"][0]["designation"] = f"Maintenance {caractere} four"
    with pytest.raises(ValueError, match="caractère"):
        creer_facturx(f)


@pytest.mark.parametrize("espace", ["\u202f", "\u2009", "\u00a0"])
def test_espaces_speciales_remplacees(facture_par_numero, espace):
    """Word met une espace fine avant « : » ou « € » ; elle devient une espace normale à l'affichage."""
    f = facture_par_numero("F2026-041")
    f["escompte"] = f"Aucun escompte{espace}: paiement à réception"
    contenu = creer_facturx(f)
    brut = "".join(page.extract_text() for page in PdfReader(BytesIO(contenu)).pages)
    assert espace not in brut
    assert "Aucun escompte : paiement à réception" in _texte_pdf(contenu)


def test_texte_trop_long_pour_une_page_refuse(facture_par_numero):
    f = facture_par_numero("F2026-041")
    f["lignes"][0]["designation"] = "mot " * 6000
    with pytest.raises(ValueError, match="mise en page"):
        creer_facturx(f)


# --- Seconde relecture (20/10/2026) ----------------------------------------

@pytest.mark.parametrize("separateur", ["\n", "\r\n", "\t"])
def test_retour_a_la_ligne_d_une_cellule_accepte(facture_par_numero, separateur):
    """Alt+Entrée dans Excel met un retour à la ligne dans la cellule : il devient une espace."""
    f = facture_par_numero("F2026-041")
    f["acheteur_adresse"] = f"Bât. B{separateur}3 place du Marché"
    assert "Bât. B 3 place du Marché" in _texte_pdf(creer_facturx(f))


@pytest.mark.parametrize("vide", ["", "   "])
def test_date_d_echeance_faite_d_espaces_ignoree(facture_par_numero, vide):
    f = facture_par_numero("F2026-041")
    f["date_echeance"] = vide
    assert "échéance" not in _texte_pdf(creer_facturx(f))


def test_deux_numeros_qui_donnent_le_meme_fichier_ne_s_ecrasent_pas(facture_par_numero, tmp_path, monkeypatch):
    import creer_facturx as module
    premiere = facture_par_numero("F2026-041")
    seconde = facture_par_numero("F2026-041")
    seconde["numero_facture"] = "F2026/041"
    monkeypatch.setattr(module, "SORTIE", tmp_path)
    monkeypatch.setattr(module, "lire_factures", lambda: [premiere, seconde])
    module.ecrire_factures()
    assert [p.name for p in tmp_path.iterdir()] == ["F2026-041.pdf"]
    _, xml = facturx.get_xml_from_pdf((tmp_path / "F2026-041.pdf").read_bytes(), check_xsd=False)
    assert b"<ram:ID>F2026-041</ram:ID>" in xml  # la première n'a pas été écrasée


def _ecrire(module, factures, dossier, monkeypatch):
    monkeypatch.setattr(module, "SORTIE", dossier)
    monkeypatch.setattr(module, "lire_factures", lambda: factures)
    module.ecrire_factures()
    return sorted(p.name for p in dossier.iterdir())


def test_collision_de_noms_sans_tenir_compte_des_majuscules(facture_par_numero, tmp_path, monkeypatch):
    """macOS et Windows ne distinguent pas F2026-041.pdf de f2026-041.pdf."""
    import creer_facturx as module
    premiere, seconde = facture_par_numero("F2026-041"), facture_par_numero("F2026-041")
    seconde["numero_facture"] = "f2026-041"
    assert _ecrire(module, [premiere, seconde], tmp_path, monkeypatch) == ["F2026-041.pdf"]


def test_facture_refusee_ne_reserve_pas_le_nom(facture_par_numero, tmp_path, monkeypatch):
    """Une facture refusée (SIREN client absent) ne bloque pas la suivante qui donne le même nom."""
    import creer_facturx as module
    refusee, valide = facture_par_numero("F2026-041"), facture_par_numero("F2026-041")
    refusee["acheteur_siren"] = None
    valide["numero_facture"] = "F2026/041"
    assert _ecrire(module, [refusee, valide], tmp_path, monkeypatch) == ["F2026-041.pdf"]


def test_generer_xml_ecrit_aussi_sans_collision(facture_par_numero, tmp_path, monkeypatch):
    import generer_xml as module
    premiere, seconde = facture_par_numero("F2026-041"), facture_par_numero("F2026-041")
    seconde["numero_facture"] = "F2026/041"
    assert _ecrire(module, [premiere, seconde], tmp_path, monkeypatch) == ["F2026-041.xml"]


# --- F2026-045 : franchise en base de TVA (plan 2026-10-20, section 4.4) -----------------------------------
# Décision 6 d'Amad (recommandation validée) : la ligne de TVA des totaux porte la mention, pas « TVA 0 % sur... ».

MENTION_FRANCHISE = "TVA non applicable, art. 293 B du CGI"


def _pdf045(facture_par_numero) -> bytes:
    return creer_facturx(facture_par_numero("F2026-045"))


def test_franchise_xml_embarque_identique_a_generer_xml(facture_par_numero):
    pdf = _pdf045(facture_par_numero)
    nom, xml = facturx.get_xml_from_pdf(pdf, check_xsd=True)
    assert nom == "factur-x.xml"
    assert xml == generer_xml(facture_par_numero("F2026-045"))


def test_franchise_reconnue_comme_factur_x_en16931(facture_par_numero):
    from lxml import etree

    _, xml = facturx.get_xml_from_pdf(_pdf045(facture_par_numero))
    racine = etree.fromstring(xml)
    assert facturx.get_flavor(racine) == "factur-x"
    assert facturx.get_level(racine) == "en16931"


def test_franchise_polices_incorporees(facture_par_numero):
    lecteur = PdfReader(BytesIO(_pdf045(facture_par_numero)))
    for page in lecteur.pages:
        for police in page["/Resources"]["/Font"].values():
            police = police.get_object()
            descendante = police.get("/DescendantFonts")
            descripteur = (descendante[0].get_object() if descendante else police)["/FontDescriptor"]
            assert "/FontFile2" in descripteur.get_object(), police["/BaseFont"]


def test_franchise_la_mention_est_dans_le_bloc_mentions_legales(facture_par_numero):
    texte = _texte_pdf(_pdf045(facture_par_numero))
    assert "Mentions légales" in texte
    assert MENTION_FRANCHISE in texte.split("Mentions légales", 1)[1]


def test_franchise_identite_du_vendeur_en_clair(facture_par_numero):
    texte = _texte_pdf(_pdf045(facture_par_numero))
    for attendu in ("Julie Morel EI", "SIREN 123456782", "Entrepreneur individuel (EI)", "8 rue des Lilas", "Meaux"):
        assert attendu in texte, attendu


def test_franchise_pas_de_numero_de_tva_pour_le_vendeur(facture_par_numero):
    """Seul le numéro de TVA du client (Boulangerie Martin SAS) est affiché."""
    texte = _texte_pdf(_pdf045(facture_par_numero))
    assert texte.count("N° TVA intracommunautaire") == 1
    assert "N° TVA intracommunautaire FR59902118769" in texte


def test_franchise_totaux_sans_taux_zero_affiche(facture_par_numero):
    texte = _texte_pdf(_pdf045(facture_par_numero))
    assert "TVA 0 % sur" not in texte, "la ligne de TVA des totaux ne doit pas laisser lire un taux zéro"


def test_franchise_totaux_montant_de_tva_nul_et_net_a_payer(facture_par_numero):
    import re

    texte = _texte_pdf(_pdf045(facture_par_numero))
    assert re.search(r"(?<!\d)0,00 €", texte), "montant de TVA 0,00 € attendu"
    assert "Total HT 1 080,00 €" in texte
    assert "Total TTC 1 080,00 €" in texte
    assert "Net à payer 1 080,00 €" in texte


def test_franchise_le_pdf_affiche_le_texte_du_tableur(facture_par_numero):
    f = facture_par_numero("F2026-045")
    for ligne in f["lignes"]:
        ligne["motif_exoneration"] = "Mention modifiée pour le test"
    texte = _texte_pdf(creer_facturx(f))
    assert "Mention modifiée pour le test" in texte
    assert MENTION_FRANCHISE not in texte


@pytest.mark.parametrize("numero", VALIDES)
def test_pas_de_mention_de_franchise_sur_une_facture_avec_tva(pdfs, numero):
    texte = _texte_pdf(pdfs[numero])
    assert "293 B" not in texte
    assert "TVA non applicable" not in texte
