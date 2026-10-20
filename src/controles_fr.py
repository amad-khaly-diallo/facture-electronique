"""Contrôles des mentions obligatoires françaises, avant de générer le XML.

Pourquoi ce module : un validateur EN 16931 contrôle la norme européenne, pas toutes les règles
françaises (SIREN du client, nature de l'opération...). Le programme doit donc les vérifier lui-même.
Source des règles : docs/04-reforme-facture-electronique.md.

Contrat (décrit par tests/test_controles_fr.py) :
    controler_mentions(facture) -> list[str]
    - liste vide si la facture est complète ;
    - nom de la colonne pour une mention manquante, par exemple "acheteur_siren" ;
    - "<colonne>:invalide" pour une valeur présente mais incorrecte, par exemple "acheteur_siren:invalide" ;
    - "total_ht:invalide" si total_ht est absent ou illisible ;
    - "date_echeance_ou_conditions_paiement" si date_echeance ET conditions_paiement sont tous deux vides ;
    - "lignes" si la facture n'a aucune ligne ;
    - "ligne_<n>:<champ>" ou "ligne_<n>:<champ>:invalide" pour la ligne en position n (1, 2...).

Règles à appliquer :
    - toujours obligatoires : numero_facture, date_emission, date_livraison_prestation,
      vendeur_raison_sociale, vendeur_siren, vendeur_adresse, acheteur_raison_sociale,
      acheteur_siren, acheteur_adresse, nature_operation, penalites_retard, indemnite_recouvrement,
      et depuis l'étape 7b : type_document, escompte, vendeur_cp, vendeur_ville, vendeur_pays,
      acheteur_cp, acheteur_ville, acheteur_pays, vendeur_forme_juridique ;
    - société : vendeur_capital (nombre positif ou nul) et vendeur_rcs (art. R123-237 code de commerce) ;
      entrepreneur individuel (EI, micro-entreprise...) : « EI » dans le nom, sinon
      "vendeur_raison_sociale:invalide" ;
    - numero_facture : 35 caractères au plus, lettres, chiffres, + - _ / (BR-FR-01, BR-FR-02) ;
    - pays : code à deux lettres (FR), sinon "<prefixe>_pays:invalide" (livraison_pays s'il est rempli) ;
    - code postal français (vendeur, client, livraison) : 5 chiffres, sinon "<prefixe>_cp:invalide" ;
    - dates (émission, livraison, échéance) : vraie date du tableur, sinon "<champ>:invalide" ;
    - total_tva, total_ttc, montant_a_payer : absents ou illisibles donnent "<champ>:invalide",
      comme total_ht (la cohérence des montants est contrôlée par generer_xml) ;
    - chaque ligne : designation, quantite, unite_code, prix_unitaire_ht, taux_tva, code_categorie_tva,
      montant_ht ; nombres lisibles ; prix unitaire positif ou nul ; taux de la liste française
      (BR-FR-16) ; remise_pct facultative, de 0 (inclus) à 1 (exclu) ; catégorie de TVA de la liste
      BR-FR-15, taux > 0 en S et nul ailleurs ; motif_exoneration exigé en E, AE, K, G, O ;
    - il faut une date d'échéance ou des conditions de paiement : date_echeance OU conditions_paiement,
      au moins l'un des deux (sinon "date_echeance_ou_conditions_paiement") ;
    - franchise en base de TVA (plan 2026-10-20) : est_en_franchise(facture) est vrai si la facture a des
      lignes et que toutes sont en catégorie E avec motif_exoneration_code (BT-121) = VATEX-FR-FRANCHISE ;
      ce code est le seul admis au palier 0, et seulement sur une ligne E ("ligne_<n>:motif_exoneration_code:invalide") ;
      toutes les lignes E portent le même texte et le même code que la première ligne E (BR-E-01) :
      "ligne_<n>:motif_exoneration:incoherent" ou "ligne_<n>:motif_exoneration_code:incoherent" ;
      mélange de lignes S et E : "lignes:melange_s_e" (périmètre du palier 0, pas une règle fiscale) ;
    - vendeur_tva obligatoire dès qu'une ligne est en catégorie S (BR-S-02), ou si total_ht > 150 € HT
      sauf en franchise (BR-FR-CO-16 : le SIREN est alors répété en BT-32) ;
      acheteur_tva obligatoire si total_ht est strictement > 150 € HT ; total_ht absent ou illisible
      (non convertible en Decimal fini : "abc", "1 000,00", NaN, Infinity...) : "total_ht:invalide",
      et le seuil n'est pas évalué ; total_ht n'est pas un champ obligatoire ;
    - un SIREN présent doit avoir 9 chiffres et passer la clé de Luhn ; un SIREN entier (tableur) est
      accepté via str(), sans zéros ajoutés, et les espaces (y compris insécables) sont nettoyés ;
    - nature_operation vaut BIENS, SERVICES ou MIXTE, comparée après strip().upper() ;
    - si l'un des champs livraison_adresse, livraison_cp, livraison_ville est rempli, les trois le sont.
"""

