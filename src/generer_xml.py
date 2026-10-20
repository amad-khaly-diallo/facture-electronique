"""Étape 2 : fabriquer le XML CII (profil EN 16931) d'une facture.

Ordre des éléments : XSD Factur-X 1.09 EN 16931 livré avec la bibliothèque factur-x
(.venv/lib/python3.12/site-packages/facturx/xsd_and_schematron/facturx-en16931/).
Règles françaises (BR-FR) : schematron 20260216_BR-FR-Flux2-Schematron-CII_V1.3.0.xsl,
livré dans Mustang-CLI 2.26.0 (dossier xslt/XP_Z12_012 du jar).
Les codes BT renvoient à docs/04-reforme-facture-electronique.md.

Lancement : python src/generer_xml.py  (écrit un fichier par facture dans output/)
"""
import re
import sys
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from lxml import etree

from controles_fr import est_entrepreneur_individuel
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

# À VÉRIFIER face aux spécifications françaises : libellés des notes BT-22 (aucun code BT-21 connu).
NATURES_OPERATION = {
    "BIENS": "Livraisons de biens",
    "SERVICES": "Prestations de services",
    "MIXTE": "Livraisons de biens et prestations de services",
}
# BT-23, cadre de facturation : valeurs acceptées par BR-FR-08 (B1, S1, M1, B2...).
# Le schematron ne donne le sens que de deux chiffres : 2 = facture déjà payée (BR-FR-CO-09),
# 4 = facture définitive après acompte (BR-FR-CO-08). Hypothèse du projet : 1 = facture simple.
# À VÉRIFIER dans la spécification officielle.
CADRES_FACTURATION = {"BIENS": "B1", "SERVICES": "S1", "MIXTE": "M1"}
# À VÉRIFIER face aux spécifications françaises : libellé de l'option pour la TVA sur les débits.
NOTE_OPTION_DEBITS = "Option pour le paiement de la taxe d'après les débits"
# Code de sujet BT-21 de chaque mention légale (BR-FR-05 : obligatoires ; BR-FR-06 : une seule fois chacune).
CODES_MENTIONS = (
    ("AAB", "escompte"),
    ("PMD", "penalites_retard"),
    ("PMT", "indemnite_recouvrement"),
)
# Note BAR (BR-FR-20) : type de traitement. Palier 0 : clients entreprises en France, donc B2B.
# Avec B2B, BR-FR-11 exige le SIREN de l'acheteur et BR-FR-21 son adresse électronique.
TRAITEMENT_BAR = "B2B"
# Schéma des adresses électroniques BT-34 et BT-49, exigé par BR-FR-21 (code 0225 de la liste EAS).
SCHEMA_ADRESSE_ELECTRONIQUE = "0225"
# Format et longueur d'une adresse électronique : motif testé par BR-FR-23, limite de BR-FR-25.
FORMAT_ADRESSE_ELECTRONIQUE = re.compile(r"^[A-Za-z0-9+\-_/]+$")
LONGUEUR_MAX_ADRESSE_ELECTRONIQUE = 125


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


def _controler_devise(numero: str, facture: dict):
    devise = devise_facture(facture)
    if devise != "EUR":
        raise ValueError(f"{numero} : devise {devise} non prise en charge (hors périmètre du palier 0)")


def _controler_type_document(numero: str, facture: dict):
    """380 accepté en texte, en entier ou en décimal (Excel peut rendre 380.0)."""
    type_document = _texte(facture.get("type_document"))
    if type_document != "380":
        raise ValueError(
            f"{numero} : type_document {type_document} "
            "non pris en charge (avoirs 381 hors périmètre du palier 0)"
        )


def _controler_autoliquidation(numero: str, facture: dict):
    autoliquidation = _normaliser(facture.get("autoliquidation"))
    if autoliquidation == "oui":
        raise ValueError(
            f"{numero} : autoliquidation non prise en charge au palier 0 (catégorie de TVA à implémenter)"
        )
    if autoliquidation not in ("", "non"):
        raise ValueError(
            f"{numero} : autoliquidation doit valoir Oui ou Non, trouvé : {facture.get('autoliquidation')!r}"
        )


def _controler_option_debits(numero: str, facture: dict):
    if _normaliser(facture.get("option_tva_debits")) not in ("oui", "non"):
        raise ValueError(
            f"{numero} : option_tva_debits doit valoir Oui ou Non, "
            f"trouvé : {facture.get('option_tva_debits')!r}"
        )


