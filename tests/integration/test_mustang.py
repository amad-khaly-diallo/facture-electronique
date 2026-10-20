"""Intégration avec le validateur Mustang. Lancer avec : pytest -m integration"""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.conftest import VALIDES

pytestmark = pytest.mark.integration

OUTILS = Path(__file__).resolve().parents[2] / "outils"
JARS = sorted(OUTILS.glob("Mustang-CLI*.jar"))

besoin_mustang = pytest.mark.skipif(not JARS or not shutil.which("java"), reason="Mustang ou Java absent")


@besoin_mustang
def test_mustang_s_execute():
    resultat = subprocess.run(["java", "-jar", str(JARS[-1]), "--help"], capture_output=True, text=True, timeout=120)
    assert "Mustang" in (resultat.stdout + resultat.stderr)


@besoin_mustang
@pytest.mark.xfail(raises=NotImplementedError, reason="generer_xml non implémenté", strict=False)
@pytest.mark.parametrize("numero", VALIDES)
def test_mustang_valide_nos_xml(facture_par_numero, tmp_path, numero):
    from generer_xml import generer_xml

    fichier = tmp_path / f"{numero}.xml"
    fichier.write_bytes(generer_xml(facture_par_numero(numero)))
    resultat = subprocess.run(
        ["java", "-jar", str(JARS[-1]), "--action", "validate", "--source", str(fichier), "--disable-file-logging"],
        capture_output=True, text=True, timeout=180,
    )
    sortie = resultat.stdout + resultat.stderr
    assert re.search(r"status=[\"']valid[\"']", sortie), sortie[-2000:]
