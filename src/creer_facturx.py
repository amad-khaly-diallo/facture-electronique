"""Étape 10 : fabriquer le Factur-X d'une facture (PDF lisible + XML CII embarqué).

Le problème : une facture électronique doit être lue par une machine (le XML) et, pendant la transition,
souvent aussi par un humain. Factur-X met les deux dans un seul fichier : un PDF/A-3 qui affiche la
facture et qui transporte le XML en pièce jointe (factur-x.xml).

Déroulé de creer_facturx(facture) :
1. controles_fr.controler_mentions : refus (ValueError) si une mention obligatoire manque ;
2. generer_xml : XML CII EN 16931 (mêmes calculs de montants que le PDF) ;
3. dessiner_pdf : PDF lisible avec reportlab, polices incorporées (exigence PDF/A) ;
4. ajouter_profil_couleur : profil sRGB déclaré (« OutputIntent », exigence PDF/A) ;
5. bibliothèque factur-x : XML joint, métadonnées XMP PDF/A-3 et Factur-X.

Lancement : python src/creer_facturx.py  (écrit output/<numero>.pdf pour chaque facture complète)
"""
import os
import sys
from decimal import Decimal
from io import BytesIO
from pathlib import Path

import facturx
import reportlab
from PIL import ImageCms
from pypdf import PdfWriter
from pypdf.generic import (ArrayObject, DictionaryObject, NameObject, NumberObject, StreamObject,
                           TextStringObject)
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from reportlab.platypus.doctemplate import LayoutError

from controles_fr import controler_mentions
from generer_xml import (NATURES_OPERATION, NOTE_OPTION_DEBITS, _nature, _normaliser, _texte, calculer_lignes,
                         calculer_totaux, ecrire_sans_collision, generer_xml,
                         informations_legales_vendeur, lancer_commande, montant_fr)
from lire_tableur import lire_factures

SORTIE = Path(__file__).resolve().parent.parent / "output"

# Polices Bitstream Vera, livrées avec reportlab : elles sont incorporées dans le PDF (PDF/A l'exige ;
# les polices standard comme Helvetica ne le sont pas).
DOSSIER_POLICES = os.path.join(os.path.dirname(reportlab.__file__), "fonts")
POLICE, POLICE_GRAS = "Vera", "VeraBd"
pdfmetrics.registerFont(TTFont(POLICE, os.path.join(DOSSIER_POLICES, "Vera.ttf")))
pdfmetrics.registerFont(TTFont(POLICE_GRAS, os.path.join(DOSSIER_POLICES, "VeraBd.ttf")))

# Caractères présents dans les deux polices (normale et grasse) : les autres sont refusés.
CARACTERES_DE_LA_POLICE = (set(pdfmetrics.getFont(POLICE).face.charToGlyph)
                           & set(pdfmetrics.getFont(POLICE_GRAS).face.charToGlyph))
# Espaces que Word ou Excel insèrent (fine insécable, fine, insécable) et que la police n'a pas toutes.
ESPACES_SPECIALES = ("\u202f", "\u2009", "\u00a0")

# Codes d'unité UN/ECE rec. 20 utilisés dans le tableur, en clair pour le lecteur humain.
UNITES = {"C62": "unité", "HUR": "heure", "DAY": "jour", "KGM": "kg", "MTR": "m", "LTR": "l"}

STYLE = ParagraphStyle("normal", fontName=POLICE, fontSize=9, leading=12)
STYLE_PETIT = ParagraphStyle("petit", parent=STYLE, fontSize=8, leading=10)
STYLE_GRAS = ParagraphStyle("gras", parent=STYLE, fontName=POLICE_GRAS)
STYLE_TITRE = ParagraphStyle("titre", parent=STYLE, fontName=POLICE_GRAS, fontSize=18, leading=22)
STYLE_DROITE = ParagraphStyle("droite", parent=STYLE, alignment=TA_RIGHT)
STYLE_GRAS_DROITE = ParagraphStyle("gras_droite", parent=STYLE_GRAS, alignment=TA_RIGHT)
GRIS = colors.Color(0.93, 0.93, 0.93)
# Mentions légales affichées en clair, avec leur libellé (le texte vient du tableur).
MENTIONS_LEGALES = (
    ("escompte", "Escompte"),
    ("penalites_retard", "Pénalités de retard"),
    ("indemnite_recouvrement", "Frais de recouvrement"),
)
# Police par défaut des cellules de tableau : sans elle, reportlab déclare Helvetica (non incorporée).
POLICE_DES_CELLULES = ("FONTNAME", (0, 0), (-1, -1), POLICE)


# --- Formats français --------------------------------------------------------

def _decimal(valeur) -> Decimal:
    return Decimal(str(valeur))


