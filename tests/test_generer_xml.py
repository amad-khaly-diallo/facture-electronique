"""Spécification de src/generer_xml.py : XML CII au profil EN 16931.

xfail tant que generer_xml lève NotImplementedError. Une fois le module écrit, retirer le marqueur.
Les codes BT cités renvoient à docs/04-reforme-facture-electronique.md.
"""
from decimal import Decimal

import pytest
from lxml import etree

from generer_xml import generer_xml
from tests.conftest import VALIDES, montant

pytestmark = pytest.mark.xfail(raises=NotImplementedError, reason="generer_xml non implémenté", strict=False)


def _xml(facture_par_numero, numero):
    contenu = generer_xml(facture_par_numero(numero))
    assert isinstance(contenu, bytes), "generer_xml doit retourner des octets UTF-8"
    return etree.fromstring(contenu)


def _texte(racine, chemin, ns):
    noeuds = racine.xpath(chemin, namespaces=ns)
    assert noeuds, f"élément absent : {chemin}"
    return noeuds[0].text if hasattr(noeuds[0], "text") else str(noeuds[0])


@pytest.mark.parametrize("numero", VALIDES)
def test_racine_et_profil(facture_par_numero, ns, numero):
    racine = _xml(facture_par_numero, numero)
    assert racine.tag == f"{{{ns['rsm']}}}CrossIndustryInvoice"
    profil = _texte(racine, "//rsm:ExchangedDocumentContext/ram:GuidelineSpecifiedDocumentContextParameter/ram:ID", ns)
    assert profil == "urn:cen.eu:en16931:2017"


@pytest.mark.parametrize("numero", VALIDES)
def test_en_tete_bt1_bt2_bt3(facture_par_numero, ns, numero):
    facture = facture_par_numero(numero)
    racine = _xml(facture_par_numero, numero)
    assert _texte(racine, "//rsm:ExchangedDocument/ram:ID", ns) == numero                       # BT-1
    assert _texte(racine, "//rsm:ExchangedDocument/ram:TypeCode", ns) == "380"                  # BT-3
    date = racine.xpath("//rsm:ExchangedDocument/ram:IssueDateTime/udt:DateTimeString", namespaces=ns)[0]
    assert date.get("format") == "102"
    assert date.text == facture["date_emission"].strftime("%Y%m%d")                             # BT-2


@pytest.mark.parametrize("numero", VALIDES)
def test_devise_eur(facture_par_numero, ns, numero):
    racine = _xml(facture_par_numero, numero)
    assert _texte(racine, "//ram:ApplicableHeaderTradeSettlement/ram:InvoiceCurrencyCode", ns) == "EUR"  # BT-5


@pytest.mark.parametrize("numero", VALIDES)
def test_vendeur_nom_et_siren(facture_par_numero, ns, numero):
    facture = facture_par_numero(numero)
    racine = _xml(facture_par_numero, numero)
    vendeur = "//ram:ApplicableHeaderTradeAgreement/ram:SellerTradeParty"
    assert _texte(racine, f"{vendeur}/ram:Name", ns) == facture["vendeur_raison_sociale"]       # BT-27
    siren = racine.xpath(f"{vendeur}/ram:SpecifiedLegalOrganization/ram:ID", namespaces=ns)[0]
    assert siren.text == facture["vendeur_siren"] and siren.get("schemeID") == "0002"          # BT-30


@pytest.mark.parametrize("numero", VALIDES)
def test_acheteur_nom_et_siren(facture_par_numero, ns, numero):
    facture = facture_par_numero(numero)
    racine = _xml(facture_par_numero, numero)
    acheteur = "//ram:ApplicableHeaderTradeAgreement/ram:BuyerTradeParty"
    assert _texte(racine, f"{acheteur}/ram:Name", ns) == facture["acheteur_raison_sociale"]    # BT-44
    siren = racine.xpath(f"{acheteur}/ram:SpecifiedLegalOrganization/ram:ID", namespaces=ns)[0]
    assert siren.text == facture["acheteur_siren"] and siren.get("schemeID") == "0002"         # BT-47


def test_tva_client_absente_si_vide(facture_par_numero, ns):
    racine = _xml(facture_par_numero, "F2026-044")
    tva = racine.xpath("//ram:BuyerTradeParty/ram:SpecifiedTaxRegistration/ram:ID", namespaces=ns)
    assert tva == [], "pas d'élément de TVA acheteur vide : on l'omet"


def test_adresse_de_livraison_042(facture_par_numero, ns):
    racine = _xml(facture_par_numero, "F2026-042")
    cp = _texte(racine, "//ram:ApplicableHeaderTradeDelivery/ram:ShipToTradeParty/ram:PostalTradeAddress/ram:PostcodeCode", ns)
    assert cp == "94300"                                                                         # BT-78


def test_bon_de_commande_042(facture_par_numero, ns):
    racine = _xml(facture_par_numero, "F2026-042")
    assert _texte(racine, "//ram:BuyerOrderReferencedDocument/ram:IssuerAssignedID", ns) == "BC-HL-2026-118"  # BT-13


@pytest.mark.parametrize("numero", VALIDES)
def test_nombre_de_lignes(facture_par_numero, ns, numero):
    facture = facture_par_numero(numero)
    racine = _xml(facture_par_numero, numero)
    assert len(racine.xpath("//ram:IncludedSupplyChainTradeLineItem", namespaces=ns)) == len(facture["lignes"])


@pytest.mark.parametrize("numero", VALIDES)
def test_totaux(facture_par_numero, ns, numero):
    facture = facture_par_numero(numero)
    racine = _xml(facture_par_numero, numero)
    somme = "//ram:SpecifiedTradeSettlementHeaderMonetarySummation"
    assert Decimal(_texte(racine, f"{somme}/ram:TaxBasisTotalAmount", ns)) == montant(facture["total_ht"])     # BT-109
    assert Decimal(_texte(racine, f"{somme}/ram:TaxTotalAmount", ns)) == montant(facture["total_tva"])         # BT-110
    assert Decimal(_texte(racine, f"{somme}/ram:GrandTotalAmount", ns)) == montant(facture["total_ttc"])       # BT-112
    assert Decimal(_texte(racine, f"{somme}/ram:DuePayableAmount", ns)) == montant(facture["montant_a_payer"]) # BT-115


@pytest.mark.parametrize("numero", VALIDES)
def test_montants_a_deux_decimales(facture_par_numero, ns, numero):
    racine = _xml(facture_par_numero, numero)
    for noeud in racine.xpath("//ram:SpecifiedTradeSettlementHeaderMonetarySummation/*", namespaces=ns):
        partie_decimale = noeud.text.split(".")[1] if "." in noeud.text else ""
        assert len(partie_decimale) == 2, f"{noeud.tag} = {noeud.text}"
