"""Spécification de src/generer_xml.py : XML CII au profil EN 16931.

Module implémenté : marqueur xfail retiré à la clôture (étape 8).
Les codes BT cités renvoient à docs/04-reforme-facture-electronique.md.
"""
import copy
import re
from decimal import Decimal

import facturx
import pytest
from lxml import etree

from generer_xml import generer_xml
from tests.conftest import VALIDES, montant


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


# ---------------------------------------------------------------------------
# Tests ajoutés le 20/10/2026 selon docs/plans/2026-10-20-generer-xml.md et les
# décisions d'Amad du même jour. Ordre des éléments : XSD Factur-X 1.09 EN 16931.
# ---------------------------------------------------------------------------
ACHETEUR = "//ram:ApplicableHeaderTradeAgreement/ram:BuyerTradeParty"
VENDEUR = "//ram:ApplicableHeaderTradeAgreement/ram:SellerTradeParty"
LIVRAISON = "//ram:ApplicableHeaderTradeDelivery"
REGLEMENT = "//ram:ApplicableHeaderTradeSettlement"
TOTAUX = "//ram:SpecifiedTradeSettlementHeaderMonetarySummation"


def _xml_de(facture):
    """Génère le XML d'un dict de facture (éventuellement modifié à la main)."""
    contenu = generer_xml(facture)
    assert isinstance(contenu, bytes), "generer_xml doit retourner des octets UTF-8"
    return etree.fromstring(contenu)


def _noms_enfants(noeud):
    return [etree.QName(e).localname for e in noeud]


def _un_noeud(racine, chemin, ns):
    noeuds = racine.xpath(chemin, namespaces=ns)
    assert len(noeuds) == 1, f"attendu 1 élément, trouvé {len(noeuds)} : {chemin}"
    return noeuds[0]


def _contenus_notes(racine, ns):
    return [n.text for n in racine.xpath("//rsm:ExchangedDocument/ram:IncludedNote/ram:Content", namespaces=ns)]


def _facture_a_une_ligne(facture, prix, quantite=1, remise_pct=0, taux=0.2, deux_lignes=False):
    """Facture 041 réduite à une (ou deux) ligne(s) de prix donné, totaux cohérents recalculés ici."""
    ligne = facture["lignes"][0]
    ligne.update(quantite=quantite, prix_unitaire_ht=prix, remise_pct=remise_pct, taux_tva=taux)
    brut = Decimal(str(prix)).quantize(Decimal("0.01"))
    remise = (brut * Decimal(str(remise_pct))).quantize(Decimal("0.01"), rounding="ROUND_HALF_UP")
    net = brut - remise  # prix net = brut - remise unitaire arrondie (décision 2)
    ligne["montant_ht"] = float(net * quantite)
    facture["lignes"] = [ligne]
    if deux_lignes:
        seconde = copy.deepcopy(ligne)
        seconde["numero_ligne"] = 2
        facture["lignes"].append(seconde)
    ht = sum(Decimal(str(l["montant_ht"])) for l in facture["lignes"])
    tva = (ht * Decimal(str(taux))).quantize(Decimal("0.01"), rounding="ROUND_HALF_UP")
    facture.update(total_ht=float(ht), total_tva=float(tva), total_ttc=float(ht + tva), montant_a_payer=float(ht + tva))
    return facture


# --- Bloc 1 : squelette et en-tête ------------------------------------------

def test_sortie_en_octets_utf8_avec_declaration_xml(facture_par_numero):
    contenu = generer_xml(facture_par_numero("F2026-041"))
    assert isinstance(contenu, bytes)
    assert contenu.lstrip().startswith(b"<?xml")
    assert re.search(rb"encoding=[\"']UTF-8[\"']", contenu[:100], re.IGNORECASE)
    contenu.decode("utf-8")


def test_ordre_des_enfants_de_la_racine(facture_par_numero):
    racine = _xml(facture_par_numero, "F2026-041")
    assert _noms_enfants(racine) == ["ExchangedDocumentContext", "ExchangedDocument", "SupplyChainTradeTransaction"]


def test_ordre_des_blocs_de_la_transaction(facture_par_numero, ns):
    racine = _xml(facture_par_numero, "F2026-041")
    transaction = _un_noeud(racine, "//rsm:SupplyChainTradeTransaction", ns)
    assert _noms_enfants(transaction) == [
        "IncludedSupplyChainTradeLineItem", "ApplicableHeaderTradeAgreement",
        "ApplicableHeaderTradeDelivery", "ApplicableHeaderTradeSettlement",
    ]


def test_ordre_des_enfants_du_document(facture_par_numero, ns):
    racine = _xml(facture_par_numero, "F2026-041")
    document = _un_noeud(racine, "//rsm:ExchangedDocument", ns)
    noms = _noms_enfants(document)
    assert noms[:3] == ["ID", "TypeCode", "IssueDateTime"]
    assert set(noms[3:]) == {"IncludedNote"}


