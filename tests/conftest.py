"""Fixtures partagées. Les tests s'appuient sur les 4 factures fictives du tableur."""
import copy
from decimal import Decimal

import pytest

from lire_tableur import lire_factures

NUMEROS = ["F2026-041", "F2026-042", "F2026-043", "F2026-044"]
VALIDES = ["F2026-041", "F2026-042", "F2026-044"]  # F2026-043 n'a pas de SIREN client, volontairement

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
