"""Étape 6 : formulaire /vendeur et écriture de vendeur.json (src/interface/vendeur.py et app.py, dev-interface).

Seule page qui affiche les valeurs privées. Tout se passe dans tmp_path (isoler_vendeur : DOSSIER_PRIVE, GITIGNORE
et lire_tableur.VENDEUR_PRIVE repointés ; garde contre le vrai data/prive/).
Contrat choisi par le testeur :
- champs de formulaire : <input name="<clé>"> pour chaque clé de CLES_VENDEUR_EXIGEES et CLES_VENDEUR_FACULTATIVES ;
  case « Remplacer mon fichier actuel » : name="remplacer" ; jeton : champ caché csrf_token ;
- succès : page 200 qui dit « Fichier enregistré » puis le contrôle de F2026-045 en libellés (aucune valeur) ;
- refus : 422 (ou 200) avec un message en français, fichier non écrit/non modifié ;
- constantes de interface.vendeur : GITIGNORE (fichier .gitignore) et DOSSIER_PRIVE (dossier autorisé), lues à l'appel.
"""
import json
import os
import stat

import pytest

import lire_tableur
from controles_fr import controler_mentions
from lire_tableur import (CLES_VENDEUR_EXIGEES, CLES_VENDEUR_FACULTATIVES, appliquer_vendeur_prive, lire_factures,
                          lire_vendeur_prive)
from tests.aide_vendeur_prive import (ADRESSE_SENTINELLE, SENTINELLES, VRAI_DOSSIER_PRIVE, faux_vendeur,
                                      surveiller_ouvertures)
from tests.interface.conftest import isoler_vendeur, jeton, normaliser, page, texte_page

TOUTES_LES_CLES = CLES_VENDEUR_EXIGEES + CLES_VENDEUR_FACULTATIVES


def _envoyer(client, donnees, avec_jeton=True):
    corps = dict(donnees)
    if avec_jeton:
        corps["csrf_token"] = jeton(client)
    return client.post("/vendeur", data=corps)


def _refus(reponse, vendeur_fichier):
    assert reponse.status_code in (200, 422)
    assert "Fichier enregistré" not in texte_page(reponse)
    return texte_page(reponse)


# --- GET /vendeur ----------------------------------------------------------------------------------------------------

def test_formulaire_vide_quand_le_fichier_n_existe_pas(client, monkeypatch, tmp_path):
    isoler_vendeur(monkeypatch, tmp_path)
    reponse = client.get("/vendeur")
    assert reponse.status_code == 200
    document = page(reponse)
    for cle in TOUTES_LES_CLES:
        champs = document.xpath(f'//input[@name="{cle}"]')
        assert len(champs) == 1, cle
        assert (champs[0].get("value") or "") == "", cle
    assert len(document.xpath('//input[@name="csrf_token"]')) == 1
    assert len(document.xpath('//input[@name="remplacer"]')) == 1


def test_formulaire_en_francais_sans_noms_de_colonne_bruts(client, monkeypatch, tmp_path):
    isoler_vendeur(monkeypatch, tmp_path)
    texte = texte_page(client.get("/vendeur"))
    for cle in TOUTES_LES_CLES:
        assert cle not in texte
    assert "Remplacer mon fichier actuel" in texte


def test_formulaire_prerempli_quand_le_fichier_existe_et_jamais_mis_en_cache(client, monkeypatch, tmp_path):
    isoler_vendeur(monkeypatch, tmp_path, ecrire=True)
    reponse = client.get("/vendeur")
    document = page(reponse)
    for cle, valeur in faux_vendeur().items():
        assert document.xpath(f'//input[@name="{cle}"]/@value') == [valeur], cle
    assert "no-store" in reponse.headers["Cache-Control"]


def test_les_valeurs_privees_n_apparaissent_que_sur_cette_page(client, monkeypatch, tmp_path, sortie):
    isoler_vendeur(monkeypatch, tmp_path, ecrire=True)
    for url in ("/", "/factures/F2026-045", "/factures/F2026-041", "/static/app.js"):
        corps = client.get(url).get_data(as_text=True)
        for sentinelle in SENTINELLES:
            assert sentinelle not in corps, (url, sentinelle)


def test_get_n_ecrit_rien(client, monkeypatch, tmp_path):
    vendeur = isoler_vendeur(monkeypatch, tmp_path)
    client.get("/vendeur")
    assert not vendeur.dossier.exists()


