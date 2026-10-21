"""Étape 2 : formats d'affichage (src/interface/formats.py, agent dev-interface). Affichage seulement."""
import pytest


@pytest.mark.parametrize("fraction, attendu", [(0.2, "20 %"), (0.055, "5,5 %"), (0, "0 %"), (0.05, "5 %"),
                                               (0.1, "10 %"), (0.21, "21 %")])
def test_formater_taux(fraction, attendu):
    from interface.formats import formater_taux

    assert formater_taux(fraction) == attendu