def test_notes_041_une_par_mention_avec_libelles_exacts(facture_par_numero, ns):
    facture = facture_par_numero("F2026-041")
    racine = _xml(facture_par_numero, "F2026-041")
    attendues = [
        "Prestations de services",
        facture["escompte"],
        facture["penalites_retard"],
        facture["indemnite_recouvrement"],
        "B2B",  # note BAR, étape 8b
    ]
    contenus = _contenus_notes(racine, ns)
    assert sorted(contenus) == sorted(attendues), "une note par mention, option débits absente (valeur Non)"


def test_notes_codes_sujet_bt21_limites_aux_codes_du_schematron(facture_par_numero, ns):
    """Étape 8b : codes de sujet AAB, PMD, PMT (BR-FR-05) et BAR (BR-FR-20). Aucun autre code inventé."""
    racine = _xml(facture_par_numero, "F2026-041")
    codes = [c.text for c in racine.xpath("//ram:IncludedNote/ram:SubjectCode", namespaces=ns)]
    assert sorted(codes) == ["AAB", "BAR", "PMD", "PMT"]


@pytest.mark.parametrize("nature, libelle", [
    ("BIENS", "Livraisons de biens"),
    ("SERVICES", "Prestations de services"),
    ("MIXTE", "Livraisons de biens et prestations de services"),
])
def test_note_nature_operation(facture_par_numero, ns, nature, libelle):
    facture = facture_par_numero("F2026-041")
    facture["nature_operation"] = nature
    contenus = _contenus_notes(_xml_de(facture), ns)
    assert contenus.count(libelle) == 1
    autres = {"Livraisons de biens", "Prestations de services", "Livraisons de biens et prestations de services"} - {libelle}
    assert not autres & set(contenus), "une seule nature d'opération par facture"


@pytest.mark.parametrize("nature, libelle", [
    ("services", "Prestations de services"),
    (" services ", "Prestations de services"),
    ("Services", "Prestations de services"),
    ("biens", "Livraisons de biens"),
    ("\tMixte\n", "Livraisons de biens et prestations de services"),
])
def test_note_nature_operation_normalisee_strip_upper(facture_par_numero, ns, nature, libelle):
    """Décision n° 5 (étape 7) : la nature est comparée après strip().upper(), comme dans controles_fr."""
    facture = facture_par_numero("F2026-041")
    facture["nature_operation"] = nature
    contenus = _contenus_notes(_xml_de(facture), ns)
    assert contenus.count(libelle) == 1
    autres = {"Livraisons de biens", "Prestations de services", "Livraisons de biens et prestations de services"} - {libelle}
    assert not autres & set(contenus), "une seule nature d'opération par facture"


def test_note_nature_operation_042_mixte(facture_par_numero, ns):
    contenus = _contenus_notes(_xml(facture_par_numero, "F2026-042"), ns)
    assert "Livraisons de biens et prestations de services" in contenus


def test_note_option_tva_debits_presente_si_oui(facture_par_numero, ns):
    facture = facture_par_numero("F2026-041")
    facture["option_tva_debits"] = "Oui"
    contenus = _contenus_notes(_xml_de(facture), ns)
    assert contenus.count("Option pour le paiement de la taxe d'après les débits") == 1
    assert len(contenus) == 6  # 5 mentions + note BAR (étape 8b)


@pytest.mark.parametrize("valeur", ["Non"])
def test_note_option_tva_debits_absente_si_non(facture_par_numero, ns, valeur):
    facture = facture_par_numero("F2026-041")
    facture["option_tva_debits"] = valeur
    contenus = _contenus_notes(_xml_de(facture), ns)
    assert not [c for c in contenus if "débits" in c]


@pytest.mark.parametrize("option", ["Oui", "Non"])
def test_bt8_date_echeance_type_non_utilise(facture_par_numero, ns, option):
    facture = facture_par_numero("F2026-041")
    facture["option_tva_debits"] = option
    assert _xml_de(facture).xpath("//ram:DueDateTypeCode", namespaces=ns) == []


def test_043_genere_sans_planter_et_xml_bien_forme(facture_par_numero, ns):
    contenu = generer_xml(facture_par_numero("F2026-043"))
    racine = etree.fromstring(contenu)
    assert racine.tag == f"{{{ns['rsm']}}}CrossIndustryInvoice"
    assert _texte(racine, "//rsm:ExchangedDocument/ram:ID", ns) == "F2026-043"


# --- Bloc 2 : vendeur -------------------------------------------------------

@pytest.mark.parametrize("numero", VALIDES)
def test_vendeur_tva_avec_schemeid_va(facture_par_numero, ns, numero):
    facture = facture_par_numero(numero)
    tva = _un_noeud(_xml(facture_par_numero, numero), f"{VENDEUR}/ram:SpecifiedTaxRegistration/ram:ID", ns)
    assert tva.text == facture["vendeur_tva"] and tva.get("schemeID") == "VA"                    # BT-31


