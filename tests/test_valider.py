"""Tests unitaires de la recherche du validateur Mustang."""
import pytest

import valider


def test_trouve_le_jar_le_plus_recent(tmp_path, monkeypatch):
    (tmp_path / "Mustang-CLI-2.25.0.jar").write_bytes(b"")
    (tmp_path / "Mustang-CLI-2.26.0.jar").write_bytes(b"")
    monkeypatch.setattr(valider, "OUTILS", tmp_path)
    assert valider.trouver_mustang().name == "Mustang-CLI-2.26.0.jar"


def test_message_clair_si_mustang_absent(tmp_path, monkeypatch):
    monkeypatch.setattr(valider, "OUTILS", tmp_path)
    with pytest.raises(SystemExit) as erreur:
        valider.trouver_mustang()
    assert "Mustang" in str(erreur.value)