import re
from datetime import date
from decimal import Decimal, InvalidOperation

CHAMPS_OBLIGATOIRES = [
    "numero_facture", "date_emission", "date_livraison_prestation",
    "vendeur_raison_sociale", "vendeur_siren", "vendeur_adresse",
    "acheteur_raison_sociale", "acheteur_siren", "acheteur_adresse",
    "nature_operation", "penalites_retard", "indemnite_recouvrement",
    # Étape 7b (20/10/2026). escompte : conditions d'escompte, article L441-9 du code de commerce, et note
    # AAB exigée par BR-FR-05 (« mention d'escompte ou d'absence d'escompte »). Code postal, ville et pays :
    # l'adresse complète (le pays est exigé par l'EN 16931, BR-09 et BR-11). type_document : BT-3.
    "type_document", "escompte",
    "vendeur_cp", "vendeur_ville", "vendeur_pays",
    "acheteur_cp", "acheteur_ville", "acheteur_pays",
    # Forme juridique du vendeur : décide des mentions de la société (capital, RCS) ou de l'EI.
    "vendeur_forme_juridique",
]
# Formes juridiques traitées comme entrepreneur individuel (pas de capital, pas d'obligation RCS ici).
FORMES_ENTREPRENEUR_INDIVIDUEL = ("EI", "ENTREPRENEUR INDIVIDUEL", "MICRO-ENTREPRISE", "MICRO-ENTREPRENEUR",
                                  "AUTO-ENTREPRENEUR")
CHAMPS_DATE = ("date_emission", "date_livraison_prestation", "date_echeance")
# BR-FR-15 : catégories de TVA utilisables en France. S = taux normal, Z = taux zéro, les autres
# (exonération, autoliquidation, intracommunautaire, export, hors champ) exigent un motif (BT-120).
CATEGORIES_TVA = ("S", "E", "AE", "K", "G", "O", "Z")
CATEGORIES_AVEC_MOTIF = ("E", "AE", "K", "G", "O")
# Entrepreneur individuel : « EI » ou « entrepreneur individuel » à côté du nom (loi du 14/02/2022).
MENTION_EI = re.compile(r"\bEI\b|\b[Ee]ntrepreneur individuel\b")
CHAMPS_PAYS = ("vendeur_pays", "acheteur_pays")
CHAMPS_TOTAUX = ("total_tva", "total_ttc", "montant_a_payer")
CHAMPS_LIGNE = ("designation", "quantite", "unite_code", "prix_unitaire_ht",
                "taux_tva", "code_categorie_tva", "montant_ht")
