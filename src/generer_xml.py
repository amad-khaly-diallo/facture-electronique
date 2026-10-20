"""Étape 2 : fabriquer le XML CII (profil EN 16931) d'une facture.

Ordre des éléments : XSD Factur-X 1.09 EN 16931 livré avec la bibliothèque factur-x
(.venv/lib/python3.12/site-packages/facturx/xsd_and_schematron/facturx-en16931/).
Les codes BT renvoient à docs/04-reforme-facture-electronique.md.

Lancement : python src/generer_xml.py  (écrit un fichier par facture dans output/)
"""
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from lxml import etree

from lire_tableur import lire_factures

SORTIE = Path(__file__).resolve().parent.parent / "output"

# Espaces de noms CII : définis une seule fois, ici.
NS = {
    "rsm": "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100",
    "ram": "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100",
    "udt": "urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100",
}

PROFIL = "urn:cen.eu:en16931:2017"  # BT-24
CENTIME = Decimal("0.01")

# À VÉRIFIER face aux spécifications françaises : libellés des notes BT-22 (aucun code BT-21 inventé).
NATURES_OPERATION = {
    "BIENS": "Livraisons de biens",
    "SERVICES": "Prestations de services",
    "MIXTE": "Livraisons de biens et prestations de services",
}
# À VÉRIFIER face aux spécifications françaises : libellé de la mention d'option pour la TVA sur les débits.
NOTE_OPTION_DEBITS = "Option pour le paiement de la taxe d'après les débits"


# --- Utilitaires -------------------------------------------------------------

def _balise(nom: str) -> str:
    prefixe, local = nom.split(":")
    return f"{{{NS[prefixe]}}}{local}"


def _ajouter(parent, nom: str, texte=None, **attributs):
    noeud = etree.SubElement(parent, _balise(nom), **attributs)
    if texte is not None:
        noeud.text = texte
    return noeud


def _decimal(valeur) -> Decimal:
    """Convertit une valeur du tableur en Decimal, sans passer par la représentation binaire du float."""
    return Decimal(str(valeur))


def _arrondi(valeur: Decimal) -> Decimal:
    return valeur.quantize(CENTIME, rounding=ROUND_HALF_UP)


def _montant(valeur: Decimal) -> str:
    """Montant en texte à deux décimales."""
    return format(_arrondi(valeur), "f")


def _taux(fraction) -> Decimal:
    """Taux du tableur (0.2) en pourcentage (20.00)."""
    return _arrondi(_decimal(fraction) * 100)


def _quantite(valeur) -> str:
    return format(_decimal(valeur).normalize(), "f")


def _date_102(date) -> str:
    return date.strftime("%Y%m%d")


def _texte(valeur):
    """Texte propre d'une cellule, ou None si vide. Un entier lu par Excel s'écrit sans « .0 »."""
    if valeur is None:
        return None
    if isinstance(valeur, float) and valeur.is_integer():
        valeur = int(valeur)
    texte = str(valeur).strip()
    return texte or None


def _date_avec_format(parent, nom: str, date):
    conteneur = _ajouter(parent, nom)
    _ajouter(conteneur, "udt:DateTimeString", _date_102(date), format="102")


# --- Garde-fous du périmètre du palier 0 -------------------------------------

def _normaliser(valeur) -> str:
    """Valeur de cellule en texte comparable : sans espaces autour, sans différence de casse."""
    return "" if valeur is None else str(valeur).strip().casefold()


def devise_facture(facture: dict) -> str:
    """Devise de la facture (BT-5) : source unique de tous les currencyID. Vide : EUR."""
    return _texte(facture.get("devise")) or "EUR"


def controler_perimetre(facture: dict):
    """Refuse ce que le palier 0 ne sait pas encore produire correctement (ValueError)."""
    numero = facture["numero_facture"]
    devise = devise_facture(facture)
    if devise != "EUR":
        raise ValueError(f"{numero} : devise {devise} non prise en charge (hors périmètre du palier 0)")
    type_document = str(facture.get("type_document")).strip()
    if type_document != "380":
        raise ValueError(
            f"{numero} : type_document {type_document} non pris en charge (avoirs 381 hors périmètre du palier 0)"
        )
    autoliquidation = _normaliser(facture.get("autoliquidation"))
    if autoliquidation == "oui":
        raise ValueError(
            f"{numero} : autoliquidation non prise en charge au palier 0 (catégorie de TVA à implémenter)"
        )
    if autoliquidation not in ("", "non"):
        raise ValueError(
            f"{numero} : autoliquidation doit valoir Oui ou Non, trouvé : {facture.get('autoliquidation')!r}"
        )
    if _normaliser(facture.get("option_tva_debits")) not in ("oui", "non"):
        raise ValueError(
            f"{numero} : option_tva_debits doit valoir Oui ou Non, trouvé : {facture.get('option_tva_debits')!r}"
        )