# --- POST /vendeur : succès -------------------------------------------------------------------------------------------

def test_enregistre_le_fichier_complet_en_0600_et_relit_sans_erreur(client, monkeypatch, tmp_path):
    vendeur = isoler_vendeur(monkeypatch, tmp_path)
    reponse = _envoyer(client, faux_vendeur())
    assert reponse.status_code == 200
    assert lire_vendeur_prive(vendeur.fichier) == faux_vendeur()
    assert stat.S_IMODE(vendeur.fichier.stat().st_mode) == 0o600


def test_cree_le_dossier_et_ne_laisse_aucun_fichier_temporaire(client, monkeypatch, tmp_path):
    vendeur = isoler_vendeur(monkeypatch, tmp_path)
    assert not vendeur.dossier.exists()
    _envoyer(client, faux_vendeur())
    assert [p.name for p in vendeur.dossier.iterdir()] == ["vendeur.json"]


def test_ecriture_par_remplacement_atomique(client, monkeypatch, tmp_path):
    vendeur = isoler_vendeur(monkeypatch, tmp_path)
    destinations = []
    reel = os.replace

    def espion(source, destination, *args, **kwargs):
        destinations.append(str(destination))
        return reel(source, destination, *args, **kwargs)

    monkeypatch.setattr(os, "replace", espion)
    _envoyer(client, faux_vendeur())
    assert any(d.endswith("vendeur.json") for d in destinations)


def test_la_reponse_dit_fichier_enregistre_puis_le_controle_sans_aucune_valeur(client, monkeypatch, tmp_path):
    isoler_vendeur(monkeypatch, tmp_path)
    reponse = _envoyer(client, faux_vendeur())
    corps = reponse.get_data(as_text=True)
    for sentinelle in SENTINELLES:
        assert sentinelle not in corps
    texte = texte_page(reponse)
    assert "Fichier enregistré" in texte
    assert "F2026-045" in texte and "Conforme" in texte


def test_vendeur_invalide_est_enregistre_et_le_controle_le_dit_par_libelle(client, monkeypatch, tmp_path):
    vendeur = isoler_vendeur(monkeypatch, tmp_path)
    reponse = _envoyer(client, {**faux_vendeur(), "vendeur_siren": "123456789"})
    texte = texte_page(reponse)
    assert "Fichier enregistré" in texte
    assert "SIREN du vendeur : invalide" in texte
    assert "123456789" not in reponse.get_data(as_text=True)
    assert ADRESSE_SENTINELLE not in reponse.get_data(as_text=True)
    attendu = controler_mentions(appliquer_vendeur_prive(
        next(f for f in lire_factures() if f["numero_facture"] == "F2026-045"),
        lire_vendeur_prive(vendeur.fichier)))
    assert "vendeur_siren:invalide" in attendu


def test_seules_les_cles_admises_sont_ecrites(client, monkeypatch, tmp_path):
    vendeur = isoler_vendeur(monkeypatch, tmp_path)
    _envoyer(client, {**faux_vendeur(), "vendeur_iban": "FR76IBAN_SENTINELLE", "acheteur_siren": "902118769",
                      "remplacer": "on", "csrf_token_en_trop": "x"})
    contenu = json.loads(vendeur.fichier.read_text(encoding="utf-8"))
    assert set(contenu) == set(faux_vendeur())
    assert "IBAN_SENTINELLE" not in vendeur.fichier.read_text(encoding="utf-8")


def test_valeurs_nettoyees_et_champs_facultatifs_vides_omis(client, monkeypatch, tmp_path):
    vendeur = isoler_vendeur(monkeypatch, tmp_path)
    donnees = {k: f"  {v}  " for k, v in faux_vendeur().items()}
    donnees.update(vendeur_tva="", vendeur_rcs="   ", vendeur_capital="", vendeur_adresse_electronique="")
    _envoyer(client, donnees)
    assert json.loads(vendeur.fichier.read_text(encoding="utf-8")) == faux_vendeur()


def test_champ_facultatif_rempli_est_ecrit(client, monkeypatch, tmp_path):
    vendeur = isoler_vendeur(monkeypatch, tmp_path)
    _envoyer(client, {**faux_vendeur(), "vendeur_tva": "FR11732829320"})
    assert lire_vendeur_prive(vendeur.fichier)["vendeur_tva"] == "FR11732829320"