def test_vendeur_adresse_041(facture_par_numero, ns):
    facture = facture_par_numero("F2026-041")
    racine = _xml(facture_par_numero, "F2026-041")
    adresse = f"{VENDEUR}/ram:PostalTradeAddress"
    assert _texte(racine, f"{adresse}/ram:PostcodeCode", ns) == facture["vendeur_cp"]            # BT-38
    assert _texte(racine, f"{adresse}/ram:LineOne", ns) == facture["vendeur_adresse"]            # BT-35
    assert _texte(racine, f"{adresse}/ram:CityName", ns) == facture["vendeur_ville"]             # BT-37
    assert _texte(racine, f"{adresse}/ram:CountryID", ns) == facture["vendeur_pays"]             # BT-40


def test_ordre_des_enfants_du_vendeur(facture_par_numero, ns):
    vendeur = _un_noeud(_xml(facture_par_numero, "F2026-041"), VENDEUR, ns)
    assert _noms_enfants(vendeur) == [
        "Name", "Description",  # BT-33, après relecture du 20/10/2026
        "SpecifiedLegalOrganization", "PostalTradeAddress",
        "URIUniversalCommunication",  # BT-34, étape 8b
        "SpecifiedTaxRegistration",
    ]


def test_ordre_des_enfants_de_l_adresse(facture_par_numero, ns):
    adresse = _un_noeud(_xml(facture_par_numero, "F2026-041"), f"{VENDEUR}/ram:PostalTradeAddress", ns)
    assert _noms_enfants(adresse) == ["PostcodeCode", "LineOne", "CityName", "CountryID"]


def test_siren_entier_ecrit_en_texte_sans_point_zero(facture_par_numero, ns):
    facture = facture_par_numero("F2026-041")
    facture["vendeur_siren"] = 812345676
    siren = _un_noeud(_xml_de(facture), f"{VENDEUR}/ram:SpecifiedLegalOrganization/ram:ID", ns)
    assert siren.text == "812345676"


# --- Bloc 3 : acheteur et références ----------------------------------------

def test_acheteur_tva_avec_schemeid_va(facture_par_numero, ns):
    facture = facture_par_numero("F2026-041")
    tva = _un_noeud(_xml(facture_par_numero, "F2026-041"), f"{ACHETEUR}/ram:SpecifiedTaxRegistration/ram:ID", ns)
    assert tva.text == facture["acheteur_tva"] and tva.get("schemeID") == "VA"                   # BT-48


def test_acheteur_adresse_041(facture_par_numero, ns):
    facture = facture_par_numero("F2026-041")
    racine = _xml(facture_par_numero, "F2026-041")
    adresse = f"{ACHETEUR}/ram:PostalTradeAddress"
    assert _texte(racine, f"{adresse}/ram:PostcodeCode", ns) == facture["acheteur_cp"]           # BT-53
    assert _texte(racine, f"{adresse}/ram:LineOne", ns) == facture["acheteur_adresse"]           # BT-50
    assert _texte(racine, f"{adresse}/ram:CityName", ns) == facture["acheteur_ville"]            # BT-52
    assert _texte(racine, f"{adresse}/ram:CountryID", ns) == facture["acheteur_pays"]            # BT-55


@pytest.mark.parametrize("siren", [None, ""])
def test_043_siren_acheteur_vide_organisation_omise(facture_par_numero, ns, siren):
    facture = facture_par_numero("F2026-043")
    facture["acheteur_siren"] = siren
    racine = _xml_de(facture)
    acheteur = _un_noeud(racine, ACHETEUR, ns)
    assert acheteur.xpath("ram:SpecifiedLegalOrganization", namespaces=ns) == [], "omis, jamais écrit vide"
    assert _texte(racine, f"{ACHETEUR}/ram:Name", ns) == "Garage Lefèvre EURL"
    assert _texte(racine, f"{ACHETEUR}/ram:SpecifiedTaxRegistration/ram:ID", ns) == "FR09534082193"


def test_043_tel_que_dans_le_tableur_sans_organisation_acheteur(facture_par_numero, ns):
    racine = _xml(facture_par_numero, "F2026-043")
    assert racine.xpath(f"{ACHETEUR}/ram:SpecifiedLegalOrganization", namespaces=ns) == []


@pytest.mark.parametrize("numero", ["F2026-041", "F2026-043", "F2026-044"])
def test_pas_de_bon_de_commande_si_vide(facture_par_numero, ns, numero):
    racine = _xml(facture_par_numero, numero)
    assert racine.xpath("//ram:BuyerOrderReferencedDocument", namespaces=ns) == []


def test_ordre_des_enfants_de_l_accord_commercial_042(facture_par_numero, ns):
    accord = _un_noeud(_xml(facture_par_numero, "F2026-042"), "//ram:ApplicableHeaderTradeAgreement", ns)
    assert _noms_enfants(accord) == ["SellerTradeParty", "BuyerTradeParty", "BuyerOrderReferencedDocument"]


# --- Bloc 4 : livraison -----------------------------------------------------