# --- Calculs -----------------------------------------------------------------

def calculer_lignes(facture: dict) -> list:
    """Prix, remise et montant de chaque ligne, en Decimal (sans contrôle : voir controler_lignes).

    Remise dans le prix : remise unitaire = prix brut x remise_pct, arrondie au centime ;
    prix net = brut - remise ; total de ligne = quantité x prix net, arrondi au centime.
    """
    resultat = []
    for ligne in facture["lignes"]:
        brut = _arrondi(_decimal(ligne["prix_unitaire_ht"]))
        pct = _decimal(ligne.get("remise_pct") or 0)
        remise = _arrondi(brut * pct) if pct else Decimal("0.00")
        net = brut - remise
        quantite = _decimal(ligne["quantite"])
        total = _arrondi(quantite * net)
        resultat.append({"ligne": ligne, "brut": brut, "remise": remise, "net": net, "total": total})
    return resultat


def controler_lignes(facture: dict, calculees: list):
    """Compare le montant_ht du tableur au montant calculé de chaque ligne (ValueError si écart)."""
    for element in calculees:
        ligne = element["ligne"]
        attendu = _arrondi(_decimal(ligne["montant_ht"]))
        if element["total"] != attendu:
            raise ValueError(
                f"{facture['numero_facture']} ligne {ligne['numero_ligne']} : montant_ht du tableur = "
                f"{_montant(attendu)}, calculé = {_montant(element['total'])}"
            )


def calculer_totaux(lignes: list) -> dict:
    """Totaux recalculés depuis les lignes ; la TVA est calculée sur le total par taux, arrondie une fois."""
    bases = defaultdict(Decimal)
    for element in lignes:
        ligne = element["ligne"]
        bases[(ligne["code_categorie_tva"], _taux(ligne["taux_tva"]))] += element["total"]
    recapitulatif = [
        {"categorie": categorie, "taux": taux, "base": base, "tva": _arrondi(base * taux / 100)}
        for (categorie, taux), base in bases.items()
    ]
    somme_lignes = sum((e["total"] for e in lignes), Decimal("0.00"))
    tva = sum((r["tva"] for r in recapitulatif), Decimal("0.00"))
    return {
        "recapitulatif": recapitulatif,
        "somme_lignes": somme_lignes,
        "total_ht": somme_lignes,
        "total_tva": tva,
        "total_ttc": somme_lignes + tva,
        "montant_a_payer": somme_lignes + tva,  # pas d'acompte au palier 0
    }


def controler_totaux(facture: dict, totaux: dict):
    """Compare les totaux du tableur aux totaux calculés (ValueError si écart)."""
    for champ in ("total_ht", "total_tva", "total_ttc", "montant_a_payer"):
        attendu = _arrondi(_decimal(facture[champ]))
        if attendu != totaux[champ]:
            raise ValueError(
                f"{facture['numero_facture']} : {champ} du tableur = {_montant(attendu)}, "
                f"calculé = {_montant(totaux[champ])}"
            )


# --- Blocs du XML ------------------------------------------------------------

def en_tete(racine, facture: dict):
    """BT-24 (profil), BT-1, BT-3, BT-2 et notes BT-22."""
    contexte = _ajouter(racine, "rsm:ExchangedDocumentContext")
    parametre = _ajouter(contexte, "ram:GuidelineSpecifiedDocumentContextParameter")
    _ajouter(parametre, "ram:ID", PROFIL)

    document = _ajouter(racine, "rsm:ExchangedDocument")
    _ajouter(document, "ram:ID", _texte(facture["numero_facture"]))
    _ajouter(document, "ram:TypeCode", "380")  # seul type pris en charge (controler_perimetre)
    _date_avec_format(document, "ram:IssueDateTime", facture["date_emission"])
    for note in notes_bt22(facture):
        _ajouter(_ajouter(document, "ram:IncludedNote"), "ram:Content", note)


def notes_bt22(facture: dict) -> list:
    """Mentions françaises sans code EN 16931, portées en notes BT-22 (une par mention, sans BT-21).

    À VÉRIFIER face aux spécifications françaises : ni le code de sujet BT-21 ni le code BT-8
    ne sont utilisés, faute de source dans docs/04.
    """
    notes = []
    nature = _texte(facture.get("nature_operation"))
    if nature:
        cle = nature.upper()  # nature est déjà strip() ; même normalisation que controles_fr
        if cle not in NATURES_OPERATION:
            raise ValueError(f"{facture['numero_facture']} : nature_operation inconnue : {nature}")
        notes.append(NATURES_OPERATION[cle])  # À VÉRIFIER (spécifications françaises)
    if _normaliser(facture.get("option_tva_debits")) == "oui":
        notes.append(NOTE_OPTION_DEBITS)  # À VÉRIFIER (spécifications françaises)
    for champ in ("escompte", "penalites_retard", "indemnite_recouvrement"):  # À VÉRIFIER
        texte = _texte(facture.get(champ))
        if texte:
            notes.append(texte)
    return notes