def _nombre_fr(valeur) -> str:
    """Nombre sans zéros inutiles, virgule décimale : 6 donne « 6 », 1.5 donne « 1,5 »."""
    texte = format(_decimal(valeur).normalize(), "f")
    return texte.replace(".", ",")


def _pourcentage_fr(fraction) -> str:
    """Fraction du tableur en pourcentage : 0.2 donne « 20 % », 0.055 donne « 5,5 % »."""
    return f"{_nombre_fr(_decimal(fraction) * 100)} %"


def _date_fr(date) -> str:
    return date.strftime("%d/%m/%Y")


def _texte_affichable(texte) -> str:
    """Texte prêt pour la police : espaces spéciales (fine, insécable) remplacées par une espace normale ;
    ValueError si un caractère manque dans la police (il s'afficherait en carré vide, interdit en PDF/A)."""
    texte = str(texte)
    for espace in ESPACES_SPECIALES + ("\r\n", "\n", "\r", "\t"):  # retours à la ligne d'une cellule Excel
        texte = texte.replace(espace, " ")
    absents = sorted({c for c in texte if ord(c) not in CARACTERES_DE_LA_POLICE})
    if absents:
        raise ValueError(f"caractère non affichable dans le PDF : {' '.join(absents)!r} dans {texte[:60]!r}")
    return texte


def _p(texte, style=STYLE) -> Paragraph:
    """Paragraphe ; le texte du tableur est échappé (un « & » ou un « < » ne casse pas la mise en page)."""
    texte = _texte_affichable(texte).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return Paragraph(texte, style)


# --- Blocs du PDF ------------------------------------------------------------

def _bloc_partie(titre: str, facture: dict, prefixe: str) -> list:
    """Nom, adresse, SIREN et numéro de TVA du vendeur ou du client."""
    lignes = [_p(titre, STYLE_PETIT), _p(_texte(facture[f"{prefixe}_raison_sociale"]), STYLE_GRAS)]
    if prefixe == "vendeur" and informations_legales_vendeur(facture):
        lignes.append(_p(informations_legales_vendeur(facture), STYLE_PETIT))  # BT-33, R123-237
    lignes += [_p(_texte(facture[f"{prefixe}_adresse"])),
              _p(f"{_texte(facture[f'{prefixe}_cp'])} {_texte(facture[f'{prefixe}_ville'])} "
                 f"({_texte(facture[f'{prefixe}_pays'])})")]
    if _texte(facture.get(f"{prefixe}_siren")):
        lignes.append(_p(f"SIREN {_texte(facture[f'{prefixe}_siren'])}"))
    if _texte(facture.get(f"{prefixe}_tva")):
        lignes.append(_p(f"N° TVA intracommunautaire {_texte(facture[f'{prefixe}_tva'])}"))
    return lignes


