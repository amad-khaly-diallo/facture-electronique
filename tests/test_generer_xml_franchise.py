"""Spécification du XML CII d'une facture en franchise en base de TVA (plan 2026-10-20, section 4.3).

Règles EN 16931 visées (schematron FACTUR-X_EN16931.sch du jar Mustang 2.26.0) : BR-E-01, BR-E-02, BR-E-05,
BR-E-08, BR-E-09, BR-E-10. BT-32 (schemeID="FC") remplace BT-31 quand le vendeur n'a pas de numéro de TVA.
Module testé : src/generer_xml.py (agent dev-xml).
"""
import copy
from decimal import Decimal

import facturx
import pytest
from lxml import etree

from generer_xml import generer_xml
from tests.conftest import FRANCHISE, NUMEROS

MOTIF = "TVA non applicable, art. 293 B du CGI"
SIREN_VENDEUR = "123456782"
VENDEUR = "//ram:ApplicableHeaderTradeAgreement/ram:SellerTradeParty"
ACHETEUR = "//ram:ApplicableHeaderTradeAgreement/ram:BuyerTradeParty"
LIGNES = "//ram:IncludedSupplyChainTradeLineItem"
VENTILATIONS = "//ram:ApplicableHeaderTradeSettlement/ram:ApplicableTradeTax"
TOTAUX = "//ram:SpecifiedTradeSettlementHeaderMonetarySummation"
NOTES = "//rsm:ExchangedDocument/ram:IncludedNote"


def _xml_de(facture):
    return etree.fromstring(generer_xml(facture))


def _un(racine, chemin, ns):
    noeuds = racine.xpath(chemin, namespaces=ns)
    assert len(noeuds) == 1, f"attendu 1 élément, trouvé {len(noeuds)} : {chemin}"
    return noeuds[0]


def _texte(racine, chemin, ns):
    return _un(racine, chemin, ns).text


def _noms_enfants(noeud):
    return [etree.QName(e).localname for e in noeud]


def _xml045(facture_par_numero):
    return _xml_de(facture_par_numero("F2026-045"))


# --- Schéma ---------------------------------------------------------------------

@pytest.mark.parametrize("numero", FRANCHISE)
def test_xsd_factur_x_en16931_valide(facture_par_numero, numero):
    facturx.xml_check_xsd(generer_xml(facture_par_numero(numero)), flavor="factur-x", level="en16931")


def test_xsd_valide_avec_un_numero_de_tva_vendeur(facture_par_numero):
    f = facture_par_numero("F2026-045")
    f["vendeur_tva"] = "FR11123456782"
    facturx.xml_check_xsd(generer_xml(f), flavor="factur-x", level="en16931")


# --- Lignes : catégorie E, taux 0, aucun motif --------------------------------------

def test_lignes_en_categorie_e_au_taux_zero(facture_par_numero, ns):
    xml045 = _xml045(facture_par_numero)
    lignes = xml045.xpath(LIGNES, namespaces=ns)
    assert len(lignes) == 2
    for ligne in lignes:
        taxe = _un(ligne, "ram:SpecifiedLineTradeSettlement/ram:ApplicableTradeTax", ns)
        assert _texte(taxe, "ram:CategoryCode", ns) == "E"
        assert _texte(taxe, "ram:RateApplicablePercent", ns) == "0.00"  # BR-E-05
        assert _texte(taxe, "ram:TypeCode", ns) == "VAT"


def test_aucun_motif_au_niveau_de_la_ligne(facture_par_numero, ns):
    xml045 = _xml045(facture_par_numero)
    assert xml045.xpath(f"{LIGNES}//ram:ExemptionReason | {LIGNES}//ram:ExemptionReasonCode", namespaces=ns) == []


# --- Ventilation de la TVA (BG-23) ---------------------------------------------------

def test_une_seule_ventilation_e_avec_base_et_tva_a_zero(facture_par_numero, ns):
    xml045 = _xml045(facture_par_numero)
    bloc = _un(xml045, VENTILATIONS, ns)  # BR-E-01 : un seul bloc
    assert _texte(bloc, "ram:CategoryCode", ns) == "E"
    assert Decimal(_texte(bloc, "ram:BasisAmount", ns)) == Decimal("1080.00")  # BR-E-08 : somme des lignes
    assert _texte(bloc, "ram:BasisAmount", ns) == "1080.00"
    assert _texte(bloc, "ram:CalculatedAmount", ns) == "0.00"  # BR-E-09
    assert _texte(bloc, "ram:RateApplicablePercent", ns) == "0.00"
    assert _texte(bloc, "ram:TypeCode", ns) == "VAT"


