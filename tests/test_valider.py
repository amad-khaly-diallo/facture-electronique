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


# --- valider() : lecture du statut du rapport Mustang (décision d'Amad du 20/10/2026) ---

class _Resultat:
    def __init__(self, stdout="", stderr="", returncode=0):
        self.stdout, self.stderr, self.returncode = stdout, stderr, returncode


@pytest.fixture
def faux_mustang(tmp_path, monkeypatch):
    """Remplace subprocess.run (pas de Java) et enregistre la commande lancée."""
    (tmp_path / "Mustang-CLI-2.26.0.jar").write_bytes(b"")
    monkeypatch.setattr(valider, "OUTILS", tmp_path)
    appels = []

    def _regler(resultat):
        def _faux_run(commande, *args, **kwargs):
            appels.append(commande)
            return resultat
        monkeypatch.setattr(valider.subprocess, "run", _faux_run)
        return appels

    return _regler


RAPPORT_VALIDE = '<?xml version="1.0"?><validation><summary status="valid"/></validation>'
RAPPORT_INVALIDE = '<?xml version="1.0"?><validation><summary status="invalid"/></validation>'


def test_valider_renvoie_true_si_statut_valid(faux_mustang):
    faux_mustang(_Resultat(stdout=RAPPORT_VALIDE))
    assert valider.valider("facture.xml") is True


def test_valider_renvoie_false_si_statut_invalid(faux_mustang):
    faux_mustang(_Resultat(stdout=RAPPORT_INVALIDE))
    assert valider.valider("facture.xml") is False


def test_valider_statut_invalid_n_est_pas_pris_pour_valid(faux_mustang):
    faux_mustang(_Resultat(stdout=RAPPORT_INVALIDE, returncode=0))
    assert valider.valider("facture.xml") is False, "'invalid' contient 'valid' : lire le statut entier"


def test_valider_ignore_le_code_retour_et_lit_le_statut(faux_mustang):
    faux_mustang(_Resultat(stdout=RAPPORT_VALIDE, returncode=1))
    assert valider.valider("facture.xml") is True
    faux_mustang(_Resultat(stdout=RAPPORT_INVALIDE, returncode=0))
    assert valider.valider("facture.xml") is False


def test_valider_lit_aussi_la_sortie_d_erreur(faux_mustang):
    faux_mustang(_Resultat(stdout="", stderr=RAPPORT_VALIDE))
    assert valider.valider("facture.xml") is True


def test_valider_renvoie_false_sans_rapport(faux_mustang):
    faux_mustang(_Resultat(stdout="", stderr="Exception in thread main", returncode=1))
    assert valider.valider("facture.xml") is False


def test_valider_accepte_les_apostrophes_dans_le_statut(faux_mustang):
    faux_mustang(_Resultat(stdout=(
        "<?xml version='1.0' encoding='UTF-8'?>"
        "<validation filename='F.xml'>"
        "<xml><info><version>2</version></info><messages></messages><summary status='valid'/></xml>"
        "<messages></messages><summary status='valid'/></validation>")))
    assert valider.valider("facture.xml") is True


def test_valider_lance_mustang_sans_journal_sur_disque(faux_mustang):
    appels = faux_mustang(_Resultat(stdout=RAPPORT_VALIDE))
    valider.valider("output/F2026-041.xml")
    commande = appels[0]
    assert "--disable-file-logging" in commande
    assert commande[commande.index("--action") + 1] == "validate"
    assert commande[commande.index("--source") + 1] == "output/F2026-041.xml"
    assert commande[0] == "java" and commande[1] == "-jar"


# --- Étape 8, corrections du relecteur : le statut GLOBAL fait foi ---
# Structure réelle d'un rapport Mustang 2.26.0 (constatée sur output/F2026-041.xml) :
# <validation><xml>...<summary status="valid"/></xml><messages></messages><summary status="valid"/></validation>
# Le résumé global est le dernier enfant direct de <validation> ; celui de <xml> vient en premier.

def _rapport(interne, global_=None):
    fin = f'<summary status="{global_}"/>' if global_ else ""
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<validation filename="F.xml">'
            f'<xml><info><version>2</version></info><messages></messages><summary status="{interne}"/></xml>'
            f'<messages></messages>{fin}</validation>')


