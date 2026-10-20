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
| 2. Contrôler les mentions françaises | `src/controles_fr.py` | prêt, testé |
| 3. Générer le XML CII | `src/generer_xml.py` | prêt, testé (étape 8, 20/10) |
| 4. Valider | `src/valider.py` | prêt, testé (booléen lu dans le résumé global Mustang) |
| 5. Créer le Factur-X | `src/creer_facturx.py` | à écrire |
| 6. Envoyer et suivre | `src/envoyer_b2brouter.py` | `ping` prêt et testé, import spécifié |

## Tests

```bash
pytest                    # unitaires et spécifications, sans réseau
pytest -m integration     # Mustang et bac à sable B2Brouter
```

Les tests des modules pas encore écrits sont marqués `xfail` : ils décrivent le comportement attendu.

## Règles

- Uniquement des clés `test_` ou `stag_`. Le script refuse toute autre clé.
- `.env` ne quitte jamais l'ordinateur.
