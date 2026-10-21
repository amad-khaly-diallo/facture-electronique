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


# --- executer_mustang et resumer_rapport (plan 2026-10-21-interface-web, étape 4, agent dev-xml) -------------------
# Rapports réels de Mustang 2.26.0 capturés en local sur des factures fictives : tests/interface/rapports/.
# Constat du 21/10/2026 : les notices sont des éléments <notice type="27" ...> (comme <error> et <warning type="4">).

import subprocess as _subprocess
from pathlib import Path as _Path

RAPPORTS = _Path(__file__).resolve().parent / "interface" / "rapports"
REGLES_BR_DE = {"BR-DE-1", "BR-DE-2", "BR-DE-15", "BR-DE-21"}


def _rapport_capture(nom):
    return (RAPPORTS / nom).read_text(encoding="utf-8")


def test_executer_mustang_rend_stdout_et_stderr_et_la_bonne_commande(faux_mustang):
    appels = faux_mustang(_Resultat(stdout="A", stderr="B"))
    sortie = valider.executer_mustang("x.pdf")
    assert isinstance(sortie, str)
    assert "A" in sortie and "B" in sortie
    commande = appels[0]
    assert commande[0] == "java" and commande[1] == "-jar"
    assert commande[commande.index("--action") + 1] == "validate"
    assert "--disable-file-logging" in commande
    assert commande[commande.index("--source") + 1] == "x.pdf"


def test_executer_mustang_passe_le_delai_de_180_secondes(faux_mustang, monkeypatch):
    faux_mustang(_Resultat(stdout="A"))
    delais = []

    def _run(commande, *args, **kwargs):
        delais.append(kwargs.get("timeout"))
        return _Resultat(stdout="A")

    monkeypatch.setattr(valider.subprocess, "run", _run)
    valider.executer_mustang("x.pdf")
    assert delais == [180]


def test_executer_mustang_delai_depasse_leve_runtimeerror_avec_180(faux_mustang, monkeypatch):
    faux_mustang(_Resultat())

    def _run(*args, **kwargs):
        raise _subprocess.TimeoutExpired("java", 180)

    monkeypatch.setattr(valider.subprocess, "run", _run)
    with pytest.raises(RuntimeError, match="180"):
        valider.executer_mustang("x.pdf")


def test_executer_mustang_java_absent_leve_runtimeerror_avec_java(faux_mustang, monkeypatch):
    faux_mustang(_Resultat())

    def _run(*args, **kwargs):
        raise FileNotFoundError("java")

    monkeypatch.setattr(valider.subprocess, "run", _run)
    with pytest.raises(RuntimeError, match="Java"):
        valider.executer_mustang("x.pdf")


def test_executer_mustang_sans_jar_laisse_trouver_mustang_quitter(tmp_path, monkeypatch):
    monkeypatch.setattr(valider, "OUTILS", tmp_path)
    with pytest.raises(SystemExit):
        valider.executer_mustang("x.pdf")


def test_resumer_rapport_041_pdf_valide_avec_les_quatre_notices_br_de():
    resume = valider.resumer_rapport(_rapport_capture("F2026-041_pdf.xml"))
    assert set(resume) >= {"statut", "erreurs", "avertissements", "notices"}
    assert resume["statut"] == "valid"
    assert resume["erreurs"] == [] and resume["avertissements"] == []
    assert len(resume["notices"]) == 4
    assert {n["regle"] for n in resume["notices"]} == REGLES_BR_DE


def test_resumer_rapport_043_xml_valide_avec_les_trois_avertissements_br_fr():
    resume = valider.resumer_rapport(_rapport_capture("F2026-043_xml.xml"))
    assert resume["statut"] == "valid"
    assert resume["erreurs"] == []
    assert len(resume["avertissements"]) == 3
    assert {a["regle"] for a in resume["avertissements"]} == {"BR-FR-11", "BR-FR-12", "BR-FR-21"}
    assert REGLES_BR_DE <= {n["regle"] for n in resume["notices"]}
    assert len(resume["notices"]) == 5  # les quatre BR-DE et PEPPOL-EN16931-R010


def test_resumer_rapport_invalide_reel_donne_les_cinq_erreurs():
    resume = valider.resumer_rapport(_rapport_capture("invalide_xml.xml"))
    assert resume["statut"] == "invalid"
    assert {e["regle"] for e in resume["erreurs"]} == {"BR-E-01", "BR-E-08", "BR-E-09", "BR-E-10", "BR-S-01"}
    assert len(resume["erreurs"]) == 5


@pytest.mark.parametrize("nom", ["F2026-041_pdf.xml", "F2026-043_xml.xml", "invalide_xml.xml"])
def test_messages_nettoyes_et_non_vides(nom):
    resume = valider.resumer_rapport(_rapport_capture(nom))
    for liste in (resume["erreurs"], resume["avertissements"], resume["notices"]):
        for element in liste:
            assert set(element) == {"regle", "message"}
            assert element["message"] and element["message"] == " ".join(element["message"].split())
            assert "<" not in element["message"]


def test_message_d_une_notice_garde_son_texte():
    resume = valider.resumer_rapport(_rapport_capture("F2026-041_pdf.xml"))
    message = next(n["message"] for n in resume["notices"] if n["regle"] == "BR-DE-1")
    assert "PAYMENT INSTRUCTIONS" in message


def test_resumer_rapport_statut_global_prime_sur_la_section_interne():
    rapport = ('<?xml version="1.0"?><validation><xml><messages><error type="4">[BR-CO-15] Total faux</error>'
               '</messages><summary status="valid"/></xml><summary status="invalid"/></validation>')
    resume = valider.resumer_rapport(rapport)
    assert resume["statut"] == "invalid"
    assert len(resume["erreurs"]) == 1
    assert resume["erreurs"][0]["regle"] == "BR-CO-15"


def test_resumer_rapport_lit_aussi_les_messages_de_la_section_pdf():
    rapport = ('<?xml version="1.0"?><validation><xml><messages></messages><summary status="valid"/></xml>'
               '<messages><error type="1">Police non incorporée</error></messages>'
               '<summary status="invalid"/></validation>')
    resume = valider.resumer_rapport(rapport)
    assert resume["statut"] == "invalid"
    assert resume["erreurs"] == [{"regle": "", "message": "Police non incorporée"}]


@pytest.mark.parametrize("rapport", [
    "",
    "pas un rapport",
    '<validation><xml><summary status="valid"/></xml></validation>',
    '<validation><summary status="valid"',
])
def test_resumer_rapport_sans_resume_global_leve_valueerror(rapport):
    with pytest.raises(ValueError):
        valider.resumer_rapport(rapport)


def test_resumer_rapport_ne_modifie_pas_statut_global_ni_valider(faux_mustang):
    """valider() et statut_global() sont inchangés : même statut lu sur le rapport réel."""
    rapport = _rapport_capture("F2026-043_xml.xml")
    assert valider.statut_global(rapport) == valider.resumer_rapport(rapport)["statut"] == "valid"
    faux_mustang(_Resultat(stdout=rapport))
    assert valider.valider("x.xml") is True
