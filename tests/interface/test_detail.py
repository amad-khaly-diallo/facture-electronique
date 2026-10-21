"""Étape 2 : détail d'une facture et validation du numéro (src/interface/app.py, dev-interface)."""
import pytest

from controles_fr import controler_mentions
from generer_xml import montant_fr
from lire_tableur import lire_factures
from tests.aide_vendeur_prive import DEPOT
from tests.aide_vendeur_prive import surveiller_ouvertures
from tests.conftest import FRANCHISE, NUMEROS
from tests.interface.conftest import generer_fichiers, normaliser, page, texte_page

TOUS = NUMEROS + FRANCHISE


def _facture(numero):
    return next(f for f in lire_factures() if f["numero_facture"] == numero)


def _boutons(reponse):
    return page(reponse).xpath("//button")


def _bouton(reponse, mot):
    trouves = [b for b in _boutons(reponse) if mot in normaliser(b.text_content())]
    assert len(trouves) == 1, f"bouton « {mot} » : {len(trouves)} trouvé(s)"
    return trouves[0]


def test_detail_041_lignes_totaux_et_siren_du_client(client):
    facture = _facture("F2026-041")
    reponse = client.get("/factures/F2026-041")
    assert reponse.status_code == 200
    assert len(page(reponse).xpath("//*[@data-ligne]")) == len(facture["lignes"])
    texte = texte_page(reponse)
    for champ in ("total_ht", "total_tva", "total_ttc", "montant_a_payer"):
        assert normaliser(montant_fr(facture[champ])) in texte, champ
    assert str(facture["acheteur_siren"]) in texte
    assert facture["acheteur_raison_sociale"] in texte
    assert facture["vendeur_raison_sociale"] in texte
    assert "Conforme" in texte


@pytest.mark.parametrize("numero", TOUS)
def test_detail_une_ligne_de_tableau_par_ligne_de_facture(client, numero):
    reponse = client.get(f"/factures/{numero}")
    assert reponse.status_code == 200
    assert len(page(reponse).xpath("//*[@data-ligne]")) == len(_facture(numero)["lignes"])


@pytest.mark.parametrize("numero", TOUS)
def test_detail_montants_des_lignes_au_format_montant_fr(client, numero):
    texte = texte_page(client.get(f"/factures/{numero}"))
    for ligne in _facture(numero)["lignes"]:
        assert normaliser(montant_fr(ligne["montant_ht"])) in texte
        assert ligne["designation"] in texte


def test_detail_042_remise_livraison_et_bon_de_commande(client):
    facture = _facture("F2026-042")
    assert any(float(l.get("remise_pct") or 0) == 0.05 for l in facture["lignes"]), "donnée de départ"
    assert facture["livraison_adresse"] and facture["numero_bon_commande"], "donnée de départ"
    texte = texte_page(client.get("/factures/F2026-042"))
    assert "5 %" in texte
    assert str(facture["livraison_adresse"]) in texte
    assert str(facture["numero_bon_commande"]) in texte


def test_detail_043_montre_l_anomalie_et_desactive_generer(client):
    reponse = client.get("/factures/F2026-043")
    assert reponse.status_code == 200
    assert "SIREN du client : manquant" in texte_page(reponse)
    assert "Conforme" not in texte_page(reponse)
    assert _bouton(reponse, "Générer").get("disabled") is not None
    codes = page(reponse).xpath("//*[@data-code]/@data-code")
    assert codes == controler_mentions(_facture("F2026-043"))


def test_detail_044_conforme_sous_le_seuil(client):
    assert "Conforme" in texte_page(client.get("/factures/F2026-044"))


def test_detail_045_affiche_la_mention_de_franchise(client):
    facture = _facture("F2026-045")
    mention = facture["lignes"][0]["motif_exoneration"]
    assert mention == "TVA non applicable, art. 293 B du CGI"
    assert mention in texte_page(client.get("/factures/F2026-045"))


def test_detail_les_codes_bruts_ne_sont_pas_affiches(client):
    texte = texte_page(client.get("/factures/F2026-043"))
    assert "acheteur_siren" not in texte