def test_adresse_de_livraison_042_complete(facture_par_numero, ns):
    facture = facture_par_numero("F2026-042")
    racine = _xml(facture_par_numero, "F2026-042")
    adresse = f"{LIVRAISON}/ram:ShipToTradeParty/ram:PostalTradeAddress"
    assert _texte(racine, f"{adresse}/ram:LineOne", ns) == facture["livraison_adresse"]          # BT-75
    assert _texte(racine, f"{adresse}/ram:CityName", ns) == facture["livraison_ville"]           # BT-77
    assert _texte(racine, f"{adresse}/ram:PostcodeCode", ns) == facture["livraison_cp"]          # BT-78


def test_pays_de_livraison_repris_de_livraison_pays_s_il_existe(facture_par_numero, ns):
    facture = facture_par_numero("F2026-042")
    facture["livraison_pays"] = "BE"
    racine = _xml_de(facture)
    assert _texte(racine, f"{LIVRAISON}/ram:ShipToTradeParty/ram:PostalTradeAddress/ram:CountryID", ns) == "BE"  # BT-80


def test_pays_de_livraison_repris_de_acheteur_pays_sinon(facture_par_numero, ns):
    facture = facture_par_numero("F2026-042")
    assert "livraison_pays" not in facture
    # 20/10/2026 : client étranger hors périmètre. Limite : avec un seul pays possible, ce test ne distingue plus
    # un vrai repli sur acheteur_pays d'un « FR » écrit en dur ; il vérifie seulement la mise en majuscules.
    facture["acheteur_pays"] = "fr"
    racine = _xml_de(facture)
    assert _texte(racine, f"{LIVRAISON}/ram:ShipToTradeParty/ram:PostalTradeAddress/ram:CountryID", ns) == "FR"


def test_pays_de_livraison_042_tel_que_dans_le_tableur(facture_par_numero, ns):
    racine = _xml(facture_par_numero, "F2026-042")
    assert _texte(racine, f"{LIVRAISON}/ram:ShipToTradeParty/ram:PostalTradeAddress/ram:CountryID", ns) == "FR"


@pytest.mark.parametrize("numero", VALIDES)
def test_date_de_livraison_format_102(facture_par_numero, ns, numero):
    facture = facture_par_numero(numero)
    racine = _xml(facture_par_numero, numero)
    date = _un_noeud(racine, f"{LIVRAISON}/ram:ActualDeliverySupplyChainEvent/ram:OccurrenceDateTime/udt:DateTimeString", ns)
    assert date.get("format") == "102"
    assert date.text == facture["date_livraison_prestation"].strftime("%Y%m%d")                  # BT-72


def test_livraison_sans_adresse_041(facture_par_numero, ns):
    racine = _xml(facture_par_numero, "F2026-041")
    livraison = _un_noeud(racine, LIVRAISON, ns)
    assert livraison.xpath("ram:ShipToTradeParty", namespaces=ns) == []
    assert livraison.xpath("ram:ActualDeliverySupplyChainEvent", namespaces=ns) != []


def test_ordre_des_enfants_de_la_livraison_042(facture_par_numero, ns):
    livraison = _un_noeud(_xml(facture_par_numero, "F2026-042"), LIVRAISON, ns)
    assert _noms_enfants(livraison) == ["ShipToTradeParty", "ActualDeliverySupplyChainEvent"]


# --- Bloc 5 : lignes --------------------------------------------------------

@pytest.mark.parametrize("numero", VALIDES)
def test_champs_de_chaque_ligne(facture_par_numero, ns, numero):
    facture = facture_par_numero(numero)
    racine = _xml(facture_par_numero, numero)
    noeuds = racine.xpath("//ram:IncludedSupplyChainTradeLineItem", namespaces=ns)
    for noeud, ligne in zip(noeuds, facture["lignes"]):
        assert _texte(noeud, "ram:AssociatedDocumentLineDocument/ram:LineID", ns) == str(ligne["numero_ligne"])  # BT-126
        assert _texte(noeud, "ram:SpecifiedTradeProduct/ram:Name", ns) == ligne["designation"]                   # BT-153
        quantite = _un_noeud(noeud, "ram:SpecifiedLineTradeDelivery/ram:BilledQuantity", ns)
        assert Decimal(quantite.text) == Decimal(str(ligne["quantite"]))                                           # BT-129
        assert quantite.get("unitCode") == ligne["unite_code"]                                                     # BT-130
        total = _texte(noeud, "ram:SpecifiedLineTradeSettlement/ram:SpecifiedTradeSettlementLineMonetarySummation/ram:LineTotalAmount", ns)
        assert total == f"{montant(ligne['montant_ht'])}"                                                          # BT-131


@pytest.mark.parametrize("numero", VALIDES)
def test_tva_de_chaque_ligne(facture_par_numero, ns, numero):
    facture = facture_par_numero(numero)
    racine = _xml(facture_par_numero, numero)
    noeuds = racine.xpath("//ram:IncludedSupplyChainTradeLineItem", namespaces=ns)
    for noeud, ligne in zip(noeuds, facture["lignes"]):
        tva = _un_noeud(noeud, "ram:SpecifiedLineTradeSettlement/ram:ApplicableTradeTax", ns)
        assert _texte(tva, "ram:TypeCode", ns) == "VAT"
        assert _texte(tva, "ram:CategoryCode", ns) == ligne["code_categorie_tva"] == "S"
        assert _texte(tva, "ram:RateApplicablePercent", ns) == "20.00"                              # fraction 0.2 -> 20.00