def _tableau_simple(lignes: list, largeurs: list) -> Table:
    tableau = Table(lignes, colWidths=largeurs, hAlign="LEFT")
    tableau.setStyle(TableStyle([POLICE_DES_CELLULES, ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                 ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    return tableau


def _en_tete(facture: dict) -> list:
    infos = [
        [_p("Numéro"), _p(_texte(facture["numero_facture"]), STYLE_GRAS)],
        [_p("Date d'émission"), _p(_date_fr(facture["date_emission"]))],
        [_p("Date de livraison ou de prestation"), _p(_date_fr(facture["date_livraison_prestation"]))],
    ]
    if _texte(facture.get("numero_bon_commande")):
        infos.append([_p("Bon de commande"), _p(_texte(facture["numero_bon_commande"]))])
    infos.append([_p("Nature de l'opération"), _p(NATURES_OPERATION[_nature(facture)])])
    return [
        _tableau_simple([[_p("FACTURE", STYLE_TITRE), _tableau_simple(infos, [55 * mm, 45 * mm])]],
                        [80 * mm, 100 * mm]),
        Spacer(1, 6 * mm),
        _tableau_simple([[_bloc_partie("Vendeur", facture, "vendeur"),
                          _bloc_partie("Client", facture, "acheteur")]], [90 * mm, 90 * mm]),
    ]


def _livraison(facture: dict) -> list:
    if not _texte(facture.get("livraison_adresse")):
        return []
    pays = _texte(facture.get("livraison_pays")) or _texte(facture.get("acheteur_pays"))
    adresse = (f"{_texte(facture['livraison_adresse'])}, {_texte(facture['livraison_cp'])} "
               f"{_texte(facture['livraison_ville'])} ({pays})")
    return [Spacer(1, 3 * mm), _p(f"Adresse de livraison : {adresse}")]


def _tableau_lignes(calculees: list) -> Table:
    """Désignation, quantité, unité, prix unitaire HT brut, remise par unité, prix net, total HT, TVA.

    Le total se calcule sur le prix net, remise arrondie par unité (même calcul que le XML, BT-146 à BT-148) :
    le lecteur peut refaire quantité x prix net.
    """
    entete = ["Désignation", "Qté", "Unité", "PU HT", "Remise", "PU net", "Total HT", "TVA"]
    lignes = [[_p(t, STYLE_GRAS if i < 3 else STYLE_GRAS_DROITE) for i, t in enumerate(entete)]]
    for element in calculees:
        ligne = element["ligne"]
        remise = _p("", STYLE_DROITE)
        if element["remise"]:  # remise par unité, puis le pourcentage sur une seconde ligne
            remise = [_p(montant_fr(element["remise"]), STYLE_DROITE),
                      _p(f"({_pourcentage_fr(ligne['remise_pct'])})", STYLE_DROITE)]
        unite = _texte(ligne["unite_code"])
        lignes.append([
            _p(_texte(ligne["designation"])), _p(_nombre_fr(ligne["quantite"]), STYLE_DROITE),
            _p(UNITES.get(unite, unite)), _p(montant_fr(element["brut"]), STYLE_DROITE),
            remise, _p(montant_fr(element["net"]), STYLE_DROITE),
            _p(montant_fr(element["total"]), STYLE_DROITE),
            _p(_pourcentage_fr(ligne["taux_tva"]), STYLE_DROITE),
        ])
    largeurs = [44 * mm, 11 * mm, 14 * mm, 23 * mm, 23 * mm, 23 * mm, 25 * mm, 17 * mm]
    tableau = Table(lignes, colWidths=largeurs, repeatRows=1)
    tableau.setStyle(TableStyle([
        POLICE_DES_CELLULES,
        ("BACKGROUND", (0, 0), (-1, 0), GRIS),
        ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.grey),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    return tableau


def _totaux(totaux: dict) -> Table:
    lignes = [[_p("Total HT"), _p(montant_fr(totaux["total_ht"]), STYLE_DROITE)]]
    for r in totaux["recapitulatif"]:
        # Franchise : la ligne porte la mention (décision 6 du plan), pas « TVA 0 % sur... » qui ferait lire un taux.
        libelle = r.get("motif") or f"TVA {_nombre_fr(r['taux'])} % sur {montant_fr(r['base'])}"
        lignes.append([_p(libelle), _p(montant_fr(r["tva"]), STYLE_DROITE)])
    lignes += [[_p("Total TTC", STYLE_GRAS), _p(montant_fr(totaux["total_ttc"]), STYLE_DROITE)],
               [_p("Net à payer", STYLE_GRAS), _p(montant_fr(totaux["montant_a_payer"]), STYLE_DROITE)]]
    tableau = Table(lignes, colWidths=[60 * mm, 30 * mm], hAlign="RIGHT")
    tableau.setStyle(TableStyle([POLICE_DES_CELLULES, ("LINEABOVE", (0, -2), (-1, -2), 0.5, colors.black),
                                 ("BACKGROUND", (0, -1), (-1, -1), GRIS)]))
    return tableau


def _paiement_et_mentions(facture: dict, totaux: dict) -> list:
    """Conditions de paiement, échéance et mentions légales (escompte, pénalités, indemnité, débits)."""
    blocs = [_p("Paiement", STYLE_GRAS)]
    if _texte(facture.get("conditions_paiement")):
        blocs.append(_p(f"Conditions : {_texte(facture['conditions_paiement'])}"))
    if _texte(facture.get("date_echeance")):
        blocs.append(_p(f"Date d'échéance : {_date_fr(facture['date_echeance'])}"))
    blocs += [Spacer(1, 3 * mm), _p("Mentions légales", STYLE_GRAS)]
    for champ, libelle in MENTIONS_LEGALES:
        if _texte(facture.get(champ)):
            blocs.append(_p(f"{libelle} : {_texte(facture[champ])}"))
    if _normaliser(facture.get("option_tva_debits")) == "oui":
        blocs.append(_p(NOTE_OPTION_DEBITS))
    for r in totaux["recapitulatif"]:
        if r.get("motif"):  # franchise en base de TVA : texte du tableur (BT-120), jamais écrit par le code
            blocs.append(_p(r["motif"]))
    return blocs


def dessiner_pdf(facture: dict, calculees: list, totaux: dict) -> bytes:
    """PDF lisible de la facture (A4), avec les montants déjà calculés pour le XML."""
    tampon = BytesIO()
    numero = _texte(facture["numero_facture"])
    document = SimpleDocTemplate(
        tampon, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm, bottomMargin=15 * mm,
        title=f"Facture {numero}", author=_texte(facture["vendeur_raison_sociale"]), lang="fr-FR",
        initialFontName=POLICE,  # police de départ des pages ; sinon Helvetica, non incorporée
    )
    contenu = _en_tete(facture) + _livraison(facture)
    contenu += [Spacer(1, 6 * mm), _tableau_lignes(calculees), Spacer(1, 4 * mm), _totaux(totaux),
                Spacer(1, 6 * mm)]
    contenu += _paiement_et_mentions(facture, totaux)
    contenu += [Spacer(1, 8 * mm),
                _p("Facture électronique au format Factur-X (profil EN 16931) : "
                   "les données structurées sont jointes au fichier (factur-x.xml).", STYLE_PETIT)]
    pied = _pied_de_page(numero)
    try:
        document.build(contenu, onFirstPage=pied, onLaterPages=pied)
    except LayoutError as erreur:  # un texte plus haut qu'une page, par exemple
        raise ValueError(f"{numero} : mise en page impossible ({erreur})") from erreur
    return tampon.getvalue()


def _pied_de_page(numero: str):
    """Numéro de facture et de page en bas de chaque page (utile dès la deuxième page)."""
    texte_numero = _texte_affichable(numero)

    def dessiner(canevas, document):
        canevas.saveState()
        canevas.setFont(POLICE, 8)
        canevas.drawRightString(A4[0] - 15 * mm, 8 * mm, f"Facture {texte_numero} - page {document.page}")
        canevas.restoreState()

    return dessiner


# --- PDF/A et Factur-X -------------------------------------------------------

def ajouter_profil_couleur(pdf: bytes) -> bytes:
    """Déclare le profil de couleur sRGB du document (OutputIntent), exigé par PDF/A (ISO 19005-3, 6.2.4.3).

    Le profil ICC est fabriqué par Pillow (littleCMS) : aucun fichier à télécharger.
    """
    profil = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    ecrivain = PdfWriter(clone_from=BytesIO(pdf))
    flux = StreamObject()
    flux.set_data(profil)
    flux[NameObject("/N")] = NumberObject(3)  # 3 composantes : rouge, vert, bleu
    intention = DictionaryObject({
        NameObject("/Type"): NameObject("/OutputIntent"),
        NameObject("/S"): NameObject("/GTS_PDFA1"),
        NameObject("/OutputConditionIdentifier"): TextStringObject("sRGB"),
        NameObject("/Info"): TextStringObject("sRGB IEC61966-2.1"),
        # _add_object : méthode interne de pypdf, sans équivalent public pour créer un objet indirect.
        NameObject("/DestOutputProfile"): ecrivain._add_object(flux),
    })
    ecrivain.root_object[NameObject("/OutputIntents")] = ArrayObject([ecrivain._add_object(intention)])
    sortie = BytesIO()
    ecrivain.write(sortie)
    return sortie.getvalue()


def creer_facturx(facture: dict) -> bytes:
    """Factur-X (profil EN 16931) de la facture, en octets. ValueError si une mention manque."""
    anomalies = controler_mentions(facture)
    if anomalies:
        raise ValueError(f"{facture.get('numero_facture')} : mentions manquantes ou invalides : "
                         + ", ".join(anomalies))
    xml = generer_xml(facture)
    calculees = calculer_lignes(facture)
    pdf = ajouter_profil_couleur(dessiner_pdf(facture, calculees, calculer_totaux(calculees)))
    # AFRelationship « Alternative » : le XML dit la même chose que le PDF (profil EN 16931). Admis par la
    # spécification Factur-X 1.07.2, § 6.2.2 (lu dans une source secondaire) ; Mustang 2.26.0 l'accepte.
    numero = _texte(facture["numero_facture"])
    vendeur = _texte(facture["vendeur_raison_sociale"])
    metadonnees = {  # sinon la bibliothèque écrit titre et sujet en anglais
        "author": vendeur,
        "keywords": "Facture, Factur-X",
        "title": f"{vendeur} : facture {numero}",
        "subject": f"Facture {numero} du {_date_fr(facture['date_emission'])} émise par {vendeur}",
    }
    return facturx.generate_from_binary(pdf, xml, flavor="factur-x", level="en16931",
                                        pdf_metadata=metadonnees, lang="fr-FR", afrelationship="alternative")


def ecrire_factures():
    SORTIE.mkdir(exist_ok=True)
    ecrire_sans_collision(lire_factures(), SORTIE, "pdf", creer_facturx)


def main(argv=None) -> int:
    """Sans option : un PDF par facture du tableur, dans SORTIE. Avec `--vendeur-prive NUMERO` : seulement
    cette facture, avec le vendeur du fichier privé, dans SORTIE/prive (code 1 et message court si le
    fichier privé est absent ou invalide ; rien n'est écrit, jamais de repli sur le vendeur fictif)."""
    code = lancer_commande(sys.argv[1:] if argv is None else argv, creer_facturx, "pdf", SORTIE)
    if code is None:
        ecrire_factures()
        return 0
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
