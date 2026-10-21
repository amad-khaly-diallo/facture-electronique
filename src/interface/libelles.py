"""Traduction en français des codes renvoyés par controles_fr.controler_mentions.

Ce module ne fait que traduire : il ne contrôle rien. Sources des libellés : docs/04 (mentions obligatoires,
contrôles de l'étape 7b, franchise en base de TVA) et la docstring de src/controles_fr.py.
"""
import re

CHAMPS = {
    "numero_facture": "Numéro de facture",
    "type_document": "Type de document",
    "date_emission": "Date d'émission",
    "date_livraison_prestation": "Date de livraison ou de prestation",
    "date_echeance": "Date d'échéance",
    "conditions_paiement": "Conditions de paiement",
    "devise": "Devise",
    "numero_bon_commande": "Numéro de bon de commande",
    "vendeur_raison_sociale": "Nom du vendeur",
    "vendeur_forme_juridique": "Forme juridique du vendeur",
    "vendeur_siren": "SIREN du vendeur",
    "vendeur_tva": "Numéro de TVA du vendeur",
    "vendeur_adresse": "Adresse du vendeur",
    "vendeur_cp": "Code postal du vendeur",
    "vendeur_ville": "Ville du vendeur",
    "vendeur_pays": "Pays du vendeur",
    "vendeur_capital": "Capital du vendeur",
    "vendeur_rcs": "RCS du vendeur",
    "vendeur_adresse_electronique": "Adresse électronique du vendeur",
    "acheteur_raison_sociale": "Nom du client",
    "acheteur_siren": "SIREN du client",
    "acheteur_tva": "Numéro de TVA du client",
    "acheteur_adresse": "Adresse du client",
    "acheteur_cp": "Code postal du client",
    "acheteur_ville": "Ville du client",
    "acheteur_pays": "Pays du client",
    "acheteur_adresse_electronique": "Adresse électronique du client",
    "livraison_adresse": "Adresse de livraison",
    "livraison_cp": "Code postal de livraison",
    "livraison_ville": "Ville de livraison",
    "livraison_pays": "Pays de livraison",
    "nature_operation": "Nature de l'opération",
    "escompte": "Conditions d'escompte",
    "penalites_retard": "Pénalités de retard",
    "indemnite_recouvrement": "Indemnité forfaitaire de recouvrement",
    "total_ht": "Total HT",
    "total_tva": "Total de TVA",
    "total_ttc": "Total TTC",
    "montant_a_payer": "Net à payer",
}

# Début de libellé pour une ligne : « Ligne 2, <libellé> ».
CHAMPS_LIGNE = {
    "designation": "désignation",
    "quantite": "quantité",
    "unite_code": "unité",
    "prix_unitaire_ht": "prix unitaire HT",
    "remise_pct": "remise",
    "taux_tva": "taux de TVA",
    "code_categorie_tva": "catégorie de TVA",
    "montant_ht": "montant HT",
    "motif_exoneration": "motif d'exonération",
    "motif_exoneration_code": "code du motif d'exonération",
}

# Codes qui ne suivent pas la forme « champ » ou « champ:problème ».
CAS_PARTICULIERS = {
    "date_echeance_ou_conditions_paiement": ("Date d'échéance ou conditions de paiement",
                                             "manquantes toutes les deux"),
    "lignes": ("Lignes de la facture", "aucune ligne"),
    "lignes:melange_s_e": ("Lignes", "taux normal et franchise mélangés, non pris en charge"),
    # controles_fr : forme « EI » dont le nom du vendeur ne porte pas la mention « EI » (loi du 14/02/2022).
    "vendeur_raison_sociale:invalide": ("Nom du vendeur", "la mention « EI » manque"),
}

PROBLEMES = {"invalide": "invalide", "incoherent": "différent de la première ligne"}
# Pour les motifs d'exonération, la référence est la première ligne exonérée (BR-E-01), pas la première ligne.
PROBLEMES_EXONERATION = {"incoherent": "différent de la première ligne exonérée"}
CHAMPS_EXONERATION = ("motif_exoneration", "motif_exoneration_code")
A_VERIFIER = "à vérifier"

NATURES_OPERATION = {"BIENS": "Livraison de biens", "SERVICES": "Prestation de services",
                     "MIXTE": "Biens et services"}
UNITES = {"C62": "unité", "DAY": "jour", "HUR": "heure"}

_LIGNE = re.compile(r"ligne_(\d+)")


def _resultat(code: str, champ: str, probleme: str) -> dict:
    return {"code": code, "champ": champ, "probleme": probleme, "texte": f"{champ} : {probleme}"}


def _inconnu(code: str) -> dict:
    return _resultat(code, code, A_VERIFIER)


def libelle_anomalie(code: str) -> dict:
    """{"code", "champ", "probleme", "texte"} pour un code de controler_mentions. Jamais d'exception."""
    code = str(code)
    if code in CAS_PARTICULIERS:
        champ, probleme = CAS_PARTICULIERS[code]
        return _resultat(code, champ, probleme)
    morceaux = code.split(":")
    ligne = _LIGNE.fullmatch(morceaux[0])
    if ligne:
        if len(morceaux) < 2 or morceaux[1] not in CHAMPS_LIGNE or len(morceaux) > 3:
            return _inconnu(code)
        champ = f"Ligne {int(ligne.group(1))}, {CHAMPS_LIGNE[morceaux[1]]}"
        suite = morceaux[2:]
        if suite and suite[0] in PROBLEMES_EXONERATION and morceaux[1] in CHAMPS_EXONERATION:
            return _resultat(code, champ, PROBLEMES_EXONERATION[suite[0]])
    else:
        if morceaux[0] not in CHAMPS or len(morceaux) > 2:
            return _inconnu(code)
        champ = CHAMPS[morceaux[0]]
        suite = morceaux[1:]
    if not suite:
        return _resultat(code, champ, "manquant")
    if suite[0] in PROBLEMES:
        return _resultat(code, champ, PROBLEMES[suite[0]])
    return _inconnu(code)