def test_remise_de_ligne_042_dans_le_prix(facture_par_numero, ns):
    racine = _xml(facture_par_numero, "F2026-042")
    ligne1 = racine.xpath("//ram:IncludedSupplyChainTradeLineItem", namespaces=ns)[0]
    accord = "ram:SpecifiedLineTradeAgreement"
    assert _texte(ligne1, f"{accord}/ram:GrossPriceProductTradePrice/ram:ChargeAmount", ns) == "2450.00"      # BT-148
    remise = _un_noeud(ligne1, f"{accord}/ram:GrossPriceProductTradePrice/ram:AppliedTradeAllowanceCharge", ns)
    assert _texte(remise, "ram:ChargeIndicator/udt:Indicator", ns) == "false"                                 # remise, pas frais
    assert _texte(remise, "ram:ActualAmount", ns) == "122.50"                                                 # BT-147
    assert _texte(ligne1, f"{accord}/ram:NetPriceProductTradePrice/ram:ChargeAmount", ns) == "2327.50"       # BT-146
    total = "ram:SpecifiedLineTradeSettlement/ram:SpecifiedTradeSettlementLineMonetarySummation/ram:LineTotalAmount"
    assert _texte(ligne1, total, ns) == "2327.50"


def test_042_pas_de_remise_en_bg27_ni_en_pied_de_facture(facture_par_numero, ns):
    racine = _xml(facture_par_numero, "F2026-042")
    assert racine.xpath("//ram:SpecifiedTradeAllowanceCharge", namespaces=ns) == []


@pytest.mark.parametrize("numero, indices", [("F2026-041", [0]), ("F2026-042", [1, 2]), ("F2026-044", [0, 1])])
def test_lignes_sans_remise_prix_brut_omis(facture_par_numero, ns, numero, indices):
    facture = facture_par_numero(numero)
    lignes = _xml(facture_par_numero, numero).xpath("//ram:IncludedSupplyChainTradeLineItem", namespaces=ns)
    for i in indices:
        accord = lignes[i].xpath("ram:SpecifiedLineTradeAgreement", namespaces=ns)[0]
        assert accord.xpath("ram:GrossPriceProductTradePrice", namespaces=ns) == []                           # BT-148 omis
        net = _texte(accord, "ram:NetPriceProductTradePrice/ram:ChargeAmount", ns)
        assert net == f"{montant(facture['lignes'][i]['prix_unitaire_ht'])}"                                  # BT-146


def test_ordre_des_enfants_d_une_ligne(facture_par_numero, ns):
    ligne = _xml(facture_par_numero, "F2026-041").xpath("//ram:IncludedSupplyChainTradeLineItem", namespaces=ns)[0]
    assert _noms_enfants(ligne) == [
        "AssociatedDocumentLineDocument", "SpecifiedTradeProduct", "SpecifiedLineTradeAgreement",
        "SpecifiedLineTradeDelivery", "SpecifiedLineTradeSettlement",
    ]
    reglement = ligne.xpath("ram:SpecifiedLineTradeSettlement", namespaces=ns)[0]
    assert _noms_enfants(reglement) == ["ApplicableTradeTax", "SpecifiedTradeSettlementLineMonetarySummation"]


def test_ordre_des_elements_du_prix_avec_remise(facture_par_numero, ns):
    ligne1 = _xml(facture_par_numero, "F2026-042").xpath("//ram:IncludedSupplyChainTradeLineItem", namespaces=ns)[0]
    accord = ligne1.xpath("ram:SpecifiedLineTradeAgreement", namespaces=ns)[0]
    assert _noms_enfants(accord) == ["GrossPriceProductTradePrice", "NetPriceProductTradePrice"]
    brut = accord.xpath("ram:GrossPriceProductTradePrice", namespaces=ns)[0]
    assert _noms_enfants(brut) == ["ChargeAmount", "AppliedTradeAllowanceCharge"]
    assert _noms_enfants(brut.xpath("ram:AppliedTradeAllowanceCharge", namespaces=ns)[0]) == ["ChargeIndicator", "ActualAmount"]


def test_remise_unitaire_arrondie_au_demi_superieur(facture_par_numero, ns):
    facture = _facture_a_une_ligne(facture_par_numero("F2026-041"), prix=10.10, remise_pct=0.05)  # 10.10 x 5 % = 0.505
    ligne = _xml_de(facture).xpath("//ram:IncludedSupplyChainTradeLineItem", namespaces=ns)[0]
    accord = "ram:SpecifiedLineTradeAgreement"
    assert _texte(ligne, f"{accord}/ram:GrossPriceProductTradePrice/ram:ChargeAmount", ns) == "10.10"
    assert _texte(ligne, f"{accord}/ram:GrossPriceProductTradePrice/ram:AppliedTradeAllowanceCharge/ram:ActualAmount", ns) == "0.51"
    assert _texte(ligne, f"{accord}/ram:NetPriceProductTradePrice/ram:ChargeAmount", ns) == "9.59"