def _controler_pays(numero: str, facture: dict):
    """Palier 0 : vendeur et client en France (TVA intracommunautaire et export hors périmètre)."""
    for champ in ("vendeur_pays", "acheteur_pays"):
        pays = (_texte(facture.get(champ)) or "").upper()
        if pays != "FR":
            raise ValueError(f"{numero} : {champ} {pays} hors périmètre du palier 0 (France seulement)")


def _controler_categories_tva(numero: str, facture: dict):
    """Palier 0 : taux normal (S) seulement. Les autres catégories exigent un motif d'exonération (BT-120)
    et des règles (BR-E, BR-Z, BR-AE...) que le générateur n'écrit pas encore."""
    for ligne in facture["lignes"]:
        categorie = _categorie_tva(ligne)
        if categorie != "S":
            raise ValueError(f"{numero} ligne {ligne.get('numero_ligne')} : catégorie de TVA {categorie} "
                             "hors périmètre du palier 0 (taux normal S seulement)")


def controler_perimetre(facture: dict):
    """Refuse ce que le palier 0 ne sait pas encore produire correctement (ValueError)."""
    numero = facture["numero_facture"]
    for controle in (_controler_devise, _controler_type_document, _controler_autoliquidation,
                     _controler_option_debits, _controler_pays, _controler_categories_tva):
        controle(numero, facture)


def _categorie_tva(ligne: dict) -> str:
    """Code de catégorie de TVA de la ligne, sans espaces et en majuscules (« s » donne « S »)."""
    return (_texte(ligne.get("code_categorie_tva")) or "").upper()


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
    """Totaux recalculés depuis les lignes ; TVA calculée sur le total de chaque taux, arrondie une fois."""
    bases = defaultdict(Decimal)
    for element in lignes:
        ligne = element["ligne"]
        bases[(_categorie_tva(ligne), _taux(ligne["taux_tva"]))] += element["total"]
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

def _nature(facture: dict):
    """Nature de l'opération normalisée (BIENS, SERVICES, MIXTE), ou None si vide.

    Même normalisation que controles_fr : strip() puis upper(). Valeur inconnue : ValueError.
    """
    nature = _texte(facture.get("nature_operation"))
    if not nature:
        return None
    cle = nature.upper()
    if cle not in NATURES_OPERATION:
        raise ValueError(f"{facture['numero_facture']} : nature_operation inconnue : {nature}")
    return cle


def en_tete(racine, facture: dict):
    """BT-23 (cadre de facturation), BT-24 (profil), BT-1, BT-3, BT-2 et notes BG-1."""
    contexte = _ajouter(racine, "rsm:ExchangedDocumentContext")
    nature = _nature(facture)
    if nature:
        processus = _ajouter(contexte, "ram:BusinessProcessSpecifiedDocumentContextParameter")
        _ajouter(processus, "ram:ID", CADRES_FACTURATION[nature])  # BT-23, BR-FR-08
    parametre = _ajouter(contexte, "ram:GuidelineSpecifiedDocumentContextParameter")
    _ajouter(parametre, "ram:ID", PROFIL)

    document = _ajouter(racine, "rsm:ExchangedDocument")
    _ajouter(document, "ram:ID", _texte(facture["numero_facture"]))
    _ajouter(document, "ram:TypeCode", "380")  # seul type pris en charge (controler_perimetre)
    _date_avec_format(document, "ram:IssueDateTime", facture["date_emission"])
    for contenu, code in notes_bg1(facture):
        note = _ajouter(document, "ram:IncludedNote")
        _ajouter(note, "ram:Content", contenu)  # BT-22
        if code:
            _ajouter(note, "ram:SubjectCode", code)  # BT-21, après Content (ordre du XSD)


def notes_bg1(facture: dict) -> list:
    """Notes de la facture (BG-1), en couples (contenu BT-22, code de sujet BT-21 ou None).

    - Nature de l'opération et option débits : pas de code de sujet connu, note sans BT-21.
      À VÉRIFIER face aux spécifications françaises (libellés ; BT-8 non utilisé).
    - Escompte, pénalités, indemnité : codes AAB, PMD, PMT (BR-FR-05, BR-FR-06).
      Colonne vide : pas de note.
    - Type de traitement : note BAR (BR-FR-20).
    """
    notes = []
    nature = _nature(facture)
    if nature:
        notes.append((NATURES_OPERATION[nature], None))
    if _normaliser(facture.get("option_tva_debits")) == "oui":
        notes.append((NOTE_OPTION_DEBITS, None))
    for code, champ in CODES_MENTIONS:
        texte = _texte(facture.get(champ))
        if texte:
            notes.append((texte, code))
    notes.append((TRAITEMENT_BAR, "BAR"))
    return notes