NOMBRES_LIGNE = ("quantite", "prix_unitaire_ht", "taux_tva", "montant_ht")
# BR-FR-01 et BR-FR-02 (schematron BR-FR V1.3.0) : identifiant de facture.
FORMAT_NUMERO_FACTURE = re.compile(r"^[A-Za-z0-9+\-_/]{1,35}$")
# BR-FR-16 : taux de TVA autorisés, en pourcentage (liste du schematron BR-FR V1.3.0).
TAUX_TVA_AUTORISES = {Decimal(t) for t in (
    "0", "0.9", "1.05", "1.75", "2.1", "5.5", "7", "8.5", "9.2", "9.6", "10", "13", "19.6", "20", "20.6",
)}
CHAMPS_SIREN = ("vendeur_siren", "acheteur_siren")
CHAMPS_LIVRAISON = ("livraison_adresse", "livraison_cp", "livraison_ville")
NATURES_OPERATION = ("BIENS", "SERVICES", "MIXTE")

# Seuil au-delà duquel les numéros de TVA du vendeur et du client sont obligatoires (strictement supérieur).
# Source : economie.gouv.fr, page « Mentions obligatoires d'une facture » (25/02/2026) et
# BOI-TVA-DECLA-30-20-20-20 § 20 (art. 242 nonies A, II, annexe II CGI).
# À VÉRIFIER : le BOFiP ne dispense explicitement que le numéro du vendeur ; l'obligation pour le client
# est conservée par prudence. Pas de contrôle « client professionnel » : le projet ne traite que le B2B.
SEUIL_TVA_HT = Decimal("150")

# Franchise en base de TVA : seul code BT-121 admis au palier 0 (XP Z12-012, BR-FR-CO-16 ; plan 2026-10-20).
CODE_FRANCHISE = "VATEX-FR-FRANCHISE"


def _est_vide(valeur) -> bool:
    """Vrai pour None, une chaîne vide ou des espaces seuls (les nombres et dates ne sont jamais vides)."""
    return valeur is None or str(valeur).strip() == ""


def _nettoyer_siren(siren) -> str:
    """Convertit en texte (un entier du tableur est accepté, sans zéros ajoutés) et retire tous les
    espaces, y compris insécables (U+00A0, U+202F) : str.split() les traite comme des espaces."""
    return "".join(str(siren).split())


def siren_valide(siren) -> bool:
    """Vrai si le SIREN a 9 chiffres et passe la clé de Luhn."""
    if _est_vide(siren):
        return False
    texte = _nettoyer_siren(siren)
    if len(texte) != 9 or not (texte.isascii() and texte.isdigit()):
        return False
    # algorithme de Luhn, pratique documentée (pas de texte INSEE officiel trouvé au 20/10/2026)
    total = 0
    for rang, chiffre in enumerate(reversed(texte)):
        n = int(chiffre)
        if rang % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def _lire_nombre(valeur):
    """Convertit une valeur en Decimal (jamais en float). Retourne None si absente ou illisible :
    clé manquante, None, texte vide, non convertible, ou non fini (NaN, Infinity : Decimal ne lève
    pas d'exception pour ceux-là, d'où le test is_finite())."""
    if _est_vide(valeur):
        return None
    try:
        montant = Decimal(str(valeur))
    except InvalidOperation:
        return None
    return montant if montant.is_finite() else None


_lire_total_ht = _lire_nombre  # nom d'origine (étape 7), gardé pour la lisibilité de _anomalies_tva


def _anomalies_champs_obligatoires(facture: dict) -> list:
    """Champs toujours obligatoires, avec la validité des SIREN et de la nature de l'opération."""
    anomalies = []
    for champ in CHAMPS_OBLIGATOIRES:
        valeur = facture.get(champ)
        if _est_vide(valeur):
            anomalies.append(champ)
        elif champ in CHAMPS_SIREN and not siren_valide(valeur):
            anomalies.append(f"{champ}:invalide")
        elif champ == "nature_operation" and str(valeur).strip().upper() not in NATURES_OPERATION:
            anomalies.append("nature_operation:invalide")
        elif champ == "numero_facture" and not FORMAT_NUMERO_FACTURE.match(str(valeur)):
            anomalies.append("numero_facture:invalide")
        elif champ in CHAMPS_PAYS and not re.fullmatch(r"[A-Za-z]{2}", str(valeur).strip()):
            anomalies.append(f"{champ}:invalide")
    return anomalies