# --- Bloc 6 : récapitulatif TVA ---------------------------------------------

@pytest.mark.parametrize("numero", VALIDES)
def test_un_seul_recapitulatif_tva(facture_par_numero, ns, numero):
    racine = _xml(facture_par_numero, numero)
    assert len(racine.xpath(f"{REGLEMENT}/ram:ApplicableTradeTax", namespaces=ns)) == 1


@pytest.mark.parametrize("numero, base, tva", [
    ("F2026-041", "1000.00", "200.00"),
    ("F2026-042", "3017.50", "603.50"),
    ("F2026-044", "120.00", "24.00"),
])
def test_recapitulatif_tva_montants(facture_par_numero, ns, numero, base, tva):
    bloc = _un_noeud(_xml(facture_par_numero, numero), f"{REGLEMENT}/ram:ApplicableTradeTax", ns)
    assert _texte(bloc, "ram:BasisAmount", ns) == base                                           # BT-116
    assert _texte(bloc, "ram:CalculatedAmount", ns) == tva                                       # BT-117
    assert _texte(bloc, "ram:TypeCode", ns) == "VAT"
    assert _texte(bloc, "ram:CategoryCode", ns) == "S"                                           # BT-118
    assert _texte(bloc, "ram:RateApplicablePercent", ns) == "20.00"                              # BT-119


def test_ordre_des_enfants_du_recapitulatif_tva(facture_par_numero, ns):
    bloc = _un_noeud(_xml(facture_par_numero, "F2026-041"), f"{REGLEMENT}/ram:ApplicableTradeTax", ns)
    assert _noms_enfants(bloc) == ["CalculatedAmount", "TypeCode", "BasisAmount", "CategoryCode", "RateApplicablePercent"]


def test_tva_arrondie_sur_le_total_et_non_ligne_par_ligne(facture_par_numero, ns):
    facture = _facture_a_une_ligne(facture_par_numero("F2026-041"), prix=0.33, deux_lignes=True)
    assert facture["total_ht"] == 0.66 and facture["total_tva"] == 0.13
    bloc = _un_noeud(_xml_de(facture), f"{REGLEMENT}/ram:ApplicableTradeTax", ns)
    assert _texte(bloc, "ram:BasisAmount", ns) == "0.66"
    assert _texte(bloc, "ram:CalculatedAmount", ns) == "0.13", "0.66 x 20 % = 0.132 ; ligne par ligne donnerait 0.14"


def test_tva_arrondie_au_demi_superieur(facture_par_numero, ns):
    facture = _facture_a_une_ligne(facture_par_numero("F2026-041"), prix=0.05, taux=0.1)  # 0.05 x 10 % = 0.005
    assert facture["total_tva"] == 0.01
    bloc = _un_noeud(_xml_de(facture), f"{REGLEMENT}/ram:ApplicableTradeTax", ns)
    assert _texte(bloc, "ram:CalculatedAmount", ns) == "0.01", "ROUND_HALF_UP : 0.005 -> 0.01 (le demi pair donnerait 0.00)"
    assert _texte(bloc, "ram:RateApplicablePercent", ns) == "10.00"


# --- Bloc 7 : paiement, totaux, contrôles de cohérence ----------------------

@pytest.mark.parametrize("numero, somme", [("F2026-041", "1000.00"), ("F2026-042", "3017.50"), ("F2026-044", "120.00")])
def test_total_des_lignes_bt106(facture_par_numero, ns, numero, somme):
    racine = _xml(facture_par_numero, numero)
    assert _texte(racine, f"{TOTAUX}/ram:LineTotalAmount", ns) == somme
    lignes = racine.xpath("//ram:SpecifiedLineTradeSettlement//ram:LineTotalAmount", namespaces=ns)
    assert sum(Decimal(l.text) for l in lignes) == Decimal(somme)


def test_taxtotal_porte_la_devise_eur(facture_par_numero, ns):
    racine = _xml(facture_par_numero, "F2026-041")
    assert _un_noeud(racine, f"{TOTAUX}/ram:TaxTotalAmount", ns).get("currencyID") == "EUR"


def test_ordre_des_enfants_des_totaux(facture_par_numero, ns):
    totaux = _un_noeud(_xml(facture_par_numero, "F2026-041"), TOTAUX, ns)
    assert _noms_enfants(totaux) == ["LineTotalAmount", "TaxBasisTotalAmount", "TaxTotalAmount", "GrandTotalAmount", "DuePayableAmount"]


def test_ordre_des_enfants_du_reglement(facture_par_numero, ns):
    reglement = _un_noeud(_xml(facture_par_numero, "F2026-041"), REGLEMENT, ns)
    assert _noms_enfants(reglement) == [
        "InvoiceCurrencyCode", "ApplicableTradeTax", "SpecifiedTradePaymentTerms",
        "SpecifiedTradeSettlementHeaderMonetarySummation",
    ]