def _adresse(parent, code_postal, adresse, ville, pays):
    """PostalTradeAddress : BT-38/53/78, BT-35/50/75, BT-37/52/77, BT-40/55/80 (ordre du XSD)."""
    bloc = _ajouter(parent, "ram:PostalTradeAddress")
    for nom, valeur in (("ram:PostcodeCode", code_postal), ("ram:LineOne", adresse),
                        ("ram:CityName", ville), ("ram:CountryID", pays)):
        if _texte(valeur):
            texte = _texte(valeur)
            _ajouter(bloc, nom, texte.upper() if nom == "ram:CountryID" else texte)  # ISO 3166 : « FR »


def adresse_electronique(facture: dict, prefixe: str):
    """BT-34 (vendeur) ou BT-49 (acheteur) : colonne *_adresse_electronique si remplie, sinon le SIREN.

    Le SIREN seul est l'adresse la plus simple qui respecte BR-FR-21 (l'adresse commence par le SIREN).
    Une adresse de la colonne est contrôlée (ValueError). Retourne None si les deux sont vides.
    """
    siren = _texte(facture.get(f"{prefixe}_siren"))
    adresse = _texte(facture.get(f"{prefixe}_adresse_electronique"))
    if not adresse:
        return siren
    colonne = f"{facture['numero_facture']} : {prefixe}_adresse_electronique {adresse!r}"
    if siren and not adresse.startswith(siren):
        raise ValueError(f"{colonne} ne commence pas par le SIREN {siren} (BR-FR-21)")
    if not FORMAT_ADRESSE_ELECTRONIQUE.match(adresse):
        raise ValueError(f"{colonne} : format refusé, lettres, chiffres, + - _ / seulement (BR-FR-23)")
    if len(adresse) > LONGUEUR_MAX_ADRESSE_ELECTRONIQUE:
        raise ValueError(f"{colonne} : plus de 125 caractères (BR-FR-25)")
    return adresse


def montant_fr(valeur) -> str:
    """Montant au format français, arrondi au centime : 1234.5 donne « 1 234,50 € »."""
    arrondi = _arrondi(_decimal(valeur))
    return f"{arrondi:,.2f}".replace(",", " ").replace(".", ",") + " €"


def informations_legales_vendeur(facture: dict):
    """BT-33 : forme, capital et RCS d'une société (article R123-237 du code de commerce),
    ou mention d'entrepreneur individuel. None si la forme n'est pas renseignée."""
    forme = _texte(facture.get("vendeur_forme_juridique"))
    if not forme:
        return None
    if est_entrepreneur_individuel(forme):
        return "Entrepreneur individuel (EI)"
    morceaux = [forme]
    if _texte(facture.get("vendeur_capital")):
        morceaux[0] += f" au capital de {montant_fr(facture['vendeur_capital'])}"
    if _texte(facture.get("vendeur_rcs")):
        morceaux.append(_texte(facture["vendeur_rcs"]))
    return " - ".join(morceaux)


def nom_de_fichier(numero) -> str:
    """Nom de fichier sûr tiré du numéro de facture : « 2026/041 » donne « 2026-041 ».
    Tout caractère autre que lettre, chiffre, + _ - est remplacé, pour ne jamais sortir de output/."""
    return re.sub(r"[^A-Za-z0-9+_-]", "-", str(_texte(numero)))


def _partie(parent, nom_balise: str, facture: dict, prefixe: str):
    partie = _ajouter(parent, nom_balise)
    _ajouter(partie, "ram:Name", _texte(facture[f"{prefixe}_raison_sociale"]))
    if prefixe == "vendeur" and informations_legales_vendeur(facture):
        _ajouter(partie, "ram:Description", informations_legales_vendeur(facture))  # BT-33
    siren = _texte(facture.get(f"{prefixe}_siren"))
    if siren:  # champ vide : élément omis, jamais écrit vide
        _ajouter(_ajouter(partie, "ram:SpecifiedLegalOrganization"), "ram:ID", siren, schemeID="0002")
    _adresse(partie, facture.get(f"{prefixe}_cp"), facture.get(f"{prefixe}_adresse"),
             facture.get(f"{prefixe}_ville"), facture.get(f"{prefixe}_pays"))
    adresse = adresse_electronique(facture, prefixe)
    if adresse:
        communication = _ajouter(partie, "ram:URIUniversalCommunication")
        _ajouter(communication, "ram:URIID", adresse, schemeID=SCHEMA_ADRESSE_ELECTRONIQUE)
    tva = _texte(facture.get(f"{prefixe}_tva"))
    if tva:
        # schemeID="VA" : numéro de TVA, accepté par Mustang 2.26.0 le 20/10/2026.
        # À VÉRIFIER dans la liste de codes officielle.
        _ajouter(_ajouter(partie, "ram:SpecifiedTaxRegistration"), "ram:ID", tva, schemeID="VA")