def test_barre_d_actions_dans_l_ordre_et_etat_initial(client, sortie):
    reponse = client.get("/factures/F2026-041")
    textes = [normaliser(b.text_content()) for b in _boutons(reponse)]
    indices = [next(i for i, t in enumerate(textes) if mot in t) for mot in ("Générer", "Valider", "Importer", "Rafraîchir")]
    assert indices == sorted(indices)
    assert _bouton(reponse, "Générer").get("disabled") is None
    assert _bouton(reponse, "Valider").get("disabled") is not None, "rien n'est généré : Valider désactivé"
    assert _bouton(reponse, "Importer").get("disabled") is not None


def test_bouton_valider_porte_l_attribut_d_attente(client, sortie):
    assert _bouton(client.get("/factures/F2026-041"), "Valider").get("data-attente") is not None


def test_apres_generation_le_detail_affiche_apercu_et_liens(client, sortie, factures):
    """Choix du testeur : si les fichiers existent au chargement, la page rend l'iframe, les deux liens
    et active Valider (l'état vient du disque, pas seulement du JavaScript)."""
    generer_fichiers("F2026-041", sortie, factures)
    reponse = client.get("/factures/F2026-041")
    document = page(reponse)
    cadres = document.xpath("//iframe/@src")
    assert len(cadres) == 1 and cadres[0].startswith("/factures/F2026-041/pdf")
    texte = texte_page(reponse)
    assert "Télécharger le PDF" in texte and "Télécharger le XML" in texte
    liens = document.xpath("//a/@href")
    assert any("/factures/F2026-041/xml" in l for l in liens)
    assert any("/factures/F2026-041/pdf" in l and "telecharger=1" in l for l in liens)
    assert _bouton(reponse, "Valider").get("disabled") is None


def test_sans_generation_pas_d_apercu(client, sortie):
    assert page(client.get("/factures/F2026-041")).xpath("//iframe") == []


# --- Numéro validé avant tout chemin ----------------------------------------------------------------------------------

def test_facture_inconnue_donne_404(client):
    assert client.get("/factures/F2026-999").status_code == 404


@pytest.mark.parametrize("url", [
    "/factures/..%2F..%2Fetc%2Fpasswd",
    "/factures/F2026-041%2F..",
    "/factures/" + "A" * 36,
    "/factures/F2026 041",
    "/factures/F2026-041.pdf",
    "/factures/..",
    "/factures/F2026-041%00",
    "/factures/F2026-041%0A",
    "/factures/%2e%2e%2f%2e%2e%2fetc%2fpasswd",
    "/factures/..%2F..%2Fetc%2Fpasswd/pdf",
    "/factures/..%2F..%2Fetc%2Fpasswd/xml",
    "/factures/F2026-041%2F../pdf",
    "/factures/" + "A" * 36 + "/pdf",
    "/factures/F2026-041.xml/xml",
])
def test_numero_invalide_donne_404_et_n_ouvre_aucun_fichier_hors_du_perimetre(client, sortie, monkeypatch, url):
    with surveiller_ouvertures(monkeypatch) as ouverts:
        reponse = client.get(url)
    assert reponse.status_code == 404
    assert [p for p in ouverts if "passwd" in p] == []
    assert [p for p in ouverts if p.startswith(str(sortie))] == []


@pytest.mark.parametrize("numero", ["..%2F..%2Fetc%2Fpasswd", "F2026-041%2F..", "A" * 36, "F2026 041", "F2026-999"])
@pytest.mark.parametrize("action", ["generer", "valider"])
def test_actions_avec_un_numero_invalide_donnent_404_et_n_ecrivent_rien(client, sortie, faux_mustang, numero, action):
    from tests.interface.conftest import poster

    appels = faux_mustang("<validation><summary status=\"valid\"/></validation>")
    reponse = poster(client, f"/api/factures/{numero}/{action}", json={"vendeur_prive": False})
    assert reponse.status_code == 404
    assert list(sortie.rglob("*")) == []
    assert appels == []


def test_numero_de_35_caracteres_valides_mais_inconnu_donne_404_pas_500(client):
    assert client.get("/factures/" + "A" * 35).status_code == 404
