"""Intégration avec le bac à sable B2Brouter : lecture seule, aucun envoi.
Lancer avec : pytest -m integration. Ignoré si .env ou la clé de test manque.
"""
import pytest
import requests

import envoyer_b2brouter as api

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not api.CLE.startswith(("test_", "stag_")), reason="pas de clé de test dans .env"),
]


def test_le_bac_a_sable_repond_et_connait_le_compte():
    reponse = requests.get(f"{api.BASE}/accounts", params={"offset": 0, "limit": 25}, headers=api._entetes(), timeout=api.TIMEOUT)
    assert reponse.status_code == 200
    ids = [str(c.get("id")) for c in reponse.json().get("accounts", [])]
    assert api.ACCOUNT_ID in ids