def test_ventilation_porte_le_texte_et_le_code_de_la_franchise(facture_par_numero, ns):
    xml045 = _xml045(facture_par_numero)
    bloc = _un(xml045, VENTILATIONS, ns)
    assert _texte(bloc, "ram:ExemptionReason", ns) == MOTIF  # BT-120
    assert _texte(bloc, "ram:ExemptionReasonCode", ns) == "VATEX-FR-FRANCHISE"  # BT-121


def test_ordre_des_elements_de_la_ventilation_selon_le_xsd(facture_par_numero, ns):
    xml045 = _xml045(facture_par_numero)
    bloc = _un(xml045, VENTILATIONS, ns)
    assert _noms_enfants(bloc) == ["CalculatedAmount", "TypeCode", "ExemptionReason", "BasisAmount",
                                   "CategoryCode", "ExemptionReasonCode", "RateApplicablePercent"]


def test_le_texte_de_la_mention_vient_du_tableur(facture_par_numero, ns):
    f = facture_par_numero("F2026-045")
    for ligne in f["lignes"]:
        ligne["motif_exoneration"] = "Mention modifiée pour le test"
    bloc = _un(_xml_de(f), VENTILATIONS, ns)
    assert _texte(bloc, "ram:ExemptionReason", ns) == "Mention modifiée pour le test"


# --- Vendeur : BT-32 (FC) à la place de BT-31 (VA) ---------------------------------------

def test_vendeur_sans_tva_porte_le_siren_en_bt32_avec_le_schema_fc(facture_par_numero, ns):
    xml045 = _xml045(facture_par_numero)
    vendeur = _un(xml045, VENDEUR, ns)
    ids = vendeur.xpath("ram:SpecifiedTaxRegistration/ram:ID", namespaces=ns)
    assert len(ids) == 1
    assert ids[0].get("schemeID") == "FC"
    assert ids[0].text == SIREN_VENDEUR


def test_vendeur_sans_tva_n_a_pas_de_bt31_va(facture_par_numero, ns):
    xml045 = _xml045(facture_par_numero)
    assert xml045.xpath(f"{VENDEUR}//ram:ID[@schemeID='VA']", namespaces=ns) == []


def test_aucun_identifiant_vide_dans_le_xml(facture_par_numero, ns):
    xml045 = _xml045(facture_par_numero)
    for noeud in xml045.xpath("//ram:ID", namespaces=ns):
        assert (noeud.text or "").strip() != "", etree.tostring(noeud)
    assert xml045.xpath("//ram:SpecifiedTaxRegistration[not(ram:ID)]", namespaces=ns) == []


def test_bt30_et_bt34_du_vendeur_inchanges(facture_par_numero, ns):
    xml045 = _xml045(facture_par_numero)
    vendeur = _un(xml045, VENDEUR, ns)
    organisation = _un(vendeur, "ram:SpecifiedLegalOrganization/ram:ID", ns)
    assert (organisation.get("schemeID"), organisation.text) == ("0002", SIREN_VENDEUR)
    adresse = _un(vendeur, "ram:URIUniversalCommunication/ram:URIID", ns)
    assert (adresse.get("schemeID"), adresse.text) == ("0225", SIREN_VENDEUR)


def test_acheteur_garde_son_numero_de_tva_en_va_sans_fc(facture_par_numero, ns):
    xml045 = _xml045(facture_par_numero)
    ids = xml045.xpath(f"{ACHETEUR}/ram:SpecifiedTaxRegistration/ram:ID", namespaces=ns)
    assert [(i.get("schemeID"), i.text) for i in ids] == [("VA", "FR59902118769")]


def test_vendeur_avec_numero_de_tva_ecrit_bt31_et_pas_de_fc(facture_par_numero, ns):
    f = facture_par_numero("F2026-045")
    f["vendeur_tva"] = "FR11123456782"
    vendeur = _un(_xml_de(f), VENDEUR, ns)
    ids = vendeur.xpath("ram:SpecifiedTaxRegistration/ram:ID", namespaces=ns)
    assert [(i.get("schemeID"), i.text) for i in ids] == [("VA", "FR11123456782")]