def vendeur(accord, facture: dict):
    """BG-4 : BT-27, BT-30, BT-34, BT-31 ; BG-5 : BT-35, BT-37, BT-38, BT-40."""
    _partie(accord, "ram:SellerTradeParty", facture, "vendeur")


def acheteur(accord, facture: dict):
    """BG-7 : BT-44, BT-47, BT-49, BT-48 ; BG-8 : BT-50, BT-52, BT-53, BT-55 ; BT-13."""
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
        document_ligne = _ajouter(bloc, "ram:AssociatedDocumentLineDocument")
        _ajouter(document_ligne, "ram:LineID", _texte(ligne["numero_ligne"]))
        _ajouter(_ajouter(bloc, "ram:SpecifiedTradeProduct"), "ram:Name", _texte(ligne["designation"]))

        accord = _ajouter(bloc, "ram:SpecifiedLineTradeAgreement")
        if element["remise"]:
            brut = _ajouter(accord, "ram:GrossPriceProductTradePrice")
            _ajouter(brut, "ram:ChargeAmount", _montant(element["brut"]))  # BT-148
            remise = _ajouter(brut, "ram:AppliedTradeAllowanceCharge")
            _ajouter(_ajouter(remise, "ram:ChargeIndicator"), "udt:Indicator", "false")
            _ajouter(remise, "ram:ActualAmount", _montant(element["remise"]))  # BT-147
        prix_net = _ajouter(accord, "ram:NetPriceProductTradePrice")
        _ajouter(prix_net, "ram:ChargeAmount", _montant(element["net"]))  # BT-146

        livraison_ligne = _ajouter(bloc, "ram:SpecifiedLineTradeDelivery")
        _ajouter(livraison_ligne, "ram:BilledQuantity", _quantite(ligne["quantite"]),
                 unitCode=_texte(ligne["unite_code"]))

        reglement = _ajouter(bloc, "ram:SpecifiedLineTradeSettlement")
        taxe = _ajouter(reglement, "ram:ApplicableTradeTax")
        _ajouter(taxe, "ram:TypeCode", "VAT")
        _ajouter(taxe, "ram:CategoryCode", _categorie_tva(ligne))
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
    echeance = facture.get("date_echeance") if _texte(facture.get("date_echeance")) else None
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


def ecrire_sans_collision(factures: list, dossier: Path, extension: str, fabriquer):
    """Écrit le fichier de chaque facture dans `dossier` ; renvoie la liste des chemins écrits.

    Le nom vient du numéro (nom_de_fichier). Il n'est réservé qu'une fois le fichier fabriqué : une facture
    refusée ne bloque pas la suivante. Deux numéros qui donnent le même nom, majuscules comprises (macOS et
    Windows ne les distinguent pas), ne s'écrasent pas : la seconde facture est refusée avec un message.
    """
    pris, ecrits = set(), []
    for facture in factures:
        numero = facture["numero_facture"]
        nom = f"{nom_de_fichier(numero)}.{extension}"
        if nom.casefold() in pris:
            print(f"Refusée : {numero} : fichier {nom} déjà utilisé par une autre facture", file=sys.stderr)
            continue
        try:
            contenu = fabriquer(facture)
        except ValueError as erreur:
            print(f"Refusée : {erreur}", file=sys.stderr)
            continue
        (dossier / nom).write_bytes(contenu)
        pris.add(nom.casefold())
        ecrits.append(dossier / nom)
        print(f"Écrit : {dossier / nom}")
    return ecrits


def ecrire_factures():
    SORTIE.mkdir(exist_ok=True)
    ecrire_sans_collision(lire_factures(), SORTIE, "xml", generer_xml)


if __name__ == "__main__":
    ecrire_factures()