def _adresse(parent, code_postal, adresse, ville, pays):
    """PostalTradeAddress : BT-38/53/78, BT-35/50/75, BT-37/52/77, BT-40/55/80 (ordre du XSD)."""
    bloc = _ajouter(parent, "ram:PostalTradeAddress")
    for nom, valeur in (("ram:PostcodeCode", code_postal), ("ram:LineOne", adresse),
                        ("ram:CityName", ville), ("ram:CountryID", pays)):
        if _texte(valeur):
            _ajouter(bloc, nom, _texte(valeur))


def _partie(parent, nom_balise: str, facture: dict, prefixe: str):
    partie = _ajouter(parent, nom_balise)
    _ajouter(partie, "ram:Name", _texte(facture[f"{prefixe}_raison_sociale"]))
    siren = _texte(facture.get(f"{prefixe}_siren"))
    if siren:  # champ vide : élément omis, jamais écrit vide
        _ajouter(_ajouter(partie, "ram:SpecifiedLegalOrganization"), "ram:ID", siren, schemeID="0002")
    _adresse(partie, facture.get(f"{prefixe}_cp"), facture.get(f"{prefixe}_adresse"),
             facture.get(f"{prefixe}_ville"), facture.get(f"{prefixe}_pays"))
    tva = _texte(facture.get(f"{prefixe}_tva"))
    if tva:
        # schemeID="VA" : VA = numéro de TVA (liste de codes des identifiants fiscaux), accepté par Mustang 2.26.0 le 20/10/2026, À VÉRIFIER
        _ajouter(_ajouter(partie, "ram:SpecifiedTaxRegistration"), "ram:ID", tva, schemeID="VA")


def vendeur(accord, facture: dict):
    """BG-4 : BT-27, BT-30, BT-31 ; BG-5 : BT-35, BT-37, BT-38, BT-40."""
    _partie(accord, "ram:SellerTradeParty", facture, "vendeur")


def acheteur(accord, facture: dict):
    """BG-7 : BT-44, BT-47, BT-48 ; BG-8 : BT-50, BT-52, BT-53, BT-55 ; BT-13."""
    _partie(accord, "ram:BuyerTradeParty", facture, "acheteur")
    bon = _texte(facture.get("numero_bon_commande"))
    if bon:
        _ajouter(_ajouter(accord, "ram:BuyerOrderReferencedDocument"), "ram:IssuerAssignedID", bon)


def livraison(transaction, facture: dict):
    """BT-72 ; BG-15 : BT-75, BT-77, BT-78, BT-80."""
    bloc = _ajouter(transaction, "ram:ApplicableHeaderTradeDelivery")
    champs = [facture.get(f"livraison_{c}") for c in ("adresse", "cp", "ville")]
    if any(_texte(c) for c in champs):
        destinataire = _ajouter(bloc, "ram:ShipToTradeParty")
        pays = _texte(facture.get("livraison_pays")) or _texte(facture.get("acheteur_pays"))  # BT-80
        _adresse(destinataire, facture.get("livraison_cp"), facture.get("livraison_adresse"),
                 facture.get("livraison_ville"), pays)
    if facture.get("date_livraison_prestation"):
        evenement = _ajouter(bloc, "ram:ActualDeliverySupplyChainEvent")
        _date_avec_format(evenement, "ram:OccurrenceDateTime", facture["date_livraison_prestation"])


