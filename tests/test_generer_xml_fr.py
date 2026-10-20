"""Spécification de l'étape 8b : conformité du XML aux règles françaises (schematron BR-FR).

Source des règles : 20260216_BR-FR-Flux2-Schematron-CII_V1.3.0.xsl, livré dans Mustang-CLI 2.26.0
(dossier xslt/XP_Z12_012 du jar). Les numéros BR-FR cités viennent de ce fichier.
"""
import facturx
import pytest
from lxml import etree

from generer_xml import generer_xml, nom_de_fichier
from tests.conftest import NUMEROS, VALIDES

VENDEUR = "//ram:ApplicableHeaderTradeAgreement/ram:SellerTradeParty"
ACHETEUR = "//ram:ApplicableHeaderTradeAgreement/ram:BuyerTradeParty"
NOTES = "//rsm:ExchangedDocument/ram:IncludedNote"

# Code de sujet BT-21 -> colonne du tableur dont le texte va dans la note (BR-FR-05).
CODES_MENTIONS = {
    "AAB": "escompte",
    "PMD": "penalites_retard",
    "PMT": "indemnite_recouvrement",
}


def _xml_de(facture):
    return etree.fromstring(generer_xml(facture))


def _notes_de_code(racine, ns, code):
    return racine.xpath(f"{NOTES}[ram:SubjectCode = '{code}']", namespaces=ns)


def _contenu(note, ns):
    return note.xpath("ram:Content", namespaces=ns)[0].text


def _noms_enfants(noeud):
    return [etree.QName(e).localname for e in noeud]


# --- Notes à code de sujet (BR-FR-05, BR-FR-06) ------------------------------

@pytest.mark.parametrize("numero", NUMEROS)
@pytest.mark.parametrize("code, colonne", CODES_MENTIONS.items())
def test_mention_legale_avec_son_code_une_seule_fois(facture_par_numero, ns, numero, code, colonne):
    facture = facture_par_numero(numero)
    notes = _notes_de_code(_xml_de(facture), ns, code)
    assert len(notes) == 1, f"BR-FR-05/06 : une note {code} exactement"
    assert _contenu(notes[0], ns) == facture[colonne]


@pytest.mark.parametrize("colonne", CODES_MENTIONS.values())
@pytest.mark.parametrize("vide", [None, "", "   "])
def test_mention_vide_pas_de_note(facture_par_numero, ns, colonne, vide):
    """Une colonne vide ne donne jamais de note vide. Mustang signalera alors BR-FR-05."""
    facture = facture_par_numero("F2026-041")
    facture[colonne] = vide
    racine = _xml_de(facture)
    code = next(c for c, col in CODES_MENTIONS.items() if col == colonne)
    assert _notes_de_code(racine, ns, code) == []
    assert all(n.text and n.text.strip() for n in racine.xpath(f"{NOTES}/ram:Content", namespaces=ns))


def test_ordre_contenu_puis_code_dans_une_note(facture_par_numero, ns):
    racine = _xml_de(facture_par_numero("F2026-041"))
    notes_codees = racine.xpath(f"{NOTES}[ram:SubjectCode]", namespaces=ns)
    assert len(notes_codees) == 4, "AAB, PMD, PMT et BAR"
    for note in notes_codees:
        assert _noms_enfants(note) == ["Content", "SubjectCode"]


def test_nature_et_option_debits_sans_code_invente(facture_par_numero, ns):
    """Pas de code de sujet connu pour ces deux mentions : la note reste sans BT-21."""
    facture = facture_par_numero("F2026-041")
    facture["option_tva_debits"] = "Oui"
    racine = _xml_de(facture)
    for texte in ("Prestations de services", "Option pour le paiement de la taxe d'après les débits"):
        notes = racine.xpath(f"{NOTES}[ram:Content = $t]", t=texte, namespaces=ns)
        assert len(notes) == 1
        assert notes[0].xpath("ram:SubjectCode", namespaces=ns) == []


# --- Note BAR : type de traitement (BR-FR-20 ; BR-FR-31, message numéroté BR-FR-30/BT-21) ---