@pytest.mark.parametrize("vide", [None, "", "   "])
def test_numero_de_tva_vendeur_vide_ou_en_espaces_donne_le_siren_en_fc(facture_par_numero, ns, vide):
    f = facture_par_numero("F2026-045")
    f["vendeur_tva"] = vide
    ids = _xml_de(f).xpath(f"{VENDEUR}/ram:SpecifiedTaxRegistration/ram:ID", namespaces=ns)
    assert [(i.get("schemeID"), i.text) for i in ids] == [("FC", SIREN_VENDEUR)]


# --- Totaux et mentions ----------------------------------------------------------------

def test_totaux_tva_nulle_et_ttc_egal_ht(facture_par_numero, ns):
    xml045 = _xml045(facture_par_numero)
    totaux = _un(xml045, TOTAUX, ns)
    tva = _un(totaux, "ram:TaxTotalAmount", ns)
    assert tva.text == "0.00"
    assert tva.get("currencyID") == "EUR"
    assert _texte(totaux, "ram:TaxBasisTotalAmount", ns) == "1080.00"
    assert _texte(totaux, "ram:GrandTotalAmount", ns) == "1080.00"
    assert _texte(totaux, "ram:DuePayableAmount", ns) == "1080.00"


def test_bt33_entrepreneur_individuel(facture_par_numero, ns):
    xml045 = _xml045(facture_par_numero)
    assert _texte(xml045, f"{VENDEUR}/ram:Description", ns) == "Entrepreneur individuel (EI)"


@pytest.mark.parametrize("code", ["AAB", "PMD", "PMT", "BAR"])
def test_notes_obligatoires_presentes_une_fois(facture_par_numero, ns, code):
    xml045 = _xml045(facture_par_numero)
    notes = xml045.xpath(f"{NOTES}[ram:SubjectCode = '{code}']", namespaces=ns)
    assert len(notes) == 1
    if code == "BAR":
        assert notes[0].xpath("ram:Content", namespaces=ns)[0].text == "B2B"


# --- Hors périmètre : refus nets ------------------------------------------------------------

def test_melange_s_et_e_hors_perimetre(facture_par_numero):
    f = facture_par_numero("F2026-045")
    f["lignes"][1].update(code_categorie_tva="S", taux_tva=0.2, motif_exoneration=None,
                          motif_exoneration_code=None)
    with pytest.raises(ValueError, match="hors périmètre"):
        generer_xml(f)


def test_e_sans_code_de_franchise_hors_perimetre(facture_par_numero):
    f = facture_par_numero("F2026-045")
    for ligne in f["lignes"]:
        ligne["motif_exoneration_code"] = None
    with pytest.raises(ValueError, match="hors périmètre"):
        generer_xml(f)


def test_un_autre_code_vatex_hors_perimetre(facture_par_numero):
    f = facture_par_numero("F2026-045")
    for ligne in f["lignes"]:
        ligne["motif_exoneration_code"] = "VATEX-EU-132"
    with pytest.raises(ValueError, match="hors périmètre"):
        generer_xml(f)


@pytest.mark.parametrize("categorie", ["Z", "AE", "K", "G", "O"])
def test_autres_categories_toujours_hors_perimetre(facture_par_numero, categorie):
    f = facture_par_numero("F2026-045")
    for ligne in f["lignes"]:
        ligne["code_categorie_tva"] = categorie
    with pytest.raises(ValueError, match="hors périmètre"):
        generer_xml(f)


# --- Non-régression des factures avec TVA ------------------------------------------------------

@pytest.mark.parametrize("numero", NUMEROS)
def test_factures_avec_tva_sans_fc_ni_motif(facture_par_numero, ns, numero):
    racine = _xml_de(facture_par_numero(numero))
    assert racine.xpath("//ram:ID[@schemeID='FC']", namespaces=ns) == []
    assert racine.xpath("//ram:ExemptionReason | //ram:ExemptionReasonCode", namespaces=ns) == []


@pytest.mark.parametrize("numero", NUMEROS)
def test_la_colonne_du_code_ne_change_pas_le_xml_des_factures_avec_tva(facture_par_numero, numero):
    """Le XML d'une facture avec TVA ne dépend pas des nouvelles colonnes : colonnes retirées, XML identique."""
    f = facture_par_numero(numero)
    sans = copy.deepcopy(f)
    for ligne in sans["lignes"]:
        ligne.pop("motif_exoneration_code", None)
        ligne.pop("motif_exoneration", None)
    assert generer_xml(f) == generer_xml(sans)