@pytest.mark.parametrize("numero", VALIDES)
def test_conditions_et_echeance_de_paiement(facture_par_numero, ns, numero):
    facture = facture_par_numero(numero)
    racine = _xml(facture_par_numero, numero)
    termes = _un_noeud(racine, f"{REGLEMENT}/ram:SpecifiedTradePaymentTerms", ns)
    assert _texte(termes, "ram:Description", ns) == facture["conditions_paiement"]                # BT-20
    echeance = _un_noeud(termes, "ram:DueDateDateTime/udt:DateTimeString", ns)
    assert echeance.get("format") == "102"
    assert echeance.text == facture["date_echeance"].strftime("%Y%m%d")                           # BT-9


def test_echeance_seule_si_conditions_vides(facture_par_numero, ns):
    facture = facture_par_numero("F2026-041")
    facture["conditions_paiement"] = None
    termes = _un_noeud(_xml_de(facture), f"{REGLEMENT}/ram:SpecifiedTradePaymentTerms", ns)
    assert termes.xpath("ram:Description", namespaces=ns) == []
    assert termes.xpath("ram:DueDateDateTime", namespaces=ns) != []


@pytest.mark.parametrize("champ, valeur_fausse, attendue, calculee", [
    ("total_ht", 1001, "1001", "1000"),
    ("total_tva", 199, "199", "200"),
    ("total_ttc", 1300, "1300", "1200"),
    ("montant_a_payer", 1100, "1100", "1200"),
])
def test_totaux_incoherents_leve_valueerror(facture_par_numero, champ, valeur_fausse, attendue, calculee):
    facture = facture_par_numero("F2026-041")
    facture[champ] = valeur_fausse
    with pytest.raises(ValueError) as erreur:
        generer_xml(facture)
    message = str(erreur.value)
    assert "F2026-041" in message
    assert re.search(rf"(?<![\d.]){attendue}(\.00)?(?!\d)", message), f"valeur du tableur absente : {message}"
    assert re.search(rf"(?<![\d.]){calculee}(\.00)?(?!\d)", message), f"valeur calculée absente : {message}"


def test_totaux_coherents_ne_levent_pas_d_erreur(facture_par_numero):
    generer_xml(facture_par_numero("F2026-042"))


@pytest.mark.parametrize("numero", VALIDES + ["F2026-043"])
def test_le_xml_respecte_le_schema_xsd_factur_x_en16931(facture_par_numero, numero):
    contenu = generer_xml(facture_par_numero(numero))
    facturx.xml_check_xsd(contenu, flavor="factur-x", level="en16931")


# --- Bloc 8 : règles ajoutées par le développeur, validées par Amad (étape 8) ---

def test_montant_de_ligne_incoherent_leve_valueerror(facture_par_numero):
    facture = facture_par_numero("F2026-041")
    facture["lignes"][0]["montant_ht"] = 999.99      # quantité x prix net = 1000.00
    with pytest.raises(ValueError) as erreur:
        generer_xml(facture)
    message = str(erreur.value)
    assert "F2026-041" in message
    assert "ligne 1" in message
    assert "999.99" in message, f"valeur du tableur absente : {message}"
    assert "1000.00" in message, f"valeur calculée absente : {message}"


def test_montant_de_ligne_avec_remise_incoherent_leve_valueerror(facture_par_numero):
    facture = facture_par_numero("F2026-042")
    facture["lignes"][0]["montant_ht"] = 2450.00     # montant brut : la remise n'est pas appliquée
    with pytest.raises(ValueError) as erreur:
        generer_xml(facture)
    message = str(erreur.value)
    assert "F2026-042" in message and "2450.00" in message and "2327.50" in message, message


def test_montant_de_ligne_correct_ne_leve_rien(facture_par_numero):
    facture = facture_par_numero("F2026-042")        # ligne 1 : 2327.50 après remise
    assert Decimal(str(facture["lignes"][0]["montant_ht"])) == Decimal("2327.50")
    generer_xml(facture)


def test_montant_de_ligne_a_un_demi_centime_pres_arrondi_ne_leve_rien(facture_par_numero):
    facture = facture_par_numero("F2026-041")
    facture["lignes"][0]["montant_ht"] = 1000.004    # s'arrondit à 1000.00
    generer_xml(facture)


@pytest.mark.parametrize("nature", ["PRODUITS", "Vente", "BIEN", "XYZ"])
def test_nature_operation_inconnue_leve_valueerror(facture_par_numero, nature):
    facture = facture_par_numero("F2026-041")
    facture["nature_operation"] = nature
    with pytest.raises(ValueError) as erreur:
        generer_xml(facture)
    message = str(erreur.value)
    assert "F2026-041" in message
    assert nature in message, f"valeur en cause absente : {message}"