def _texte_cellule(valeur) -> str:
    """Texte d'une cellule ; un nombre entier lu par Excel s'écrit sans « .0 » (77186.0 donne 77186)."""
    if isinstance(valeur, float) and valeur.is_integer():
        valeur = int(valeur)
    return "" if valeur is None else str(valeur).strip()


def _pays(valeur) -> str:
    return _texte_cellule(valeur).upper()


def _code_postal_invalide(code_postal, pays: str) -> bool:
    """En France, un code postal a 5 chiffres. Un code saisi comme nombre perd son zéro (01000 donne 1000)."""
    return pays == "FR" and not re.fullmatch(r"\d{5}", _texte_cellule(code_postal))


def _anomalies_adresses(facture: dict) -> list:
    """Codes postaux français du vendeur et du client (les champs vides sont déjà signalés)."""
    anomalies = []
    for prefixe in ("vendeur", "acheteur"):
        code_postal = facture.get(f"{prefixe}_cp")
        pays = _pays(facture.get(f"{prefixe}_pays"))
        if not _est_vide(code_postal) and _code_postal_invalide(code_postal, pays):
            anomalies.append(f"{prefixe}_cp:invalide")
    return anomalies


def _anomalies_dates(facture: dict) -> list:
    """Une date doit être une vraie date du tableur (date ou datetime), pas un texte ni un nombre."""
    return [f"{c}:invalide" for c in CHAMPS_DATE
            if not _est_vide(facture.get(c)) and not isinstance(facture.get(c), date)]


def est_entrepreneur_individuel(forme) -> bool:
    """Vrai si la forme juridique désigne un entrepreneur individuel (EI, micro-entreprise...)."""
    return _texte_cellule(forme).upper() in FORMES_ENTREPRENEUR_INDIVIDUEL


def _anomalies_vendeur(facture: dict) -> list:
    """Mentions liées à la forme du vendeur.

    Société : capital social et immatriculation RCS (article R123-237 du code de commerce).
    Entrepreneur individuel (forme « EI ») : « EI » à côté du nom (loi du 14/02/2022) ;
    capital et RCS facultatifs.
    """
    forme = _texte_cellule(facture.get("vendeur_forme_juridique")).upper()
    if not forme:
        return []  # déjà signalé comme champ obligatoire
    if est_entrepreneur_individuel(forme):
        nom = _texte_cellule(facture.get("vendeur_raison_sociale"))
        return ["vendeur_raison_sociale:invalide"] if nom and not MENTION_EI.search(nom) else []
    anomalies = []
    capital = facture.get("vendeur_capital")
    if _est_vide(capital):
        anomalies.append("vendeur_capital")
    elif _lire_nombre(capital) is None or _lire_nombre(capital) < 0:
        anomalies.append("vendeur_capital:invalide")
    if _est_vide(facture.get("vendeur_rcs")):
        anomalies.append("vendeur_rcs")
    return anomalies


def _anomalies_totaux(facture: dict) -> list:
    """TVA, TTC et net à payer : présents et lisibles. Leur cohérence est contrôlée par generer_xml."""
    return [f"{c}:invalide" for c in CHAMPS_TOTAUX if _lire_nombre(facture.get(c)) is None]


def _anomalie_nombre_de_ligne(champ: str, valeur):
    """Nom de l'anomalie pour un nombre de ligne illisible ou hors règles, sinon None."""
    nombre = _lire_nombre(valeur)
    if nombre is None:
        return "invalide"
    if champ == "prix_unitaire_ht" and nombre < 0:  # BR-27 : prix net jamais négatif
        return "invalide"
    if champ == "taux_tva" and (nombre * 100).normalize() not in TAUX_TVA_AUTORISES:  # BR-FR-16
        return "invalide"
    return None


