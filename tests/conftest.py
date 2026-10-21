"""Fixtures partagées. Les tests s'appuient sur les 4 factures fictives du tableur."""
import copy
from decimal import Decimal

import pytest

import lire_tableur
from lire_tableur import lire_factures

NUMEROS = ["F2026-041", "F2026-042", "F2026-043", "F2026-044"]
VALIDES = ["F2026-041", "F2026-042", "F2026-044"]  # F2026-043 n'a pas de SIREN client, volontairement
# F2026-045 : vendeur EI en franchise en base de TVA, sans numéro de TVA. Hors NUMEROS et VALIDES exprès : des tests
# écrits pour une SARL avec numéro de TVA (BT-33 « SARL au capital... », BT-31) échoueraient sur elle.
# F2026-046 : copie de F2026-045 (seul le numéro change), pour un nouvel import en mode vendeur réel (045 est déjà prise).
FRANCHISE = ["F2026-045", "F2026-046"]

# Valeur d'origine de la constante, gardée pour le test qui vérifie son emplacement (la fixture ci-dessous la remplace).
VENDEUR_PRIVE_ORIGINAL = lire_tableur.VENDEUR_PRIVE

NS = {
    "rsm": "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100",
    "ram": "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100",
    "udt": "urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100",
}


@pytest.fixture(scope="session")
def factures():
    return lire_factures()


@pytest.fixture
def facture_par_numero(factures):
    """Retourne une copie modifiable de la facture demandée."""
    index = {f["numero_facture"]: f for f in factures}

    def _get(numero):
        return copy.deepcopy(index[numero])

    return _get


@pytest.fixture
def ns():
    return NS


def montant(valeur) -> Decimal:
    """Convertit un montant du tableur en Decimal arrondi au centime."""
    return Decimal(str(valeur)).quantize(Decimal("0.01"))


@pytest.fixture(autouse=True)
def _vendeur_prive_inexistant(monkeypatch, tmp_path_factory):
    """Protège data/prive/ pour tous les tests : VENDEUR_PRIVE pointe vers un chemin inexistant de tmp.

    Un test qui a besoin d'un faux fichier repointe lui-même la constante (tests/aide_vendeur_prive.py).
    Seuls les modules déjà importés sont réglés : envoyer_b2brouter lit .env à l'import, on ne l'importe pas ici.
    """
    import sys

    inexistant = tmp_path_factory.mktemp("garde_prive") / "absent" / "vendeur.json"
    monkeypatch.setattr(lire_tableur, "VENDEUR_PRIVE", inexistant)
    for nom in ("generer_xml", "creer_facturx", "envoyer_b2brouter"):
        module = sys.modules.get(nom)
        if module is not None and hasattr(module, "VENDEUR_PRIVE"):
            monkeypatch.setattr(module, "VENDEUR_PRIVE", inexistant)
