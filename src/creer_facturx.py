"""Étape 4 : glisser le XML validé dans un PDF pour obtenir un fichier Factur-X.

Il faut un PDF « visuel » de la facture (n'importe quel PDF lisible pour commencer),
puis la bibliothèque factur-x y insère le XML.
À écrire mardi, une fois que generer_xml.py produit un XML valide.
"""


def creer_facturx(pdf_visuel: str, xml: bytes, sortie: str) -> None:
    # Piste : from facturx import generate_from_file
    # generate_from_file(pdf_visuel, xml, output_pdf_file=sortie, flavor="factur-x", level="en16931")
    # Vérifie la signature exacte dans la documentation de factur-x.
    raise NotImplementedError("À écrire après generer_xml.py")