@pytest.mark.parametrize("numero", NUMEROS)
def test_une_note_bar_qui_vaut_b2b(facture_par_numero, ns, numero):
    notes = _notes_de_code(_xml_de(facture_par_numero(numero)), ns, "BAR")
    assert len(notes) == 1
    assert _contenu(notes[0], ns) == "B2B"


# --- Adresses électroniques BT-34 et BT-49 (BR-FR-12, 13, 21, 23) -----------

@pytest.mark.parametrize("numero", NUMEROS)
def test_bt34_adresse_du_vendeur_egale_a_son_siren(facture_par_numero, ns, numero):
    facture = facture_par_numero(numero)
    uri = _xml_de(facture).xpath(f"{VENDEUR}/ram:URIUniversalCommunication/ram:URIID", namespaces=ns)
    assert len(uri) == 1
    assert uri[0].text == str(facture["vendeur_siren"])
    assert uri[0].get("schemeID") == "0225"


@pytest.mark.parametrize("numero", VALIDES)
def test_bt49_adresse_de_l_acheteur_egale_a_son_siren(facture_par_numero, ns, numero):
    facture = facture_par_numero(numero)
    uri = _xml_de(facture).xpath(f"{ACHETEUR}/ram:URIUniversalCommunication/ram:URIID", namespaces=ns)
    assert len(uri) == 1
    assert uri[0].text == str(facture["acheteur_siren"])
    assert uri[0].get("schemeID") == "0225"


def test_043_sans_siren_ni_adresse_pas_de_bt49(facture_par_numero, ns):
    racine = _xml_de(facture_par_numero("F2026-043"))
    assert racine.xpath(f"{ACHETEUR}/ram:URIUniversalCommunication", namespaces=ns) == []


@pytest.mark.parametrize("prefixe, chemin", [("vendeur", VENDEUR), ("acheteur", ACHETEUR)])
def test_colonne_adresse_electronique_prioritaire_sur_le_siren(facture_par_numero, ns, prefixe, chemin):
    facture = facture_par_numero("F2026-041")
    adresse = f"{facture[f'{prefixe}_siren']}_FACTURES"
    facture[f"{prefixe}_adresse_electronique"] = f"  {adresse} "
    uri = _xml_de(facture).xpath(f"{chemin}/ram:URIUniversalCommunication/ram:URIID", namespaces=ns)
    assert [u.text for u in uri] == [adresse]
    assert uri[0].get("schemeID") == "0225"


@pytest.mark.parametrize("adresse, motif", [
    ("123456789_FACTURES", "SIREN"),        # BR-FR-21 : doit commencer par le SIREN
    ("{siren} FACTURES", "format"),          # BR-FR-23 : pas d'espace
    ("{siren}.factures", "format"),          # BR-FR-23 : le point n'est pas dans le motif testé
    ("{siren}" + "X" * 117, "125"),          # BR-FR-25 : 126 caractères
])
@pytest.mark.parametrize("prefixe", ["vendeur", "acheteur"])
def test_colonne_adresse_electronique_non_conforme_leve_valueerror(facture_par_numero, prefixe, adresse, motif):
    facture = facture_par_numero("F2026-041")
    facture[f"{prefixe}_adresse_electronique"] = adresse.format(siren=facture[f"{prefixe}_siren"])
    with pytest.raises(ValueError) as erreur:
        generer_xml(facture)
    message = str(erreur.value)
    assert "F2026-041" in message
    assert f"{prefixe}_adresse_electronique" in message
    assert motif in message


def test_adresse_electronique_de_125_caracteres_acceptee(facture_par_numero, ns):
    facture = facture_par_numero("F2026-041")
    adresse = f"{facture['acheteur_siren']}" + "X" * 116
    facture["acheteur_adresse_electronique"] = adresse
    uri = _xml_de(facture).xpath(f"{ACHETEUR}/ram:URIUniversalCommunication/ram:URIID", namespaces=ns)
    assert [u.text for u in uri] == [adresse]


