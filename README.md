# Facture électronique : palier 0

Test de faisabilité : partir des factures d'un « outil maison » (ici un tableur),
produire un Factur-X valide au profil EN 16931, l'envoyer dans le bac à sable
de B2Brouter et récupérer son statut.

Le palier 0 est réussi quand une facture fictive est acceptée dans le bac à sable.

## Installation

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env   # déjà fait sur ce poste
```

Le validateur Mustang est dans `outils/` (Java requis).

## Chaîne de traitement

| Étape | Script | État |
| --- | --- | --- |
| 1. Lire le tableur | `src/lire_tableur.py` | prêt, testé |
| 2. Contrôler les mentions obligatoires | `src/controles_fr.py` | prêt, testé (en-tête, totaux et lignes) |
| 3. Générer le XML CII | `src/generer_xml.py` | prêt, testé (étape 8, 20/10 ; franchise en base de TVA ajoutée le 20/10) |
| 4. Valider | `src/valider.py` | prêt, testé (booléen lu dans le résumé global Mustang) |
| 5. Créer le Factur-X | `src/creer_facturx.py` | prêt, testé (PDF/A-3 validé par Mustang, franchise incluse) |
| 6. Envoyer et suivre | `src/envoyer_b2brouter.py` | `ping` et import prêts, testés ; essai de F2026-041 refusé (422, vendeur hors du compte) ; nouvel essai avec F2026-045 à faire |

## Tests

```bash
pytest                    # unitaires et spécifications, sans réseau
pytest -m integration tests/integration/test_mustang.py   # validation Mustang (XML et PDF)
```

Produire les fichiers dans `output/` :

```bash
python src/generer_xml.py     # un XML CII par facture
python src/creer_facturx.py   # un PDF Factur-X par facture complète ; les autres sont refusées avec la raison
```

Les tests des modules pas encore écrits sont marqués `xfail` : ils décrivent le comportement attendu.

## Règles

- Uniquement des clés `test_` ou `stag_`. Le script refuse toute autre clé.
- `.env` ne quitte jamais l'ordinateur.