def test_valider_section_interne_valid_mais_resume_global_invalid_renvoie_false(faux_mustang):
    faux_mustang(_Resultat(stdout=_rapport("valid", "invalid")))
    assert valider.valider("facture.xml") is False, "le premier status= (section interne) ne doit pas l'emporter"


def test_valider_section_interne_et_resume_global_valid_renvoie_true(faux_mustang):
    faux_mustang(_Resultat(stdout=_rapport("valid", "valid")))
    assert valider.valider("facture.xml") is True


def test_valider_section_interne_et_resume_global_invalid_renvoie_false(faux_mustang):
    faux_mustang(_Resultat(stdout=_rapport("invalid", "invalid")))
    assert valider.valider("facture.xml") is False


def test_valider_rapport_sans_resume_global_renvoie_false(faux_mustang):
    """Rapport tronqué : seule la section interne est valid, pas de résumé global -> on ne conclut pas valid."""
    faux_mustang(_Resultat(stdout=_rapport("valid")))
    assert valider.valider("facture.xml") is False


# --- Étape 8 : délai maximal sur l'appel à Mustang ---

def test_valider_renvoie_false_si_mustang_depasse_le_delai(faux_mustang, monkeypatch):
    faux_mustang(_Resultat(stdout=RAPPORT_VALIDE))

    def _expire(commande, *args, **kwargs):
        raise valider.subprocess.TimeoutExpired(cmd=commande, timeout=180)

    monkeypatch.setattr(valider.subprocess, "run", _expire)
    assert valider.valider("facture.xml") is False


def test_valider_passe_un_delai_de_180_secondes_a_subprocess_run(faux_mustang, monkeypatch):
    faux_mustang(_Resultat(stdout=RAPPORT_VALIDE))
    recus = {}

    def _espion(commande, *args, **kwargs):
        recus.update(kwargs)
        return _Resultat(stdout=RAPPORT_VALIDE)

    monkeypatch.setattr(valider.subprocess, "run", _espion)
    valider.valider("facture.xml")
    assert recus.get("timeout") == 180


# --- statut_global() : analyse directe du rapport (spécification d'Amad, 20/10/2026) ---
# Structure réelle Mustang 2.26.0 (constatée sur output/F2026-041.xml, messages abrégés) :
# <validation filename= datetime=><xml><info>...</info><messages>...</messages><summary status=/></xml>
#   <messages></messages><summary status=/></validation>

def test_statut_global_renvoie_valid_si_tout_est_valide():
    rapport = ('<?xml version="1.0" encoding="UTF-8"?>\n'
               '<validation filename="F.xml" datetime="2026-10-20 12:00:00">'
               '<xml><info><version>2</version><rules><fired>14</fired><failed>0</failed></rules></info>'
               '<messages><warning type="4">...</warning></messages><summary status="valid"/></xml>'
               '<messages></messages><summary status="valid"/></validation>')
    assert valider.statut_global(rapport) == "valid"


def test_statut_global_renvoie_invalid_si_section_valide_mais_resume_global_invalide():
    rapport = ('<?xml version="1.0" encoding="UTF-8"?>\n'
               '<validation filename="F.xml" datetime="2026-10-20 12:00:00">'
               '<xml><info><version>2</version></info><messages></messages><summary status="valid"/></xml>'
               '<messages></messages><summary status="invalid"/></validation>')
    assert valider.statut_global(rapport) == "invalid"


def test_statut_global_leve_valueerror_sans_resume_global():
    rapport = ('<?xml version="1.0" encoding="UTF-8"?>\n'
               '<validation filename="F.xml" datetime="2026-10-20 12:00:00">'
               '<xml><info><version>2</version></info><messages></messages><summary status="valid"/></xml>'
               '<messages></messages></validation>')
    with pytest.raises(ValueError):
        valider.statut_global(rapport)


def test_valider_ne_propage_pas_la_valueerror_sans_resume_global(faux_mustang):
    faux_mustang(_Resultat(stdout=_rapport("valid")))
    try:
        resultat = valider.valider("facture.xml")
    except ValueError as erreur:
        pytest.fail(f"valider() ne doit pas propager ValueError : {erreur}")
    assert resultat is False


def test_valider_ecrit_un_message_sur_stderr_sans_resume_global(faux_mustang, capsys):
    faux_mustang(_Resultat(stdout=_rapport("valid")))
    valider.valider("facture.xml")
    assert capsys.readouterr().err.strip() != ""