def lignes(transaction, calculees: list):
    """BG-25 : BT-126, BT-129, BT-130, BT-131, BT-146 à BT-148, BT-151, BT-152, BT-153."""
    for element in calculees:
        ligne = element["ligne"]
        bloc = _ajouter(transaction, "ram:IncludedSupplyChainTradeLineItem")
        _ajouter(_ajouter(bloc, "ram:AssociatedDocumentLineDocument"), "ram:LineID", _texte(ligne["numero_ligne"]))
        _ajouter(_ajouter(bloc, "ram:SpecifiedTradeProduct"), "ram:Name", _texte(ligne["designation"]))

        accord = _ajouter(bloc, "ram:SpecifiedLineTradeAgreement")
        if element["remise"]:
            brut = _ajouter(accord, "ram:GrossPriceProductTradePrice")
            _ajouter(brut, "ram:ChargeAmount", _montant(element["brut"]))  # BT-148
            remise = _ajouter(brut, "ram:AppliedTradeAllowanceCharge")
            _ajouter(_ajouter(remise, "ram:ChargeIndicator"), "udt:Indicator", "false")
            _ajouter(remise, "ram:ActualAmount", _montant(element["remise"]))  # BT-147
        _ajouter(_ajouter(accord, "ram:NetPriceProductTradePrice"), "ram:ChargeAmount", _montant(element["net"]))

        livraison_ligne = _ajouter(bloc, "ram:SpecifiedLineTradeDelivery")
        _ajouter(livraison_ligne, "ram:BilledQuantity", _quantite(ligne["quantite"]), unitCode=_texte(ligne["unite_code"]))

        reglement = _ajouter(bloc, "ram:SpecifiedLineTradeSettlement")
        taxe = _ajouter(reglement, "ram:ApplicableTradeTax")
        _ajouter(taxe, "ram:TypeCode", "VAT")
        _ajouter(taxe, "ram:CategoryCode", _texte(ligne["code_categorie_tva"]))
        _ajouter(taxe, "ram:RateApplicablePercent", _montant(_taux(ligne["taux_tva"])))
        somme = _ajouter(reglement, "ram:SpecifiedTradeSettlementLineMonetarySummation")
        _ajouter(somme, "ram:LineTotalAmount", _montant(element["total"]))


def recapitulatif_tva(reglement, totaux: dict):
    """BG-23 : un bloc par couple (catégorie, taux). BT-116 à BT-119."""
    for r in totaux["recapitulatif"]:
        bloc = _ajouter(reglement, "ram:ApplicableTradeTax")
        _ajouter(bloc, "ram:CalculatedAmount", _montant(r["tva"]))
        _ajouter(bloc, "ram:TypeCode", "VAT")
        _ajouter(bloc, "ram:BasisAmount", _montant(r["base"]))
        _ajouter(bloc, "ram:CategoryCode", r["categorie"])
        _ajouter(bloc, "ram:RateApplicablePercent", _montant(r["taux"]))


def paiement_et_totaux(reglement, facture: dict, totaux: dict):
    """BT-20, BT-9 ; BG-22 : BT-106, BT-109, BT-110, BT-112, BT-115."""
    conditions = _texte(facture.get("conditions_paiement"))
    echeance = facture.get("date_echeance")
    if conditions or echeance:  # BR-CO-25 : l'un des deux au moins
        termes = _ajouter(reglement, "ram:SpecifiedTradePaymentTerms")
        if conditions:
            _ajouter(termes, "ram:Description", conditions)
        if echeance:
            _date_avec_format(termes, "ram:DueDateDateTime", echeance)

    somme = _ajouter(reglement, "ram:SpecifiedTradeSettlementHeaderMonetarySummation")
    _ajouter(somme, "ram:LineTotalAmount", _montant(totaux["somme_lignes"]))
    _ajouter(somme, "ram:TaxBasisTotalAmount", _montant(totaux["total_ht"]))
    _ajouter(somme, "ram:TaxTotalAmount", _montant(totaux["total_tva"]), currencyID=devise_facture(facture))
    _ajouter(somme, "ram:GrandTotalAmount", _montant(totaux["total_ttc"]))
    _ajouter(somme, "ram:DuePayableAmount", _montant(totaux["montant_a_payer"]))


def generer_xml(facture: dict) -> bytes:
    """Retourne le XML CII de la facture, en octets UTF-8."""
    controler_perimetre(facture)
    calculees = calculer_lignes(facture)
    controler_lignes(facture, calculees)
    totaux = calculer_totaux(calculees)
    controler_totaux(facture, totaux)

    racine = etree.Element(_balise("rsm:CrossIndustryInvoice"), nsmap=NS)
    en_tete(racine, facture)
    transaction = _ajouter(racine, "rsm:SupplyChainTradeTransaction")
    lignes(transaction, calculees)
    accord = _ajouter(transaction, "ram:ApplicableHeaderTradeAgreement")
    vendeur(accord, facture)
    acheteur(accord, facture)
    livraison(transaction, facture)
    reglement = _ajouter(transaction, "ram:ApplicableHeaderTradeSettlement")
    _ajouter(reglement, "ram:InvoiceCurrencyCode", devise_facture(facture))
    recapitulatif_tva(reglement, totaux)
    paiement_et_totaux(reglement, facture, totaux)
    return etree.tostring(racine, xml_declaration=True, encoding="UTF-8", pretty_print=True)


def ecrire_factures():
    SORTIE.mkdir(exist_ok=True)
    for facture in lire_factures():
        chemin = SORTIE / f"{facture['numero_facture']}.xml"
        chemin.write_bytes(generer_xml(facture))
        print(f"Écrit : {chemin}")


if __name__ == "__main__":
    ecrire_factures()