def test_colonne_adresse_electronique_vide_retombe_sur_le_siren(facture_par_numero, ns):
    facture = facture_par_numero("F2026-041")
    facture["acheteur_adresse_electronique"] = "  "
    uri = _xml_de(facture).xpath(f"{ACHETEUR}/ram:URIUniversalCommunication/ram:URIID", namespaces=ns)
    assert [u.text for u in uri] == [str(facture["acheteur_siren"])]


@pytest.mark.parametrize("chemin", [VENDEUR, ACHETEUR])
def test_ordre_adresse_electronique_dans_la_partie(facture_par_numero, ns, chemin):
    partie = _xml_de(facture_par_numero("F2026-041")).xpath(chemin, namespaces=ns)[0]
    noms = _noms_enfants(partie)
    assert noms.index("PostalTradeAddress") < noms.index("URIUniversalCommunication")
    assert noms.index("URIUniversalCommunication") < noms.index("SpecifiedTaxRegistration")


# --- Cadre de facturation BT-23 (BR-FR-08) ----------------------------------

@pytest.mark.parametrize("nature, cadre", [
    ("BIENS", "B1"), ("SERVICES", "S1"), ("MIXTE", "M1"), (" services ", "S1"),
])
def test_bt23_cadre_de_facturation_selon_la_nature(facture_par_numero, ns, nature, cadre):
    facture = facture_par_numero("F2026-041")
    facture["nature_operation"] = nature
    racine = _xml_de(facture)
    chemin = "//rsm:ExchangedDocumentContext/ram:BusinessProcessSpecifiedDocumentContextParameter/ram:ID"
    assert [n.text for n in racine.xpath(chemin, namespaces=ns)] == [cadre]


def test_bt23_avant_le_profil(facture_par_numero, ns):
    contexte = _xml_de(facture_par_numero("F2026-042")).xpath("//rsm:ExchangedDocumentContext", namespaces=ns)[0]
    assert _noms_enfants(contexte) == [
        "BusinessProcessSpecifiedDocumentContextParameter", "GuidelineSpecifiedDocumentContextParameter",
    ]


# --- Restes de l'étape 8 ----------------------------------------------------

def test_type_document_lu_comme_nombre_decimal(facture_par_numero, ns):
    """Excel peut rendre 380 sous la forme 380.0."""
    facture = facture_par_numero("F2026-041")
    facture["type_document"] = 380.0
    assert _xml_de(facture).xpath("//rsm:ExchangedDocument/ram:TypeCode", namespaces=ns)[0].text == "380"


def test_categorie_tva_nettoyee_sur_la_ligne_et_le_recapitulatif(facture_par_numero, ns):
    facture = facture_par_numero("F2026-042")
    facture["lignes"][0]["code_categorie_tva"] = " s "
    facture["lignes"][1]["code_categorie_tva"] = "S\n"
    racine = _xml_de(facture)
    lignes = racine.xpath("//ram:SpecifiedLineTradeSettlement/ram:ApplicableTradeTax/ram:CategoryCode", namespaces=ns)
    assert [c.text for c in lignes] == ["S", "S", "S"]
    recap = racine.xpath("//ram:ApplicableHeaderTradeSettlement/ram:ApplicableTradeTax", namespaces=ns)
    assert len(recap) == 1, "même catégorie après nettoyage : un seul bloc de TVA"
    assert recap[0].xpath("ram:CategoryCode", namespaces=ns)[0].text == "S"


# --- Schéma XSD toujours respecté -------------------------------------------

@pytest.mark.parametrize("numero", NUMEROS)
def test_xsd_avec_adresses_electroniques_explicites(facture_par_numero, numero):
    facture = facture_par_numero(numero)
    facture["vendeur_adresse_electronique"] = f"{facture['vendeur_siren']}_FACTURES"
    facture["option_tva_debits"] = "Oui"
    facturx.xml_check_xsd(generer_xml(facture), flavor="factur-x", level="en16931")


# --- Corrections après relecture (20/10/2026) --------------------------------