@pytest.mark.parametrize("nature", ["BIENS", "SERVICES", "MIXTE", " SERVICES ", "SERVICES\t"])
def test_nature_operation_valide_ne_leve_rien(facture_par_numero, nature):
    facture = facture_par_numero("F2026-041")
    facture["nature_operation"] = nature
    generer_xml(facture)


# --- Étape 8, corrections du relecteur : devise ---

@pytest.mark.parametrize("devise", ["USD", "GBP"])
def test_devise_autre_que_eur_leve_valueerror(facture_par_numero, devise):
    """Hors périmètre au palier 0 : currencyID de TaxTotalAmount ne doit pas mentir sur la devise."""
    facture = facture_par_numero("F2026-041")
    facture["devise"] = devise
    with pytest.raises(ValueError) as erreur:
        generer_xml(facture)
    message = str(erreur.value)
    assert "F2026-041" in message
    assert devise in message, f"devise en cause absente : {message}"


@pytest.mark.parametrize("numero", VALIDES)
def test_currencyid_de_taxtotal_egal_a_la_devise_de_facture(facture_par_numero, ns, numero):
    racine = _xml(facture_par_numero, numero)
    devise = _texte(racine, f"{REGLEMENT}/ram:InvoiceCurrencyCode", ns)
    assert _un_noeud(racine, f"{TOTAUX}/ram:TaxTotalAmount", ns).get("currencyID") == devise


# --- Étape 8, garde-fous décidés par Amad ---

MESSAGE_TYPE = "non pris en charge (avoirs 381 hors périmètre du palier 0)"
NOTE_DEBITS = "Option pour le paiement de la taxe d'après les débits"


@pytest.mark.parametrize("valeur", ["380", 380, " 380 "])
def test_type_document_380_accepte_sous_toutes_ses_formes(facture_par_numero, ns, valeur):
    facture = facture_par_numero("F2026-041")
    facture["type_document"] = valeur
    assert _texte(_xml_de(facture), "//rsm:ExchangedDocument/ram:TypeCode", ns) == "380"


@pytest.mark.parametrize("valeur", [None, "", "381", "XYZ"])
def test_type_document_autre_que_380_leve_valueerror(facture_par_numero, valeur):
    facture = facture_par_numero("F2026-041")
    facture["type_document"] = valeur
    with pytest.raises(ValueError) as erreur:
        generer_xml(facture)
    message = str(erreur.value)
    assert "F2026-041" in message
    assert "type_document" in message
    assert MESSAGE_TYPE in message
    if valeur:  # la valeur en cause figure dans le message (vide : formulation libre)
        assert f"type_document {valeur} {MESSAGE_TYPE}" in message


@pytest.mark.parametrize("valeur", ["Oui", " oui ", "OUI"])
def test_autoliquidation_oui_leve_valueerror(facture_par_numero, valeur):
    facture = facture_par_numero("F2026-041")
    facture["autoliquidation"] = valeur
    with pytest.raises(ValueError) as erreur:
        generer_xml(facture)
    message = str(erreur.value)
    assert "F2026-041" in message
    assert "autoliquidation non prise en charge au palier 0 (catégorie de TVA à implémenter)" in message


@pytest.mark.parametrize("valeur", ["Non", " non ", "NON", None, ""])
def test_autoliquidation_non_ou_vide_ne_leve_rien(facture_par_numero, valeur):
    facture = facture_par_numero("F2026-041")
    facture["autoliquidation"] = valeur
    generer_xml(facture)


@pytest.mark.parametrize("valeur", ["X", "yes", "Autoliquidation", "peut-être"])
def test_autoliquidation_valeur_inconnue_leve_valueerror(facture_par_numero, valeur):
    facture = facture_par_numero("F2026-041")
    facture["autoliquidation"] = valeur
    with pytest.raises(ValueError) as erreur:
        generer_xml(facture)
    message = str(erreur.value)
    assert "F2026-041" in message
    assert "autoliquidation" in message


@pytest.mark.parametrize("valeur", ["oui", " OUI ", "Oui"])
def test_option_tva_debits_oui_normalisee_ajoute_la_note(facture_par_numero, ns, valeur):
    facture = facture_par_numero("F2026-041")
    facture["option_tva_debits"] = valeur
    assert _contenus_notes(_xml_de(facture), ns).count(NOTE_DEBITS) == 1


@pytest.mark.parametrize("valeur", ["Non", " non ", "NON"])
def test_option_tva_debits_non_normalisee_sans_note(facture_par_numero, ns, valeur):
    facture = facture_par_numero("F2026-041")
    facture["option_tva_debits"] = valeur
    assert NOTE_DEBITS not in _contenus_notes(_xml_de(facture), ns)


@pytest.mark.parametrize("valeur", ["peut-être", None, "", "   "])
def test_option_tva_debits_inconnue_ou_vide_leve_valueerror(facture_par_numero, valeur):
    facture = facture_par_numero("F2026-041")
    facture["option_tva_debits"] = valeur
    with pytest.raises(ValueError) as erreur:
        generer_xml(facture)
    message = str(erreur.value)
    assert "F2026-041" in message
    assert "option_tva_debits" in message