def _anomalies_categorie(position: int, ligne: dict) -> list:
    """Catégorie de TVA connue (BR-FR-15), cohérente avec le taux ; motif d'exonération si besoin (BT-120)."""
    categorie = _texte_cellule(ligne.get("code_categorie_tva")).upper()
    if categorie not in CATEGORIES_TVA:
        return [f"ligne_{position}:code_categorie_tva:invalide"]
    anomalies = []
    taux = _lire_nombre(ligne.get("taux_tva"))
    if taux is not None and (taux == 0) != (categorie != "S"):  # BR-S-05 ; taux nul hors catégorie S
        anomalies.append(f"ligne_{position}:taux_tva:invalide")
    if categorie in CATEGORIES_AVEC_MOTIF and _est_vide(ligne.get("motif_exoneration")):
        anomalies.append(f"ligne_{position}:motif_exoneration")
    code = _code_exoneration(ligne)
    if code and (categorie != "E" or code != CODE_FRANCHISE):
        anomalies.append(f"ligne_{position}:motif_exoneration_code:invalide")
    return anomalies


def _code_exoneration(ligne: dict) -> str:
    """Code BT-121 de la ligne, nettoyé et en majuscules ("" si absent)."""
    return _texte_cellule(ligne.get("motif_exoneration_code")).upper()


def _categorie(ligne: dict) -> str:
    return _texte_cellule(ligne.get("code_categorie_tva")).upper()


def est_en_franchise(facture: dict) -> bool:
    """Vrai si la facture a au moins une ligne et que toutes sont en catégorie E avec le code
    VATEX-FR-FRANCHISE (comparaison après strip().upper())."""
    lignes = facture.get("lignes") or []
    return bool(lignes) and all(
        _categorie(ligne) == "E" and _code_exoneration(ligne) == CODE_FRANCHISE for ligne in lignes)


def _anomalies_coherence_ventilation(facture: dict) -> list:
    """Une seule ventilation E (BR-E-01) : mêmes texte et code sur toutes les lignes E, la première
    ligne E servant de référence. Mélange S et E refusé (périmètre du palier 0)."""
    lignes = facture.get("lignes") or []
    anomalies = []
    if any(_categorie(l) == "S" for l in lignes) and any(_categorie(l) == "E" for l in lignes):
        anomalies.append("lignes:melange_s_e")
    reference = None
    for position, ligne in enumerate(lignes, start=1):
        if _categorie(ligne) != "E":
            continue
        if reference is None:
            reference = ligne
            continue
        if _texte_cellule(ligne.get("motif_exoneration")) != _texte_cellule(reference.get("motif_exoneration")):
            anomalies.append(f"ligne_{position}:motif_exoneration:incoherent")
        if _code_exoneration(ligne) != _code_exoneration(reference):
            anomalies.append(f"ligne_{position}:motif_exoneration_code:incoherent")
    return anomalies


def _anomalies_ligne(position: int, ligne: dict) -> list:
    """Champs obligatoires d'une ligne (quantité, désignation, prix unitaire HT, taux de TVA...)."""
    anomalies = []
    for champ in CHAMPS_LIGNE:
        valeur = ligne.get(champ)
        if _est_vide(valeur):
            anomalies.append(f"ligne_{position}:{champ}")
        elif champ in NOMBRES_LIGNE and _anomalie_nombre_de_ligne(champ, valeur):
            anomalies.append(f"ligne_{position}:{champ}:invalide")
        elif champ == "code_categorie_tva":
            anomalies += [a for a in _anomalies_categorie(position, ligne) if a not in anomalies]
    remise = ligne.get("remise_pct")
    if not _est_vide(remise):
        taux_remise = _lire_nombre(remise)
        if taux_remise is None or not Decimal(0) <= taux_remise < 1:
            anomalies.append(f"ligne_{position}:remise_pct:invalide")
    return anomalies