@pytest.mark.parametrize("numero", NUMEROS)
def test_bt33_informations_legales_du_vendeur(facture_par_numero, ns, numero):
    """Forme, capital et RCS (article R123-237 du code de commerce) dans BT-33, juste après le nom."""
    vendeur = _xml_de(facture_par_numero(numero)).xpath(VENDEUR, namespaces=ns)[0]
    assert vendeur.xpath("ram:Description", namespaces=ns)[0].text == (
        "SARL au capital de 10 000,00 € - RCS Meaux 812 345 676")
    assert _noms_enfants(vendeur)[:2] == ["Name", "Description"]


def test_bt33_entrepreneur_individuel(facture_par_numero, ns):
    facture = facture_par_numero("F2026-041")
    facture.update(vendeur_forme_juridique="EI", vendeur_capital=None, vendeur_rcs=None)
    texte = _xml_de(facture).xpath(f"{VENDEUR}/ram:Description", namespaces=ns)[0].text
    assert texte == "Entrepreneur individuel (EI)"


def test_pas_de_bt33_pour_l_acheteur(facture_par_numero, ns):
    assert _xml_de(facture_par_numero("F2026-041")).xpath(f"{ACHETEUR}/ram:Description", namespaces=ns) == []


def test_codes_pays_ecrits_en_majuscules(facture_par_numero, ns):
    """La liste ISO 3166 est en majuscules : « fr » serait refusé par le validateur."""
    facture = facture_par_numero("F2026-042")
    facture.update(vendeur_pays="fr", acheteur_pays=" Fr ")
    pays = _xml_de(facture).xpath("//ram:PostalTradeAddress/ram:CountryID", namespaces=ns)
    assert [p.text for p in pays] == ["FR", "FR", "FR"]  # vendeur, acheteur, livraison (repli)


@pytest.mark.parametrize("categorie", ["E", "Z", "AE", " e "])
def test_categorie_autre_que_s_hors_perimetre(facture_par_numero, categorie):
    """Palier 0 : seul le taux normal (S) est produit ; le motif d'exonération BT-120 n'est pas écrit."""
    facture = facture_par_numero("F2026-041")
    facture["lignes"][0].update(code_categorie_tva=categorie, taux_tva=0)
    with pytest.raises(ValueError, match="hors périmètre"):
        generer_xml(facture)


@pytest.mark.parametrize("numero, nom", [
    ("F2026-041", "F2026-041"), ("2026/041", "2026-041"), ("../x", "---x"), ("/tmp/x", "-tmp-x"),
])
def test_nom_de_fichier_sans_separateur_de_dossier(numero, nom):
    assert nom_de_fichier(numero) == nom


@pytest.mark.parametrize("champ", ["vendeur_pays", "acheteur_pays"])
def test_pays_autre_que_la_france_hors_perimetre(facture_par_numero, champ):
    """Palier 0 : vendeur et client en France, comme la devise en euros."""
    facture = facture_par_numero("F2026-041")
    facture[champ] = "BE"
    with pytest.raises(ValueError, match="hors périmètre"):
        generer_xml(facture)


@pytest.mark.parametrize("vide", ["", "   "])
def test_date_d_echeance_faite_d_espaces_sans_bt9(facture_par_numero, ns, vide):
    facture = facture_par_numero("F2026-041")
    facture["date_echeance"] = vide
    assert _xml_de(facture).xpath("//ram:DueDateDateTime", namespaces=ns) == []


@pytest.mark.parametrize("forme", ["EI", "Entrepreneur individuel", "micro-entreprise", "Micro-entrepreneur"])
def test_bt33_formes_d_entrepreneur_individuel(facture_par_numero, ns, forme):
    facture = facture_par_numero("F2026-041")
    facture.update(vendeur_forme_juridique=forme, vendeur_capital=None, vendeur_rcs=None)
    texte = _xml_de(facture).xpath(f"{VENDEUR}/ram:Description", namespaces=ns)[0].text
    assert texte == "Entrepreneur individuel (EI)"