# --- POST /vendeur : refus --------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("cle", CLES_VENDEUR_EXIGEES)
def test_cle_exigee_absente_ou_vide_est_refusee_sans_ecrire(client, monkeypatch, tmp_path, cle):
    vendeur = isoler_vendeur(monkeypatch, tmp_path)
    donnees = faux_vendeur()
    donnees[cle] = "   "
    texte = _refus(_envoyer(client, donnees), vendeur.fichier)
    assert not vendeur.fichier.exists()
    assert cle not in texte


def test_refus_sans_siren_nomme_le_siren_du_vendeur(client, monkeypatch, tmp_path):
    vendeur = isoler_vendeur(monkeypatch, tmp_path)
    donnees = faux_vendeur()
    del donnees["vendeur_siren"]
    texte = _refus(_envoyer(client, donnees), vendeur.fichier)
    assert "SIREN du vendeur" in texte
    assert not vendeur.fichier.exists()


def test_fichier_existant_sans_remplacer_est_refuse_et_inchange(client, monkeypatch, tmp_path):
    vendeur = isoler_vendeur(monkeypatch, tmp_path, ecrire=True)
    avant = vendeur.fichier.read_bytes()
    texte = _refus(_envoyer(client, {**faux_vendeur(), "vendeur_ville": "AutreVille"}), vendeur.fichier)
    assert vendeur.fichier.read_bytes() == avant
    assert "Remplacer" in texte


def test_fichier_existant_avec_remplacer_est_remplace_en_0600(client, monkeypatch, tmp_path):
    vendeur = isoler_vendeur(monkeypatch, tmp_path, ecrire=True)
    _envoyer(client, {**faux_vendeur(), "vendeur_ville": "AutreVille", "remplacer": "on"})
    assert lire_vendeur_prive(vendeur.fichier)["vendeur_ville"] == "AutreVille"
    assert stat.S_IMODE(vendeur.fichier.stat().st_mode) == 0o600


def test_refuse_si_gitignore_n_ignore_pas_data_prive(client, monkeypatch, tmp_path):
    vendeur = isoler_vendeur(monkeypatch, tmp_path)
    vendeur.gitignore.write_text(".env\n__pycache__/\n", encoding="utf-8")
    texte = _refus(_envoyer(client, faux_vendeur()), vendeur.fichier)
    assert "gitignore" in texte.lower()
    assert not vendeur.dossier.exists()


def test_refuse_si_gitignore_est_absent(client, monkeypatch, tmp_path):
    vendeur = isoler_vendeur(monkeypatch, tmp_path)
    vendeur.gitignore.unlink()
    _refus(_envoyer(client, faux_vendeur()), vendeur.fichier)
    assert not vendeur.dossier.exists()


def test_refuse_un_chemin_hors_du_dossier_prive_attendu(client, monkeypatch, tmp_path):
    vendeur = isoler_vendeur(monkeypatch, tmp_path)
    ailleurs = tmp_path / "ailleurs" / "vendeur.json"
    monkeypatch.setattr(lire_tableur, "VENDEUR_PRIVE", ailleurs)
    _refus(_envoyer(client, faux_vendeur()), ailleurs)
    assert not ailleurs.exists() and not ailleurs.parent.exists()


def test_refuse_un_chemin_qui_remonte_par_des_points_points(client, monkeypatch, tmp_path):
    vendeur = isoler_vendeur(monkeypatch, tmp_path)
    piege = vendeur.dossier / ".." / "evade" / "vendeur.json"
    monkeypatch.setattr(lire_tableur, "VENDEUR_PRIVE", piege)
    _refus(_envoyer(client, faux_vendeur()), piege)
    assert not (tmp_path / "evade").exists()


def test_sans_jeton_donne_400_et_n_ecrit_rien(client, monkeypatch, tmp_path):
    vendeur = isoler_vendeur(monkeypatch, tmp_path)
    assert _envoyer(client, faux_vendeur(), avec_jeton=False).status_code == 400
    assert not vendeur.dossier.exists()


def test_le_vrai_dossier_prive_reste_hors_de_portee_des_tests(client, monkeypatch, tmp_path):
    """Garde : même sans repointer, la constante par défaut du module n'est pas écrite par les tests (la garde
    d'accès lève AssertionError si le code visait le vrai data/prive/)."""
    import interface.vendeur as module

    isoler_vendeur(monkeypatch, tmp_path)
    assert module.DOSSIER_PRIVE != VRAI_DOSSIER_PRIVE