def _anomalies_lignes(facture: dict) -> list:
    lignes = facture.get("lignes")
    if not lignes:
        return ["lignes"]
    anomalies = []
    for position, ligne in enumerate(lignes, start=1):
        anomalies += _anomalies_ligne(position, ligne)
    return anomalies + _anomalies_coherence_ventilation(facture)


def _anomalies_echeance(facture: dict) -> list:
    """Il faut au moins l'un des deux : date_echeance ou conditions_paiement ("vide" comme _est_vide :
    None, texte vide, espaces seuls ou clé absente). Sinon : "date_echeance_ou_conditions_paiement".
    Source : mention « date ou délai de paiement » (economie.gouv.fr, page « Mentions obligatoires
    d'une facture », 25/02/2026) et règle BR-CO-25 de l'EN 16931. Décision d'Amad du 20/10/2026."""
    if _est_vide(facture.get("date_echeance")) and _est_vide(facture.get("conditions_paiement")):
        return ["date_echeance_ou_conditions_paiement"]
    return []


def _anomalies_tva(facture: dict) -> list:
    """Numéros de TVA du vendeur et du client, exigés au-dessus du seuil. Si total_ht est absent ou
    illisible, le seuil ne peut pas être évalué : on signale "total_ht:invalide" et on n'exige aucune TVA."""
    total = _lire_total_ht(facture.get("total_ht"))
    anomalies = []
    # BR-S-02 (EN 16931) : une ligne au taux normal exige le numéro de TVA du vendeur, quel que soit le total.
    # En franchise (BR-FR-CO-16), le numéro de TVA du vendeur n'est pas exigé : le SIREN est répété en BT-32.
    exiger_vendeur = _a_une_ligne_au_taux_normal(facture) or (
        total is not None and total > SEUIL_TVA_HT and not est_en_franchise(facture))
    if exiger_vendeur and _est_vide(facture.get("vendeur_tva")):
        anomalies.append("vendeur_tva")
    if total is None:
        return ["total_ht:invalide"] + anomalies
    if total > SEUIL_TVA_HT and _est_vide(facture.get("acheteur_tva")):
        anomalies.append("acheteur_tva")
    return anomalies


def _a_une_ligne_au_taux_normal(facture: dict) -> bool:
    lignes = facture.get("lignes") or []
    return any(_categorie(ligne) == "S" for ligne in lignes)


def _anomalies_livraison(facture: dict) -> list:
    """Règle de cohérence interne (pas une règle fiscale) : les trois champs livraison_* sont remplis
    ensemble ou pas du tout."""
    if all(_est_vide(facture.get(c)) for c in CHAMPS_LIVRAISON):
        return []
    anomalies = [c for c in CHAMPS_LIVRAISON if _est_vide(facture.get(c))]
    pays = _pays(facture.get("livraison_pays"))
    if pays and not re.fullmatch(r"[A-Z]{2}", pays):
        anomalies.append("livraison_pays:invalide")
        pays = ""
    pays = pays or _pays(facture.get("acheteur_pays"))  # même repli que generer_xml pour BT-80
    code_postal = facture.get("livraison_cp")
    if not _est_vide(code_postal) and _code_postal_invalide(code_postal, pays):
        anomalies.append("livraison_cp:invalide")
    return anomalies


def controler_mentions(facture: dict) -> list:
    """Retourne la liste des mentions manquantes ou invalides (vide si tout va bien).

    Ordre : champs obligatoires, vendeur, adresses, dates, échéance, TVA, totaux, livraison, lignes.
    La facture reçue n'est pas modifiée.
    """
    anomalies = _anomalies_champs_obligatoires(facture)
    anomalies += _anomalies_vendeur(facture)
    anomalies += _anomalies_adresses(facture)
    anomalies += _anomalies_dates(facture)
    anomalies += _anomalies_echeance(facture)
    anomalies += _anomalies_tva(facture)
    anomalies += _anomalies_totaux(facture)
    anomalies += _anomalies_livraison(facture)
    anomalies += _anomalies_lignes(facture)
    return anomalies
